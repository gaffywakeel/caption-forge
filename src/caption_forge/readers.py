"""Read word-level timestamps from common transcription outputs.

Supported shapes (auto-detected):

* A plain list:            ``[{"word"|"text": "hi", "start": 0.0, "end": 0.4}, ...]``
* Whisper / faster-whisper: ``{"segments": [{"words": [...]}, ...]}``
* OpenAI ``verbose_json``:   ``{"words": [{"word": "hi", "start": 0.0, "end": 0.4}, ...]}``
  (any ``segments`` it also returns carry no words and are skipped)
* WhisperX:
  ``{"word_segments": [{"word": "hi", "start": 0.0, "end": 0.4, "score": 0.9}, ...]}``
* ElevenLabs Scribe:
  ``{"words": [{"text": "hi", "start": 0, "end": 0.4, "type": "word"}, ...]}``
* Deepgram:                 ``{"results": {"channels": [{"alternatives": [{"words": [...]}]}]}}``
* AssemblyAI (times in milliseconds):
  ``{"audio_duration": 3, "words": [{"text": "hi", "start": 0, "end": 400}, ...]}``
"""

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Union

from .models import Word
from .subtitles import SubtitleFormatError, parse_subtitles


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
    return Word(text=" ".join(str(text).split()), start=start, end=end)


def _is_number(value: Any) -> bool:
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def _fill_missing_times(items: List[Any]) -> List[Any]:
    """Give words without ``start``/``end`` the times of their neighbours.

    WhisperX cannot align some tokens (numbers, symbols) and leaves their
    times out. Such a word starts where the previous word ended and ends
    where the next timed word starts, so it keeps its place in the cue.
    """
    filled = [dict(w) if isinstance(w, dict) else w for w in items]
    for i, item in enumerate(filled):
        if not isinstance(item, dict):
            continue
        start, end = item.get("start"), item.get("end")
        if start is not None and end is not None:
            continue
        prev = filled[i - 1] if i > 0 and isinstance(filled[i - 1], dict) else {}
        prev_end = prev.get("end")
        next_time = None
        for later in filled[i + 1 :]:
            if isinstance(later, dict):
                candidate = later.get("start")
                if candidate is None:
                    candidate = later.get("end")
                if candidate is not None:
                    next_time = candidate
                    break
        borrowed_start = start is None
        if start is None:
            start = prev_end if prev_end is not None else (end if end is not None else next_time)
        if end is None:
            end = next_time if next_time is not None else start
        if start is None or end is None:
            raise InputFormatError(
                f"word #{i} has no 'start'/'end' and no timed neighbour to borrow from"
            )
        if _is_number(start) and _is_number(end) and float(end) < float(start):
            if borrowed_start:
                start = end
            else:
                end = start
        item["start"], item["end"] = start, end
    return filled


def _deepgram_words(results: Any) -> List[Any]:
    """Words of Deepgram's first channel and alternative.

    Deepgram gives each word a lower-case ``word`` and, with smart formatting
    or punctuation on, a ``punctuated_word``; the latter is what people read.
    """
    try:
        raw = results["channels"][0]["alternatives"][0]["words"]
    except (KeyError, IndexError, TypeError) as exc:
        raise InputFormatError(
            "Deepgram JSON needs results.channels[0].alternatives[0].words"
        ) from exc
    if not isinstance(raw, list):
        raise InputFormatError("Deepgram 'words' is not a list")
    return [
        {**w, "word": w["punctuated_word"]}
        if isinstance(w, dict) and w.get("punctuated_word") is not None
        else w
        for w in raw
    ]


def _is_assemblyai(data: Dict[str, Any]) -> bool:
    """AssemblyAI transcripts carry ``audio_duration``, or an ``id`` and ``status``."""
    return "audio_duration" in data or ("id" in data and "status" in data)


def _ms_to_seconds(items: List[Any]) -> List[Any]:
    """Copy AssemblyAI words with ``start``/``end`` converted from ms to seconds."""
    converted = []
    for item in items:
        if isinstance(item, dict):
            item = dict(item)
            for key in ("start", "end"):
                if _is_number(item.get(key)):
                    item[key] = float(item[key]) / 1000.0
        converted.append(item)
    return converted


