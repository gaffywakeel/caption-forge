"""Estimate word timings from a plain script when no transcription is available.

This is a heuristic: each word gets a share of the total duration weighted by
its length, with a little extra time after punctuation. It is good enough for
voiceovers read at a steady pace; use real word timestamps when you have them.
"""

import re
from typing import List

from .models import Word

_PAUSE_WEIGHT = {",": 2.0, ";": 2.5, ":": 2.5, ".": 4.0, "!": 4.0, "?": 4.0, "…": 4.0}


def _weight(token: str) -> float:
    letters = len(re.sub(r"\W", "", token)) or 1
    return letters + 1.0  # +1 so very short words still get visible time


def _pause_after(token: str) -> float:
    return _PAUSE_WEIGHT.get(token[-1], 0.0) if token else 0.0


def estimate_words(script: str, duration: float, lead_in: float = 0.0) -> List[Word]:
    """Spread the words of ``script`` across ``duration`` seconds."""
    if duration <= 0:
        raise ValueError("duration must be positive")
    if lead_in < 0 or lead_in >= duration:
        raise ValueError("lead_in must be between 0 and duration")

    tokens = script.split()
    if not tokens:
        return []

    # The final pause is dropped so the last word ends exactly at `duration`.
    pauses = [_pause_after(t) for t in tokens[:-1]] + [0.0]
    total = sum(_weight(t) for t in tokens) + sum(pauses)
    scale = (duration - lead_in) / total

    words: List[Word] = []
    cursor = lead_in
    for token, pause in zip(tokens, pauses):
        end = cursor + _weight(token) * scale
        words.append(Word(token, round(cursor, 3), round(end, 3)))
        cursor = end + pause * scale
    return words


def shift_words(words: List[Word], offset: float) -> List[Word]:
    """Move every word ``offset`` seconds later (earlier when negative).

    Times are clamped at 0. A word that would end at or before 0 is dropped,
    since it would never be on screen.
    """
    if offset == 0:
        return list(words)
    shifted = []
    for w in words:
        end = w.end + offset
        if end <= 0:
            continue
        shifted.append(Word(w.text, max(0.0, w.start + offset), end))
    return shifted
