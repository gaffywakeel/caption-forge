"""Command-line interface: ``caption-forge``."""

import argparse
import math
import sys
from dataclasses import replace
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import __version__
from .align import apply_script, estimate_words, shift_words
from .grouping import (
    DEFAULT_FILLERS,
    DEFAULT_PROFANITY,
    group_words,
    mask_profanity,
    remove_fillers,
    strip_punctuation,
)
from .models import Cue, Word
from .presets import ANIMATIONS, PRESETS, Preset, get_preset, load_presets
from .readers import InputFormatError, parse_text, read_words
from .stats import compute_stats, format_stats
from .writers import WRITERS

_ASS_ALIGNMENTS = {"top": 8, "middle": 5, "bottom": 2}


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise argparse.ArgumentTypeError(f"must be a finite number of seconds, got {text!r}")
    return value


def _add_output_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("-o", "--output", help="output file (format inferred from extension)")
    p.add_argument("-f", "--format", choices=sorted(WRITERS), help="output format")
    p.add_argument(
        "--preset",
        metavar="NAME",
        help=f"{', '.join(PRESETS)} or a name from --preset-file (default: shorts, "
        "or the file's preset when it defines only one)",
    )
    _add_preset_file_arg(p)
    p.add_argument("--max-words", type=int, help="max words per cue (preset default)")
    p.add_argument("--max-chars", type=int, help="max characters per cue (preset default)")
    p.add_argument(
        "--max-lines",
        type=int,
        choices=[1, 2],
        help="2 breaks cues longer than half of --max-chars into two lines (preset default)",
    )
    p.add_argument("--max-gap", type=float, default=0.6, help="silence (s) that forces a new cue")
    p.add_argument(
        "--min-duration",
        type=_finite_float,
        default=0.3,
        metavar="SECONDS",
        help="merge or extend cues shorter than this (default 0.3; 0 turns it off)",
    )
    p.add_argument(
        "--offset",
        type=_finite_float,
        default=0.0,
        metavar="SECONDS",
        help="shift every caption by this many seconds (negative moves them earlier)",
    )
    p.add_argument("--font", help="override the preset font (ASS)")
    p.add_argument("--font-size", type=int, help="override the preset font size (ASS)")
    p.add_argument("--position", choices=_ASS_ALIGNMENTS, help="vertical caption position (ASS)")
    p.add_argument("--margin-v", type=int, metavar="PIXELS", help="vertical margin in pixels (ASS)")
    p.add_argument("--highlight-color", help="RGB hex for the active word (ASS)")
    p.add_argument("--no-highlight", action="store_true", help="disable word highlighting (ASS)")
    p.add_argument(
        "--animate",
        choices=list(ANIMATIONS),
        help="animate the active word: 'pop' scales it up and back (ASS, preset default)",
    )
    p.add_argument(
        "--box",
        action=argparse.BooleanOptionalAction,
        help="draw a semi-transparent box behind the text instead of an outline (ASS)",
    )
    p.add_argument("--box-color", help="RGB hex for the --box background (default 000000)")
    p.add_argument(
        "--box-opacity",
        type=int,
        metavar="PERCENT",
        help="--box opacity from 0 (clear) to 100 (solid), default 60",
    )
    p.add_argument(
        "--emphasize",
        action="append",
        metavar="WORDS",
        help="comma-separated words to draw in --emphasis-color and upper case (ASS); "
        "repeatable",
    )
    p.add_argument(
        "--emphasize-file",
        metavar="PATH",
        help="file of words to emphasise, separated by commas, spaces or new lines; "
        "lines starting with # are ignored",
    )
    p.add_argument(
        "--emphasis-color", help="RGB hex for emphasised words (ASS, default FF3B30)"
    )
    p.add_argument(
        "--case", choices=["upper", "keep"], help="force upper case or keep original text"
    )
    p.add_argument(
        "--remove-fillers",
        action="store_true",
        help=f"drop filler words before grouping ({', '.join(DEFAULT_FILLERS)})",
    )
    p.add_argument(
        "--fillers",
        metavar="WORDS",
        help="comma-separated words to drop instead of the default list; "
        "implies --remove-fillers",
    )
    p.add_argument(
        "--strip-punctuation",
        action="store_true",
        help="strip leading and trailing punctuation from displayed words",
    )
    p.add_argument(
        "--mask-profanity",
        action="store_true",
        help="replace the middle letters of swear words with * (small English list)",
    )
    p.add_argument(
        "--mask-file",
        metavar="PATH",
        help="file of more words to mask, in the --emphasize-file format; "
        "implies --mask-profanity",
    )


def _add_preset_file_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--preset-file",
        metavar="PATH",
        help="JSON file of your own presets; one named like a built-in preset replaces it",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="caption-forge",
        description="Turn word timings into styled captions for Shorts, Reels and TikTok.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    conv = sub.add_parser(
        "convert", help="convert word-timing JSON (or an SRT/VTT file) to captions"
    )
    conv.add_argument(
        "input",
        help="JSON from Whisper, WhisperX, ElevenLabs Scribe, Deepgram, AssemblyAI, "
        "a plain word list, or an .srt/.vtt file ('-' for stdin)",
    )
    conv.add_argument(
        "--script",
        metavar="PATH",
        help="the script that was read out; captions use its spelling and punctuation "
        "with the input's timings",
    )
    _add_output_args(conv)

    est = sub.add_parser("script", help="estimate timings from a plain-text script")
    est.add_argument("input", help="text file with the script ('-' for stdin)")
    est.add_argument("-d", "--duration", type=float, required=True, help="audio length (s)")
    est.add_argument("--lead-in", type=float, default=0.0, help="silence before speech (s)")
    _add_output_args(est)

    stats = sub.add_parser(
        "stats",
        help="print word, cue and pacing numbers for the captions convert would write",
    )
    stats.add_argument(
        "input", help="same inputs as convert ('-' for stdin); grouping options apply"
    )
    stats.add_argument(
        "--script", metavar="PATH", help="correct the spelling from this script first"
    )
    _add_output_args(stats)

    listing = sub.add_parser("presets", help="list available style presets")
    _add_preset_file_arg(listing)
    return parser


