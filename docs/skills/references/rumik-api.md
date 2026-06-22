# Rumik API Reference For Agents

This is a compact reference for coding agents. Prefer the package API over
hand-written HTTP/WebSocket clients when integrating with Pipecat.

Useful links:

- Rumik AI: https://rumik.ai/
- PyPI package: https://pypi.org/project/pipecat-rumik/
- Rumik AI playground: https://playground.rumik.ai/
- Rumik API docs: https://playground.rumik.ai/docs

## Audio Contract

- HTTP TTS returns WAV audio.
- WebSocket TTS returns raw PCM chunks.
- Audio is 24 kHz, mono, signed 16-bit PCM.
- The package converts HTTP WAV responses to raw Pipecat PCM frames.

## Main Endpoints

- `POST /v1/tts`: request/response TTS. Returns `audio/wav`.
- `POST /v1/tts/ws-connect`: mint a one-shot WebSocket session.
- WebSocket session: send synthesis JSON frames and receive binary PCM chunks
  plus JSON control frames.

## Settings To Payload Mapping

`RumikTTSSettings` is the public settings dataclass shared by
`RumikTTSService.Settings` and `RumikHttpTTSService.Settings`. It maps to Rumik
request fields:

| Setting | Request Field | Notes |
| --- | --- | --- |
| `model` | `model` | Usually `muga` or `mulberry`. |
| `voice` | `speaker` | Preset speaker voice, for example `speaker_1`. |
| `description` | `description` | Expressive voice description for Mulberry. |
| `f0_up_key` | `f0_up_key` | Pitch shift for preset speaker voices. |
| `temperature` | `temperature` | Optional sampling temperature. |
| `top_p` | `top_p` | Optional nucleus sampling value. |
| `top_k` | `top_k` | Optional top-k sampling value. |
| `repetition_penalty` | `repetition_penalty` | Optional repetition penalty. |
| `max_new_tokens` | `max_new_tokens` | Optional output length cap. |

Fields set to `None` or omitted settings should not be forced into the payload
unless the application intentionally wants that provider value.

## WebSocket Behavior

The WebSocket flow is:

1. Mint a session through `/v1/tts/ws-connect`.
2. Connect to the returned `ws_url` with the returned token.
3. Send synthesis JSON text frames on the persistent connection.
4. Receive optional `queued` control frames.
5. Receive binary PCM chunks.
6. Receive a terminal `done`, `cancelled`, or `error` control frame.

The package serializes synthesis over one WebSocket connection so Pipecat audio
chunks are routed to the active audio context deterministically.

Client frames:

| Frame | Meaning |
| --- | --- |
| `{"text":"..."}` | Start synthesis. If another request is generating, the sidecar treats this as latest-wins barge-in. |
| `{"type":"cancel"}` | Explicitly cancel the current generation without a replacement. |
| `{"type":"close"}` | End the WebSocket session. |

Server control frames include:

| Frame | Meaning |
| --- | --- |
| `{"type":"done", ...}` | Generation finished normally. |
| `{"type":"cancelled", "reason":"interrupt"}` | Previous generation stopped because a newer text request replaced it. |
| `{"type":"cancelled", "reason":"cancel"}` | Previous generation stopped because the client sent explicit cancel. |
| `{"type":"timeout"}` / `{"error":true, ...}` | Idle timeout or provider error. |

## Errors

Handle all non-2xx HTTP responses as provider errors. Common statuses include:

- `400`: malformed request or unsupported model.
- `401`: missing or invalid bearer token.
- `403`: key revoked or account disabled.
- `422`: validation failure.
- `429`: rate limit hit.
- `503`: upstream temporarily unavailable.

For WebSocket errors, expect JSON control frames with an error message or error
flag. Stop the active TTS context and surface the provider error through
Pipecat.
