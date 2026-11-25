"""Synthesize the spoken test commands (tests/audio/*.wav, 16 kHz mono PCM16) with Windows SAPI.

    uv run python scripts/make_clips.py            # only missing clips
    uv run python scripts/make_clips.py --force    # regenerate all listed here
"""

from __future__ import annotations

import sys
from pathlib import Path

import win32com.client

OUT = Path(__file__).resolve().parents[1] / "tests" / "audio"

CLIPS = {
    "15-snap": "Put Notepad on the left side of the screen.",
    "16-volume": "Set the volume to thirty percent.",
    "17-status": "How much battery do I have, and which Wi-Fi am I connected to?",
    "18-timer": "Set a timer for ten seconds called tea.",
    "19-type": "Type this into Notepad: Meeting notes for Thursday.",
    "20-web": "Read the web page example dot com and tell me what it says.",
    "21-screen": "Look at the active window and tell me what it shows.",
    "22-clipboard": "What's in my clipboard right now?",
    "23-app": "Open the Paint app.",
}

SAFT16kHz16BitMono = 18
SSFMCreateForWrite = 3


def make(name: str, text: str) -> None:
    stream = win32com.client.Dispatch("SAPI.SpFileStream")
    fmt = win32com.client.Dispatch("SAPI.SpAudioFormat")
    fmt.Type = SAFT16kHz16BitMono
    stream.Format = fmt
    stream.Open(str(OUT / f"{name}.wav"), SSFMCreateForWrite)
    voice = win32com.client.Dispatch("SAPI.SpVoice")
    voice.AudioOutputStream = stream
    voice.Rate = 0
    voice.Speak(text)
    stream.Close()


if __name__ == "__main__":
    force = "--force" in sys.argv
    for name, text in CLIPS.items():
        if force or not (OUT / f"{name}.wav").exists():
            make(name, text)
            print("made", name)
