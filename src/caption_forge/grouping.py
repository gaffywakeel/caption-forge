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
) -> List[Cue]:
    """Split ``words`` into cues.

    A new cue starts when adding the next word would exceed ``max_words`` or
    ``max_chars``, when the silence before it is longer than ``max_gap``
    seconds, or (optionally) right after a word that ends a sentence.
    """
    if max_words < 1:
        raise ValueError("max_words must be at least 1")
    if max_chars < 1:
        raise ValueError("max_chars must be at least 1")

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
    return cues
