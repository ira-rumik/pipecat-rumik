import io
import json
import unittest
import wave
from unittest.mock import AsyncMock

from pipecat.frames.frames import ErrorFrame, TTSAudioRawFrame

from pipecat_rumik import RumikHttpTTSService


def _make_wav(pcm: bytes, *, sample_rate: int = 24000, channels: int = 1) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return buffer.getvalue()


class _FakeHttpResponse:
    def __init__(self, *, status=200, body=b"", text=""):
        self.status = status
        self._body = body
        self._text = text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def read(self):
        return self._body

    async def text(self):
        return self._text


class _FakeClientSession:
    def __init__(self, response: _FakeHttpResponse):
        self.response = response
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


class RumikHttpTTSServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_constructor_accepts_explicit_rumik_sample_rate(self):
        session = _FakeClientSession(_FakeHttpResponse(body=_make_wav(b"\x01\x00")))
        service = RumikHttpTTSService(
            api_key="key",
            gateway_url="https://example.test",
            aiohttp_session=session,
            sample_rate=24000,
        )

        self.assertEqual(service._init_sample_rate, 24000)

    async def test_constructor_rejects_unsupported_sample_rate(self):
        session = _FakeClientSession(_FakeHttpResponse(body=_make_wav(b"\x01\x00")))

        with self.assertRaisesRegex(ValueError, "24000"):
            RumikHttpTTSService(
                api_key="key",
                gateway_url="https://example.test",
                aiohttp_session=session,
                sample_rate=16000,
            )

    async def test_http_request_uses_rumik_tts_endpoint_headers_and_payload(self):
        pcm = b"\x01\x00\x02\x00"
        session = _FakeClientSession(_FakeHttpResponse(body=_make_wav(pcm)))
        service = RumikHttpTTSService(
            api_key="test-api-key",
            gateway_url="https://example.test/",
            aiohttp_session=session,
            settings=RumikHttpTTSService.Settings(
                model="mulberry",
                voice="speaker_2",
                description="warm",
                f0_up_key=-1,
                temperature=0.7,
                top_p=0.9,
                top_k=32,
                repetition_penalty=1.1,
                max_new_tokens=1024,
            ),
        )

        frames = [frame async for frame in service.run_tts(" hello   world ", "ctx-1")]

        self.assertEqual(len(frames), 1)
        self.assertIsInstance(frames[0], TTSAudioRawFrame)
        url, kwargs = session.calls[0]
        self.assertEqual(url, "https://example.test/v1/tts")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-api-key")
        self.assertEqual(kwargs["headers"]["Content-Type"], "application/json")
        self.assertEqual(
            kwargs["json"],
            {
                "text": "hello world",
                "model": "mulberry",
                "description": "warm",
                "speaker": "speaker_2",
                "f0_up_key": -1,
                "temperature": 0.7,
                "top_p": 0.9,
                "top_k": 32,
                "repetition_penalty": 1.1,
                "max_new_tokens": 1024,
            },
        )

    async def test_wav_response_is_converted_to_raw_pcm_frame(self):
        pcm = b"\x01\x00\x02\x00\x03\x00\x04\x00"
        session = _FakeClientSession(_FakeHttpResponse(body=_make_wav(pcm)))
        service = RumikHttpTTSService(
            api_key="key",
            gateway_url="https://example.test",
            aiohttp_session=session,
        )

        frames = [frame async for frame in service.run_tts("hello", "ctx-1")]

        self.assertEqual(len(frames), 1)
        frame = frames[0]
        self.assertIsInstance(frame, TTSAudioRawFrame)
        self.assertEqual(frame.audio, pcm)
        self.assertEqual(frame.sample_rate, 24000)
        self.assertEqual(frame.num_channels, 1)
        self.assertEqual(frame.context_id, "ctx-1")
        _, kwargs = session.calls[0]
        self.assertEqual(kwargs["json"], {"text": "hello", "model": "muga"})

    async def test_unexpected_wav_sample_rate_yields_error_frame(self):
        session = _FakeClientSession(
            _FakeHttpResponse(body=_make_wav(b"\x01\x00", sample_rate=16000))
        )
        service = RumikHttpTTSService(
            api_key="key",
            gateway_url="https://example.test",
            aiohttp_session=session,
        )

        frames = [frame async for frame in service.run_tts("hello", "ctx-1")]

        self.assertEqual(len(frames), 1)
        self.assertIsInstance(frames[0], ErrorFrame)
        self.assertIn("Expected 24000 Hz WAV", frames[0].error)

    async def test_stereo_wav_yields_error_frame(self):
        session = _FakeClientSession(
            _FakeHttpResponse(body=_make_wav(b"\x01\x00\x02\x00", channels=2))
        )
        service = RumikHttpTTSService(
            api_key="key",
            gateway_url="https://example.test",
            aiohttp_session=session,
        )

        frames = [frame async for frame in service.run_tts("hello", "ctx-1")]

        self.assertEqual(len(frames), 1)
        self.assertIsInstance(frames[0], ErrorFrame)
        self.assertIn("Expected mono WAV", frames[0].error)

    async def test_optional_http_generation_settings_are_omitted_when_none(self):
        session = _FakeClientSession(_FakeHttpResponse(body=_make_wav(b"\x01\x00")))
        service = RumikHttpTTSService(
            api_key="key",
            gateway_url="https://example.test",
            aiohttp_session=session,
            settings=RumikHttpTTSService.Settings(
                voice=None,
                description=None,
                f0_up_key=None,
                temperature=None,
                top_p=None,
                top_k=None,
                repetition_penalty=None,
                max_new_tokens=None,
            ),
        )

        _ = [frame async for frame in service.run_tts("hello", "ctx-1")]

        _, kwargs = session.calls[0]
        self.assertEqual(kwargs["json"], {"text": "hello", "model": "muga"})

    async def test_wav_response_is_chunked_by_pipecat_chunk_size(self):
        pcm = b"\x01\x00" * 100
        session = _FakeClientSession(_FakeHttpResponse(body=_make_wav(pcm)))
        service = RumikHttpTTSService(
            api_key="key",
            gateway_url="https://example.test",
            aiohttp_session=session,
        )
        service._sample_rate = 50

        frames = [frame async for frame in service.run_tts("hello", "ctx-1")]

        self.assertEqual([len(frame.audio) for frame in frames], [50, 50, 50, 50])

    async def test_http_error_statuses_yield_error_frame(self):
        for status in (400, 401, 402, 403, 422, 429, 502, 503):
            with self.subTest(status=status):
                body = json.dumps({"error": "bad"}).encode("utf-8")
                session = _FakeClientSession(
                    _FakeHttpResponse(status=status, body=body, text="provider error")
                )
                service = RumikHttpTTSService(
                    api_key="key",
                    gateway_url="https://example.test",
                    aiohttp_session=session,
                )

                frames = [frame async for frame in service.run_tts("hello", "ctx-1")]

                self.assertEqual(len(frames), 1)
                self.assertIsInstance(frames[0], ErrorFrame)
                self.assertIn(f"HTTP {status}", frames[0].error)

    async def test_http_error_status_stops_metrics(self):
        session = _FakeClientSession(_FakeHttpResponse(status=429, text="rate limited"))
        service = RumikHttpTTSService(
            api_key="key",
            gateway_url="https://example.test",
            aiohttp_session=session,
        )
        service.stop_all_metrics = AsyncMock()

        _ = [frame async for frame in service.run_tts("hello", "ctx-1")]

        service.stop_all_metrics.assert_awaited_once()

    async def test_invalid_wav_yields_error_frame(self):
        session = _FakeClientSession(_FakeHttpResponse(body=b"not a wav"))
        service = RumikHttpTTSService(
            api_key="key",
            gateway_url="https://example.test",
            aiohttp_session=session,
        )

        frames = [frame async for frame in service.run_tts("hello", "ctx-1")]

        self.assertEqual(len(frames), 1)
        self.assertIsInstance(frames[0], ErrorFrame)
        self.assertIn("Rumik HTTP TTS error", frames[0].error)

    async def test_invalid_wav_stops_metrics(self):
        session = _FakeClientSession(_FakeHttpResponse(body=b"not a wav"))
        service = RumikHttpTTSService(
            api_key="key",
            gateway_url="https://example.test",
            aiohttp_session=session,
        )
        service.stop_all_metrics = AsyncMock()

        _ = [frame async for frame in service.run_tts("hello", "ctx-1")]

        service.stop_all_metrics.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
