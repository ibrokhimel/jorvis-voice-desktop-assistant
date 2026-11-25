import base64, json, os, sys, wave, urllib.request, pathlib
root = pathlib.Path(__file__).resolve().parents[2]
key = None
for l in (root / ".env").read_text().splitlines():
    if l.startswith("GEMINI_API_KEY=") or l.startswith("GOOGLE_API_KEY="):
        key = l.split("=", 1)[1].strip().strip('"'); break
assert key, "no key"
model, voice = "gemini-2.5-flash-preview-tts", "Kore"
out = pathlib.Path(__file__).parent / "public" / "audio"
for i, text in enumerate(json.loads((pathlib.Path(__file__).parent / "narration.json").read_text())):
    body = {"contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
              "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "x-goog-api-key": key})
    for attempt in range(3):
        try:
            d = json.load(urllib.request.urlopen(req, timeout=120)); break
        except Exception as e:
            print("retry", i, type(e).__name__, getattr(e, "code", "")); 
    pcm = base64.b64decode(d["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
    p = out / f"vo{i+1}.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
    print(p.name, round(len(pcm) / 48000, 1), "s")
