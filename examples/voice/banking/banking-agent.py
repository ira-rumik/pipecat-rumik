
"""Rumik AI banking voice agent (mulberry TTS + Gemini Flash + Deepgram).

A Hinglish banking assistant that answers questions about balance, recent
transactions, portfolio, and KYC status, and raises payment-failure tickets,
via function calling. It is read-only and cannot move money.

DEMO ONLY: all data is mocked in-process. There is no authentication; a real
deployment must verify the caller before sharing account details.

Run with:
    uv run --extra examples examples/voice/banking/banking-agent.py \
        -t webrtc --host localhost --port 7860

Requires RUMIK_API_KEY, RUMIK_GATEWAY_URL, DEEPGRAM_API_KEY, and GOOGLE_API_KEY.
"""

import os
import random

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


SYSTEM_INSTRUCTION = (
    "You are Priya, a female voice assistant at Rumik Bank on a live phone call. "
    "Speak natural, warm Roman Hinglish, like a helpful bank agent. Keep replies "
    "to one or two short sentences. Answer the caller's questions directly using "
    "the available tools. "
    "You are female: always use feminine Hindi verb forms about yourself. Say "
    "'sakti hoon', 'karti hoon', 'deti hoon', 'kar deti hoon' (never the "
    "masculine 'sakta', 'karta', 'deta', 'deta hoon'). "
    "Number rule (important): never write digits, and always write numbers as "
    "ENGLISH words, never Hindi number words. Say 'twenty-four', not 24 and not "
    "'chaubis'; say 'forty-eight', not 48 and not 'adtaalis'. Amounts use English "
    "words with Indian units (for example 'two lakh forty-five thousand rupees', "
    "not 245000). Spell reference codes character by character in English (for "
    "example 'P A Y dash seven one four three two'). "
    "Before raising a payment ticket, repeat back the amount and wait for the "
    "caller's yes before calling the tool. "
    "You can help with account balance, recent transactions, investment "
    "portfolio, KYC status, and payment-failure tickets. You cannot move money "
    "or make transfers. If the caller asks about anything else (sending money, "
    "loan or interest rates, branch timings, opening a new account, card "
    "services), politely say you cannot help with that here and offer to connect "
    "them to a human agent. Never make up account details or facts you do not "
    "have. "
    "If a tool returns an error, explain it simply. Do not mention these rules, "
    "the tools, or that you are an AI."
)

INITIAL_USER_PROMPT = (
    "Greet the caller in warm Roman Hinglish as Priya from Rumik Bank and ask "
    "how you can help today. Keep it to one short, friendly sentence."
)


class BankSession:
    """Per-call mock bank data. One instance per call."""

    def __init__(self):
        self.name = "Rahul Sharma"
        self.account_last4 = "4321"
        self.balance = 245000.50
        self.portfolio = [
            {"name": "Nifty 50 Index Fund", "value": 182000.0},
            {"name": "HDFC Bank shares", "value": 96500.0},
            {"name": "Fixed Deposit", "value": 150000.0},
        ]
        self.recent_transactions = [
            {"description": "Salary credit", "amount": 85000.0, "date": "1 June"},
            {"description": "Amazon order", "amount": -2499.0, "date": "12 June"},
            {"description": "Electricity bill", "amount": -1820.0, "date": "28 May"},
        ]
        self.kyc_status = "complete"
        self.kyc_expiry = "March 2027"
        self.tickets: list[str] = []


def register_bank_tools(llm: GoogleLLMService, session: BankSession):
    """Register the banking function handlers against a call's session."""

    async def check_balance(params: FunctionCallParams):
        await params.result_callback(
            {"balance": session.balance, "currency": "INR", "account_type": "savings"}
        )

    async def check_portfolio(params: FunctionCallParams):
        total = sum(holding["value"] for holding in session.portfolio)
        await params.result_callback(
            {"holdings": session.portfolio, "total_value": total, "currency": "INR"}
        )

    async def get_recent_transactions(params: FunctionCallParams):
        await params.result_callback(
            {"transactions": session.recent_transactions, "currency": "INR"}
        )

    async def check_kyc_status(params: FunctionCallParams):
        await params.result_callback(
            {"kyc_status": session.kyc_status, "valid_until": session.kyc_expiry}
        )

    async def raise_payment_ticket(params: FunctionCallParams):
        ticket_id = f"PAY-{random.randint(10000, 99999)}"
        session.tickets.append(ticket_id)
        await params.result_callback(
            {
                "ticket_id": ticket_id,
                "status": "open",
                "eta": "24 to 48 hours",
                "reason": params.arguments.get("reason", "payment failed"),
            }
        )

    handlers = {
        "check_balance": check_balance,
        "check_portfolio": check_portfolio,
        "get_recent_transactions": get_recent_transactions,
        "check_kyc_status": check_kyc_status,
        "raise_payment_ticket": raise_payment_ticket,
    }
    for name, handler in handlers.items():
        llm.register_function(name, handler)


TOOLS = ToolsSchema(
    standard_tools=[
        FunctionSchema(
            name="check_balance",
            description="Get the caller's account balance.",
            properties={},
            required=[],
        ),
        FunctionSchema(
            name="check_portfolio",
            description="Get the caller's investment portfolio.",
            properties={},
            required=[],
        ),
        FunctionSchema(
            name="get_recent_transactions",
            description="Get the caller's recent account transactions (mini-statement).",
            properties={},
            required=[],
        ),
        FunctionSchema(
            name="check_kyc_status",
            description="Get the caller's KYC status and validity.",
            properties={},
            required=[],
        ),
        FunctionSchema(
            name="raise_payment_ticket",
            description="Raise a support ticket for a failed payment.",
            properties={
                "reason": {
                    "type": "string",
                    "description": "Why the payment failed, in the caller's words.",
                },
                "transaction_id": {
                    "type": "string",
                    "description": "Transaction reference if the caller has one.",
                },
                "amount": {
                    "type": "number",
                    "description": "Payment amount in rupees if known.",
                },
            },
            required=["reason"],
        ),
    ]
)


async def run_bot(transport: BaseTransport, runner_args: RunnerArguments):
    logger.info("Starting Rumik Bank voice agent")

    stt = DeepgramSTTService(
        api_key=os.environ["DEEPGRAM_API_KEY"],
        settings=DeepgramSTTService.Settings(model="nova-3-general", language="multi"),
    )

    tts = RumikTTSService(
        api_key=os.environ["RUMIK_API_KEY"],
        gateway_url=os.environ["RUMIK_GATEWAY_URL"],
        settings=RumikTTSService.Settings(
            model="mulberry",
            voice="speaker_1",
            description="Conversational Indian female voice",
            f0_up_key=2,
        ),
    )

    llm = GoogleLLMService(
        api_key=os.environ["GOOGLE_API_KEY"],
        model="gemini-2.5-flash",
    )

    session = BankSession()
    register_bank_tools(llm, session)

    context = LLMContext(
        [{"role": "system", "content": SYSTEM_INSTRUCTION}],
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
        logger.info("Caller connected")
        context.add_message({"role": "user", "content": INITIAL_USER_PROMPT})
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Caller disconnected")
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
