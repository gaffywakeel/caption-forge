"""Named style presets for ASS output and default grouping."""

import json
import re
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Tuple, Union

ANIMATIONS: Tuple[str, ...] = ("none", "pop")


@dataclass(frozen=True)
class Preset:
    name: str
    width: int = 1080
    height: int = 1920
    font: str = "Arial"
    font_size: int = 96
    bold: bool = True
    primary_color: str = "FFFFFF"  # RGB hex
    highlight_color: str = "FFE000"  # colour of the word being spoken
    outline_color: str = "000000"
    outline: int = 6
    shadow: int = 0
    alignment: int = 5  # ASS numpad alignment: 5 = middle centre, 2 = bottom centre
    margin_v: int = 0
    uppercase: bool = True
    max_words: int = 3
    max_chars: int = 18
    # 2 breaks a cue longer than half of max_chars into two balanced lines.
    max_lines: int = 1
    # ASS only: "pop" briefly scales the active word up and back down.
    animation: str = "none"
    # ASS only: draw an opaque box behind the text (BorderStyle=3) instead of an
    # outline, for captions over busy footage. ``outline`` becomes the box padding.
    box: bool = False
    box_color: str = "000000"  # RGB hex
    box_opacity: int = 60  # percent: 0 is invisible, 100 is solid
    # ASS only: words drawn in ``emphasis_color`` and upper case. Matching ignores
    # case and edge punctuation, so "free" matches "Free!".
    emphasis_words: Tuple[str, ...] = ()
    emphasis_color: str = "FF3B30"  # RGB hex

    def __post_init__(self) -> None:
        # Accept any iterable (a list from the CLI or a JSON preset) but store a tuple
        # so the frozen preset stays hashable.
        object.__setattr__(self, "emphasis_words", _word_tuple(self.emphasis_words))
        for key in (
            "primary_color", "highlight_color", "outline_color", "box_color", "emphasis_color",
        ):
            if not re.fullmatch(r"#?[0-9a-fA-F]{6}", getattr(self, key)):
                raise ValueError(f"{key} must be 6 hex digits with an optional leading #")
        for key in ("width", "height", "font_size"):
            if getattr(self, key) <= 0:
                raise ValueError(f"{key} must be positive")
        for key in ("outline", "shadow", "margin_v"):
            if getattr(self, key) < 0:
                raise ValueError(f"{key} must be 0 or more")
        if self.max_lines not in (1, 2):
            raise ValueError(f"max_lines must be 1 or 2, got {self.max_lines!r}")
        if self.animation not in ANIMATIONS:
            known = ", ".join(ANIMATIONS)
            raise ValueError(f"animation must be one of {known}, got {self.animation!r}")
        if not 0 <= self.box_opacity <= 100:
            raise ValueError(f"box_opacity must be 0 to 100, got {self.box_opacity!r}")


def _word_tuple(words: Iterable[str]) -> Tuple[str, ...]:
    if isinstance(words, str):
        raise ValueError("emphasis_words must be a list of words, not a string")
    return tuple(w.strip() for w in words if w.strip())


PRESETS: Dict[str, Preset] = {
    # Big, centred, one-to-three words at a time: TikTok / Reels / Shorts.
    "shorts": Preset(name="shorts", animation="pop"),
    # Same idea but sits in the lower third so it does not cover faces.
    "reels-lower": Preset(name="reels-lower", alignment=2, margin_v=420),
    # Classic widescreen subtitles: smaller, sentence case, two lines.
    "youtube": Preset(
        name="youtube",
        width=1920,
        height=1080,
        font_size=56,
        bold=False,
        uppercase=False,
        outline=3,
        shadow=1,
        alignment=2,
        margin_v=60,
        highlight_color="FFFFFF",
        max_words=10,
        max_chars=42,
        max_lines=2,
    ),
}


# Preset fields a preset file may set; the name comes from the file's key.
_FILE_FIELDS = {f.name: f.type for f in fields(Preset) if f.name != "name"}

# Keyed by the field annotation, which dataclasses type as Any.
_TYPE_NAMES: Dict[Any, str] = {int: "a whole number", bool: "true or false", str: "a string"}


def _check_value(where: str, key: str, value: Any) -> None:
    kind = _FILE_FIELDS[key]
    if kind in _TYPE_NAMES:
        # type() rather than isinstance(): true is not a font size.
        ok, expected = type(value) is kind, _TYPE_NAMES[kind]
    else:  # emphasis_words
        ok = isinstance(value, list) and all(isinstance(w, str) for w in value)
        expected = "a list of strings"
    if not ok:
        raise ValueError(f"{where}: {key!r} must be {expected}, got {json.dumps(value)}")


def load_presets(path: Union[str, Path]) -> Dict[str, Preset]:
    """Read presets from a JSON file: ``{"name": {"font_size": 80, ...}, ...}``.

    Each preset may set any :class:`Preset` field except ``name``; the others keep
    the ``Preset`` defaults. Unknown keys and values of the wrong type raise
    ``ValueError``.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise ValueError(f"preset file {path} is not valid JSON: {exc}") from None
    if not isinstance(data, dict) or not data:
        raise ValueError(f"preset file {path} must be an object of preset names to settings")
    loaded: Dict[str, Preset] = {}
    for name, settings in data.items():
        where = f"preset {name!r} in {path}"
        if not isinstance(settings, dict):
            raise ValueError(f"{where} must be an object of settings")
        unknown = [k for k in settings if k not in _FILE_FIELDS]
        if unknown:
            raise ValueError(
                f"{where}: unknown key {', '.join(map(repr, unknown))} "
                f"(allowed: {', '.join(_FILE_FIELDS)})"
            )
        for key, value in settings.items():
            _check_value(where, key, value)
        try:
            loaded[name] = Preset(name=name, **settings)
        except ValueError as exc:
            raise ValueError(f"{where}: {exc}") from None
    return loaded


def get_preset(
    name: str, presets: Optional[Mapping[str, Preset]] = None, **overrides: Any
) -> Preset:
    """Look up ``name`` in ``presets`` (default: the built-in ones) and apply overrides."""
    available = PRESETS if presets is None else presets
    try:
        base = available[name]
    except KeyError:
        known = ", ".join(sorted(available))
        raise ValueError(f"unknown preset {name!r} (choose from: {known})") from None
    clean = {k: v for k, v in overrides.items() if v is not None}
    return replace(base, **clean) if clean else base
