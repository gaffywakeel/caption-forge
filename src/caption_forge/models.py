"""Core data types."""

from dataclasses import dataclass, field
from typing import List

from .text import join_words


@dataclass(frozen=True)
class Word:
    """A single spoken word with start/end times in seconds."""

    text: str
    start: float
    end: float

    def __post_init__(self) -> None:
        if self.start < 0:
            raise ValueError(f"word {self.text!r} starts before 0: {self.start}")
        if self.end < self.start:
            raise ValueError(
                f"word {self.text!r} ends ({self.end}) before it starts ({self.start})"
            )


@dataclass
class Cue:
    """A caption shown on screen: one or more words displayed together."""

    words: List[Word] = field(default_factory=list)

    @property
    def start(self) -> float:
        return self.words[0].start

    @property
    def end(self) -> float:
        return self.words[-1].end

    @property
    def text(self) -> str:
        return join_words([w.text for w in self.words])
