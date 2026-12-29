"""Serialise cues to SRT, WebVTT, Advanced SubStation Alpha (ASS) and JSON."""

import html
import json
from typing import Callable, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

from .grouping import _strip_word_edges
from .models import Cue
from .presets import Preset, get_preset
from .text import join_words


def _clock(seconds: float, sep: str) -> str:
    ms_total = int(round(seconds * 1000))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{ms:03d}"


def _ass_clock(seconds: float) -> str:
    cs_total = int(round(seconds * 100))
    hours, rem = divmod(cs_total, 360_000)
    minutes, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hours:d}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _ass_color(rgb_hex: str, alpha: int = 0) -> str:
    """ASS colours are &HAABBGGRR; convert from RGB hex. ``alpha`` 0 is opaque, 255 clear."""
    rgb_hex = rgb_hex.lstrip("#").upper()
    if len(rgb_hex) != 6:
        raise ValueError(f"colour must be 6 hex digits, got {rgb_hex!r}")
    r, g, b = rgb_hex[0:2], rgb_hex[2:4], rgb_hex[4:6]
    return f"&H{alpha:02X}{b}{g}{r}"


# Pop animation: the active word grows to POP_SCALE % and settles back to 100 %.
POP_SCALE = 115
POP_MS = 160


def _pop_tags(duration_ms: int) -> str:
    """ASS transforms for the pop, squeezed into ``duration_ms`` when the word is short."""
    total = min(POP_MS, duration_ms)
    if total < 2:
        return ""
    half = total // 2
    return (
        f"{{\\t(0,{half},\\fscx{POP_SCALE}\\fscy{POP_SCALE})"
        f"\\t({half},{total},\\fscx100\\fscy100)}}"
    )


def _emphasis_key(text: str) -> str:
    """Compare words ignoring case and edge punctuation: "Free!" matches "free"."""
    return _strip_word_edges(text).casefold()


def _emphasis_keys(words: Iterable[str]) -> FrozenSet[str]:
    return frozenset(k for k in (_emphasis_key(w) for w in words) if k)


def _ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def split_lines(texts: Sequence[str], max_lines: int, max_chars: int) -> List[List[int]]:
    """Group word indexes into lines.

    With ``max_lines=2``, a cue longer than half of ``max_chars`` is broken into
    two lines as close to equal length as possible (the top line is the shorter
    one when there is a choice). Otherwise every word stays on one line.
    """
    indexes = list(range(len(texts)))
    if max_lines < 2 or len(texts) < 2 or len(join_words(texts)) <= max_chars / 2:
        return [indexes]

    def key(k: int) -> Tuple[int, bool]:
        top, bottom = len(join_words(texts[:k])), len(join_words(texts[k:]))
        return (max(top, bottom), top > bottom)

    k = min(range(1, len(texts)), key=key)
    return [indexes[:k], indexes[k:]]


def _plain_text(cue: Cue, preset: Optional[Preset] = None) -> str:
    texts = [w.text.upper() if preset and preset.uppercase else w.text for w in cue.words]
    if preset is None:
        return join_words(texts)
    lines = split_lines(texts, preset.max_lines, preset.max_chars)
    return "\n".join(join_words([texts[i] for i in line]) for line in lines)


def to_srt(cues: Sequence[Cue], preset: Optional[Preset] = None) -> str:
    blocks = []
    for i, cue in enumerate(cues, start=1):
        text = _plain_text(cue, preset)
        blocks.append(f"{i}\n{_clock(cue.start, ',')} --> {_clock(cue.end, ',')}\n{text}\n")
    return "\n".join(blocks)


def to_vtt(cues: Sequence[Cue], preset: Optional[Preset] = None) -> str:
    lines = ["WEBVTT", ""]
    for cue in cues:
        text = html.escape(_plain_text(cue, preset), quote=False)
        lines += [f"{_clock(cue.start, '.')} --> {_clock(cue.end, '.')}", text, ""]
    return "\n".join(lines)


