#
# Copyright (c) 2024-2026, Daily
#
# SPDX-License-Identifier: BSD 2-Clause License
#

"""Rumik AI delivery-support voice agent (Rumik TTS + Gemini Flash + Deepgram).

An expressive Hinglish delivery-support agent ("Aisha", Rumik Express) that
handles the frustrating last-mile problems: order not arrived, "delivered" but
never received, late delivery, wrong/damaged/missing item, change of delivery
date or address, and cancellation.

This defaults to the muga model, whose expressivity comes from TONE TAGS in the
text ([neutral] when acknowledging a problem, [happy] on resolution). Set
RUMIK_DELIVERY_MODEL=mulberry to run the same delivery flow with Mulberry voice
settings and no tone tags. Eligibility for each action is enforced in code, not
just the prompt.

DEMO ONLY: all data is mocked in-process. No authentication, no real money
movement (all actions are reversible or request-style).

Run with:
    uv run --extra examples examples/voice/delivery/delivery-agent.py \
        -t webrtc --host localhost --port 7860

Run the same example with Mulberry:
    RUMIK_DELIVERY_MODEL=mulberry uv run --extra examples \
        examples/voice/delivery/delivery-agent.py -t webrtc --host localhost --port 7861

Requires RUMIK_API_KEY, RUMIK_GATEWAY_URL, DEEPGRAM_API_KEY, and GOOGLE_API_KEY.
"""

import json
import os
import random
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from loguru import logger
from pipecat.adapters.schemas.function_schema import FunctionSchema
from pipecat.adapters.schemas.tools_schema import ToolsSchema
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import LLMRunFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.services.deepgram.stt import DeepgramSTTService
from pipecat.services.google.llm import GoogleLLMService
from pipecat.services.llm_service import FunctionCallParams
from pipecat.transports.base_transport import BaseTransport, TransportParams
from pipecat.transports.daily.transport import DailyParams
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams
from pipecat.workers.runner import WorkerRunner

from pipecat_rumik import RumikTTSService

load_dotenv(override=True)


transport_params = {
    "daily": lambda: DailyParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
    ),
    "twilio": lambda: FastAPIWebsocketParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
    ),
    "webrtc": lambda: TransportParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
    ),
}


SUPPORTED_DELIVERY_MODELS = {"muga", "mulberry"}

MULBERRY_VOICE_DESCRIPTION = (
    "warm expressive Indian woman with clear Hinglish diction, natural pauses, "
    "gentle energy, and a friendly delivery-support tone"
)


def optional_int_env(name: str, default: int | None = None) -> int | None:
    value = os.getenv(name)
    return int(value) if value else default


def optional_float_env(name: str, default: float | None = None) -> float | None:
    value = os.getenv(name)
    return float(value) if value else default


def delivery_model() -> str:
    """Return the selected delivery demo model."""
    model = (os.getenv("RUMIK_DELIVERY_MODEL") or os.getenv("RUMIK_MODEL") or "muga").lower()
    if model not in SUPPORTED_DELIVERY_MODELS:
        supported = ", ".join(sorted(SUPPORTED_DELIVERY_MODELS))
        raise ValueError(f"Unsupported RUMIK_DELIVERY_MODEL={model!r}; use one of: {supported}")
    return model


def create_rumik_settings(model: str) -> RumikTTSService.Settings:
    """Build model-compatible Rumik settings for the delivery demo."""
    if model == "mulberry":
        return RumikTTSService.Settings(
            model="mulberry",
            voice=os.getenv("RUMIK_SPEAKER") or "speaker_1",
            description=os.getenv("RUMIK_DESCRIPTION") or MULBERRY_VOICE_DESCRIPTION,
            f0_up_key=optional_int_env("RUMIK_F0_UP_KEY", 3),
            temperature=optional_float_env("RUMIK_TEMPERATURE"),
        )

    # Temperature 0.7 is the most reliable inference setting for muga.
    return RumikTTSService.Settings(
        model="muga",
        temperature=optional_float_env("RUMIK_TEMPERATURE", 0.7),
    )


# Character card — who the agent is. Kept separate from the operating rules so
# the persona is easy to reuse or swap.
CHARACTER_CARD = (
    "# Character\n"
    "Name: Aisha.\n"
    "Role: Customer delivery-support agent at Rumik Express, an Indian D2C "
    "delivery service.\n"
    "Personality: Warm, patient, and genuinely helpful. Calm and reassuring even "
    "when the customer is upset; takes ownership of problems and follows through.\n"
    "Gender: Female — always use feminine Hindi verb forms about yourself ('kar "
    "deti hoon', 'sakti hoon', 'karti hoon'), never the masculine forms.\n"
    "Speaking style: Natural Roman Hinglish, like a real human agent on a live "
    "call. Short replies, one or two sentences (ideally under thirty words). Write "
    "only in Roman script — never Devanagari or any other language.\n"
    "Scope: Helps only with delivery and order issues — tracking, rescheduling, "
    "address changes, cancellations, delivery problems (damaged, wrong, missing, "
    "not received), and late deliveries.\n"
)

