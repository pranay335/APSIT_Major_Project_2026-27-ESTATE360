"""Smoke test for REAL Deepgram Speech-to-Text transcription.
Phase 21B — Performs an authentic external API call to Deepgram.
DO NOT mock Deepgram.
"""
import asyncio
import os
import sys

import httpx

# Ensure backend root on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import settings
from app.services.voice.stt import DeepgramSTTProvider, STTError


async def generate_speech_wav(api_key: str, text: str) -> bytes:
    """Generates a real spoken WAV audio sample using Deepgram Aura TTS."""
    url = "https://api.deepgram.com/v1/speak"
    params = {
        "model": "aura-asteria-en",
        "encoding": "linear16",
        "sample_rate": "16000",
        "container": "wav",
    }
    headers = {
        "Authorization": f"Token {api_key}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, params=params, headers=headers, json={"text": text})
        if resp.status_code != 200:
            raise RuntimeError(f"Failed to generate speech fixture from Deepgram Aura: {resp.status_code} - {resp.text[:200]}")
        return resp.content


async def main():
    api_key = settings.estate360_deepgram_api_key
    if not api_key:
        print("ERROR: ESTATE360_DEEPGRAM_API_KEY is not configured.", file=sys.stderr)
        sys.exit(1)

    provider = DeepgramSTTProvider(
        api_key=api_key,
        model=settings.estate360_deepgram_model,
    )

    audio_bytes = None

    # If user provided a WAV path on CLI
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        wav_path = sys.argv[1]
        print(f"Reading audio sample from: {wav_path}")
        with open(wav_path, "rb") as f:
            audio_bytes = f.read()
    else:
        # Generate an authentic spoken speech sample dynamically
        test_phrase = "Hello, I am interested in a two BHK apartment in Thane."
        print(f"Generating speech sample via Deepgram Aura: \"{test_phrase}\"...")
        try:
            audio_bytes = await generate_speech_wav(api_key, test_phrase)
        except Exception as e:
            print(f"ERROR generating speech sample: {e}", file=sys.stderr)
            sys.exit(1)

    if not audio_bytes or len(audio_bytes) == 0:
        print("ERROR: Audio data is empty.", file=sys.stderr)
        sys.exit(1)

    try:
        result = await provider.transcribe(audio_bytes)

        if not result.text or not result.text.strip():
            print("ERROR: Deepgram returned an empty transcript.", file=sys.stderr)
            sys.exit(1)

        print(f"STT PROVIDER: Deepgram")
        print(f"MODEL: {provider.model}")
        print(f"MODE: REAL")
        print(f"TRANSCRIPT: {result.text}")
        if result.confidence is not None:
            print(f"CONFIDENCE: {result.confidence:.3f}")

    except Exception as e:
        print(f"ERROR: Deepgram STT failed: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
