"""Spacing and tokenising rules for Chinese and Japanese, which do not use spaces.

Characters are recognised by Unicode range. Korean is not included because it
puts spaces between words.
"""

from typing import List, Sequence

_CJK_RANGES = (
    (0x3000, 0x30FF),  # CJK punctuation, hiragana, katakana
    (0x31F0, 0x31FF),  # small katakana
    (0x3400, 0x4DBF),  # ideographs, extension A
    (0x4E00, 0x9FFF),  # ideographs
    (0xF900, 0xFAFF),  # compatibility ideographs
    (0xFE30, 0xFE4F),  # vertical punctuation
    (0xFF01, 0xFF9F),  # full-width forms and half-width katakana
    (0x20000, 0x3FFFF),  # supplementary ideographs
)
# Characters that may not start a line, so they stay with the one before.
_NO_BREAK_BEFORE = "ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶー々"
_OPENERS = "([{“‘「『（【《〈｢"
_ASCII_PUNCTUATION = ".,!?;:\'\"()[]{}-…"


def is_cjk(char: str) -> bool:
    """True for a Chinese or Japanese character, including their punctuation."""
    code = ord(char)
    return any(low <= code <= high for low, high in _CJK_RANGES)


def _needs_space(left: str, right: str) -> bool:
    # ASCII punctuation is ignored, so "好," followed by "的" joins too.
    a = left.rstrip(_ASCII_PUNCTUATION)[-1:]
    b = right.lstrip(_ASCII_PUNCTUATION)[:1]
    if not a or not b:
        return True
    if is_cjk(a) and (is_cjk(b) or b.isdigit() or not a.isalnum()):
        return False
    return not (is_cjk(b) and (a.isdigit() or not b.isalnum()))


def join_words(texts: Sequence[str], shown: Sequence[str] = ()) -> str:
    """Join words with spaces, except between Chinese or Japanese characters.

    ``shown`` replaces what is written (for example with ASS tags added) while
    ``texts`` still decides where the spaces go.
    """
    out = list(shown or texts)
    for i in range(1, len(out)):
        if _needs_space(texts[i - 1], texts[i]):
            out[i] = " " + out[i]
    return "".join(out)


def split_units(chunk: str) -> List[str]:
    """Split a space-free ``chunk`` of script into timeable words.

    Each Chinese or Japanese character becomes its own word, with its
    punctuation; runs of other letters and digits stay whole. A chunk without
    such characters is returned unchanged.
    """
    if not any(is_cjk(c) for c in chunk):
        return [chunk]
    units: List[str] = []
    prefix = ""  # opening brackets waiting for the next word
    run = ""  # a word in another script, such as "CapCut"
    for char in chunk:
        ideograph = is_cjk(char) and char.isalnum()
        if run and (ideograph or char in _OPENERS):
            units.append(run)
            run = ""
        if ideograph:
            if char in _NO_BREAK_BEFORE and units and not prefix:
                units[-1] += char
            else:
                units.append(prefix + char)
                prefix = ""
        elif char in _OPENERS:
            prefix += char
        elif char.isalnum() or run:
            run += prefix + char
            prefix = ""
            if is_cjk(char) and not char.isalnum():  # "OK、" ends the word
                units.append(run)
                run = ""
        elif units and not prefix:
            units[-1] += char
        else:
            prefix += char
    if run or not units:
        units.append(run + prefix)
    else:
        units[-1] += prefix
    return units
