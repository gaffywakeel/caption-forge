"""Group words into on-screen cues."""

from typing import List, Sequence

from .models import Cue, Word

SENTENCE_END = (".", "!", "?", "…")


def group_words(
    words: Sequence[Word],
    max_words: int = 3,
    max_chars: int = 24,
    max_gap: float = 0.6,
    break_on_punctuation: bool = True,
    min_duration: float = 0.0,
) -> List[Cue]:
    """Split ``words`` into cues.

    A new cue starts when adding the next word would exceed ``max_words`` or
    ``max_chars``, when the silence before it is longer than ``max_gap``
    seconds, or (optionally) right after a word that ends a sentence.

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
    if not min_duration >= 0:
        raise ValueError("min_duration must be 0 or more")

    cues: List[Cue] = []
    current: List[Word] = []

    for word in words:
        if current:
            prev = current[-1]
            projected_chars = len(" ".join(w.text for w in current)) + 1 + len(word.text)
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
    if min_duration > 0:
        cues = _apply_min_duration(cues, min_duration, max_words, max_chars, max_gap)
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
            and len(first.text) + 1 + len(second.text) <= max_chars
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
