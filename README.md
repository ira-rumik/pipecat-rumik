# pipecat-rumik

Rumik text-to-speech services for Pipecat.

The package exposes both Rumik TTS paths:

```python
from pipecat_rumik import RumikHttpTTSService, RumikTTSService, RumikTTSSettings
```

It follows Pipecat's provider conventions from Deepgram, Sarvam, and
ElevenLabs, while supporting interruption behavior for interactive voice
pipelines.

## Installation

```bash
pip install pipecat-rumik
```

For local development from this repository:

```bash
env PYTHONPATH=src python examples/smoke_rumik_ws.py
```

## Environment

Required:

```bash
export RUMIK_API_KEY=...
export RUMIK_GATEWAY_URL=...
```

Optional smoke-test variables:

```bash
export RUMIK_MODEL=muga
export RUMIK_SPEAKER_ID=0
export RUMIK_DESCRIPTION=neutral
export RUMIK_TEMPERATURE=0.6
export RUMIK_TOPK=40
export RUMIK_MAX_NEW_TOKENS=2048
```

## WebSocket TTS

`RumikTTSService` uses the persistent WebSocket API:

1. `POST /v1/tts/ws-connect`
2. Connect to the returned `ws_url` with the minted token
3. Send `{"text": "...", "speaker_id": 0}`
4. Receive raw PCM chunks plus JSON control frames

```python
import os

from pipecat_rumik import RumikTTSService

tts = RumikTTSService(
    api_key=os.environ["RUMIK_API_KEY"],
    gateway_url=os.environ["RUMIK_GATEWAY_URL"],
    settings=RumikTTSService.Settings(
        model="muga",
        speaker_id=0,
    ),
)
```

By default, the WebSocket service uses full-response aggregation. This avoids
per-sentence TTFB gaps for Rumik's current API. Disable it when you prefer
Pipecat's normal sentence aggregation:

```python
tts = RumikTTSService(
    api_key=os.environ["RUMIK_API_KEY"],
    gateway_url=os.environ["RUMIK_GATEWAY_URL"],
    full_response_aggregation=False,
)
```

## HTTP TTS

`RumikHttpTTSService` uses `POST /v1/tts`, parses the returned WAV container,
and emits raw PCM frames for Pipecat.

```python
import os

import aiohttp

from pipecat_rumik import RumikHttpTTSService

async with aiohttp.ClientSession() as session:
    tts = RumikHttpTTSService(
        api_key=os.environ["RUMIK_API_KEY"],
        gateway_url=os.environ["RUMIK_GATEWAY_URL"],
        aiohttp_session=session,
        settings=RumikHttpTTSService.Settings(
            model="muga",
            description="neutral",
            temperature=0.6,
            topk=40,
            max_new_tokens=2048,
        ),
    )
```

## Settings

Both services use `RumikTTSSettings` through Pipecat's `Settings` pattern:

```python
settings=RumikTTSService.Settings(...)
settings=RumikHttpTTSService.Settings(...)
```

| Setting | Type | Default | Used By | Description |
| --- | --- | --- | --- | --- |
| `model` | `str \| None` | `"muga"` | HTTP, WS | Rumik model identifier. |
| `voice` | `str \| None` | `None` | inherited | Reserved for Pipecat provider compatibility. |
| `language` | `Language \| str \| None` | `None` | inherited | Reserved for Pipecat provider compatibility. |
| `speaker_id` | `int` | `0` | WS | Rumik WebSocket speaker ID. |
| `description` | `str \| None` | `"neutral"` | HTTP | Voice/style description. |
| `temperature` | `float \| None` | `0.6` | HTTP | Sampling temperature. |
| `topk` | `int \| None` | `40` | HTTP | Top-k sampling. |
| `max_new_tokens` | `int \| None` | `2048` | HTTP | Maximum generated audio tokens. |

Runtime updates use Pipecat's `TTSUpdateSettingsFrame` with
`RumikTTSSettings`.

## Audio Format

Rumik currently returns 24 kHz, mono, signed 16-bit PCM.

Both constructors accept `sample_rate=24000` for Pipecat API compatibility.
Other sample rates are rejected because the provider currently does not return
resampled audio.

## WebSocket Limitations

Rumik's WebSocket protocol does not currently echo a per-message Pipecat
`context_id`. For correctness, `RumikTTSService` sends only one synthesis
request at a time on a connection.

When Pipecat interrupts playback, the service closes and reconnects the
WebSocket before allowing the next request. This prevents stale chunks from the
interrupted request from being attached to the next audio context.

## Testing

See [TESTING.md](TESTING.md) for the full pre-PyPI checklist:

- mocked unit tests
- live HTTP smoke test
- live WebSocket smoke test
- WebSocket sequential/concurrent/reconnect suite
- interactive conversation test
- package build and clean-room install checks

## License

This package is released under the MIT License. See [LICENSE](LICENSE).