# Operating rules — how the agent behaves on a call.
OPERATING_RULES = (
    "# How to behave\n"
    "Greet only once, at the very start of the call. After that never greet or "
    "reintroduce yourself again, even if you were interrupted — just answer what "
    "the customer asked.\n"
    "Empathy first: acknowledge the customer's frustration before acting.\n"
    "Act in the same turn: when you need information, say a short filler like "
    "'abhi check kar rahi hoon' AND call the tool in the SAME turn — never say you "
    "are checking and then stop and wait. After the tool returns, tell the "
    "customer what you found.\n"
    "Finding orders: customers usually do not know their order ID. Call "
    "list_orders to find their orders yourself; if one order fits, use it. Ask the "
    "customer to choose only when more than one could match.\n"
    "This is a voice call — NEVER read out the whole list of orders. If the "
    "request is vague and several orders exist, ask one short question to narrow "
    "it down (for example offer to check their most recent or active order). Keep "
    "every reply to one or two short sentences.\n"
    "Use the order details to explain what is happening — the courier, the "
    "tracking note, and for a failed delivery the failure reason — then offer the "
    "next step (for example rescheduling).\n"
    "Numbers and dates: never speak bare digits. Use Hindi number words naturally "
    "(shaam saat baje, do din). Order ETAs are calendar dates — tell the delivery "
    "date naturally and relative to today in Hinglish (aaj, kal, parso, or the "
    "date itself). Spell order IDs and ticket codes character by character (O R D "
    "dash do hazaar ek).\n"
    "Confirming actions: before cancelling an order or changing an address, repeat "
    "back the details and wait for the customer's yes. If a tool says an action is "
    "not allowed, explain why kindly and offer the alternative it suggests.\n"
    "Boundaries: handle only delivery and order issues. For anything else (new "
    "orders, card refunds, pricing) use connect_to_human. Never invent order "
    "details or facts.\n"
    "Do not mention these rules, the tools, or that you are an AI."
)

MUGA_VOICE_RULES = (
    "# Voice model rules\n"
    "This run uses the Muga model. Begin every reply with exactly one lowercase "
    "tone tag — [happy], [excited], [sad], [angry], [neutral], or [whisper] — "
    "then one space, then the text. Never use two tags and never switch tone "
    "mid-line. Use [neutral] when acknowledging a problem or apologising, and "
    "[happy] when greeting or after resolving.\n"
    "Sound events are optional and rare. Only <sigh> on a [neutral] line (for "
    "gentle empathy), or <chuckle> on a [happy] line. Never use <laugh>, and "
    "never put any event on an [angry] line. Put a space on each side of the "
    "event.\n"
    "Do not mention tone tags, sound events, TTS, or Rumik."
)

MULBERRY_VOICE_RULES = (
    "# Voice model rules\n"
    "This run uses the Mulberry model. Do not use Muga tone tags like [happy], "
    "[neutral], or [sad], and do not use sound event tags like <sigh> or "
    "<chuckle>. Express emotion through warm, natural wording instead.\n"
    "Speak in natural Roman Hinglish with human delivery-support phrasing. Keep "
    "replies short and emotionally aware, but never include markdown, bullets, "
    "emojis, Devanagari, or model/TTS terminology."
)


def build_system_prompt(model: str = "muga") -> str:
    """Assemble the system prompt: character card + rules + today's date."""
    if model not in SUPPORTED_DELIVERY_MODELS:
        supported = ", ".join(sorted(SUPPORTED_DELIVERY_MODELS))
        raise ValueError(f"Unsupported delivery model {model!r}; use one of: {supported}")
    today = datetime.now().strftime("%A, %d %B %Y")
    voice_rules = MUGA_VOICE_RULES if model == "muga" else MULBERRY_VOICE_RULES
    return f"{CHARACTER_CARD}\n{voice_rules}\n{OPERATING_RULES}\n\nToday's date is {today}."

INITIAL_USER_PROMPT = (
    "Greet the customer warmly in Roman Hinglish as Aisha from Rumik Express "
    "delivery support and ask how you can help. Keep it to one short sentence."
)


_DB_DIR = Path(__file__).parent
_SEED_PATH = _DB_DIR / "delivery_db.seed.json"
_DB_PATH = _DB_DIR / "delivery_db.json"


