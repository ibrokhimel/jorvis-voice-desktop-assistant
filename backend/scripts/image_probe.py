"""Probe: does the Live model understand an image sent over the Live socket?

Draws a test image (red square + the word BANANA), sends it two ways and asks what it shows:
  A) realtime input `video` blob (camera/screen-share path), then a text question
  B) client content with an inline image part + the question in one turn
    uv run python scripts/image_probe.py [model]
"""

from __future__ import annotations

import asyncio
import io
import sys

from google import genai
from google.genai import types
from PIL import Image, ImageDraw, ImageFont

from jorvis.config import settings


def test_image() -> bytes:
    img = Image.new("RGB", (640, 360), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((40, 60, 260, 300), fill="red")
    try:
        font = ImageFont.truetype("arial.ttf", 64)
    except OSError:
        font = ImageFont.load_default()
    d.text((300, 140), "BANANA", fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


QUESTION = "Describe the image I just shared in one short sentence: what color is the shape and what word is written?"


async def run(client: genai.Client, model: str, mode: str, jpeg: bytes) -> None:
    cfg = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )
    try:
        async with client.aio.live.connect(model=model, config=cfg) as s:
            if mode == "realtime":
                await s.send_realtime_input(video=types.Blob(data=jpeg, mime_type="image/jpeg"))
                await asyncio.sleep(0.5)
                await s.send_client_content(turns=types.Content(role="user", parts=[types.Part(text=QUESTION)]),
                                            turn_complete=True)
            else:
                await s.send_client_content(turns=types.Content(role="user", parts=[
                    types.Part(inline_data=types.Blob(data=jpeg, mime_type="image/jpeg")),
                    types.Part(text=QUESTION)]), turn_complete=True)
            said = ""
            async for msg in s.receive():
                sc = msg.server_content
                if sc and sc.output_transcription and sc.output_transcription.text:
                    said += sc.output_transcription.text
                if sc and sc.turn_complete:
                    break
            ok = "red" in said.lower() and "banana" in said.lower()
            print(f"{'OK  ' if ok else 'MISS'} {model} [{mode}]: {said.strip()[:160]!r}")
    except Exception as e:  # noqa: BLE001
        print(f"FAIL {model} [{mode}]: {type(e).__name__}: {str(e)[:200]}")


async def main() -> None:
    client = genai.Client(api_key=settings.api_key, http_options=types.HttpOptions(api_version="v1beta"))
    model = sys.argv[1] if len(sys.argv) > 1 else settings.model
    jpeg = test_image()
    for mode in ("realtime", "content"):
        await asyncio.wait_for(run(client, model, mode, jpeg), timeout=60)


if __name__ == "__main__":
    asyncio.run(main())
