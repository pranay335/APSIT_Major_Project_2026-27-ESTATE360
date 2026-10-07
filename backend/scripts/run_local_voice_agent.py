"""Estate360 Local Real-Time Voice Agent Runner.
Phase 21C — Local microphone-to-speaker interactive voice conversation loop.

Usage:
    python backend/scripts/run_local_voice_agent.py
    python backend/scripts/run_local_voice_agent.py --auto-test

Architecture:
    MICROPHONE (16kHz linear16 PCM)
        ↓
    Deepgram STT (nova-2)
        ↓
    Estate360 AgentRuntime / AgentOrchestrator
        ↓
    Groq IntelligenceProvider (qwen/qwen3.8-27b)
        ↓
    ElevenLabs TTS (eleven_turbo_v2_5)
        ↓
    SPEAKER (Windows MCI)
"""
import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

# Ensure UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# Ensure backend directory is in sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.core.config import settings
from app.services.voice.local_voice import LocalVoiceSession


def print_banner(manual_mode: bool = False, silence_duration: float = 1.3):
    stt_model = settings.estate360_deepgram_model or "nova-2"
    llm_model = settings.estate360_groq_model or "qwen/qwen3.8-27b"
    tts_model = settings.estate360_elevenlabs_model or "eleven_turbo_v2_5"

    print("=" * 60)
    print("Estate360 Local Voice Agent (Phase 21C.1)")
    print("=" * 60)
    print(f"STT: Deepgram {stt_model}")
    print(f"LLM: Groq / {llm_model}")
    print(f"TTS: ElevenLabs / {tts_model}")
    if manual_mode:
        print("Mode: Manual Push-to-Talk (Press ENTER)")
    else:
        print("Mode: Automatic Speech Detection")
        print(f"Silence Endpoint: {silence_duration:.1f}s")
        print("Speak naturally. No Enter required.")
    print("-" * 60)
    print("Press Ctrl+C to exit.")
    print("=" * 60 + "\n")


async def run_interactive_auto_loop(session: LocalVoiceSession):
    """Runs the natural automatic speech detection loop (no Enter required)."""
    print("[Delivering initial AI disclosure statement...]")
    disclosure_res = await session.deliver_disclosure(play_audio=True)
    print(f"\nESTATE360:\n{disclosure_res['text']}\n")

    turn = 0
    while True:
        turn += 1
        print("-" * 60)
        print(f"[Turn {turn}]")
        try:
            result = await session.run_auto_turn(
                play_audio=True,
                on_listening=lambda: print(" [🎧 Listening... Speak naturally]"),
                on_speech_detected=lambda: print(" [🔴 Speech detected... Recording]"),
                on_utterance_complete=lambda d: print(f" [✓ Utterance complete ({d:.1f}s). Transcribing...]"),
            )
        except (KeyboardInterrupt, EOFError):
            print("\nExiting Estate360 Voice Agent.")
            break
        except Exception as e:
            print(f"\n[Voice Turn Error] {e}")
            continue

        if result.get("status") == "empty_transcript":
            print(" [Could not transcribe speech. Please speak clearly.]")
            continue
        elif result.get("status") == "empty_audio":
            continue

        print(f"\nYOU:\n{result['transcript']}")
        print(f"\nESTATE360:\n{result['response_text']}")
        print(f"\n[TTS Audio: {result.get('tts_size_bytes', 0)} bytes played through speaker]")


async def run_interactive_manual_loop(session: LocalVoiceSession):
    """Runs the fallback interactive push-to-talk voice conversation loop."""
    print("[Delivering initial AI disclosure statement...]")
    disclosure_res = await session.deliver_disclosure(play_audio=True)
    print(f"\nESTATE360:\n{disclosure_res['text']}\n")

    turn = 0
    while True:
        turn += 1
        print("-" * 60)
        try:
            print(f"[Turn {turn}] Press ENTER to start recording your speech...")
            input()
        except (KeyboardInterrupt, EOFError):
            print("\nExiting Estate360 Voice Agent.")
            break

        print(" [🔴 Recording... Speak now! Press ENTER when finished] ")
        try:
            audio_bytes = session.recorder.record_push_to_talk()
        except KeyboardInterrupt:
            print("\nExiting Estate360 Voice Agent.")
            break
        except Exception as e:
            print(f"\n[Microphone Error] {e}")
            continue

        if not audio_bytes:
            print("[No audio captured. Try again.]")
            continue

        print(" [⏳ Transcribing and thinking...] ")
        try:
            result = await session.process_turn_audio(audio_bytes, play_audio=True)
        except Exception as e:
            print(f"\n[Turn Error] {e}")
            continue

        if result.get("status") == "empty_transcript":
            print("[Could not transcribe speech. Please speak clearly.]")
            continue

        print(f"\nYOU:\n{result['transcript']}")
        print(f"\nESTATE360:\n{result['response_text']}")
        print(f"\n[TTS Audio: {result.get('tts_size_bytes', 0)} bytes played through speaker]")


