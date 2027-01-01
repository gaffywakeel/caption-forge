"""Read existing SRT and WebVTT subtitles as word timings.

Subtitle files only time whole cues, not words. Each cue's text is split into
words, which are spread across the cue with the same weighting
:func:`caption_forge.align.estimate_words` uses: longer words get more time,
and punctuation adds a short pause. That is enough to restyle subtitles you
already have; use real word timestamps when you have them.
"""

import html
import re
from typing import List

from .align import estimate_words
from .models import Word

# "00:01:02,500" (SRT), "00:01:02.500" or "01:02.500" (VTT).
_TIME = r"(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})"
_TIMING_LINE = re.compile(rf"^\s*{_TIME}\s*-->\s*{_TIME}")
# Strip tags and WebVTT timestamps, leaving comparisons like "2 < 3 and 5 > 4".
_TAG = re.compile(r"<(?:/?[a-zA-Z]|[0-9]+:)[^<>]*>")
_ASS_OVERRIDE = re.compile(r"\{\\[^}]*\}")  # {\an8} and friends, common in SRT


class SubtitleFormatError(ValueError):
    """Raised when a subtitle file cannot be read."""


def _seconds(hours: str, minutes: str, seconds: str, fraction: str) -> float:
    return (
        int(hours or 0) * 3600
        + int(minutes) * 60
        + int(seconds)
        + int(fraction.ljust(3, "0")) / 1000.0
    )


def _clean(line: str) -> str:
    line = _ASS_OVERRIDE.sub("", _TAG.sub("", line))
    return html.unescape(line).replace(" ", " ")


def _cue_words(text: str, start: float, end: float) -> List[Word]:
    tokens = text.split()
    if not tokens:
        return []
    if end <= start:
        # A zero-length cue: keep its words, all at the same instant.
        return [Word(t, start, start) for t in tokens]
    return estimate_words(" ".join(tokens), end, lead_in=start)


def parse_subtitles(text: str) -> List[Word]:
    """Turn the text of an SRT or WebVTT file into estimated word timings."""
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    words: List[Word] = []
    for block in re.split(r"\n[ \t]*\n", text):
        lines = block.strip("\n").split("\n")
        for i, line in enumerate(lines):
            match = _TIMING_LINE.match(line)
            if match:
                body = lines[i + 1 :]
                break
        else:
            continue  # WEBVTT header, NOTE, STYLE, REGION or stray text
        start = _seconds(*match.groups()[:4])
        end = _seconds(*match.groups()[4:])
        if end < start:
            raise SubtitleFormatError(f"cue ends before it starts: {line.strip()!r}")
        cue_text = " ".join(_clean(t) for t in body)
        words.extend(_cue_words(cue_text, start, end))
    words.sort(key=lambda w: (w.start, w.end))
    return words
