import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from pipecat.frames.frames import ErrorFrame, TTSAudioRawFrame, TTSStoppedFrame
from websockets.protocol import State

from pipecat_rumik import RumikTTSService
from pipecat_rumik.services.rumik import tts as rumik_tts


class _FakeHttpResponse:
    def __init__(self, *, status=200, body=b"", text=""):
        self.status = status
        self._body = body
        self._text = text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def json(self):
        return json.loads(self._body.decode("utf-8"))

    async def text(self):
        return self._text


class _FakeClientSession:
    instances = []

    def __init__(self, *_, **__):
        self.calls = []
        _FakeClientSession.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        body = {
            "ws_url": "ws://example.test/ws/tts",
            "token": "sess-token",
            "request_id": "request-1",
            "expires_in": 300,
        }
        return _FakeHttpResponse(body=json.dumps(body).encode("utf-8"))


class _FakeWebSocket:
    def __init__(self, messages=None):
        self.state = State.OPEN
        self.sent = []
        self.closed = False
        self.messages = list(messages or [])

    async def send(self, message):
        self.sent.append(json.loads(message))

    async def close(self):
        self.closed = True
        self.state = State.CLOSED

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self.messages:
            raise StopAsyncIteration
        message = self.messages.pop(0)
        if isinstance(message, Exception):
            raise message
        return message


class RumikTTSServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_constructor_uses_rumik_defaults_and_full_response_aggregation(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test/")

        self.assertEqual(service._gateway_url, "https://example.test")
        self.assertEqual(service._init_sample_rate, 24000)
        self.assertEqual(service._settings.model, "muga")
        self.assertIsNone(service._settings.voice)
        self.assertIsNone(service._settings.description)
        self.assertIsNone(service._settings.f0_up_key)
        self.assertIsNone(service._settings.temperature)
        self.assertIsNone(service._settings.top_p)
        self.assertIsNone(service._settings.top_k)
        self.assertIsNone(service._settings.repetition_penalty)
        self.assertIsNone(service._settings.max_new_tokens)

        aggregations = [
            aggregation async for aggregation in service._text_aggregator.aggregate("Hello. ")
        ]
        self.assertEqual(aggregations, [])
        flushed = await service._text_aggregator.flush()
        self.assertEqual(flushed.text, "Hello.")

    async def test_constructor_accepts_explicit_rumik_sample_rate(self):
        service = RumikTTSService(
            api_key="key",
            gateway_url="https://example.test",
            sample_rate=24000,
        )

        self.assertEqual(service._init_sample_rate, 24000)

    async def test_constructor_rejects_unsupported_sample_rate(self):
        with self.assertRaisesRegex(ValueError, "24000"):
            RumikTTSService(
                api_key="key",
                gateway_url="https://example.test",
                sample_rate=16000,
            )

    async def test_can_disable_full_response_aggregation(self):
        service = RumikTTSService(
            api_key="key",
            gateway_url="https://example.test",
            full_response_aggregation=False,
        )

        self.assertNotIsInstance(service._text_aggregator, rumik_tts._FullResponseTextAggregator)

    async def test_mint_websocket_session_uses_rumik_api_contract(self):
        _FakeClientSession.instances = []
        service = RumikTTSService(
            api_key="test-api-key",
            gateway_url="https://example.test/",
            settings=RumikTTSService.Settings(model="muga"),
        )

        with patch.object(rumik_tts.aiohttp, "ClientSession", _FakeClientSession):
            response = await service._mint_websocket_session()

        self.assertEqual(response["request_id"], "request-1")
        session = _FakeClientSession.instances[0]
        url, kwargs = session.calls[0]
        self.assertEqual(url, "https://example.test/v1/tts/ws-connect")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-api-key")
        self.assertEqual(kwargs["headers"]["Content-Type"], "application/json")
        self.assertEqual(kwargs["json"], {"text": "init", "model": "muga"})

    async def test_connect_websocket_uses_minted_token_url(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        websocket = _FakeWebSocket()

        with (
            patch.object(
                service,
                "_mint_websocket_session",
                AsyncMock(
                    return_value={
                        "ws_url": "ws://example.test/ws/tts",
                        "token": "sess-token",
                        "request_id": "request-1",
                    }
                ),
            ),
            patch.object(rumik_tts, "websocket_connect", AsyncMock(return_value=websocket)) as ws,
        ):
            await service._connect_websocket()

        self.assertIs(service._websocket, websocket)
        self.assertEqual(ws.call_args.args[0], "ws://example.test/ws/tts?token=sess-token")

    async def test_run_tts_sends_text_payload_and_holds_request_lock(self):
        service = RumikTTSService(
            api_key="key",
            gateway_url="https://example.test",
            settings=RumikTTSService.Settings(
                model="mulberry",
                voice="speaker_3",
                description="calm narrator",
                f0_up_key=2,
            ),
        )
        service._websocket = _FakeWebSocket()

        frames = [frame async for frame in service.run_tts(" hello   world ", "ctx-1")]

        self.assertEqual(frames, [None])
        self.assertEqual(
            service._websocket.sent,
            [
                {
                    "text": "hello world",
                    "description": "calm narrator",
                    "speaker": "speaker_3",
                    "f0_up_key": 2,
                }
            ],
        )
        self.assertEqual(service._active_context_id, "ctx-1")
        self.assertTrue(service._synthesis_lock.locked())

        service.append_to_audio_context = AsyncMock()
        service.remove_audio_context = AsyncMock()
        await service._finish_active_context()

        self.assertIsNone(service._active_context_id)
        self.assertFalse(service._synthesis_lock.locked())

    async def test_run_tts_default_payload_sends_only_text(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        service._websocket = _FakeWebSocket()

        frames = [frame async for frame in service.run_tts(" hello ", "ctx-1")]

        self.assertEqual(frames, [None])
        self.assertEqual(service._websocket.sent, [{"text": "hello"}])
        service._clear_active_context()

    async def test_binary_audio_is_appended_to_active_context(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        service._sample_rate = 24000
        service._active_context_id = "ctx-1"
        service._websocket = _FakeWebSocket([b"\x01\x00", json.dumps({"type": "done"})])
        service.append_to_audio_context = AsyncMock()
        service.remove_audio_context = AsyncMock()

        await service._receive_messages()

        context_id, frame = service.append_to_audio_context.mock_calls[0].args
        self.assertEqual(context_id, "ctx-1")
        self.assertIsInstance(frame, TTSAudioRawFrame)
        self.assertEqual(frame.audio, b"\x01\x00")
        self.assertEqual(frame.sample_rate, 24000)
        self.assertEqual(frame.num_channels, 1)

    async def test_large_binary_audio_is_forwarded_as_provider_frame(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        service._sample_rate = 24000
        service._active_context_id = "ctx-1"
        service._websocket = _FakeWebSocket([b"\x01" * 9600, json.dumps({"type": "done"})])
        service.append_to_audio_context = AsyncMock()
        service.remove_audio_context = AsyncMock()

        await service._receive_messages()

        context_id, frame = service.append_to_audio_context.mock_calls[0].args
        self.assertEqual(context_id, "ctx-1")
        self.assertIsInstance(frame, TTSAudioRawFrame)
        self.assertEqual(len(frame.audio), 9600)
        self.assertEqual(frame.context_id, "ctx-1")

    async def test_binary_audio_without_active_context_is_dropped(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        service._sample_rate = 24000
        service._websocket = _FakeWebSocket([b"\x01\x00"])
        service.get_active_audio_context_id = lambda: "playing-context"
        service.append_to_audio_context = AsyncMock()

        await service._receive_messages()

        service.append_to_audio_context.assert_not_awaited()

    async def test_done_frame_stops_after_forwarded_audio(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        service._sample_rate = 24000
        service._active_context_id = "ctx-1"
        service._websocket = _FakeWebSocket(
            [
                b"\x01" * 5000,
                json.dumps({"type": "done", "rtf": 0.8}),
            ]
        )
        service.append_to_audio_context = AsyncMock()
        service.remove_audio_context = AsyncMock()

        await service._receive_messages()

        frames = [call.args[1] for call in service.append_to_audio_context.mock_calls]
        self.assertIsInstance(frames[0], TTSAudioRawFrame)
        self.assertEqual(len(frames[0].audio), 5000)
        self.assertIsInstance(frames[1], TTSStoppedFrame)

    async def test_done_frame_stops_and_removes_audio_context(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        service._active_context_id = "ctx-1"
        service._websocket = _FakeWebSocket([json.dumps({"type": "done", "rtf": 0.8})])
        service.append_to_audio_context = AsyncMock()
        service.remove_audio_context = AsyncMock()

        await service._receive_messages()

        context_id, frame = service.append_to_audio_context.call_args.args
        self.assertEqual(context_id, "ctx-1")
        self.assertIsInstance(frame, TTSStoppedFrame)
        service.remove_audio_context.assert_awaited_once_with("ctx-1")
        self.assertIsNone(service._active_context_id)

    async def test_error_frame_appends_error_then_stop(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        service._active_context_id = "ctx-1"
        websocket = _FakeWebSocket([json.dumps({"type": "error", "message": "bad"})])
        service._websocket = websocket
        service.append_to_audio_context = AsyncMock()
        service.remove_audio_context = AsyncMock()

        await service._receive_messages()

        appended_frames = [call.args[1] for call in service.append_to_audio_context.mock_calls]
        self.assertIsInstance(appended_frames[0], ErrorFrame)
        self.assertIsInstance(appended_frames[1], TTSStoppedFrame)
        service.remove_audio_context.assert_awaited_once_with("ctx-1")
        self.assertEqual(websocket.sent, [{"type": "close"}])
        self.assertTrue(websocket.closed)
        self.assertIsNone(service._websocket)

    async def test_timeout_frame_disconnects_without_error(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        websocket = _FakeWebSocket(
            [json.dumps({"type": "timeout", "message": "Connection idle for 1 minute"})]
        )
        service._websocket = websocket
        service.push_error = AsyncMock()

        await service._receive_messages()

        self.assertEqual(websocket.sent, [{"type": "close"}])
        self.assertTrue(websocket.closed)
        self.assertIsNone(service._websocket)
        self.assertTrue(service._disconnecting)
        service.push_error.assert_not_awaited()

    async def test_websocket_close_before_done_finishes_active_context(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        await service._synthesis_lock.acquire()
        service._active_context_id = "ctx-1"
        service._websocket = _FakeWebSocket()
        service.append_to_audio_context = AsyncMock()
        service.remove_audio_context = AsyncMock()

        await service._receive_messages()

        appended_frames = [call.args[1] for call in service.append_to_audio_context.mock_calls]
        self.assertIsInstance(appended_frames[0], ErrorFrame)
        self.assertIn("closed before synthesis completed", appended_frames[0].error)
        self.assertIsInstance(appended_frames[1], TTSStoppedFrame)
        service.remove_audio_context.assert_awaited_once_with("ctx-1")
        self.assertIsNone(service._active_context_id)
        self.assertFalse(service._synthesis_lock.locked())

    async def test_websocket_receive_error_finishes_active_context(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        await service._synthesis_lock.acquire()
        service._active_context_id = "ctx-1"
        service._websocket = _FakeWebSocket([RuntimeError("boom")])
        service.append_to_audio_context = AsyncMock()
        service.remove_audio_context = AsyncMock()

        with self.assertRaises(RuntimeError):
            await service._receive_messages()

        appended_frames = [call.args[1] for call in service.append_to_audio_context.mock_calls]
        self.assertIsInstance(appended_frames[0], ErrorFrame)
        self.assertIn("boom", appended_frames[0].error)
        self.assertIsInstance(appended_frames[1], TTSStoppedFrame)
        self.assertFalse(service._synthesis_lock.locked())

    async def test_connect_replaces_completed_receive_task(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        completed_task = asyncio.create_task(asyncio.sleep(0))
        await completed_task
        service._receive_task = completed_task
        service._websocket = _FakeWebSocket()
        created_tasks = []

        def create_task(coroutine):
            coroutine.close()
            created_tasks.append(coroutine)
            return "receive-task"

        service.create_task = create_task
        service._connect_websocket = AsyncMock()

        await service._connect()

        self.assertEqual(service._receive_task, "receive-task")
        self.assertEqual(len(created_tasks), 1)

    async def test_disconnect_sends_close_frame(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        websocket = _FakeWebSocket()
        service._websocket = websocket

        await service._disconnect_websocket()

        self.assertEqual(websocket.sent, [{"type": "close"}])
        self.assertTrue(websocket.closed)
        self.assertIsNone(service._websocket)

    async def test_cleanup_disconnects_and_stops_audio_context_task(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        service._disconnect = AsyncMock()
        service._stop_audio_context_task = AsyncMock()

        with patch.object(rumik_tts.InterruptibleTTSService, "cleanup", AsyncMock()) as cleanup:
            await service.cleanup()

        service._disconnect.assert_awaited_once_with()
        service._stop_audio_context_task.assert_awaited_once_with()
        cleanup.assert_awaited_once_with()

    async def test_interruption_sends_cancel_keeps_socket_and_holds_lock(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        websocket = _FakeWebSocket()
        service._websocket = websocket
        await service._synthesis_lock.acquire()
        service._active_context_id = "ctx-1"
        service._bot_speaking = True
        service._disconnect = AsyncMock()
        service._connect = AsyncMock()

        await service.on_audio_context_interrupted("ctx-1")

        # Cancel sent on the warm socket; no disconnect/reconnect.
        self.assertIn({"type": "cancel"}, websocket.sent)
        self.assertFalse(websocket.closed)
        service._disconnect.assert_not_awaited()
        service._connect.assert_not_awaited()
        # Active context dropped (orphaned audio gets discarded), bot stopped,
        # but the lock is held until the "cancelled" frame arrives.
        self.assertIsNone(service._active_context_id)
        self.assertFalse(service._bot_speaking)
        self.assertTrue(service._cancel_pending)
        self.assertTrue(service._synthesis_lock.locked())

    async def test_cancelled_frame_releases_lock(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        await service._synthesis_lock.acquire()
        service._active_context_id = None  # cleared during the interruption
        service._cancel_pending = True
        service._websocket = _FakeWebSocket(
            [json.dumps({"type": "cancelled", "reason": "cancel", "request_id": "r1"})]
        )

        await service._receive_messages()

        self.assertFalse(service._cancel_pending)
        self.assertFalse(service._synthesis_lock.locked())

    async def test_interruption_without_socket_clears_locally(self):
        service = RumikTTSService(api_key="key", gateway_url="https://example.test")
        await service._synthesis_lock.acquire()
        service._active_context_id = "ctx-1"
        service._websocket = None  # nothing to cancel on

        await service.on_audio_context_interrupted("ctx-1")

        # No socket to cancel on: clear locally so the next request is not blocked.
        self.assertIsNone(service._active_context_id)
        self.assertFalse(service._cancel_pending)
        self.assertFalse(service._synthesis_lock.locked())


if __name__ == "__main__":
    unittest.main()
