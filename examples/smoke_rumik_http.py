"""Manual smoke test for the Rumik HTTP TTS service.

Usage:
    RUMIK_API_KEY=... RUMIK_GATEWAY_URL=... PYTHONPATH=src python examples/smoke_rumik_http.py
"""

from __future__ import annotations

import asyncio
import os
import time
import wave
from pathlib import Path

import aiohttp
from pipecat.frames.frames import ErrorFrame, TTSAudioRawFrame

from pipecat_rumik import RumikHttpTTSService, RumikTTSSettings

DEFAULT_TEXT = "Hello from Rumik HTTP text to speech. This is a production smoke test."
DEFAULT_OUTPUT = "rumik-http-smoke.wav"


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _optional_int_env(name: str) -> int | None:
    value = os.getenv(name)
    return int(value) if value else None


def _optional_float_env(name: str) -> float | None:
    value = os.getenv(name)
    return float(value) if value else None


def _load_dotenv(path: Path):
    if not path.exists():
        return

    for raw_line in path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        if key:
            os.environ.setdefault(key, value)


def _write_wav(path: Path, pcm: bytes, sample_rate: int, channels: int):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)


async def main():
    _load_dotenv(Path(".env"))

    api_key = _require_env("RUMIK_API_KEY")
    gateway_url = _require_env("RUMIK_GATEWAY_URL")
    text = os.getenv("RUMIK_SMOKE_TEXT", DEFAULT_TEXT)
    output_path = Path(os.getenv("RUMIK_HTTP_SMOKE_OUTPUT", DEFAULT_OUTPUT))

    async with aiohttp.ClientSession() as session:
        tts = RumikHttpTTSService(
            api_key=api_key,
            gateway_url=gateway_url,
            aiohttp_session=session,
            settings=RumikTTSSettings(
                model=os.getenv("RUMIK_MODEL", "muga"),
                voice=os.getenv("RUMIK_SPEAKER") or None,
                description=os.getenv("RUMIK_DESCRIPTION") or None,
                f0_up_key=_optional_int_env("RUMIK_F0_UP_KEY"),
                temperature=_optional_float_env("RUMIK_TEMPERATURE"),
                top_p=_optional_float_env("RUMIK_TOP_P"),
                top_k=_optional_int_env("RUMIK_TOP_K"),
                repetition_penalty=_optional_float_env("RUMIK_REPETITION_PENALTY"),
                max_new_tokens=_optional_int_env("RUMIK_MAX_NEW_TOKENS"),
            ),
        )

        started_at = time.perf_counter()
        first_audio_at = None
        audio_chunks: list[bytes] = []
        sample_rate = 24000
        channels = 1
        errors: list[str] = []

        async for frame in tts.run_tts(text, "rumik-http-smoke-context"):
            if isinstance(frame, ErrorFrame):
                errors.append(frame.error)
            elif isinstance(frame, TTSAudioRawFrame):
                if first_audio_at is None:
                    first_audio_at = time.perf_counter()
                audio_chunks.append(frame.audio)
                sample_rate = frame.sample_rate
                channels = frame.num_channels

    if errors:
        raise RuntimeError("; ".join(errors))

    pcm = b"".join(audio_chunks)
    if not pcm:
        raise RuntimeError("Rumik HTTP returned no audio")

    stopped_at = time.perf_counter()
    _write_wav(output_path, pcm, sample_rate=sample_rate, channels=channels)

    duration_s = len(pcm) / (sample_rate * channels * 2)
    ttfb_ms = (
        (first_audio_at - started_at) * 1000 if first_audio_at is not None else None
    )
    total_ms = (stopped_at - started_at) * 1000
    rtf = (total_ms / 1000) / duration_s if duration_s else None

    print(f"output={output_path}")
    print(f"bytes={len(pcm)}")
    print(f"chunks={len(audio_chunks)}")
    print(f"sample_rate={sample_rate}")
    print(f"channels={channels}")
    print(f"audio_duration_s={duration_s:.3f}")
    if ttfb_ms is not None:
        print(f"ttfb_ms={ttfb_ms:.1f}")
    print(f"total_ms={total_ms:.1f}")
    if rtf is not None:
        print(f"rtf={rtf:.3f}")


if __name__ == "__main__":
    asyncio.run(main())
