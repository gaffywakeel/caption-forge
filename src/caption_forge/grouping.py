"""Group words into on-screen cues."""

import math
import re
from typing import Iterable, List, Sequence, Set

from .models import Cue, Word
from .text import join_words

SENTENCE_END = (".", "!", "?", "…", "。", "！", "？", "｡", "．")

DEFAULT_FILLERS = ("um", "umm", "uh", "uhh", "uhm", "erm")

# Punctuation that can be dropped from the edges of a displayed word.
# Symbols that carry meaning, such as "$" in "$5", are left alone.
_EDGE_PUNCTUATION = (
    ".,!?;:…¿¡\"'“”‘’«»()[]{}<>-—–/\\*_·•。"
    "、，．！？：；｡､「」『』（）【】《》〈〉｢｣・･"
)

DEFAULT_PROFANITY = (
    "asshole", "assholes", "bastard", "bastards", "bitch", "bitches", "bitching",
    "bullshit", "cunt", "cunts", "fuck", "fucked", "fucker", "fuckers", "fuckin",
    "fucking", "fucks", "motherfucker", "motherfuckers", "motherfucking", "shit",
    "shits", "shitting", "shitty",
)

# A word inside a token: a run without punctuation or spaces, which may hold
# apostrophes and hyphens between such runs, as in "y'all" or "half-arsed".
_RUN = rf"[^\s{re.escape(_EDGE_PUNCTUATION)}]+"
_WORD_IN_TOKEN = re.compile(rf"{_RUN}(?:['’\-]{_RUN})*")


def group_words(
    words: Sequence[Word],
    max_words: int = 3,
    max_chars: int = 24,
    max_gap: float = 0.6,
    break_on_punctuation: bool = True,
    min_duration: float = 0.0,
    avoid_orphans: bool = True,
) -> List[Cue]:
    """Split ``words`` into cues.

    A new cue starts when adding the next word would exceed ``max_words`` or
    ``max_chars``, when the silence before it is longer than ``max_gap``
    seconds, or (optionally) right after a word that ends a sentence.

    With ``avoid_orphans``, a sentence that would end on a lone word (3 + 1
    with ``max_words=3``) takes a word from the cue before it instead (2 + 2),
    when that cue keeps at least two words and the new cue fits ``max_chars``.
    The last cue of the input counts as the end of a sentence.

    A cue shorter than ``min_duration`` seconds is merged into the cue before
    or after it when the result still fits ``max_words``, ``max_chars`` and
    ``max_gap`` (a sentence end does not stop the merge, so a quick "Go." can
    share a cue with the next words). Otherwise its last word is held on screen
    longer, up to ``min_duration`` but never past the start of the next cue.
    """
    if max_words < 1:
        raise ValueError("max_words must be at least 1")
    if max_chars < 1:
        raise ValueError("max_chars must be at least 1")
    if not math.isfinite(max_gap) or max_gap < 0:
        raise ValueError("max_gap must be a finite number 0 or more")
    if not min_duration >= 0:
        raise ValueError("min_duration must be 0 or more")

    cues: List[Cue] = []
    current: List[Word] = []

    for word in words:
        if current:
            prev = current[-1]
            projected_chars = len(join_words([w.text for w in [*current, word]]))
            should_break = (
                len(current) >= max_words
                or projected_chars > max_chars
                or word.start - prev.end > max_gap
                or (break_on_punctuation and prev.text.endswith(SENTENCE_END))
            )
            if should_break:
                cues.append(Cue(current))
                current = []
        current.append(word)

    if current:
        cues.append(Cue(current))
    if avoid_orphans:
        cues = _rebalance_orphans(cues, max_chars, max_gap, break_on_punctuation)
    if min_duration > 0:
        cues = _apply_min_duration(cues, min_duration, max_words, max_chars, max_gap)
    return cues


def remove_fillers(
    words: Sequence[Word], fillers: Iterable[str] = DEFAULT_FILLERS
) -> List[Word]:
    """Return ``words`` without filler words such as "um" and "uh".

    Call this before :func:`group_words`. Matching ignores case and leading or
    trailing punctuation, so "um" matches "Um,". The remaining words keep their
    times: the word before a filler is not stretched over it. When a dropped
    filler ended a sentence ("we won, um."), its end mark moves to the word
    before it, so grouping still breaks the cue there.
    """
    keys = {_strip_word_edges(f).casefold() for f in fillers} - {""}
    kept: List[Word] = []
    for word in words:
        if _strip_word_edges(word.text).casefold() not in keys:
            kept.append(word)
            continue
        mark = next((c for c in reversed(word.text) if c in SENTENCE_END), "")
        if mark and kept and not kept[-1].text.endswith(SENTENCE_END):
            last = kept[-1]
            kept[-1] = Word(last.text.rstrip(",;:，、；：") + mark, last.start, last.end)
    return kept


