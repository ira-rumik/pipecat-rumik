"""Manual live test suite for the Rumik WebSocket TTS service.

Runs several real Rumik checks:

1. Sequential synthesis on a single persistent WebSocket.
2. Two concurrent run_tts calls, validating service-side serialization.
3. Disconnect/reconnect after interrupting an in-flight synthesis.

Usage:
    RUMIK_API_KEY=... RUMIK_GATEWAY_URL=... PYTHONPATH=src python examples/smoke_rumik_ws_suite.py
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path

from pipecat.frames.frames import ErrorFrame, TTSAudioRawFrame, TTSStoppedFrame
from smoke_rumik_ws import _load_dotenv, _require_env

from pipecat_rumik import RumikTTSService, RumikTTSSettings


def _optional_int_env(name: str) -> int | None:
    value = os.getenv(name)
    return int(value) if value else None


@dataclass
class RequestCapture:
    context_id: str
    text: str
    started_at: float = 0.0
    first_audio_at: float | None = None
    stopped_at: float | None = None
    chunks: list[bytes] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    done: asyncio.Event = field(default_factory=asyncio.Event)
    first_audio: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def pcm(self) -> bytes:
        return b"".join(self.chunks)

    @property
    def audio_duration_s(self) -> float:
        return len(self.pcm) / (24000 * 2)

    @property
    def ttfb_ms(self) -> float | None:
        if self.first_audio_at is None:
            return None
        return (self.first_audio_at - self.started_at) * 1000

    @property
    def total_ms(self) -> float | None:
        if self.stopped_at is None:
            return None
        return (self.stopped_at - self.started_at) * 1000

    @property
    def rtf(self) -> float | None:
        if self.total_ms is None or self.audio_duration_s == 0:
            return None
        return (self.total_ms / 1000) / self.audio_duration_s


class SuiteRumikTTSService(RumikTTSService):
    """Capture audio-context frames for standalone live suite testing."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.captures: dict[str, RequestCapture] = {}
        self.connection_errors: list[str] = []

    async def append_to_audio_context(self, context_id, frame):
        capture = self.captures.get(context_id)
        if not capture:
            return

        if isinstance(frame, TTSAudioRawFrame):
            if capture.first_audio_at is None:
                capture.first_audio_at = time.perf_counter()
                capture.first_audio.set()
            capture.chunks.append(frame.audio)
            return

        if isinstance(frame, ErrorFrame):
            capture.errors.append(frame.error)
            return

        if isinstance(frame, TTSStoppedFrame):
            capture.stopped_at = time.perf_counter()
            capture.done.set()

    async def remove_audio_context(self, context_id: str):
        return

    async def push_error(self, error_msg: str, exception=None, fatal: bool = False):
        self.connection_errors.append(error_msg)

    async def smoke_connect(self):
        self._sample_rate = 24000
        self._disconnecting = False
        await self._connect_websocket()
        if not self._websocket:
            details = "; ".join(self.connection_errors) if self.connection_errors else "unknown"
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

    def create_capture(self, context_id: str, text: str) -> RequestCapture:
        capture = RequestCapture(context_id=context_id, text=text)
        self.captures[context_id] = capture
        return capture


def _write_wav(path: Path, pcm: bytes):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(pcm)


def _print_result(label: str, capture: RequestCapture):
    print(
        f"{label}: bytes={len(capture.pcm)} chunks={len(capture.chunks)} "
        f"audio_duration_s={capture.audio_duration_s:.3f} "
        f"ttfb_ms={capture.ttfb_ms:.1f} total_ms={capture.total_ms:.1f} "
        f"rtf={capture.rtf:.3f}",
        flush=True,
    )


async def _run_request(
    tts: SuiteRumikTTSService,
    *,
    label: str,
    text: str,
    timeout_s: float,
) -> RequestCapture:
    capture = tts.captures.get(label) or tts.create_capture(label, text)
    if not capture.started_at:
        capture.started_at = time.perf_counter()

    async for frame in tts.run_tts(text, label):
        if isinstance(frame, ErrorFrame):
            capture.errors.append(frame.error)

    await asyncio.wait_for(capture.done.wait(), timeout=timeout_s)

    if capture.errors:
        raise RuntimeError(f"{label}: {'; '.join(capture.errors)}")
    if not capture.pcm:
        raise RuntimeError(f"{label}: no audio returned")

    return capture