def _segment_words(segments: Any) -> List[Any]:
    """Flatten Whisper segments, allowing segments with no word timings."""
    if not isinstance(segments, list):
        raise InputFormatError("'segments' is not a list")
    words = []
    for i, segment in enumerate(segments):
        if not isinstance(segment, dict):
            raise InputFormatError(f"segment #{i} is not an object")
        items = segment.get("words", [])
        if not isinstance(items, list):
            raise InputFormatError(f"segment #{i} 'words' is not a list")
        words.extend(items)
    return words


def _iter_raw_words(data: Any) -> Iterable[Any]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        if isinstance(data.get("results"), dict) and "channels" in data["results"]:
            return _deepgram_words(data["results"])
        if isinstance(data.get("word_segments"), list):
            # WhisperX also writes "segments"; its flat word list is simpler.
            return _fill_missing_times(data["word_segments"])
        if "words" in data and not isinstance(data["words"], list):
            raise InputFormatError("'words' is not a list")
        if "segments" in data:
            seg_words = _segment_words(data["segments"])
            # OpenAI verbose_json with word *and* segment granularities puts the
            # words at the top level and leaves the segments without any.
            if seg_words or "words" not in data:
                return seg_words
        if "words" in data:
            if _is_assemblyai(data):
                return _ms_to_seconds(data["words"])
            # ElevenLabs Scribe marks spacing/audio events; keep only real words.
            return [
                w
                for w in data["words"]
                if not isinstance(w, dict) or w.get("type", "word") == "word"
            ]
    raise InputFormatError(
        "unrecognised JSON: expected a list of words, a Whisper 'segments' "
        "object, a WhisperX 'word_segments' object, a Deepgram 'results' object, "
        "or an object with a 'words' list"
    )


def clamp_overlaps(words: List[Word]) -> List[Word]:
    """End each word no later than the next one starts.

    Some ASR outputs let word N+1 start before word N ends. Left alone, the
    ASS writer then shows two highlights at once and cues can overlap. The
    words must already be sorted by start time.
    """
    clamped = list(words)
    for i in range(len(clamped) - 1):
        word, next_start = clamped[i], clamped[i + 1].start
        if word.end > next_start:
            clamped[i] = Word(word.text, word.start, max(word.start, next_start))
    return clamped


def parse_words(data: Any) -> List[Word]:
    """Turn already-loaded JSON data into a sorted list of :class:`Word`.

    Overlapping words are clamped so each ends where the next one starts.
    """
    words = [_word_from_dict(item, i) for i, item in enumerate(_iter_raw_words(data))]
    words = [w for w in words if w.text]
    words.sort(key=lambda w: (w.start, w.end))
    return clamp_overlaps(words)


SUBTITLE_SUFFIXES = (".srt", ".vtt")


def parse_text(text: str, source: str = "<stdin>") -> List[Word]:
    """Parse word-timing JSON or SRT/WebVTT text that has no file name to go by.

    Used for standard input: text that starts with ``[`` or ``{`` is read as
    JSON, anything else as subtitles (``WEBVTT`` marks WebVTT, otherwise SRT).
    """
    text = text.lstrip("\ufeff")
    return _parse(text, source, subtitles=not text.lstrip().startswith(("[", "{")))


def _parse(text: str, source: str, subtitles: bool) -> List[Word]:
    if subtitles or text.lstrip().startswith("WEBVTT"):
        try:
            return parse_subtitles(text)
        except SubtitleFormatError as exc:
            raise InputFormatError(f"{source}: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputFormatError(f"{source}: not valid JSON ({exc})") from exc
    return parse_words(data)


def read_words(path: Union[str, Path]) -> List[Word]:
    """Load a JSON file of word timings, or an ``.srt``/``.vtt`` subtitle file.

    Subtitles only time whole cues, so their word times are estimated; see
    :mod:`caption_forge.subtitles`.
    """
    with open(path, encoding="utf-8-sig") as fh:
        text = fh.read()
    return _parse(text, str(path), subtitles=Path(path).suffix.lower() in SUBTITLE_SUFFIXES)
