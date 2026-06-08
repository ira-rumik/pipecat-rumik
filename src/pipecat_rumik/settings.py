"""Runtime-updatable Rumik TTS settings."""

from __future__ import annotations

from dataclasses import dataclass, field

from pipecat.services.settings import NOT_GIVEN, TTSSettings, _NotGiven


@dataclass
class RumikTTSSettings(TTSSettings):
    """Settings for Rumik text-to-speech services."""

    speaker_id: int | _NotGiven = field(default_factory=lambda: NOT_GIVEN)
    description: str | None | _NotGiven = field(default_factory=lambda: NOT_GIVEN)
    temperature: float | None | _NotGiven = field(default_factory=lambda: NOT_GIVEN)
    topk: int | None | _NotGiven = field(default_factory=lambda: NOT_GIVEN)
    max_new_tokens: int | None | _NotGiven = field(default_factory=lambda: NOT_GIVEN)
