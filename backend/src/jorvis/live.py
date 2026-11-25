"""Gemini Live session: audio relay, push-to-talk turns, transcripts, tool calls, reconnects."""

from __future__ import annotations

import array
import asyncio
import json
import logging
import re
from typing import Awaitable, Callable

from google import genai
from google.genai import types

from .config import Settings
from .confirm import ConfirmGate
from .paths import PathGuard
from .prompts import system_instruction
from .tasks import TaskManager
from .tools import REGISTRY
from .tools.screen import take_image

log = logging.getLogger("jorvis.live")
EmitJson = Callable[[dict], Awaitable[None]]
EmitAudio = Callable[[bytes], Awaitable[None]]
MIC_MIME = "audio/pcm;rate=16000"
SILENCE_PEAK = 300  # int16 peak below this for a whole turn = the mic delivered silence
REPLY_TIMEOUT_S = 15  # no reply this long after the user finished = stuck session
# Fast path for "stop": cancel running work as soon as the words are transcribed,
# instead of waiting ~2-3 s for the model to decide to call cancel_task.
STOP_WORDS = re.compile(r"^\W*(?:\w+\W+)?(stop|cancel|abort|wait|hold on|never ?mind)\b", re.IGNORECASE)


class LiveSession:
    def __init__(self, cfg: Settings, guard: PathGuard, tasks: TaskManager, confirm: ConfirmGate,
                 emit: EmitJson, emit_audio: EmitAudio):
        self.cfg = cfg
        self.guard = guard
        self.tasks = tasks
        self.confirm = confirm
        self.emit = emit
        self.emit_audio = emit_audio
        self.non_blocking = cfg.tool_mode != "blocking"
        self.session: genai.live.AsyncSession | None = None
        self.connected = asyncio.Event()
        self.resume_handle: str | None = None
        self.ptt_active = False
        self.turn = 0
        self._sent_audio = False
        self._audio_bytes = 0
        self._audio_peak = 0
        self._replied = True
        self._watchdog: asyncio.Task | None = None
        self._heard = ""
        self._stop_checked = True
        self._reconnect = asyncio.Event()

    # --- config ------------------------------------------------------------
    def _config(self) -> types.LiveConnectConfig:
        decls = [spec.declaration(self.non_blocking) for spec in REGISTRY.values()]
        return types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            system_instruction=system_instruction(self.guard),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.cfg.voice)
                ),
                language_code="en-US",
            ),
            tools=[types.Tool(function_declarations=decls), types.Tool(google_search=types.GoogleSearch())],
            input_audio_transcription=types.AudioTranscriptionConfig(language_codes=["en-US"]),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            # Push-to-talk: we mark turn edges ourselves; the key press interrupts Jorvis.
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(disabled=True),
                activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS,
            ),
            session_resumption=types.SessionResumptionConfig(handle=self.resume_handle),
            context_window_compression=types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow(),
            ),
        )

    # --- lifecycle ---------------------------------------------------------
    async def run_forever(self) -> None:
        if not self.cfg.api_key:
            await self.emit({"type": "connection", "status": "offline",
                             "message": "GEMINI_API_KEY is missing. Add it to the .env file and restart."})
            return
        # google-genai 3.x defaults to API v1, whose Live endpoint returns HTTP 404; Live lives on v1beta.
        client = genai.Client(api_key=self.cfg.api_key, http_options=types.HttpOptions(api_version="v1beta"))
        backoff = 1.0
        while True:
            try:
                await self.emit({"type": "connection", "status": "connecting"})
                async with client.aio.live.connect(model=self.cfg.model, config=self._config()) as session:
                    self.session = session
                    self.connected.set()
                    backoff = 1.0
                    await self.emit({"type": "connection", "status": "online", "model": self.cfg.model})
                    log.info("live session open (resumed=%s)", bool(self.resume_handle))
                    recv = asyncio.create_task(self._receive_loop(session))
                    wait_reconnect = asyncio.create_task(self._reconnect.wait())
                    done, _ = await asyncio.wait({recv, wait_reconnect}, return_when=asyncio.FIRST_COMPLETED)
                    for t in (recv, wait_reconnect):
                        if t not in done:
                            t.cancel()
                    if recv in done and recv.exception():
                        raise recv.exception()  # type: ignore[misc]
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.warning("live session dropped: %s", exc)
                msg = str(exc)
                if "not found or expired" in msg or "session expired" in msg.lower():
                    # the resumption handle is dead: retrying with it loops forever; start a fresh session
                    log.info("resumption handle expired; starting a new session")
                    self.resume_handle = None
                if "API key" in msg or "PERMISSION_DENIED" in msg or ("1008" in msg and "key" in msg.lower()):
                    await self.emit({"type": "connection", "status": "offline",
                                     "message": "Gemini rejected the API key. Check .env."})
                    return
                if "not found" in msg.lower() and "model" in msg.lower():
                    await self.emit({"type": "connection", "status": "offline",
                                     "message": f"Model {self.cfg.model} isn't available. Set JORVIS_MODEL in .env."})
                    return
            finally:
                self.session = None
                self.connected.clear()
                self._reconnect.clear()
                self.ptt_active = False
            await self.emit({"type": "connection", "status": "reconnecting"})
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 15)

    async def _receive_loop(self, session: genai.live.AsyncSession) -> None:
        while True:
            async for msg in session.receive():
                await self._handle(msg)

    # --- push-to-talk -----------------------------------------------------
    async def ptt_down(self) -> None:
        if not self.session:
            await self.emit({"type": "error", "message": "Jorvis is offline — reconnecting."})
            return
        self.ptt_active = True
        self._sent_audio = False
        self._audio_bytes = 0
        self._audio_peak = 0
        self._heard = ""
        self._stop_checked = False
        self.turn += 1
        await self.emit({"type": "state", "state": "listening", "turn": self.turn})
        await self.session.send_realtime_input(activity_start=types.ActivityStart())

    async def audio(self, pcm: bytes) -> None:
        if self.ptt_active and self.session:
            self._sent_audio = True
            self._audio_bytes += len(pcm)
            samples = array.array("h")
            samples.frombytes(pcm[: len(pcm) // 2 * 2])
            if samples:
                self._audio_peak = max(self._audio_peak, max(samples), -min(samples))
            await self.session.send_realtime_input(audio=types.Blob(data=pcm, mime_type=MIC_MIME))

    async def ptt_up(self) -> None:
        if not self.session or not self.ptt_active:
            return
        self.ptt_active = False
        await self.session.send_realtime_input(activity_end=types.ActivityEnd())
        seconds = self._audio_bytes / 2 / 16000
        log.info("turn %d: %.1fs of audio, peak %d/32767", self.turn, seconds, self._audio_peak)
        if self._sent_audio and self._audio_peak < SILENCE_PEAK:
            # The mic delivered only silence (wrong device, muted, MicStream not connected...).
            await self.emit({"type": "error", "message": "I didn't hear anything. Check the microphone "
                             "(tray menu → Microphone) and try again."})
            await self.emit({"type": "state", "state": "idle", "turn": self.turn})
        elif self._sent_audio:
            self.confirm.note_user_turn()
            self._replied = False
            await self.emit({"type": "state", "state": "thinking", "turn": self.turn})
            if self._watchdog:
                self._watchdog.cancel()
            self._watchdog = asyncio.create_task(self._reply_watchdog(self.turn))
        else:
            await self.emit({"type": "state", "state": "idle", "turn": self.turn})

    async def send_text(self, text: str, shown: str | None = None) -> None:
        """A turn typed in the island's panel: same flow as a spoken one, without audio."""
        text = (text or "").strip()[:4000]
        if not text:
            return
        if not self.session:
            await self.emit({"type": "error", "message": "Jorvis is offline — reconnecting."})
            return
        self.ptt_active = False
        self._stop_checked = True
        self.turn += 1
        self.confirm.note_user_turn()
        self._replied = False
        log.info("turn %d: typed, %d chars", self.turn, len(text))
        await self.emit({"type": "state", "state": "thinking", "turn": self.turn})
        await self.emit({"type": "caption", "who": "user", "turn": self.turn, "delta": (shown or text)[:600]})
        if self._watchdog:
            self._watchdog.cancel()
        self._watchdog = asyncio.create_task(self._reply_watchdog(self.turn))
        await self.session.send_client_content(
            turns=types.Content(role="user", parts=[types.Part(text=text)]), turn_complete=True
        )

    def new_session(self) -> None:
        """Forget the conversation: stop running work and reconnect without the resumption handle."""
        self.resume_handle = None
        self.tasks.cancel("all")
        self.request_reconnect()

    async def _reply_watchdog(self, turn: int) -> None:
        """Gemini occasionally never answers a turn (stale session). Don't leave the user on 'Thinking…'."""
        await asyncio.sleep(REPLY_TIMEOUT_S)
        if self._replied or turn != self.turn or self.ptt_active:
            return
        log.warning("turn %d: no reply after %ss — reconnecting the Live session", turn, REPLY_TIMEOUT_S)
        await self.emit({"type": "error", "message": "Gemini didn't answer. I've reconnected — please try again."})
        await self.emit({"type": "state", "state": "idle", "turn": turn})
        self.request_reconnect()

    async def notify(self, text: str) -> None:
        """Tell the model about something that happened outside the voice channel (e.g. a button)."""
        if self.session:
            await self.session.send_client_content(
                turns=types.Content(role="user", parts=[types.Part(text=text)]), turn_complete=True
            )

    async def _check_stop(self, delta: str, force: bool = False) -> None:
        """Cancel running work the moment a turn starts with a stop word."""
        if self._stop_checked:
            return
        self._heard += delta
        if not force and len(self._heard.split()) < 2 and not re.search(r"[.!?,]", self._heard):
            return  # wait for a couple of words (or the model's reply) before deciding
        self._stop_checked = True
        if STOP_WORDS.match(self._heard) and (self.tasks.running or self.confirm.pending_ids):
            cancelled = self.tasks.cancel("all")
            log.info("voice stop detected (%r): cancelled %s", self._heard, cancelled)
            await self.emit({"type": "voice_stop", "cancelled": cancelled})

    def request_reconnect(self) -> None:
        self._reconnect.set()

    # --- server messages ----------------------------------------------------
    async def _handle(self, msg: types.LiveServerMessage) -> None:
        sc = msg.server_content
        if msg.tool_call or (sc and (sc.model_turn or sc.output_transcription or sc.turn_complete)):
            self._replied = True
        if sc:
            if sc.interrupted:
                await self.emit({"type": "interrupted"})
            if sc.input_transcription and sc.input_transcription.text:
                await self.emit({"type": "caption", "who": "user", "turn": self.turn,
                                 "delta": sc.input_transcription.text})
                await self._check_stop(sc.input_transcription.text)
            if sc.output_transcription and sc.output_transcription.text:
                await self._check_stop("", force=True)  # a lone "Stop" is decided once Jorvis replies
                await self.emit({"type": "caption", "who": "jorvis", "turn": self.turn,
                                 "delta": sc.output_transcription.text})
            if sc.model_turn:
                for part in sc.model_turn.parts or []:
                    if part.inline_data and part.inline_data.data:
                        await self.emit_audio(part.inline_data.data)
            if sc.turn_complete:
                await self.emit({"type": "turn_complete", "turn": self.turn})

        if msg.tool_call:
            for fc in msg.tool_call.function_calls or []:
                await self._dispatch(fc)

        if msg.tool_call_cancellation and msg.tool_call_cancellation.ids:
            for cid in msg.tool_call_cancellation.ids:
                self.tasks.cancel(cid)

        upd = msg.session_resumption_update
        if upd and upd.resumable and upd.new_handle:
            self.resume_handle = upd.new_handle

        if msg.go_away:
            log.info("server go_away (time left %s) — reconnecting with resumption", msg.go_away.time_left)
            self.request_reconnect()

    async def _dispatch(self, fc: types.FunctionCall) -> None:
        name, call_id, args = fc.name or "", fc.id, dict(fc.args or {})
        log.info("tool call %s %s", name, json.dumps(args)[:300])
        session = self.session

        async def on_done(result: dict) -> None:
            if self.session is not session or session is None:
                return  # session was replaced; the model will not expect this answer
            image = take_image(call_id) if call_id else None
            if image:
                # look_at_screen: the screenshot goes into the conversation just before the tool's answer
                await session.send_realtime_input(video=types.Blob(data=image, mime_type="image/jpeg"))
            resp = types.FunctionResponse(id=call_id, name=name, response=result)
            if self.non_blocking:
                if result.get("error_code") == "cancelled":
                    resp.scheduling = types.FunctionResponseScheduling.SILENT
                else:
                    # WHEN_IDLE for confirmations too: INTERRUPT while Jorvis was mid-sentence
                    # produced off-topic speech in testing (2026-11-24).
                    resp.scheduling = types.FunctionResponseScheduling.WHEN_IDLE
            await session.send_tool_response(function_responses=[resp])

        self.tasks.start(name, args, call_id, on_done)
