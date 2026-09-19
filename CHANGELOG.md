# Changelog

## Unreleased

- Fixed `ImportError` on pipecat-ai 1.8 and newer, which renamed
  `pipecat.services.settings._NotGiven` to `NotGiven`. The settings module now
  imports whichever name the installed pipecat provides.

## 0.1.3

- Updated Muga and Mulberry voice pipeline examples with simple, expressive
  assistant prompts instead of TTS-focused demo prompts.
- Refined the default Mulberry voice description for a warm Indian Hinglish
  conversational assistant.
- Updated README example text to match the current full pipeline examples.

## 0.1.2

- Added Rumik AI Mulberry request fields: `voice` as `speaker`, `description`,
  `f0_up_key`, `top_p`, `top_k`, and `repetition_penalty`.
- Removed forced provider tuning defaults from request payloads; unset values
  now use Rumik AI API defaults.
- Added Muga and Mulberry full Pipecat voice pipeline examples.
- Expanded mocked HTTP and WebSocket tests for sparse payloads, provider errors,
  and WebSocket interruption behavior.

## 0.1.1

- Initial TestPyPI release of `RumikTTSService`, `RumikHttpTTSService`, and
  `RumikTTSSettings`.