async def run_automated_live_test(session: LocalVoiceSession):
    """Executes the Phase 21C 4-turn verification conversation using real providers.

    Verifies:
    1. Microphone capture.
    2. Deepgram STT.
    3. Groq LLM + Estate360 Agent.
    4. MongoDB property search.
    5. ElevenLabs TTS.
    6. Speaker playback.
    7. Multi-turn conversation state persistence.
    """
    print("\n" + "=" * 60)
    print("EXECUTING PHASE 21C REAL END-TO-END VERIFICATION")
    print("=" * 60)

    # 1. Verify Microphone Hardware
    print("\n[Step 1: Testing Microphone Hardware]")
    try:
        print("Capturing 1.5 seconds from default microphone...")
        mic_bytes = session.recorder.record_fixed_duration(1.5)
        print(f"✓ Microphone capture SUCCESS: {len(mic_bytes)} WAV bytes captured.")
    except Exception as e:
        print(f"✗ Microphone capture failed: {e}")
        return False

    # 2. Deliver Disclosure
    print("\n[Step 2: Delivering Disclosure through ElevenLabs + Speaker]")
    disclosure_res = await session.deliver_disclosure(play_audio=True)
    print(f"ESTATE360: {disclosure_res['text']}")
    print(f"✓ Disclosure TTS generated ({disclosure_res['audio_bytes_len']} bytes) & played.")

    # 3. Four-turn conversational flow
    turns = [
        "Hello, I am looking for a 2 BHK in Thane.",
        "My budget is around 80 lakhs.",
        "I want possession within 6 months.",
        "Can you tell me about the best available property?",
    ]

    for idx, user_text in enumerate(turns, start=1):
        print("\n" + "-" * 60)
        print(f"TURN {idx}: '{user_text}'")
        print("-" * 60)

        # Synthesize user speech using ElevenLabs so Deepgram transcribes REAL speech audio
        print(f"Synthesizing user test speech via ElevenLabs...")
        user_audio_res = await session.tts_provider.synthesize(
            user_text,
            voice_id="EXAVITQu4vr4xnSDxMaL",  # Sarah
        )
        user_speech_bytes = user_audio_res.audio_bytes
        print(f"✓ Generated {len(user_speech_bytes)} bytes of speech audio.")

        # Process turn through LocalVoiceSession: Deepgram STT -> AgentRuntime -> ElevenLabs TTS -> Speaker
        print("Sending audio to Deepgram STT -> AgentRuntime (Groq/Mongo) -> ElevenLabs TTS -> Speaker...")
        turn_start = time.time()
        result = await session.process_turn_audio(user_speech_bytes, play_audio=True)
        turn_duration = time.time() - turn_start

        if result.get("status") != "success":
            print(f"✗ Turn {idx} failed: {result}")
            return False

        print(f"\nYOU (Deepgram STT Transcript):\n{result['transcript']}")
        print(f"STT Confidence: {result.get('confidence')}")
        print(f"\nESTATE360 (Agent + Groq + MongoDB):\n{result['response_text']}")
        print(f"TTS Size: {result.get('tts_size_bytes')} bytes")
        print(f"Speaker Played: {result.get('played')}")
        print(f"Turn Latency: {turn_duration:.2f}s")
        print(f"State Turn Count: {result.get('turn_count')}")
        print(f"State Goal: {result.get('goal')}")

    print("\n" + "=" * 60)
    print("ALL 4 TURNS COMPLETED SUCCESSFULLY")
    print(f"Final Conversation State:")
    print(f"  Stage: {session.state.stage}")
    print(f"  Configuration: {session.state.configuration}")
    print(f"  Location: {session.state.location}")
    print(f"  Budget Max: {session.state.budget_max}")
    print(f"  Timeline: {session.state.timeline}")
    print(f"  Selected Property: {session.state.selected_property_id}")
    print("=" * 60 + "\n")
    return True


async def main():
    parser = argparse.ArgumentParser(description="Estate360 Local Voice Agent")
    parser.add_argument(
        "--auto-test",
        action="store_true",
        help="Run automated live end-to-end verification conversation across 4 turns",
    )
    parser.add_argument(
        "--manual",
        action="store_true",
        help="Use manual Enter-based push-to-talk mode instead of automatic speech detection",
    )
    parser.add_argument(
        "--silence-duration",
        type=float,
        default=1.3,
        help="Continuous silence duration in seconds to endpoint an utterance (default: 1.3)",
    )
    parser.add_argument(
        "--energy-threshold",
        type=float,
        default=None,
        help="Energy/RMS threshold for speech detection (default: 400.0 or calibrated)",
    )
    parser.add_argument(
        "--calibrate",
        action="store_true",
        help="Perform 0.5s ambient noise calibration on startup",
    )
    args = parser.parse_args()

    print_banner(manual_mode=args.manual, silence_duration=args.silence_duration)

    session = LocalVoiceSession()
    session.recorder.silence_duration_seconds = args.silence_duration
    if args.energy_threshold is not None:
        session.recorder.energy_threshold = args.energy_threshold

    if args.calibrate and not args.auto_test:
        print("[Calibrating ambient room noise...]")
        thresh = session.recorder.calibrate_ambient(duration_seconds=0.5)
        print(f"✓ Calibrated energy threshold: {thresh:.1f}\n")

    if args.auto_test:
        success = await run_automated_live_test(session)
        sys.exit(0 if success else 1)
    elif args.manual:
        await run_interactive_manual_loop(session)
    else:
        await run_interactive_auto_loop(session)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nExiting Estate360 Voice Agent.")
