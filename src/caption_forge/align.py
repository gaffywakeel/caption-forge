"""Fit a plain script to time: on its own, or onto a transcription.

:func:`apply_script` keeps a transcription's timings and takes the spelling and
punctuation from the script.

:func:`estimate_words` is for when no transcription is available. It is a
heuristic: each word gets a share of the total duration weighted by its length,
with a little extra time after punctuation. It is good enough for voiceovers
read at a steady pace; use real word timestamps when you have them.
"""

import math
import re
from difflib import SequenceMatcher
from typing import List, Tuple

from .models import Word
from .text import split_units

_PAUSE_WEIGHT = {",": 2.0, ";": 2.5, ":": 2.5, ".": 4.0, "!": 4.0, "?": 4.0, "…": 4.0,
    "、": 2.0, "，": 2.0, "；": 2.5, "：": 2.5, "。": 4.0, "！": 4.0, "？": 4.0}


def _weight(token: str) -> float:
    letters = len(re.sub(r"\W", "", token)) or 1
    return letters + 1.0  # +1 so very short words still get visible time


def _pause_after(token: str) -> float:
    return _PAUSE_WEIGHT.get(token[-1], 0.0) if token else 0.0


def _tokens(script: str) -> List[str]:
    """Words of ``script``; Chinese and Japanese are split into characters."""
    return [unit for chunk in script.split() for unit in split_units(chunk)]


def estimate_words(script: str, duration: float, lead_in: float = 0.0) -> List[Word]:
    """Spread the words of ``script`` across ``duration`` seconds."""
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("duration must be positive and finite")
    if not 0 <= lead_in < duration:
        raise ValueError("lead_in must be between 0 and duration")

    tokens = _tokens(script)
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


# Shortest time per word for script words the transcription missed to be placed
# in the silence where they belong, instead of sharing a neighbour's time.
_MIN_GAP_PER_WORD = 0.15


def _match_key(token: str) -> str:
    """What two spellings of a word are compared by: no case or punctuation."""
    if token == "&":
        return "and"
    return re.sub(r"[\W_]", "", token).casefold()


def _script_tokens(script: str) -> List[str]:
    """Words of ``script``; a lone dash or similar stays with the word before it."""
    tokens: List[str] = []
    leading = ""
    for token in _tokens(script):
        if _match_key(token):
            tokens.append(leading + token)
            leading = ""
        elif tokens:
            tokens[-1] += " " + token
        else:
            leading += token + " "
    return tokens


def _spread(tokens: List[str], start: float, end: float) -> List[Word]:
    """Share the time from ``start`` to ``end`` among ``tokens`` by length."""
    total = sum(_weight(t) for t in tokens)
    words: List[Word] = []
    cursor, done = start, 0.0
    for i, token in enumerate(tokens):
        done += _weight(token)
        stop = end if i == len(tokens) - 1 else start + (end - start) * done / total
        words.append(Word(token, cursor, stop))
        cursor = stop
    return words


def apply_script(words: List[Word], script: str) -> List[Word]:
    """Correct transcribed ``words`` using the ``script`` that was read out.

    Words are matched ignoring case and punctuation, and take the script's
    spelling with the transcription's timings. Where the two differ, the script
    words share the time of the transcribed words they replace. A script word
    the transcription missed goes in the silence around it if there is room,
    or else shares a neighbouring word's time. Transcribed words that are not
    in the script, such as ad-libs, are kept as they are.

    Raises ``ValueError`` if the script has no words, or none of them match.
    """
    tokens = _script_tokens(script)
    if not tokens:
        raise ValueError("the script has no words")
    # A transcribed Chinese or Japanese word may hold several characters, so
    # split it the same way as the script to compare the two.
    heard: List[Word] = []
    for w in words:
        if not _match_key(w.text):
            continue
        units = split_units(w.text)
        heard += [w] if len(units) == 1 else _spread(units, w.start, w.end)
    if not heard:
        return []

    matcher = SequenceMatcher(
        None,
        [_match_key(w.text) for w in heard],
        [_match_key(t) for t in tokens],
        autojunk=False,
    )
    opcodes = matcher.get_opcodes()
    if not any(op[0] == "equal" for op in opcodes):
        raise ValueError("the script does not match the transcription: no words in common")

    # Each block is a run of script words and the time they share.
    blocks: List[Tuple[List[str], float, float]] = []
    before_first: List[str] = []

    def add(texts: List[str], start: float, end: float) -> None:
        blocks.append((before_first + texts, start, end))
        before_first.clear()

    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "delete":
            for w in heard[i1:i2]:
                add([w.text], w.start, w.end)
        elif tag == "insert":
            gap_start = blocks[-1][2] if blocks else 0.0
            gap_end = heard[i1].start if i1 < len(heard) else gap_start
            if blocks and gap_end - gap_start >= _MIN_GAP_PER_WORD * (j2 - j1):
                add(tokens[j1:j2], gap_start, gap_end)
            elif blocks:
                texts, start, end = blocks[-1]
                blocks[-1] = (texts + tokens[j1:j2], start, end)
            else:
                before_first.extend(tokens[j1:j2])
        elif i2 - i1 == j2 - j1:  # one word for one word: keep each timing
            for w, token in zip(heard[i1:i2], tokens[j1:j2]):
                add([token], w.start, w.end)
        else:
            add(tokens[j1:j2], heard[i1].start, heard[i2 - 1].end)

    return [word for block in blocks for word in _spread(*block)]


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
