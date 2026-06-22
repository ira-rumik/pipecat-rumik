# Pipecat Integration

Use `RumikTTSService` for live voice agents and `RumikHttpTTSService` for simple
request/response synthesis.

Useful links:

- Rumik AI: https://rumik.ai/
- PyPI package: https://pypi.org/project/pipecat-rumik/
- Rumik AI playground: https://playground.rumik.ai/
- Rumik API docs: https://playground.rumik.ai/docs

## Install

Install the community package:

```bash
pip install pipecat-rumik
```

For the included voice examples, install the examples extra:

```bash
pip install "pipecat-rumik[examples]"
```

Set credentials through environment variables:

```bash
export RUMIK_API_KEY=...
export RUMIK_GATEWAY_URL=...
```

The full voice examples also require the STT and LLM credentials used by those
examples, such as `DEEPGRAM_API_KEY` and `OPENAI_API_KEY`.

Use the Rumik AI playground to test models, prompts, and voice settings before
copying them into a Pipecat integration: https://playground.rumik.ai/

Keep credentials in the deployment environment or a local `.env` file. Do not
hardcode keys or gateway URLs in application source.

## Add Rumik To A Pipecat Pipeline

Use this replacement pattern when adding Rumik to an existing Pipecat bot:

1. Install `pipecat-rumik`.
2. Import `RumikTTSService` from `pipecat_rumik`.
3. Create the TTS service near the other service instances.
4. Put `tts` after the LLM and before `transport.output()` in the pipeline.
5. Run the bot and test interruption by speaking over the assistant.

Pipeline order:

```python
pipeline = Pipeline(
    [
        transport.input(),
        stt,
        user_aggregator,
        llm,
        tts,
        transport.output(),
        assistant_aggregator,
    ]
)
```

## WebSocket TTS

Use this for normal real-time Pipecat voice bots.

```python
import os

from pipecat_rumik import RumikTTSService

tts = RumikTTSService(
    api_key=os.environ["RUMIK_API_KEY"],
    gateway_url=os.environ["RUMIK_GATEWAY_URL"],
    settings=RumikTTSService.Settings(
        model="muga",
    ),
)
```

`RumikTTSService.Settings` is an alias of `RumikTTSSettings`. Use the nested
alias for concise service construction.

Default behavior uses full-response aggregation so Pipecat sends one assistant
response to Rumik instead of creating one TTS request per sentence.

Disable it only when the application prefers sentence-level synthesis:

```python
tts = RumikTTSService(
    api_key=os.environ["RUMIK_API_KEY"],
    gateway_url=os.environ["RUMIK_GATEWAY_URL"],
    full_response_aggregation=False,
)
```

## HTTP TTS

Use this for batch-style synthesis, smoke tests, or tools that do not need
real-time interruption behavior.

```python
import os

import aiohttp

from pipecat_rumik import RumikHttpTTSService


async def run():
    async with aiohttp.ClientSession() as session:
        tts = RumikHttpTTSService(
            api_key=os.environ["RUMIK_API_KEY"],
            gateway_url=os.environ["RUMIK_GATEWAY_URL"],
            aiohttp_session=session,
            settings=RumikHttpTTSService.Settings(
                model="mulberry",
                voice="speaker_1",
                description=(
                    "warm expressive Indian woman with clear Hinglish diction, "
                    "natural pauses, gentle energy, and a friendly conversational delivery"
                ),
                f0_up_key=3,
            ),
        )
        # Use `tts` while the session is open.
```

The HTTP service owns no session lifecycle. The caller must create and close the
`aiohttp.ClientSession`.

## RumikTTSSettings

`RumikTTSSettings` is the shared settings type used by both services. It follows
Pipecat's runtime-configurable settings pattern.

Use service-local aliases for normal construction:

```python
RumikTTSService.Settings(model="muga")
RumikHttpTTSService.Settings(model="mulberry")
```

Use `RumikTTSSettings` directly when creating reusable settings objects or
runtime updates:

```python
from pipecat.frames.frames import TTSUpdateSettingsFrame
from pipecat_rumik import RumikTTSSettings

await task.queue_frame(
    TTSUpdateSettingsFrame(
        delta=RumikTTSSettings(
            model="mulberry",
            voice="speaker_1",
            description="warm expressive Indian woman with clear Hinglish diction",
            f0_up_key=3,
        )
    )
)
```

## Ask A Coding Agent

When using this guide on a website, give the coding agent a concrete task:

```text
Use the Rumik TTS skill to replace the current Pipecat TTS service with
RumikTTSService. Keep credentials in environment variables, use the muga model,
place TTS after the LLM and before transport output, and update the voice-agent
prompt so every spoken response starts with one supported Muga tone tag.
```

For Mulberry:

```text
Use the Rumik TTS skill to add RumikTTSService with model="mulberry",
voice="speaker_1", a warm expressive Indian woman description, and f0_up_key=3.
Do not use Muga tone tags in the LLM prompt.
```

For the delivery-support example, keep the same file and switch the model with
`RUMIK_DELIVERY_MODEL`. The example updates both TTS settings and prompt rules.

## Full Voice Examples

Run these examples from the package repository:

```bash
uv run --extra examples examples/voice/voice-rumik-muga.py -t webrtc --host localhost --port 7860
uv run --extra examples examples/voice/voice-rumik-mulberry.py -t webrtc --host localhost --port 7861
uv run --extra examples examples/voice/delivery/delivery-agent.py -t webrtc --host localhost --port 7860
RUMIK_DELIVERY_MODEL=mulberry uv run --extra examples examples/voice/delivery/delivery-agent.py -t webrtc --host localhost --port 7861
```

These examples require Rumik credentials plus the STT and LLM credentials used
by the example pipeline, for example `DEEPGRAM_API_KEY` and `OPENAI_API_KEY`.

Open:

- `http://localhost:7860/client/` for Muga.
- `http://localhost:7861/client/` for Mulberry.
- `http://localhost:7860` or `http://localhost:7861` for the delivery-support demo.

## Integration Notes

- Keep TTS after the LLM and before transport output in the Pipecat pipeline.
- Use Pipecat `Settings` objects rather than ad hoc provider dictionaries.
- Use `TTSUpdateSettingsFrame` for runtime voice/model changes.
- Do not assume concurrent in-flight synthesis over one Rumik WebSocket unless
  the server protocol includes request correlation.
- Test interruption by speaking over the bot while Rumik audio is playing.