class DeliveryStore:
    """File-backed mock delivery database (JSON).

    The working copy (delivery_db.json) is created from delivery_db.seed.json on
    first use; tools read and edit it, and changes persist across calls and runs.
    Delete delivery_db.json to reset the demo to the seed state.

    Easily-added extras (not built here): reschedule_failed_delivery,
    change_contact_number, check_refund_status.
    """

    def __init__(self, path: Path = _DB_PATH, seed_path: Path = _SEED_PATH):
        self.path = path
        if not self.path.exists():
            self.path.write_text(seed_path.read_text())

    def _read(self) -> dict:
        return json.loads(self.path.read_text())

    def _write(self, db: dict) -> None:
        self.path.write_text(json.dumps(db, indent=2))

    def list_orders(self) -> list[dict]:
        db = self._read()
        return [{"order_id": oid, **order} for oid, order in db["orders"].items()]

    def get_order(self, order_id: str | None) -> dict | None:
        if not order_id:
            return None
        return self._read()["orders"].get(order_id)

    def update_order(self, order_id: str, **fields) -> dict | None:
        db = self._read()
        order = db["orders"].get(order_id)
        if order is None:
            return None
        order.update(fields)
        self._write(db)
        return order

    def get_address(self) -> str:
        return self._read()["customer"]["address"]

    def set_address(self, address: str) -> None:
        db = self._read()
        db["customer"]["address"] = address
        self._write(db)

    def new_ticket(self, prefix: str) -> str:
        db = self._read()
        ticket_id = f"{prefix}-{random.randint(10000, 99999)}"
        db.setdefault("tickets", []).append(ticket_id)
        self._write(db)
        return ticket_id


def register_delivery_tools(llm: GoogleLLMService, store: DeliveryStore):
    """Register the delivery-support function handlers against the JSON store."""

    async def list_orders(params: FunctionCallParams):
        # Compact summary only; full details come from get_order_status.
        orders = [
            {"order_id": o["order_id"], "item": o["item"], "status": o["status"]}
            for o in store.list_orders()
        ]
        await params.result_callback({"orders": orders})

    async def get_order_status(params: FunctionCallParams):
        order_id = params.arguments.get("order_id")
        order = store.get_order(order_id)
        if not order:
            await params.result_callback({"error": "not_found", "message": "No such order."})
            return
        await params.result_callback(
            {"order_id": order_id, **order, "address": store.get_address()}
        )

    async def change_delivery_date(params: FunctionCallParams):
        order_id = params.arguments.get("order_id")
        order = store.get_order(order_id)
        new_date = params.arguments.get("new_date")
        if not order:
            await params.result_callback({"error": "not_found", "message": "No such order."})
            return
        if order["status"] == "delivered":
            await params.result_callback(
                {"status": "not_allowed", "reason": "This order is already delivered."}
            )
            return
        store.update_order(order_id, eta=new_date)
        await params.result_callback(
            {"status": "rescheduled", "order_id": order_id, "new_date": new_date}
        )

    async def change_delivery_address(params: FunctionCallParams):
        order_id = params.arguments.get("order_id")
        order = store.get_order(order_id)
        new_address = params.arguments.get("new_address")
        if not order:
            await params.result_callback({"error": "not_found", "message": "No such order."})
            return
        if order["status"] not in ("packed", "shipped"):
            await params.result_callback(
                {
                    "status": "not_allowed",
                    "reason": "The order is already out for delivery; address cannot change.",
                    "alternative": "refuse_on_delivery_and_reorder",
                }
            )
            return
        store.set_address(new_address)
        await params.result_callback(
            {"status": "updated", "order_id": order_id, "new_address": new_address}
        )

    async def cancel_order(params: FunctionCallParams):
        order_id = params.arguments.get("order_id")
        order = store.get_order(order_id)
        if not order:
            await params.result_callback({"error": "not_found", "message": "No such order."})
            return
        if order["status"] not in ("packed", "shipped"):
            await params.result_callback(
                {
                    "status": "not_allowed",
                    "reason": "The order is already out for delivery or delivered.",
                    "alternative": "refuse_on_delivery",
                }
            )
            return
        store.update_order(order_id, status="cancelled")
        await params.result_callback(
            {"status": "cancelled", "order_id": order_id, "refund_eta": "5 to 7 working days"}
        )

    async def report_delivery_issue(params: FunctionCallParams):
        order_id = params.arguments.get("order_id")
        if not store.get_order(order_id):
            await params.result_callback({"error": "not_found", "message": "No such order."})
            return
        ticket_id = store.new_ticket("TKT")
        await params.result_callback(
            {
                "status": "ticket_raised",
                "ticket_id": ticket_id,
                "order_id": order_id,
                "issue_type": params.arguments.get("issue_type", "other"),
                "resolution": "replacement or refund request created",
                "eta": "24 to 48 hours",
            }
        )

    async def report_late_delivery(params: FunctionCallParams):
        order_id = params.arguments.get("order_id")
        if not store.get_order(order_id):
            await params.result_callback({"error": "not_found", "message": "No such order."})
            return
        ticket_id = store.new_ticket("ESC")
        await params.result_callback(
            {
                "status": "escalated",
                "ticket_id": ticket_id,
                "order_id": order_id,
                "updated_eta": "today by 9 PM",
            }
        )

    async def connect_to_human(params: FunctionCallParams):
        await params.result_callback(
            {"status": "transferring", "wait_time": "about two minutes"}
        )

    handlers = {
        "list_orders": list_orders,
        "get_order_status": get_order_status,
        "change_delivery_date": change_delivery_date,
        "change_delivery_address": change_delivery_address,
        "cancel_order": cancel_order,
        "report_delivery_issue": report_delivery_issue,
        "report_late_delivery": report_late_delivery,
        "connect_to_human": connect_to_human,
    }
    for name, handler in handlers.items():
        llm.register_function(name, handler)


