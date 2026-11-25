"""End-to-end voice test: acts as the island, speaks pre-recorded WAVs into the real backend.

Start the backend first (separate terminal):   JORVIS_PORT=8799 uv run python -m jorvis
Then:                                          uv run python scripts/e2e_voice.py [port]

Each WAV (16 kHz mono PCM16, tests/audio/*.wav) is streamed as push-to-talk audio. The script
prints captions, tool steps and confirmations, and saves Jorvis's spoken replies to logs/e2e/*.wav.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
import wave
from pathlib import Path

import websockets

HERE = Path(__file__).resolve().parent
AUDIO = HERE.parent / "tests" / "audio"
OUT = HERE.parents[1] / "logs" / "e2e"
FRAME = 1280  # 40 ms of 16 kHz PCM16


def pcm(name: str) -> bytes:
    with wave.open(str(AUDIO / f"{name}.wav")) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2
        return w.readframes(w.getnframes())


class FakeIsland:
    def __init__(self, ws):
        self.ws = ws
        self.audio = bytearray()
        self.events: list[dict] = []
        self.running: set[str] = set()
        self.last_event = time.monotonic()
        self.turn_done = asyncio.Event()

    async def reader(self) -> None:
        async for frame in self.ws:
            self.last_event = time.monotonic()
            if isinstance(frame, bytes):
                self.audio.extend(frame)
                continue
            ev = json.loads(frame)
            self.events.append(ev)
            t = ev["type"]
            if t == "task_started":
                self.running.add(ev["id"])
                print(f"    ▶ {ev['title']}")
            elif t == "task_progress":
                print(f"      · {ev['text']}")
            elif t == "task_done":
                self.running.discard(ev["id"])
                print(f"    {'✓' if ev['status'] == 'ok' else '•'} {ev['status']}: {ev['summary']}")
            elif t == "confirm_request":
                print(f"    ? CONFIRM {ev['question']} {ev['details']}")
            elif t == "confirm_resolved":
                print(f"    ? resolved approved={ev['approved']} via {ev['source']}")
            elif t in ("error", "connection", "interrupted"):
                print(f"    ! {ev}")
            elif t == "turn_complete":
                self.turn_done.set()

    def captions(self, who: str, since: int) -> str:
        return "".join(e["delta"] for e in self.events[since:] if e["type"] == "caption" and e["who"] == who)

    async def say(self, name: str, settle: float = 4.0, cut_after: float | None = None) -> None:
        """Speak a WAV. With cut_after, stop waiting after that many seconds (next WAV barges in)."""
        mark = len(self.events)
        self.audio.clear()
        self.turn_done.clear()
        print(f"\n>>> {name}" + (f"  (next utterance barges in after {cut_after}s)" if cut_after else ""))
        await self.ws.send(json.dumps({"type": "ptt_down"}))
        data = pcm(name)
        for i in range(0, len(data), FRAME):
            await self.ws.send(data[i:i + FRAME])
            await asyncio.sleep(0.02)  # ~2x real time
        await self.ws.send(json.dumps({"type": "ptt_up"}))
        t0 = time.monotonic()
        # Wait until Jorvis is quiet: turn complete, no running tools, no traffic for `settle` s.
        while time.monotonic() - t0 < 90:
            await asyncio.sleep(0.25)
            if cut_after is not None and time.monotonic() - t0 >= cut_after:
                break
            quiet = time.monotonic() - self.last_event > settle
            if quiet and not self.running and self.turn_done.is_set():
                break
        print(f"    heard : {self.captions('user', mark).strip()!r}")
        print(f"    jorvis: {self.captions('jorvis', mark).strip()!r}")
        print(f"    audio : {len(self.audio) / 48000:.1f}s")
        OUT.mkdir(parents=True, exist_ok=True)
        with wave.open(str(OUT / f"{name}-reply.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(bytes(self.audio))


async def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8799
    async with websockets.connect(f"ws://127.0.0.1:{port}", max_size=2**22) as ws:
        isl = FakeIsland(ws)
        reader = asyncio.create_task(isl.reader())
        for _ in range(60):
            if any(e.get("type") == "connection" and e.get("status") == "online" for e in isl.events):
                break
            await asyncio.sleep(0.5)
        else:
            print("backend never came online")
            return
        # "name@3" = speak name, then barge in with the next utterance 3 s after releasing the key.
        for arg in sys.argv[2:] or ["01-list", "02-summary", "03-delete", "04-no", "05-missing"]:
            name, _, cut = arg.partition("@")
            await isl.say(name, cut_after=float(cut) if cut else None)
        reader.cancel()


asyncio.run(main())