def _new_service() -> SuiteRumikTTSService:
    return SuiteRumikTTSService(
        api_key=_require_env("RUMIK_API_KEY"),
        gateway_url=_require_env("RUMIK_GATEWAY_URL"),
        settings=RumikTTSSettings(
            model=os.getenv("RUMIK_MODEL", "muga"),
            voice=os.getenv("RUMIK_SPEAKER") or None,
            description=os.getenv("RUMIK_DESCRIPTION") or None,
            f0_up_key=_optional_int_env("RUMIK_F0_UP_KEY"),
        ),
    )


async def test_sequential(timeout_s: float):
    tts = _new_service()
    await tts.smoke_connect()
    try:
        texts = [
            "Sequential test one.",
            "Sequential test two on the same WebSocket.",
            "Sequential test three confirms the lock released cleanly.",
        ]
        for index, text in enumerate(texts, start=1):
            capture = await _run_request(
                tts,
                label=f"sequential-{index}",
                text=text,
                timeout_s=timeout_s,
            )
            _write_wav(Path(f"rumik-suite-sequential-{index}.wav"), capture.pcm)
            _print_result(f"sequential-{index}", capture)
    finally:
        await tts.smoke_close()


async def test_concurrent_serialization(timeout_s: float):
    tts = _new_service()
    await tts.smoke_connect()
    try:
        first_task = asyncio.create_task(
            _run_request(
                tts,
                label="concurrent-1",
                text="Concurrent test one should run first.",
                timeout_s=timeout_s,
            )
        )
        await asyncio.sleep(0.05)
        second_task = asyncio.create_task(
            _run_request(
                tts,
                label="concurrent-2",
                text="Concurrent test two should wait for test one to finish.",
                timeout_s=timeout_s,
            )
        )
        first, second = await asyncio.gather(first_task, second_task)

        if second.first_audio_at and first.stopped_at and second.first_audio_at < first.stopped_at:
            raise RuntimeError("concurrent-2 audio arrived before concurrent-1 stopped")

        _print_result("concurrent-1", first)
        _print_result("concurrent-2", second)
        print("concurrent-serialization: passed", flush=True)
    finally:
        await tts.smoke_close()


async def test_reconnect_after_interrupt(timeout_s: float):
    tts = _new_service()
    await tts.smoke_connect()
    try:
        interrupted = tts.create_capture(
            "interrupted",
            (
                "This request is intentionally long enough to start streaming audio. "
                "The smoke test will close the socket after the first audio chunk, "
                "then reconnect and synthesize a clean follow-up request."
            ),
        )
        interrupted.started_at = time.perf_counter()
        in_flight = asyncio.create_task(
            _run_request(
                tts,
                label=interrupted.context_id,
                text=interrupted.text,
                timeout_s=timeout_s,
            )
        )

        await asyncio.wait_for(interrupted.first_audio.wait(), timeout=timeout_s)
        await tts.smoke_close()
        in_flight.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await in_flight

        await tts.smoke_connect()
        follow_up = await _run_request(
            tts,
            label="post-interrupt",
            text="Reconnect after interruption test.",
            timeout_s=timeout_s,
        )
        _print_result("post-interrupt", follow_up)
        print("reconnect-after-interrupt: passed", flush=True)
    finally:
        await tts.smoke_close()


async def main():
    _load_dotenv(Path(".env"))
    timeout_s = float(os.getenv("RUMIK_SMOKE_TIMEOUT", "45"))
    cases = {
        case.strip()
        for case in os.getenv("RUMIK_SUITE_CASES", "sequential,concurrent,reconnect").split(",")
        if case.strip()
    }

    if "sequential" in cases:
        await test_sequential(timeout_s)
    if "concurrent" in cases:
        await test_concurrent_serialization(timeout_s)
    if "reconnect" in cases:
        await test_reconnect_after_interrupt(timeout_s)


if __name__ == "__main__":
    asyncio.run(main())
