#
# Copyright (c) 2024-2026, Daily
#
# SPDX-License-Identifier: BSD 2-Clause License
#

"""Place an outbound Twilio call that connects to the Rumik banking agent.

This is NOT a Pipecat bot. It uses the Twilio REST API to dial TWILIO_TO_NUMBER
and stream the call's audio to the banking agent's telephony WebSocket (/ws).

Run order (three terminals):

    1. Start the banking agent as a public telephony server:
       uv run --extra examples examples/voice/banking/banking-agent.py \
           -t twilio --host 0.0.0.0 --port 7860

    2. Expose it and copy the host into PUBLIC_SERVER_HOST in .env:
       ngrok http 7860

    3. Place the call:
       uv run --extra examples examples/voice/banking/outbound_call.py

Requires TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER,
TWILIO_TO_NUMBER, and PUBLIC_SERVER_HOST.

Only call numbers you own or have explicit consent to call. Twilio trial
accounts can only call verified numbers.
"""

import os

from dotenv import load_dotenv
from twilio.rest import Client

load_dotenv(override=True)


def main():
    account_sid = os.environ["TWILIO_ACCOUNT_SID"]
    auth_token = os.environ["TWILIO_AUTH_TOKEN"]
    from_number = os.environ["TWILIO_FROM_NUMBER"]
    to_number = os.environ["TWILIO_TO_NUMBER"]
    host = os.environ["PUBLIC_SERVER_HOST"]
    host = host.replace("https://", "").replace("http://", "").rstrip("/")

    # Bidirectional Media Streams require <Connect><Stream>. The banking agent's
    # runner serves the telephony WebSocket at /ws.
    ws_url = f"wss://{host}/ws"
    twiml = f'<Response><Connect><Stream url="{ws_url}"/></Connect></Response>'

    print(f"Placing call {from_number} -> {to_number}, streaming to {ws_url}")
    print("Make sure the banking agent server and the public tunnel are running.")

    client = Client(account_sid, auth_token)
    call = client.calls.create(to=to_number, from_=from_number, twiml=twiml)
    print(f"Call started. SID: {call.sid}")


if __name__ == "__main__":
    main()