def to_ass(cues: Sequence[Cue], preset: Optional[Preset] = None, highlight: bool = True) -> str:
    """ASS with optional active-word highlighting (one event per spoken word)."""
    p = preset or get_preset("shorts")
    if p.box:
        # BorderStyle 3 fills a box in OutlineColour, padded by the outline width.
        border_style = 3
        outline = _ass_color(p.box_color, round(255 * (100 - p.box_opacity) / 100))
    else:
        border_style = 1
        outline = _ass_color(p.outline_color)
    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {p.width}",
        f"PlayResY: {p.height}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Default,{font},{size},{primary},{primary},{outline},&H80000000,{bold},0,0,0,"
        "100,100,0,0,{border},{ow},{sh},{align},60,60,{mv},1".format(
            font=p.font,
            size=p.font_size,
            primary=_ass_color(p.primary_color),
            outline=outline,
            bold=-1 if p.bold else 0,
            border=border_style,
            ow=p.outline,
            sh=p.shadow,
            align=p.alignment,
            mv=p.margin_v,
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    def join(parts: List[str], shown: List[str], lines: List[List[int]]) -> str:
        return "\\N".join(
            join_words([shown[i] for i in line], [parts[i] for i in line]) for line in lines
        )

    hl = _ass_color(p.highlight_color)
    recolour = p.highlight_color.upper() != p.primary_color.upper()
    pop = p.animation == "pop"
    emphasis = _emphasis_keys(p.emphasis_words)
    em = _ass_color(p.emphasis_color) if emphasis else ""
    events: List[str] = []
    for cue in cues:
        marked = [_emphasis_key(w.text) in emphasis for w in cue.words]
        # Emphasised words are always upper case, whatever the preset's casing.
        shown = [
            w.text.upper() if p.uppercase or marked[i] else w.text
            for i, w in enumerate(cue.words)
        ]
        texts = [_ass_escape(t) for t in shown]
        # Resting look of each word: emphasised words carry their colour all the time.
        resting = [f"{{\\c{em}}}{t}{{\\r}}" if marked[i] else t for i, t in enumerate(texts)]
        lines = split_lines(shown, p.max_lines, p.max_chars)
        if not highlight or not (recolour or pop):
            events.append(
                f"Dialogue: 0,{_ass_clock(cue.start)},{_ass_clock(cue.end)},Default,,0,0,0,,"
                + join(resting, shown, lines)
            )
            continue
        for i, word in enumerate(cue.words):
            # Hold each frame until the next word starts so the cue never flickers off.
            end = cue.words[i + 1].start if i + 1 < len(cue.words) else cue.end
            active = texts[i]
            # The spoken word takes the highlight colour, even when it is emphasised.
            colour = hl if recolour else (em if marked[i] else "")
            if colour:
                active = f"{{\\c{colour}}}{active}"
            if pop:
                # \t times count from the event start, which is this word's start.
                active = _pop_tags(int(round((end - word.start) * 1000))) + active
            if active != texts[i]:
                active += "{\\r}"
            parts = [active if j == i else t for j, t in enumerate(resting)]
            events.append(
                f"Dialogue: 0,{_ass_clock(word.start)},{_ass_clock(end)},Default,,0,0,0,,"
                + join(parts, shown, lines)
            )
    return "\n".join(header + events) + "\n"


def to_json(cues: Sequence[Cue], preset: Optional[Preset] = None) -> str:
    """JSON for web players: ``[{start, end, text, words: [{text, start, end}]}]``.

    Times are seconds rounded to milliseconds. The preset only sets the casing;
    ``text`` is the cue's words joined as :attr:`Cue.text` does, with no line breaks.
    """

    def case(text: str) -> str:
        return text.upper() if preset and preset.uppercase else text

    data = [
        {
            "start": round(cue.start, 3),
            "end": round(cue.end, 3),
            "text": join_words([case(w.text) for w in cue.words]),
            "words": [
                {"text": case(w.text), "start": round(w.start, 3), "end": round(w.end, 3)}
                for w in cue.words
            ],
        }
        for cue in cues
    ]
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


WRITERS: Dict[str, Callable[..., str]] = {
    "srt": to_srt,
    "vtt": to_vtt,
    "ass": to_ass,
    "json": to_json,
}
