"""Smoke test for REAL ElevenLabs Text-to-Speech synthesis.
Phase 21B — Performs an authentic external API call to ElevenLabs.
DO NOT mock ElevenLabs.
"""
import asyncio
import os
import sys

# Ensure backend root on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import settings
from app.services.voice.tts import ElevenLabsTTSProvider, TTSError


async def main():
    api_key = settings.estate360_elevenlabs_api_key
    if not api_key:
        print("ERROR: ESTATE360_ELEVENLABS_API_KEY is not configured.", file=sys.stderr)
        sys.exit(1)

    provider = ElevenLabsTTSProvider(
        api_key=api_key,
        model=settings.estate360_elevenlabs_model,
        voice_id=settings.estate360_elevenlabs_voice_id,
    )

    text_to_synthesize = "Hello, this is the Estate360 voice assistant."

    tmp_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "tmp"))
    os.makedirs(tmp_dir, exist_ok=True)
    output_path = os.path.join(tmp_dir, "estate360_tts_test.mp3")

    try:
        result = await provider.synthesize(text_to_synthesize)

        if not result.audio_bytes or len(result.audio_bytes) == 0:
            print("ERROR: ElevenLabs returned empty audio payload.", file=sys.stderr)
            sys.exit(1)

        # Write output file
        with open(output_path, "wb") as f:
            f.write(result.audio_bytes)

        file_size = os.path.getsize(output_path)
        if file_size == 0:
            print("ERROR: Output file size is 0 bytes.", file=sys.stderr)
            sys.exit(1)

        # Validate MP3 signature (ID3 header or MPEG sync frame)
        is_valid_mp3 = False
        with open(output_path, "rb") as f:
            header = f.read(4)
            if header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
                is_valid_mp3 = True

        print(f"TTS PROVIDER: ElevenLabs")
        print(f"MODEL: {provider.model}")
        print(f"VOICE: {provider.voice_id}")
        print(f"MODE: REAL")
        print(f"AUDIO_FILE: {output_path}")
        print(f"AUDIO_BYTES: {file_size}")
        print(f"VALID_MP3_SIGNATURE: {is_valid_mp3}")

    except Exception as e:
        print(f"ERROR: ElevenLabs synthesis failed: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
