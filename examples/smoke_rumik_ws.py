"""Manual smoke test for the Rumik WebSocket TTS service.

This script exercises the real Rumik WebSocket path without requiring a full
Pipecat transport. It captures TTSAudioRawFrame chunks, writes a WAV file, and
prints basic latency/audio metrics.

Usage:
    RUMIK_API_KEY=... RUMIK_GATEWAY_URL=... PYTHONPATH=src python examples/smoke_rumik_ws.py
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import time
import wave
from pathlib import Path

from pipecat.frames.frames import (
    ErrorFrame,
    TTSAudioRawFrame,
    TTSStoppedFrame,
)

from pipecat_rumik import RumikTTSService, RumikTTSSettings

DEFAULT_TEXT = "Hello from Rumik text to speech. This is a production smoke test."
DEFAULT_OUTPUT = "rumik-smoke.wav"


class CapturingRumikTTSService(RumikTTSService):
    """Capture audio-context frames for standalone smoke testing."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.audio_chunks: list[bytes] = []
        self.errors: list[str] = []
        self.started_at: float | None = None
        self.first_audio_at: float | None = None
        self.stopped_at: float | None = None
        self._done = asyncio.Event()

    async def append_to_audio_context(self, context_id, frame):
        if isinstance(frame, TTSAudioRawFrame):
            if self.first_audio_at is None:
                self.first_audio_at = time.perf_counter()
            self.audio_chunks.append(frame.audio)
            return

        if isinstance(frame, ErrorFrame):
            self.errors.append(frame.error)
            return

        if isinstance(frame, TTSStoppedFrame):
            self.stopped_at = time.perf_counter()
            self._done.set()
            return

    async def remove_audio_context(self, context_id: str):
        return

    async def push_error(self, *, error_msg: str, fatal: bool = False, exception=None):
        self.errors.append(error_msg)

    async def wait_done(self, timeout_s: float):
        await asyncio.wait_for(self._done.wait(), timeout=timeout_s)

    async def smoke_connect(self):
        self._sample_rate = 24000
        self._disconnecting = False
        await self._connect_websocket()
        if not self._websocket:
            details = "; ".join(self.errors) if self.errors else "unknown error"
            raise RuntimeError(f"Rumik WebSocket did not connect: {details}")
        self._receive_task = asyncio.create_task(self._receive_messages())

    async def smoke_close(self):
        if self._receive_task:
            self._receive_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._receive_task
            self._receive_task = None
        await self._disconnect_websocket()
        self._clear_active_context()


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _optional_int_env(name: str) -> int | None:
    value = os.getenv(name)
    return int(value) if value else None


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


def _write_wav(path: Path, pcm: bytes, sample_rate: int):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)


async def main():
    _load_dotenv(Path(".env"))

    api_key = _require_env("RUMIK_API_KEY")
    gateway_url = _require_env("RUMIK_GATEWAY_URL")
    text = os.getenv("RUMIK_SMOKE_TEXT", DEFAULT_TEXT)
    output_path = Path(os.getenv("RUMIK_SMOKE_OUTPUT", DEFAULT_OUTPUT))

    tts = CapturingRumikTTSService(
        api_key=api_key,
        gateway_url=gateway_url,
        settings=RumikTTSSettings(
            model=os.getenv("RUMIK_MODEL", "muga"),
            voice=os.getenv("RUMIK_SPEAKER") or None,
            description=os.getenv("RUMIK_DESCRIPTION") or None,
            f0_up_key=_optional_int_env("RUMIK_F0_UP_KEY"),
        ),
    )

    await tts.smoke_connect()

    context_id = "rumik-smoke-context"
    tts.started_at = time.perf_counter()

    async for frame in tts.run_tts(text, context_id):
        if isinstance(frame, ErrorFrame):
            tts.errors.append(frame.error)

    try:
        await tts.wait_done(timeout_s=float(os.getenv("RUMIK_SMOKE_TIMEOUT", "45")))
    finally:
        await tts.smoke_close()

    if tts.errors:
        raise RuntimeError("; ".join(tts.errors))

    pcm = b"".join(tts.audio_chunks)
    if not pcm:
        raise RuntimeError("Rumik returned no audio chunks")

    _write_wav(output_path, pcm, sample_rate=24000)

    duration_s = len(pcm) / (24000 * 2)
    ttfb_ms = (
        (tts.first_audio_at - tts.started_at) * 1000
        if tts.first_audio_at is not None and tts.started_at is not None
        else None
    )
    total_ms = (
        (tts.stopped_at - tts.started_at) * 1000
        if tts.stopped_at is not None and tts.started_at is not None
        else None
    )
    rtf = (total_ms / 1000) / duration_s if total_ms is not None and duration_s else None

    print(f"output={output_path}")
    print(f"bytes={len(pcm)}")
    print(f"chunks={len(tts.audio_chunks)}")
    print("sample_rate=24000")
    print("channels=1")
    print(f"audio_duration_s={duration_s:.3f}")
    if ttfb_ms is not None:
        print(f"ttfb_ms={ttfb_ms:.1f}")
    if total_ms is not None:
        print(f"total_ms={total_ms:.1f}")
    if rtf is not None:
        print(f"rtf={rtf:.3f}")


if __name__ == "__main__":
    asyncio.run(main())
