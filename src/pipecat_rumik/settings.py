"""Runtime-updatable Rumik TTS settings."""

from __future__ import annotations

from dataclasses import dataclass, field

from pipecat.services.settings import NOT_GIVEN, TTSSettings

try:
    from pipecat.services.settings import NotGiven as _NotGiven  # pipecat >= 1.8
except ImportError:  # pipecat < 1.8 only exposed the private name
    from pipecat.services.settings import _NotGiven


@dataclass
class RumikTTSSettings(TTSSettings):
    """Settings for Rumik text-to-speech services."""

    description: str | None | _NotGiven = field(default_factory=lambda: NOT_GIVEN)
    f0_up_key: int | None | _NotGiven = field(default_factory=lambda: NOT_GIVEN)
    temperature: float | None | _NotGiven = field(default_factory=lambda: NOT_GIVEN)
    top_p: float | None | _NotGiven = field(default_factory=lambda: NOT_GIVEN)
    top_k: int | None | _NotGiven = field(default_factory=lambda: NOT_GIVEN)
    repetition_penalty: float | None | _NotGiven = field(default_factory=lambda: NOT_GIVEN)
    max_new_tokens: int | None | _NotGiven = field(default_factory=lambda: NOT_GIVEN)
