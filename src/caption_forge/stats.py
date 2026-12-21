"""Summary numbers for a list of cues, to help tune grouping settings."""

from dataclasses import dataclass
from typing import List, Sequence, Tuple

from .models import Cue

GAP_THRESHOLD = 1.0


@dataclass(frozen=True)
class Stats:
    words: int
    cues: int
    start: float
    end: float
    words_per_minute: float
    longest: Cue
    shortest: Cue
    gaps: List[Tuple[float, float]]  # (start, length) of silences over GAP_THRESHOLD

    @property
    def duration(self) -> float:
        return self.end - self.start


def compute_stats(cues: Sequence[Cue], gap_threshold: float = GAP_THRESHOLD) -> Stats:
    """Count words and cues and find the longest, shortest and gaps over ``gap_threshold`` s."""
    if not cues:
        raise ValueError("no cues to describe")
    words = sum(len(c.words) for c in cues)
    start, end = cues[0].start, cues[-1].end
    span = end - start
    wpm = words / (span / 60) if span > 0 else 0.0
    gaps = [
        (a.end, b.start - a.end)
        for a, b in zip(cues, cues[1:])
        if b.start - a.end > gap_threshold
    ]
    return Stats(
        words=words,
        cues=len(cues),
        start=start,
        end=end,
        words_per_minute=wpm,
        longest=max(cues, key=lambda c: c.end - c.start),
        shortest=min(cues, key=lambda c: c.end - c.start),
        gaps=gaps,
    )


def format_stats(stats: Stats) -> str:
    def cue_line(label: str, cue: Cue) -> str:
        return f"{label:<10}{cue.end - cue.start:.2f} s at {cue.start:.2f} s: {cue.text}"

    lines = [
        f"{'Words':<10}{stats.words}",
        f"{'Cues':<10}{stats.cues}",
        f"{'Spoken':<10}{stats.duration:.2f} s ({stats.start:.2f} s to {stats.end:.2f} s)",
        f"{'Pace':<10}{stats.words_per_minute:.0f} words per minute",
        cue_line("Longest", stats.longest),
        cue_line("Shortest", stats.shortest),
    ]
    if stats.gaps:
        lines.append(f"Gaps over {GAP_THRESHOLD:g} s: {len(stats.gaps)}")
        lines += [f"  {length:.2f} s at {at:.2f} s" for at, length in stats.gaps]
    else:
        lines.append(f"Gaps over {GAP_THRESHOLD:g} s: none")
    return "\n".join(lines) + "\n"
