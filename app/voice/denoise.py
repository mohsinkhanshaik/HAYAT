"""Cleaning a recording before speech recognition: hum and rumble removed, steady background noise subtracted.

HAYAT's microphone sits in a real room: a laptop fan, an air conditioner, traffic, a mains hum. Its speech detector
already adapts to that noise (app/voice/vad.py); the audio handed to Whisper did not, so the noise went into the
transcript as misheard words. Two steps, both local and with no new dependency (numpy and scipy):

1. **High-pass at 80 Hz.** Speech has almost nothing below it; hum, desk thumps and rumble live there.
2. **Spectral gating.** The noise is learned from the recording itself: for every frequency, the quietest part of the
   utterance (a low percentile of its magnitude over time) is taken as the noise there. Each moment keeps what rises
   above that, smoothly, with a floor so speech is never hollowed out. Steady noise (fans, hiss, hum) is reduced; a
   voice, which comes and goes, passes.

It does not remove other people talking or music. Those are not steady, and removing them would remove the owner too.
"""
from __future__ import annotations

from typing import Any

#: Below this, no speech worth keeping.
HIGH_PASS_HZ = 80.0
#: Over-subtraction (how far above the learned noise a sound must be to pass) and the gain floor (never below this).
OVERSUBTRACT = 1.6
GAIN_FLOOR = 0.12


def reduce_noise(samples: Any, sample_rate: int = 16000) -> Any:
    """The same audio with hum and steady noise reduced; returned unchanged when it is too short to learn from."""
    import numpy as np
    from scipy import signal

    audio = np.asarray(samples, dtype=np.float32)
    if audio.ndim != 1 or len(audio) < sample_rate // 4 or not np.isfinite(audio).all():
        return audio
    sos = signal.butter(4, HIGH_PASS_HZ, btype="highpass", fs=sample_rate, output="sos")
    audio = signal.sosfiltfilt(sos, audio).astype(np.float32)
    window = 512 if sample_rate >= 16000 else 256
    _, _, spectrum = signal.stft(audio, fs=sample_rate, nperseg=window, noverlap=window * 3 // 4)
    magnitude = np.abs(spectrum)
    if magnitude.shape[1] < 8:
        return audio
    # Minimum statistics: the quiet fifth of each bin's history is its noise.
    noise = np.percentile(magnitude, 20, axis=1, keepdims=True)
    gain = np.clip(1.0 - OVERSUBTRACT * noise / np.maximum(magnitude, 1e-9), GAIN_FLOOR, 1.0)
    # Smoothed across neighbouring frames and frequencies, so the gate does not chirp ("musical noise").
    kernel = np.outer(np.hanning(5), np.hanning(5))
    kernel /= kernel.sum()
    gain = signal.convolve2d(gain, kernel, mode="same", boundary="symm")
    _, cleaned = signal.istft(spectrum * gain, fs=sample_rate, nperseg=window, noverlap=window * 3 // 4)
    cleaned = np.asarray(cleaned[: len(audio)], dtype=np.float32)
    if len(cleaned) < len(audio):
        cleaned = np.pad(cleaned, (0, len(audio) - len(cleaned)))
    return np.clip(cleaned, -1.0, 1.0)