def _resolve_format(args: argparse.Namespace) -> str:
    if args.format:
        return str(args.format)
    if args.output:
        ext = Path(args.output).suffix.lstrip(".").lower()
        if ext in WRITERS:
            return ext
    return "srt"


def _emphasis_words(args: argparse.Namespace) -> Optional[List[str]]:
    """Words from ``--emphasize`` and ``--emphasize-file``, or None to keep the preset's."""
    if args.emphasize is None and args.emphasize_file is None:
        return None
    found: List[str] = []
    for value in args.emphasize or []:
        found += value.split(",")
    if args.emphasize_file:
        found += _read_word_list(args.emphasize_file)
    return found


def _read_word_list(path: str) -> List[str]:
    """Words separated by commas or whitespace; lines starting with # are ignored."""
    found: List[str] = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        if not line.lstrip().startswith("#"):
            found += line.replace(",", " ").split()
    return found


def _select_preset(args: argparse.Namespace) -> Tuple[str, Dict[str, Preset]]:
    """The preset name to use and every preset it can be chosen from."""
    if args.preset_file is None:
        return args.preset or "shorts", PRESETS
    loaded = load_presets(args.preset_file)
    name = args.preset
    if name is None:
        if len(loaded) > 1:
            raise ValueError(
                f"{args.preset_file} defines several presets; pick one with --preset "
                f"({', '.join(loaded)})"
            )
        name = next(iter(loaded))
    return name, {**PRESETS, **loaded}


def _build_cues(words: List[Word], args: argparse.Namespace) -> Tuple[Preset, List[Cue]]:
    """The preset and the grouped, cleaned-up cues for ``words``."""
    uppercase = None if args.case is None else args.case == "upper"
    name, presets = _select_preset(args)
    if args.margin_v is not None and args.margin_v < 0:
        raise ValueError("--margin-v must be non-negative")
    preset = get_preset(
        name,
        presets,
        font=args.font,
        font_size=args.font_size,
        alignment=_ASS_ALIGNMENTS.get(args.position),
        margin_v=args.margin_v,
        highlight_color=args.highlight_color,
        uppercase=uppercase,
        max_words=args.max_words,
        max_chars=args.max_chars,
        max_lines=args.max_lines,
        animation=args.animate,
        box=args.box,
        box_color=args.box_color,
        box_opacity=args.box_opacity,
        emphasis_words=_emphasis_words(args),
        emphasis_color=args.emphasis_color,
    )
    if args.position in ("top", "bottom") and args.margin_v is None and preset.margin_v == 0:
        # Give centred presets the same edge clearance as the horizontal margins.
        preset = replace(preset, margin_v=60)
    cues = group_words(
        words,
        max_words=preset.max_words,
        max_chars=preset.max_chars,
        max_gap=args.max_gap,
        min_duration=args.min_duration,
    )
    if args.strip_punctuation:
        # After grouping, so sentence ends still break cues.
        cues = strip_punctuation(cues)
    if args.mask_profanity or args.mask_file:
        extra = _read_word_list(args.mask_file) if args.mask_file else []
        cues = mask_profanity(cues, [*DEFAULT_PROFANITY, *extra])
    return preset, cues


def _render(words: List[Word], args: argparse.Namespace) -> str:
    preset, cues = _build_cues(words, args)
    fmt = _resolve_format(args)
    if fmt == "ass":
        return WRITERS[fmt](cues, preset, highlight=not args.no_highlight)
    return WRITERS[fmt](cues, preset)


def _emit(text: str, output: Optional[str]) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "presets":
            loaded = load_presets(args.preset_file) if args.preset_file else {}
            for name, p in {**PRESETS, **loaded}.items():
                print(f"{name:12} {p.width}x{p.height}  {p.font} {p.font_size}px  "
                      f"max {p.max_words} words / {p.max_chars} chars / {p.max_lines} line"
                      + ("s" if p.max_lines > 1 else ""))
            return 0
        if args.command in ("convert", "stats"):
            if args.input == "-":
                words = parse_text(sys.stdin.read())
            else:
                words = read_words(args.input)
        else:
            script = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(
                encoding="utf-8"
            )
            words = estimate_words(script, args.duration, args.lead_in)
        if not words:
            print("caption-forge: no words found in input", file=sys.stderr)
            return 1
        if args.command in ("convert", "stats") and args.script is not None:
            words = apply_script(words, Path(args.script).read_text(encoding="utf-8-sig"))
        words = shift_words(words, args.offset)
        if not words:
            print("caption-forge: every word ends before 0 after --offset", file=sys.stderr)
            return 1
        if args.fillers is not None:
            fillers = [f.strip() for f in args.fillers.split(",") if f.strip()]
            if not fillers:
                raise ValueError("--fillers needs at least one word")
            words = remove_fillers(words, fillers)
        elif args.remove_fillers:
            words = remove_fillers(words)
        if not words:
            print("caption-forge: every word was removed as a filler", file=sys.stderr)
            return 1
        if args.command == "stats":
            _, cues = _build_cues(words, args)
            _emit(format_stats(compute_stats(cues)), args.output)
            return 0
        _emit(_render(words, args), args.output)
        return 0
    except (InputFormatError, ValueError, OSError, OverflowError) as exc:
        print(f"caption-forge: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
