# Testing pipecat-rumik

Use this checklist before publishing a PyPI package or opening an upstream
Pipecat PR. The goal is to test four separate things: Pipecat contract behavior,
live Rumik provider behavior, real conversation behavior, and package hygiene.

The examples below assume commands are run from the `pipecat-rumik` repository
root.

## Environment

Create `.env` from `.env.example` and fill in real credentials:

```bash
cp .env.example .env
```

Required:

- `RUMIK_API_KEY`
- `RUMIK_GATEWAY_URL`

Required for full Pipecat voice pipeline examples:

- `DEEPGRAM_API_KEY`
- `OPENAI_API_KEY`

Optional:

- `RUMIK_MODEL`
- `RUMIK_SPEAKER`
- `RUMIK_DESCRIPTION`
- `RUMIK_F0_UP_KEY`
- `RUMIK_TEMPERATURE`
- `RUMIK_TOP_P`
- `RUMIK_TOP_K`
- `RUMIK_REPETITION_PENALTY`
- `RUMIK_MAX_NEW_TOKENS`
- `RUMIK_SMOKE_TIMEOUT`
- `RUMIK_SUITE_CASES`

## Offline Checks

These must pass without real Rumik credentials:

```bash
uv run --with pytest pytest -q
uv run --with ruff ruff check src tests examples scripts
uv run python -m compileall -q src tests examples scripts
env PYTHONPATH=src uv run python -c "from pipecat_rumik import RumikTTSService, RumikHttpTTSService, RumikTTSSettings; print(RumikTTSService.__name__, RumikHttpTTSService.__name__, RumikTTSSettings.__name__)"
```

Expected result:

- unit tests pass
- ruff reports no issues
- compileall is silent
- import command prints the three public class names

The GitHub Actions workflow in `.github/workflows/ci.yml` runs these offline
checks on Python 3.11 and 3.12, then builds and uploads the package artifacts.

## Live Provider Smoke Tests

Run both HTTP and WebSocket paths against the real provider:

```bash
env PYTHONPATH=src uv run python examples/smoke_rumik_http.py
env PYTHONPATH=src uv run python examples/smoke_rumik_ws.py
```

Then inspect the generated files:

```bash
uv run python scripts/inspect_wav.py rumik-http-smoke.wav rumik-smoke.wav
```

Expected result:

- non-zero bytes
- `sample_rate=24000`
- `channels=1`
- no provider error frames
- audio is understandable when listened to
- no obvious clipping, long silence, or truncation

Track these metrics over time rather than treating one run as absolute truth:

- HTTP TTFB
- WebSocket TTFB
- total synthesis time
- real-time factor
- output duration
- chunk count

Repeatedly investigate WebSocket TTFB above roughly 5 seconds, HTTP TTFB above
roughly 10 seconds, or real-time factor above 1.0 for normal short prompts.

## WebSocket Behavior Suite

The suite tests sequential reuse, one-at-a-time serialization, and reconnect
after interruption:

```bash
env PYTHONPATH=src uv run python examples/smoke_rumik_ws_suite.py
```

Run individual cases while debugging:

```bash
env PYTHONPATH=src RUMIK_SUITE_CASES=sequential uv run python examples/smoke_rumik_ws_suite.py
env PYTHONPATH=src RUMIK_SUITE_CASES=concurrent uv run python examples/smoke_rumik_ws_suite.py
env PYTHONPATH=src RUMIK_SUITE_CASES=reconnect uv run python examples/smoke_rumik_ws_suite.py
```

Expected result:

- sequential requests all complete on one service instance
- concurrent requests serialize; second audio starts after first stop
- reconnect test completes a clean post-interruption synthesis

## Interactive Conversation Test

Use the included Pipecat voice examples:

```bash
uv run --extra examples examples/voice/voice-rumik-muga.py -t webrtc --host localhost --port 7860
uv run --extra examples examples/voice/voice-rumik-mulberry.py -t webrtc --host localhost --port 7861
```

Open the local Pipecat WebRTC client for the selected port, then run this manual
script:


- short user turn: ask for a one-sentence answer
- long user turn: ask for a multi-sentence story or explanation
- early interruption: interrupt as soon as audio starts
- mid interruption: interrupt halfway through a long answer
- late interruption: interrupt near the end of an answer
- rapid recovery: speak a new turn immediately after interruption
- idle recovery: wait 3 to 5 minutes, then speak again
- browser recovery: refresh or close/reopen the client during a session

Expected result:

- no stuck speaking state
- no duplicate stop frames visible as UI/audio glitches
- no frozen queue after interruption
- reconnect occurs cleanly after timeout or shutdown
- full-response aggregation does not make the conversation feel too slow
- disconnect/reconnect timing after interruption stays bounded
- no second request waits indefinitely on the WebSocket serialization lock

## Negative Provider Checks

Run these before a public release:

- bad API key returns an error frame instead of crashing the pipeline
- bad gateway URL surfaces a connection error
- HTTP `401`, `402`, `429`, and `502` stay covered by mocked unit tests
- WebSocket `queued`, `done`, `error`, and closed-before-done behavior stay
  covered by mocked unit tests
- blank or whitespace-only input does not call the provider

## Package Build Checks

Build artifacts:

```bash
uv build
uv run --with twine twine check dist/*
```

If `uv` is not available, use Python's build module in an environment that has
`pip` available:

```bash
python -m pip install build
python -m build
```

Inspect artifact contents:

```bash
tar -tzf dist/*.tar.gz | sort
python -m zipfile -l dist/*.whl
```

Expected result:

- source package contains `src/pipecat_rumik`, `README.md`, `pyproject.toml`
- wheel contains only importable package files and metadata
- `.env`, generated WAV files, caches, and local virtualenvs are absent

Install-test the wheel in an environment with Pipecat dependencies available:

```bash
python -m pip install --force-reinstall --no-deps dist/*.whl
python -c "from pipecat_rumik import RumikTTSService, RumikHttpTTSService, RumikTTSSettings; print('ok')"
```

For a clean-room package test, create a temporary venv and install the wheel
with dependencies. This may require internet access:

```bash
python3 -m venv /tmp/pipecat-rumik-venv
/tmp/pipecat-rumik-venv/bin/python -m pip install --upgrade pip
/tmp/pipecat-rumik-venv/bin/python -m pip install dist/*.whl
/tmp/pipecat-rumik-venv/bin/python -c "from pipecat_rumik import RumikTTSService; print(RumikTTSService.__name__)"
/tmp/pipecat-rumik-venv/bin/python -m pip check
/tmp/pipecat-rumik-venv/bin/python -m unittest discover -s tests
```

The final unit-test command intentionally runs without `PYTHONPATH=src`, so it
tests the installed wheel rather than the editable source tree.

See [RELEASE.md](RELEASE.md) for TestPyPI and PyPI publishing commands.

## PyPI Blockers

Do not publish publicly until these are resolved:

- README has final install instructions and limitations
- dependency range is tested against the oldest supported Pipecat version and
  the latest version resolved by a clean install
- generated smoke-test WAV files are not included in release artifacts
- live interruption behavior is acceptable in an interactive Pipecat app
