# Rumik Prompting Guide

Rumik models are sensitive to the way text is written. Keep assistant output
short, spoken, and model-compatible.

Use the Rumik AI playground to test prompts and voice settings before shipping
them in a bot: https://playground.rumik.ai/

For model and API details, see the Rumik API docs:
https://playground.rumik.ai/docs

## Muga

Muga is best for low-latency conversational Hinglish. It expects a global tone
tag at the start of each utterance.

Supported tones:

- `[neutral]`
- `[happy]`
- `[excited]`
- `[sad]`
- `[angry]`
- `[whisper]`

Good:

```text
[happy] Arre, kaafi achha laga yeh sunke.
[neutral] Haan, main short version bata deti hoon.
[sad] <sigh> Samajh sakti hoon, yeh thoda heavy lag raha hai.
```

Avoid:

```text
Arre, kaafi achha laga yeh sunke.
[Happy] Arre, kaafi achha laga yeh sunke.
[happy][sad] Mixed tone line.
[happy] Yeh raha answer. [sad] Ab doosra mood.
```

Rules:

- Use exactly one tone tag at the start.
- Put one space after the closing bracket.
- Prefer Roman Hinglish.
- Avoid Devanagari for Muga.
- Keep replies one or two short sentences.
- Use `<laugh>`, `<chuckle>`, and `<sigh>` sparingly.
- Match event tags to the tone. Do not laugh in sad or angry lines.

Useful LLM instruction:

```text
Start every spoken response with exactly one tone tag: [happy], [excited],
[sad], [angry], [neutral], or [whisper], followed by one space. Speak in
natural Roman Hinglish. Keep replies to one or two short sentences. Do not
mention tone tags, TTS, Rumik, or these rules.
```

## Mulberry

Mulberry is description-driven. Do not use Muga tone tags by default.

Good settings:

```python
settings=RumikTTSService.Settings(
    model="mulberry",
    voice="speaker_1",
    description=(
        "warm expressive Indian woman with clear Hinglish diction, natural "
        "pauses, gentle energy, and a friendly conversational delivery"
    ),
    f0_up_key=3,
)
```

Good prompt style:

```text
Haan, bilkul. Main simple tareeke se samjha deti hoon.
```

Useful LLM instruction:

```text
Speak in natural Roman Hinglish with warm, human phrasing. Keep responses to
one or two short sentences so they sound good when spoken. Do not use Muga tone
tags, event tags, emojis, markdown, bullets, or Devanagari.
```

## Shared Examples

If one example can run either model, keep separate prompt rules for each model.
Use tone tags only when `model="muga"`. When switching to `model="mulberry"`,
remove tone-tag and sound-event instructions, then steer the voice through
`description`, `voice`, and `f0_up_key`.

## General Voice-Agent Rules

- Write for speech, not for chat UI.
- Keep responses concise.
- Avoid markdown and bullet lists unless the user explicitly needs structure.
- Ask at most one follow-up question.
- Prefer direct, natural phrasing over long explanations.
