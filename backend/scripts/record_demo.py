"""Record an automated demo video of the real Jorvis app.

Synthesized voice commands (tests/audio/*.wav) are spoken into the live session through the
dev-only /driver socket, while the real island window shows every state. ffmpeg records the
screen; the soundtrack is rebuilt from the exact audio that was exchanged:
  - the user's (synthesized) commands, placed at the moment they were sent,
  - Jorvis's real speech from Gemini, placed the way the island plays it (cut on barge-in).

Prerequisites: the app is running with JORVIS_DEV_DRIVER=1 in the backend's environment.
    uv run python scripts/record_demo.py  [--out ../demo/jorvis-demo.mp4]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import time
import wave
from pathlib import Path

import websockets

HERE = Path(__file__).resolve().parent
AUDIO = HERE.parent / "tests" / "audio"
TASK = HERE.parents[1]
FRAME = 1280  # 40 ms of 16 kHz PCM16

# (wav name, seconds to wait after release before the next command barges in; None = wait until quiet)
SCRIPT: list[tuple[str, float | None]] = [
    ("01-list", None),
    ("02-summary", None),
    ("13-save", None),
    ("06-organize", None),
    ("07-yes", 1.2),
    ("08-stop", None),
    ("09-long", 6.0),
    ("10-redirect", None),
    ("03-delete", None),
    ("04-no", None),
    ("05-missing", None),
]


def find_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    hits = sorted(Path.home().glob("AppData/Local/Microsoft/WinGet/Packages/*FFmpeg*/*/bin/ffmpeg.exe"))
    if hits:
        return str(hits[-1])
    raise SystemExit("ffmpeg not found")


class Track:
    """Mono PCM16 track laid out on a wall-clock timeline starting at t0."""

    def __init__(self, rate: int, t0: float):
        self.rate, self.t0 = rate, t0
        self.buf = bytearray()
        self.cursor = 0.0  # where the next Jorvis chunk would start playing (seconds)

    def _place(self, at: float, pcm: bytes) -> None:
        start = int(at * self.rate) * 2
        end = start + len(pcm)
        if len(self.buf) < end:
            self.buf.extend(b"\0" * (end - len(self.buf)))
        self.buf[start:end] = pcm

    def put_now(self, pcm: bytes) -> None:
        self._place(time.time() - self.t0, pcm)

    def play(self, pcm: bytes) -> None:
        """Gapless queueing like the island's Player."""
        now = time.time() - self.t0
        at = max(now + 0.05, self.cursor)
        self._place(at, pcm)
        self.cursor = at + len(pcm) / 2 / self.rate

    def cut(self) -> None:
        """Barge-in: everything queued after 'now' is never heard."""
        now = time.time() - self.t0
        keep = int(now * self.rate) * 2
        if len(self.buf) > keep:
            del self.buf[keep:]
        self.cursor = now

    def save(self, path: Path) -> None:
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.rate)
            w.writeframes(bytes(self.buf))


async def run(out: Path) -> None:
    ff = find_ffmpeg()
    work = TASK / "logs" / "demo-recording"
    work.mkdir(parents=True, exist_ok=True)
    video = work / "screen.mp4"

    async with websockets.connect("ws://127.0.0.1:8765/driver", max_size=2**22) as ws:
        rec = subprocess.Popen(
            [ff, "-y", "-loglevel", "error", "-f", "gdigrab", "-framerate", "20", "-draw_mouse", "0",
             "-i", "desktop", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(video)],
            stdin=subprocess.PIPE,
        )
        t0 = time.time()
        user = Track(16000, t0)
        jorvis = Track(24000, t0)
        state = {"last": time.time(), "turn_done": asyncio.Event(), "running": set(), "online": False}

        async def reader() -> None:
            async for frame in ws:
                state["last"] = time.time()
                if isinstance(frame, bytes):
                    jorvis.play(frame)
                    continue
                ev = json.loads(frame)
                t = ev.get("type")
                if t == "connection" and ev.get("status") == "online":
                    state["online"] = True
                elif t == "turn_complete":
                    state["turn_done"].set()
                elif t == "task_started":
                    state["running"].add(ev["id"])
                elif t == "task_done":
                    state["running"].discard(ev["id"])
                elif t == "interrupted":
                    jorvis.cut()
                if t != "caption":
                    print("   ", json.dumps(ev)[:140])

        rd = asyncio.create_task(reader())
        await asyncio.sleep(3)  # opening shot: the idle pill
        for name, cut_after in SCRIPT:
            with wave.open(str(AUDIO / f"{name}.wav")) as w:
                pcm = w.readframes(w.getnframes())
            print(f">>> {name}")
            state["turn_done"].clear()
            await ws.send(json.dumps({"type": "ptt_down"}))
            jorvis.cut()  # the island flushes Jorvis's voice when a turn starts
            user.put_now(pcm)
            for i in range(0, len(pcm), FRAME):  # real time, so the video matches the soundtrack
                await ws.send(pcm[i:i + FRAME])
                await asyncio.sleep(0.04)
            await ws.send(json.dumps({"type": "ptt_up"}))
            t_up = time.time()
            while time.time() - t_up < 120:
                await asyncio.sleep(0.25)
                if cut_after is not None and time.time() - t_up >= cut_after:
                    break
                playing = (time.time() - t0) < jorvis.cursor
                quiet = time.time() - state["last"] > 2.5
                if quiet and not playing and not state["running"] and state["turn_done"].is_set():
                    break
            await asyncio.sleep(1.0)
        await asyncio.sleep(4)  # island collapses back to the pill
        rd.cancel()
        rec.communicate(b"q")

    user.save(work / "user.wav")
    jorvis.save(work / "jorvis.wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [ff, "-y", "-loglevel", "error", "-i", str(video), "-i", str(work / "user.wav"), "-i", str(work / "jorvis.wav"),
         "-filter_complex", "[1:a]aresample=48000[u];[2:a]aresample=48000[j];[u][j]amix=inputs=2:normalize=0[a]",
         "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest", str(out)],
        check=True,
    )
    print(f"saved {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(TASK / "demo" / "jorvis-demo.mp4"))
    asyncio.run(run(Path(ap.parse_args().out)))
