# Rumik Banking Voice Agent

A Hinglish banking voice agent (mulberry TTS + Gemini Flash LLM + Deepgram STT)
that answers questions about balance, recent transactions, portfolio, and KYC
status, and raises payment-failure tickets — all via function calling.

> **Demo only.** All data is mocked in-process and the agent is read-only (it
> cannot move money). There is no authentication; a real deployment must verify
> the caller before sharing account details.

## Run locally (browser, WebRTC)

```bash
uv run --extra examples examples/voice/banking/banking-agent.py \
    -t webrtc --host localhost --port 7860
```

Open http://localhost:7860 and talk. Needs `RUMIK_API_KEY`,
`RUMIK_GATEWAY_URL`, `DEEPGRAM_API_KEY`, and `GOOGLE_API_KEY`.

## Run over the phone (outbound Twilio call)

The same agent can place a real phone call. Pipecat's runner auto-wires the
Twilio media-stream serializer (it resamples Rumik's 24 kHz audio to/from the
8 kHz μ-law narrowband phone format), so the agent itself needs no changes — it
just runs with `-t twilio`.

### Prerequisites
- A Twilio account, a Twilio phone number, and your Account SID + Auth Token.
- [ngrok](https://ngrok.com/) (or any public tunnel) to expose the local server.
- Env vars (see `.env.example`): `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`,
  `TWILIO_FROM_NUMBER`, `TWILIO_TO_NUMBER`, `PUBLIC_SERVER_HOST`, plus the Rumik,
  Deepgram, and Google keys above.

### Steps

1. Install deps:
   ```bash
   uv sync --extra examples
   ```

2. Start the agent as a public telephony server:
   ```bash
   uv run --extra examples examples/voice/banking/banking-agent.py \
       -t twilio --host 0.0.0.0 --port 7860
   ```

3. Expose it and copy the forwarding host into `PUBLIC_SERVER_HOST` in `.env`
   (host only, no scheme — e.g. `abcd-1-2-3-4.ngrok-free.app`):
   ```bash
   ngrok http 7860
   ```

4. Place the call:
   ```bash
   uv run --extra examples examples/voice/banking/outbound_call.py
   ```

Twilio dials `TWILIO_TO_NUMBER`. When the call is answered, the audio streams to
the runner's `/ws` endpoint, the banking agent starts, and Priya greets the
caller in Hinglish. Try "mera balance batao" or "last few transactions".

### Notes
- **Consent:** only call numbers you own or have explicit consent to call. Twilio
  trial accounts can only call **verified** numbers.
- **Other providers:** the runner also supports Plivo, Exotel, and Telnyx —
  switching is a `-t <provider>` change plus that provider's credentials. Only the
  Twilio outbound trigger script is included here.
- **Audio:** phone audio is narrowband (8 kHz), so it sounds different from the
  browser demo; this is expected.
