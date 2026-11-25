"""Probe which Gemini Live models this API key can use, and whether tool calls work.

    uv run python scripts/live_probe.py [model ...]
"""

from __future__ import annotations

import asyncio
import sys

from google import genai
from google.genai import types

from jorvis.config import settings

DEFAULT = ["gemini-3.8-live", "gemini-2.5-flash-native-audio-latest"]

TOOL = types.FunctionDeclaration(
    name="find_files",
    description="List files in a folder.",
    parameters_json_schema={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
)


async def probe(client: genai.Client, model: str, non_blocking: bool) -> None:
    decl = TOOL.model_copy(update={"behavior": types.Behavior.NON_BLOCKING if non_blocking else None})
    cfg = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Aoede"))),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        tools=[types.Tool(function_declarations=[decl])],
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(disabled=True)),
    )
    label = f"{model} [{'non_blocking' if non_blocking else 'blocking'}]"
    try:
        async with asyncio.timeout(40):
            async with client.aio.live.connect(model=model, config=cfg) as s:
                await s.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part(text="List the files in the samples folder.")]))
                audio = 0
                text = ""
                tool_called = False
                turns = 0
                while turns < 2:
                    async for m in s.receive():
                        sc = m.server_content
                        if sc and sc.model_turn:
                            audio += sum(len(p.inline_data.data) for p in sc.model_turn.parts or [] if p.inline_data)
                        if sc and sc.output_transcription and sc.output_transcription.text:
                            text += sc.output_transcription.text
                        if m.tool_call:
                            tool_called = True
                            fc = m.tool_call.function_calls[0]
                            resp = types.FunctionResponse(id=fc.id, name=fc.name, response={
                                "ok": True, "items": ["q3-field-report.pdf", "ideas.md"]})
                            if non_blocking:
                                resp.scheduling = types.FunctionResponseScheduling.WHEN_IDLE
                            await s.send_tool_response(function_responses=[resp])
                    turns += 1
                    if not tool_called:
                        break
                print(f"OK   {label}: tool_called={tool_called} audio={audio}B said={text.strip()[:120]!r}")
    except Exception as e:  # noqa: BLE001
        print(f"FAIL {label}: {type(e).__name__}: {str(e)[:200]}")


async def main() -> None:
    client = genai.Client(api_key=settings.api_key, http_options=types.HttpOptions(api_version="v1beta"))
    for model in sys.argv[1:] or DEFAULT:
        for nb in (True, False):
            await probe(client, model, nb)


asyncio.run(main())