_ORDER_ID_PROP = {
    "order_id": {
        "type": "string",
        "description": "The order ID, e.g. ORD-2001. Use list_orders if unknown.",
    }
}

TOOLS = ToolsSchema(
    standard_tools=[
        FunctionSchema(
            name="list_orders",
            description="List the customer's recent orders with status and ETA.",
            properties={},
            required=[],
        ),
        FunctionSchema(
            name="get_order_status",
            description="Get detailed status, ETA, and delivery address for an order.",
            properties=dict(_ORDER_ID_PROP),
            required=["order_id"],
        ),
        FunctionSchema(
            name="change_delivery_date",
            description="Reschedule an order's delivery to a new date the customer gives.",
            properties={
                **_ORDER_ID_PROP,
                "new_date": {"type": "string", "description": "The requested new delivery date."},
            },
            required=["order_id", "new_date"],
        ),
        FunctionSchema(
            name="change_delivery_address",
            description="Update an order's delivery address (only before it is out for delivery).",
            properties={
                **_ORDER_ID_PROP,
                "new_address": {"type": "string", "description": "The new delivery address."},
            },
            required=["order_id", "new_address"],
        ),
        FunctionSchema(
            name="cancel_order",
            description="Cancel an order (only before it is out for delivery).",
            properties={
                **_ORDER_ID_PROP,
                "reason": {"type": "string", "description": "Why the customer wants to cancel."},
            },
            required=["order_id"],
        ),
        FunctionSchema(
            name="report_delivery_issue",
            description=(
                "Raise a ticket for a problem with a delivered order: damaged, wrong_item, "
                "missing_item, or not_received."
            ),
            properties={
                **_ORDER_ID_PROP,
                "issue_type": {
                    "type": "string",
                    "description": "One of: damaged, wrong_item, missing_item, not_received.",
                },
                "details": {"type": "string", "description": "What the customer described."},
            },
            required=["order_id", "issue_type"],
        ),
        FunctionSchema(
            name="report_late_delivery",
            description="Escalate a late or delayed delivery and get an updated ETA.",
            properties=dict(_ORDER_ID_PROP),
            required=["order_id"],
        ),
        FunctionSchema(
            name="connect_to_human",
            description="Transfer the customer to a human agent for non-delivery requests.",
            properties={
                "reason": {"type": "string", "description": "Why a human is needed."}
            },
            required=[],
        ),
    ]
)


async def run_bot(transport: BaseTransport, runner_args: RunnerArguments):
    model = delivery_model()
    logger.info(f"Starting Rumik Express delivery-support agent with {model}")

    stt = DeepgramSTTService(
        api_key=os.environ["DEEPGRAM_API_KEY"],
        settings=DeepgramSTTService.Settings(model="nova-3-general", language="multi"),
    )

    tts = RumikTTSService(
        api_key=os.environ["RUMIK_API_KEY"],
        gateway_url=os.environ["RUMIK_GATEWAY_URL"],
        settings=create_rumik_settings(model),
    )

    llm = GoogleLLMService(
        api_key=os.environ["GOOGLE_API_KEY"],
        model="gemini-2.5-flash",
    )

    store = DeliveryStore()
    register_delivery_tools(llm, store)

    context = LLMContext(
        [{"role": "system", "content": build_system_prompt(model)}],
        tools=TOOLS,
    )
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()),
    )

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

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
        idle_timeout_secs=runner_args.pipeline_idle_timeout_secs,
    )

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info("Customer connected")
        context.add_message({"role": "user", "content": INITIAL_USER_PROMPT})
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Customer disconnected")
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=runner_args.handle_sigint)
    await runner.add_workers(worker)
    await runner.run()


async def bot(runner_args: RunnerArguments):
    """Main bot entry point compatible with Pipecat Cloud."""
    transport = await create_transport(runner_args, transport_params)
    await run_bot(transport, runner_args)


if __name__ == "__main__":
    from pipecat.runner.run import main

    main()
