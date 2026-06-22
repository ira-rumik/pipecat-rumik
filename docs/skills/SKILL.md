---
name: rumik-tts
description: Use when integrating Rumik AI text-to-speech into Pipecat or Python voice-agent pipelines, choosing between RumikTTSService and RumikHttpTTSService, configuring Muga or Mulberry voices, writing Rumik-compatible prompts, testing TTS audio, or debugging latency and interruption behavior.
---

# Rumik TTS Integration

Use this skill to integrate Rumik AI TTS through the `pipecat-rumik` package.
Prefer the existing package examples and Pipecat service patterns over custom
provider wrappers.

Useful links:

- Rumik AI: https://rumik.ai/
- PyPI package: https://pypi.org/project/pipecat-rumik/
- Rumik AI playground: https://playground.rumik.ai/
- Rumik API docs: https://playground.rumik.ai/docs

## Workflow

1. Install `pipecat-rumik` or use the local source checkout.
2. Choose the service:
   - `RumikTTSService` for interactive Pipecat voice bots.
   - `RumikHttpTTSService` for request/response synthesis and simple tests.
3. Read credentials from environment variables, never from source code.
4. Pick the model and prompt style:
   - `muga`: tone-tagged Roman Hinglish.
   - `mulberry`: description-driven expressive TTS.
   - For examples that support both, switch the prompt rules with the model; do
     not send Muga tone tags to Mulberry.
5. Validate with unit tests first, then run a real Pipecat voice example.

## Imports

```python
from pipecat_rumik import RumikHttpTTSService, RumikTTSService, RumikTTSSettings
```

## Settings

Use the nested `Settings` alias when constructing a service:

```python
settings=RumikTTSService.Settings(model="muga")
settings=RumikHttpTTSService.Settings(model="mulberry")
```

Use `RumikTTSSettings` directly when creating reusable settings objects or
runtime setting updates.

## Environment

Required for real synthesis:

```bash
export RUMIK_API_KEY=...
export RUMIK_GATEWAY_URL=...
```

Use the Rumik AI playground to test models, prompts, and voice settings before
copying them into a Pipecat integration: https://playground.rumik.ai/

Do not commit `.env`, API keys, generated WAV files, smoke outputs, or local
cache directories.

## Service Selection

Use `RumikTTSService` when interruption handling, streaming playback, and live
conversation quality matter.

```python
tts = RumikTTSService(
    api_key=os.environ["RUMIK_API_KEY"],
    gateway_url=os.environ["RUMIK_GATEWAY_URL"],
    settings=RumikTTSService.Settings(model="muga"),
)
```

Use `RumikHttpTTSService` when a single request should return one synthesized
audio result.

```python
# Inside an async function with an open aiohttp.ClientSession named `session`.
tts = RumikHttpTTSService(
    api_key=os.environ["RUMIK_API_KEY"],
    gateway_url=os.environ["RUMIK_GATEWAY_URL"],
    aiohttp_session=session,
    settings=RumikHttpTTSService.Settings(model="mulberry"),
)
```

## Prompt Rules

For Muga, start every spoken utterance with exactly one supported tone tag:
`[neutral]`, `[happy]`, `[excited]`, `[sad]`, `[angry]`, or `[whisper]`.
Keep text in Roman Hinglish and keep responses short.

For Mulberry, do not use Muga tone tags. Use `description`, optional `voice`
(`speaker_1` to `speaker_4`), and optional `f0_up_key` for voice steering.

The delivery-support example defaults to Muga but can run the same business flow
with Mulberry by setting `RUMIK_DELIVERY_MODEL=mulberry`; its prompt rules switch
automatically with the selected model.

## Validation

Run offline checks before real API tests:

```bash
uv run --extra dev pytest -q
uv run --extra dev --extra examples ruff check src tests examples scripts
```

Run voice examples only when real provider credentials are available:

```bash
uv run --extra examples examples/voice/voice-rumik-muga.py -t webrtc --host localhost --port 7860
uv run --extra examples examples/voice/voice-rumik-mulberry.py -t webrtc --host localhost --port 7861
uv run --extra examples examples/voice/delivery/delivery-agent.py -t webrtc --host localhost --port 7860
RUMIK_DELIVERY_MODEL=mulberry uv run --extra examples examples/voice/delivery/delivery-agent.py -t webrtc --host localhost --port 7861
```

## References

Read only the reference needed for the task:

- `references/pipecat-integration.md` for pipeline patterns and examples.
- `references/rumik-api.md` for payloads, audio format, and response behavior.
- `references/prompting.md` for Muga and Mulberry prompt guidance.
