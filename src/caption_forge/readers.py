"""Read word-level timestamps from common transcription outputs.

Supported shapes (auto-detected):

* A plain list:            ``[{"word"|"text": "hi", "start": 0.0, "end": 0.4}, ...]``
* Whisper / faster-whisper: ``{"segments": [{"words": [...]}, ...]}``
* ElevenLabs Scribe:        ``{"words": [{"text": "hi", "start": 0, "end": 0.4, "type": "word"}, ...]}``
"""

import json
from pathlib import Path
from typing import Any, Iterable, List, Union

from .models import Word


class InputFormatError(ValueError):
    """Raised when an input file is not a recognised word-timing shape."""


def _word_from_dict(item: Any, index: int) -> Word:
    if not isinstance(item, dict):
        raise InputFormatError(f"word #{index} is not an object: {item!r}")
    text = item.get("word", item.get("text"))
    if text is None:
        raise InputFormatError(f"word #{index} has no 'word' or 'text' field")
    try:
        start = float(item["start"])
        end = float(item["end"])
    except (KeyError, TypeError, ValueError) as exc:
        raise InputFormatError(f"word #{index} needs numeric 'start' and 'end'") from exc
    return Word(text=str(text).strip(), start=start, end=end)


def _iter_raw_words(data: Any) -> Iterable[Any]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        if "segments" in data:
            return [w for seg in data["segments"] for w in seg.get("words", [])]
        if "words" in data:
            # ElevenLabs Scribe marks spacing/audio events; keep only real words.
            return [
                w
                for w in data["words"]
                if not isinstance(w, dict) or w.get("type", "word") == "word"
            ]
    raise InputFormatError(
        "unrecognised JSON: expected a list of words, a Whisper 'segments' "
        "object, or an object with a 'words' list"
    )


def parse_words(data: Any) -> List[Word]:
    """Turn already-loaded JSON data into a sorted list of :class:`Word`."""
    words = [_word_from_dict(item, i) for i, item in enumerate(_iter_raw_words(data))]
    words = [w for w in words if w.text]
    words.sort(key=lambda w: (w.start, w.end))
    return words


def read_words(path: Union[str, Path]) -> List[Word]:
    """Load a JSON file of word timings."""
    with open(path, encoding="utf-8") as fh:
        try:
            data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise InputFormatError(f"{path}: not valid JSON ({exc})") from exc
    return parse_words(data)
