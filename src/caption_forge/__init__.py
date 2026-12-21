"""caption-forge: word-timed, styled captions for short-form video."""

__version__ = "0.1.0"

from .align import apply_script, estimate_words, shift_words  # noqa: E402
from .grouping import (  # noqa: E402
    group_words,
    mask_profanity,
    remove_fillers,
    strip_punctuation,
)
from .models import Cue, Word  # noqa: E402
from .presets import PRESETS, Preset, get_preset, load_presets  # noqa: E402
from .readers import parse_words, read_words  # noqa: E402
from .stats import Stats, compute_stats, format_stats  # noqa: E402
from .subtitles import parse_subtitles  # noqa: E402
from .writers import to_ass, to_json, to_srt, to_vtt  # noqa: E402

__all__ = [
    "Cue",
    "Word",
    "Preset",
    "PRESETS",
    "get_preset",
    "load_presets",
    "apply_script",
    "estimate_words",
    "shift_words",
    "group_words",
    "mask_profanity",
    "remove_fillers",
    "strip_punctuation",
    "parse_words",
    "parse_subtitles",
    "read_words",
    "Stats",
    "compute_stats",
    "format_stats",
    "to_ass",
    "to_json",
    "to_srt",
    "to_vtt",
]
