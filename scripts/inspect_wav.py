"""Inspect WAV files produced by Rumik smoke tests."""

from __future__ import annotations

import argparse
import math
import struct
import wave
from pathlib import Path

SILENCE_THRESHOLD = 128
CLIP_THRESHOLD = 32760


def _read_samples(path: Path) -> tuple[wave._wave_params, list[int]]:
    with wave.open(str(path), "rb") as wav:
        params = wav.getparams()
        frames = wav.readframes(params.nframes)

    if params.sampwidth != 2:
        raise ValueError(f"{path}: expected 16-bit PCM, got sample width {params.sampwidth}")

    samples = [sample[0] for sample in struct.iter_unpack("<h", frames)]
    return params, samples


def _silence_seconds(samples: list[int], *, framerate: int, channels: int, leading: bool) -> float:
    count = 0
    iterator = samples if leading else reversed(samples)
    for sample in iterator:
        if abs(sample) > SILENCE_THRESHOLD:
            break
        count += 1
    return count / (framerate * channels)


def inspect(path: Path) -> str:
    params, samples = _read_samples(path)
    if not samples:
        raise ValueError(f"{path}: no samples")

    duration_s = params.nframes / params.framerate
    peak = max(abs(sample) for sample in samples)
    clipped = sum(1 for sample in samples if abs(sample) >= CLIP_THRESHOLD)
    rms = math.sqrt(sum(sample * sample for sample in samples) / len(samples))
    leading_silence_s = _silence_seconds(
        samples,
        framerate=params.framerate,
        channels=params.nchannels,
        leading=True,
    )
    trailing_silence_s = _silence_seconds(
        samples,
        framerate=params.framerate,
        channels=params.nchannels,
        leading=False,
    )

    return (
        f"{path}: sample_rate={params.framerate} channels={params.nchannels} "
        f"sample_width={params.sampwidth * 8}-bit duration_s={duration_s:.3f} "
        f"peak={peak} rms={rms:.1f} clipped_samples={clipped} "
        f"leading_silence_s={leading_silence_s:.3f} "
        f"trailing_silence_s={trailing_silence_s:.3f}"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("wav", nargs="+", type=Path)
    args = parser.parse_args()

    for path in args.wav:
        print(inspect(path))


if __name__ == "__main__":
    main()