def strip_punctuation(cues: Sequence[Cue]) -> List[Cue]:
    """Return cues with punctuation stripped from the edges of each word.

    Call this after :func:`group_words`, so grouping still breaks cues at
    sentence ends even though the full stop is not displayed. Punctuation
    inside a word, such as the apostrophe in "don't" or the decimal point
    in "3.5", is kept, as are a leading minus sign and a leading apostrophe.
    A word that is nothing but punctuation is dropped and its time goes to
    the word before it, so the cue keeps its start and end. A cue left with
    no words is dropped.
    """
    stripped: List[Cue] = []
    for cue in cues:
        kept: List[Word] = []
        pending_start = None
        for word in cue.words:
            text = _strip_word_edges(word.text)
            if text:
                start = pending_start if pending_start is not None else word.start
                pending_start = None
                kept.append(Word(text, start, word.end))
            elif kept:
                # Give the dropped word's time to the word before it, so the
                # cue keeps its original end.
                last = kept[-1]
                kept[-1] = Word(last.text, last.start, max(last.end, word.end))
            elif pending_start is None:
                pending_start = word.start
        if kept:
            stripped.append(Cue(kept))
    return stripped


def mask_profanity(
    cues: Sequence[Cue], words: Iterable[str] = DEFAULT_PROFANITY
) -> List[Cue]:
    """Return cues with the middle letters of profane words replaced by ``*``.

    The first and last letters stay ("shit" becomes "s**t"); a two-letter word
    keeps only its first. Matching ignores case and surrounding punctuation and
    is on whole words, so "shit" does not match "Shitake". The parts of a
    hyphenated word and the stem of a possessive ("shit's") are matched too.
    Text length and timings do not change.
    """
    keys = {_strip_word_edges(w).casefold() for w in words} - {""}
    return [
        Cue([Word(_mask_token(w.text, keys), w.start, w.end) for w in cue.words])
        for cue in cues
    ]


def _mask_token(text: str, keys: Set[str]) -> str:
    def stars(word: str) -> str:
        if len(word) < 3:
            return word[:1] + "*" * (len(word) - 1)
        return word[0] + "*" * (len(word) - 2) + word[-1]

    def mask_part(part: str) -> str:
        if part.casefold() in keys:
            return stars(part)
        if part[-2:].casefold() in ("'s", "’s") and part[:-2].casefold() in keys:
            return stars(part[:-2]) + part[-2:]
        return part

    def mask_word(match: "re.Match[str]") -> str:
        word = match.group()
        if word.casefold() in keys:
            return stars(word)
        return "-".join(mask_part(part) for part in word.split("-"))

    return _WORD_IN_TOKEN.sub(mask_word, text)


def _strip_word_edges(text: str) -> str:
    """Strip edge punctuation, keeping a leading minus or apostrophe.

    A leading "-" before a digit is a minus sign, as in "-5", and a leading
    apostrophe is part of words like "'90s" or "'n'", so both stay. Trailing
    punctuation always goes.
    """
    start = 0
    while start < len(text) and text[start] in _EDGE_PUNCTUATION:
        char = text[start]
        if char in "'’":
            break
        if char == "-" and start + 1 < len(text) and text[start + 1].isdigit():
            break
        start += 1
    end = len(text)
    while end > start and text[end - 1] in _EDGE_PUNCTUATION:
        end -= 1
    return text[start:end]


def _rebalance_orphans(
    cues: List[Cue], max_chars: int, max_gap: float, break_on_punctuation: bool
) -> List[Cue]:
    """Move a word onto a lone sentence-ending word from the cue before it."""
    cues = list(cues)
    for i in range(1, len(cues)):
        orphan, prev = cues[i], cues[i - 1]
        if len(orphan.words) != 1 or len(prev.words) < 3:
            continue
        ends_sentence = orphan.text.endswith(SENTENCE_END) or i == len(cues) - 1
        if not ends_sentence:
            continue
        # Only when the split came from the size limits: not across a silence,
        # and not after a word that ends the previous sentence.
        if orphan.start - prev.end > max_gap:
            continue
        if break_on_punctuation and prev.text.endswith(SENTENCE_END):
            continue
        moved = prev.words[-1]
        new_words = [moved] + orphan.words
        if len(Cue(new_words).text) > max_chars:
            continue
        cues[i - 1] = Cue(prev.words[:-1])
        cues[i] = Cue(new_words)
    return cues


def _apply_min_duration(
    cues: List[Cue],
    min_duration: float,
    max_words: int,
    max_chars: int,
    max_gap: float,
) -> List[Cue]:
    def can_merge(first: Cue, second: Cue) -> bool:
        return (
            len(first.words) + len(second.words) <= max_words
            and len(Cue(first.words + second.words).text) <= max_chars
            and second.start - first.end <= max_gap
        )

    merged: List[Cue] = []
    i = 0
    while i < len(cues):
        cue = cues[i]
        if cue.end - cue.start < min_duration:
            if merged and can_merge(merged[-1], cue):
                merged[-1] = Cue(merged[-1].words + cue.words)
                i += 1
                continue
            if i + 1 < len(cues) and can_merge(cue, cues[i + 1]):
                # Look at the merged cue again: it may still be too short.
                cues = cues[:i] + [Cue(cue.words + cues[i + 1].words)] + cues[i + 2 :]
                continue
        merged.append(cue)
        i += 1

    # Cues that could not be merged stay up longer instead.
    result: List[Cue] = []
    for i, cue in enumerate(merged):
        if cue.end - cue.start < min_duration:
            target = cue.start + min_duration
            if i + 1 < len(merged):
                target = min(target, merged[i + 1].start)
            if target > cue.end:
                last = cue.words[-1]
                cue = Cue(cue.words[:-1] + [Word(last.text, last.start, target)])
        result.append(cue)
    return result
