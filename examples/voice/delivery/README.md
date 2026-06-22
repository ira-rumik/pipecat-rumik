# Rumik Delivery-Support Voice Agent

An expressive Hinglish delivery-support agent — **Aisha** at Rumik Express.
It defaults to Rumik's **muga** model, and the same example can be run with
**mulberry** by setting `RUMIK_DELIVERY_MODEL=mulberry`. It handles the genuinely
frustrating last-mile problems and adapts its delivery to the selected model.

> **Demo only.** All data is mocked in-process. No authentication and no real
> money movement — every action is reversible or request-style.

## Model modes
With **muga**, expressivity comes from **tone tags in the text** (`[happy]`
`[excited]` `[sad]` `[angry]` `[neutral]` `[whisper]`, plus `<sigh>`/`<chuckle>`)
that the LLM emits. The agent is prompted to pick the tone from the customer's
mood, so an angry "my order never came" gets a calm, empathetic reply instead of
a chirpy robotic one.

With **mulberry**, the same delivery-support tools and flow run without tone tags.
The prompt switches to natural emotionally aware wording, and the voice is steered
with `RUMIK_SPEAKER`, `RUMIK_DESCRIPTION`, and `RUMIK_F0_UP_KEY` instead.

## What it can do (8 tools, eligibility enforced in code)
- `list_orders`, `get_order_status`
- `change_delivery_date` — reschedule (blocked once delivered)
- `change_delivery_address` — update address (blocked once out for delivery)
- `cancel_order` — cancel (blocked once out for delivery → offers refuse-on-delivery)
- `report_delivery_issue` — damaged / wrong_item / missing_item / **not_received**
- `report_late_delivery` — escalate + updated ETA
- `connect_to_human` — for anything outside delivery support

Two mock orders are preloaded so every flow is reachable in one session:
`ORD-2001` (earbuds, out for delivery) and `ORD-2002` (kurta, delivered yesterday).

## Data store
The agent reads and writes a small JSON "database" on disk via a `DeliveryStore`
data-access layer — the tools `get_order`/`update_order`/`new_ticket` etc. load
and save it, so changes (reschedules, cancellations, raised tickets) **persist
across turns and across runs**.

- `delivery_db.seed.json` — committed initial state.
- `delivery_db.json` — working copy, created from the seed on first run
  (git-ignored). **Delete it to reset the demo** to the seed state.

## Run (browser / WebRTC)

Muga default:

```bash
uv run --extra examples examples/voice/delivery/delivery-agent.py \
    -t webrtc --host localhost --port 7860
```

Mulberry, same example:

```bash
RUMIK_DELIVERY_MODEL=mulberry uv run --extra examples \
    examples/voice/delivery/delivery-agent.py -t webrtc --host localhost --port 7861
```

Open the selected localhost URL and talk. Requires `RUMIK_API_KEY`,
`RUMIK_GATEWAY_URL`, `DEEPGRAM_API_KEY`, and `GOOGLE_API_KEY` in `.env`.

## Try these
- "Mera order abhi tak nahi aaya" → empathetic response, then status + reschedule/escalate.
- "Delivered dikha raha hai par mila nahi" → apology + raises a not-received ticket.
- "Address change karni hai" → confirms, then updates (or explains why it can't).
- "Earbuds cancel kar do" → explains it's already out for delivery, offers an alternative.

## Phone-capable
This agent also runs over the phone with `-t twilio`; see
`examples/voice/banking/README.md` for the outbound Twilio setup (it reuses the
same `outbound_call.py`).
