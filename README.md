# caption-forge

Turn word timestamps into **styled, word-by-word captions** for Shorts, Reels and TikTok, with
no dependencies beyond Python 3.9+.

- Reads word timings from **Whisper / faster-whisper**, the **OpenAI API**, **WhisperX**, **ElevenLabs Scribe**, **Deepgram**, **AssemblyAI**, or a plain JSON list
- Writes **SRT**, **WebVTT**, or **ASS** with the spoken word highlighted (and, in `shorts`, popping), karaoke style, or
  **JSON** for web players (Remotion, React, plain JS) that animate captions themselves
- Groups words into short punchy cues: max words, max characters, silence and sentence breaks,
  without leaving a lone word at the end of a sentence (3 + 1 becomes 2 + 2)
- No transcript? `caption-forge script` **estimates timings** from your script and the audio length
- Presets for vertical (`shorts`, `reels-lower`) and widescreen (`youtube`, two-line) video

## Install

```bash
pip install git+https://github.com/gaffywakeel/caption-forge
```

## Quick start

```bash
# Whisper / ElevenLabs JSON -> highlighted vertical captions
caption-forge convert words.json -o captions.ass

# Plain SRT for any editor
caption-forge convert words.json -o captions.srt

# Cues and word timings as JSON for a web player
caption-forge convert words.json -o captions.json

# Restyle subtitles you already have (.srt or .vtt)
caption-forge convert existing.srt -o captions.ass

# Read from stdin with '-' (JSON, SRT or WebVTT)
caption-forge convert - -o captions.srt < words.json

# Fix the transcription's spelling and punctuation from your script
caption-forge convert words.json --script script.txt -o captions.ass

# Only have the script and the voiceover length?
caption-forge script script.txt --duration 32.5 -o captions.ass

# Word count, pace, longest and shortest cue and long gaps, to tune the settings
caption-forge stats words.json --max-words 3

# Burn into a video with ffmpeg
ffmpeg -i video.mp4 -vf "ass=captions.ass" -c:a copy out.mp4
```

Burning in with fonts, importing into CapCut, Premiere, DaVinci Resolve or Blender, and
other ffmpeg details are in the [usage guide](docs/usage.md).

Getting word timings with Whisper:

```bash
whisper voiceover.mp3 --word_timestamps True --output_format json
caption-forge convert voiceover.json -o captions.ass
```

## Options

| Flag | What it does |
| --- | --- |
| `-o, --output` | Output file; the format comes from the extension (`.srt`, `.vtt`, `.ass`, `.json`) |
| `-f, --format` | Force a format: `srt`, `vtt`, `ass` or `json` |
| `--preset NAME` | `shorts` (default), `reels-lower`, `youtube`, or one from `--preset-file`. Run `caption-forge presets` to list them |
| `--preset-file PATH` | Load your own presets from a JSON file. See [Custom presets](#custom-presets) |
| `--script PATH` | (`convert` only) The script that was read out: captions take its spelling and punctuation and keep the input's timings. See [Correcting a transcription](#correcting-a-transcription-with-your-script) |
| `--max-words`, `--max-chars` | Cue size limits (each preset has its own defaults) |
| `--max-lines 1\|2` | `2` breaks a cue longer than half of `--max-chars` into two balanced lines (`youtube` uses 2, the vertical presets 1) |
| `--max-gap` | A silence longer than this many seconds starts a new cue (default 0.6) |
| `--min-duration SECONDS` | A cue shorter than this joins the cue before or after it when the word, character and silence limits allow; otherwise it stays on screen longer, up to this length but never past the next cue (default 0.3, `0` turns it off) |
| `--offset SECONDS` | Shift every caption by this many seconds, for example `-1.5` when the video was trimmed. Times stop at 0, and words that would end before 0 are dropped |
| `--font`, `--font-size`, `--highlight-color` | Style overrides for ASS output (colour is RGB hex) |
| `--position top\|middle\|bottom` | Place ASS captions at the top, middle or bottom centre. Moving to the top or bottom uses a 60 px margin if the preset has no vertical margin. |
| `--margin-v PIXELS` | Override the ASS vertical margin. Use `0` to place captions flush with the edge. Negative values are rejected. |
| `--no-highlight` | One static event per cue instead of per-word highlighting |
| `--animate pop\|none` | `pop` briefly scales the spoken word to 115% and back (about 160 ms) in ASS output; `shorts` pops by default, `--animate none` turns it off. `--no-highlight` turns it off too |
| `--box`, `--box-color`, `--box-opacity PERCENT` | Draw a box behind the text instead of an outline (ASS `BorderStyle=3`), for captions over busy footage. The colour is RGB hex (default `000000`), the opacity runs from 0 (clear) to 100 (solid, default 60), and the preset's outline width becomes the box padding. Preset fields: `box`, `box_color`, `box_opacity` |
| `--emphasize WORDS`, `--emphasize-file PATH`, `--emphasis-color` | Draw keywords in a second colour (RGB hex, default `FF3B30`) and upper case in ASS output, for example `--emphasize money,free,secret`. Matching ignores case and leading or trailing punctuation, so `free` matches `Free!`. `--emphasize` can be repeated; the file lists words separated by commas, spaces or new lines, and lines starting with `#` are ignored. The spoken word still takes the highlight colour. Preset fields: `emphasis_words`, `emphasis_color` |
| `--case upper\|keep` | Force upper case, or keep the original casing |
| `--remove-fillers`, `--fillers WORDS` | Drop filler words before grouping (default `um`, `umm`, `uh`, `uhh`, `uhm`, `erm`); `--fillers like,basically` uses your list instead. Matching ignores case and leading or trailing punctuation. The word before a filler keeps its end time, and a filler's full stop moves to the word before it |
| `--strip-punctuation` | Strip leading and trailing punctuation from each displayed word, after grouping, so cues still break at sentence ends but commas and full stops are not shown |
| `--mask-profanity`, `--mask-file PATH` | Replace the middle letters of swear words with `*` (`shit` becomes `s**t`) in every output format. The built-in list is small, English only, and leaves out mild words such as `damn`; `--mask-file` adds your own (same format as `--emphasize-file`) and implies `--mask-profanity`. Matching ignores case and surrounding punctuation and is on whole words, including the parts of hyphenated words and possessives. A two-letter word keeps only its first letter |

## Custom presets

Keep your own styles in a JSON file that maps each preset name to its settings:

```json
{
  "brand": {"font": "Montserrat", "font_size": 88, "highlight_color": "00E5FF", "animation": "pop"},
  "podcast": {"alignment": 2, "margin_v": 300, "uppercase": false, "max_words": 5, "max_chars": 28}
}
```

```bash
caption-forge presets --preset-file my.json
```

```bash
caption-forge convert words.json --preset-file my.json --preset brand -o captions.ass
```

Settings are `Preset` fields: `width`, `height`, `font`, `font_size`, `bold`,
`primary_color`, `highlight_color`, `outline_color`, `outline`, `shadow`, `alignment`
(ASS numpad position), `margin_v`, `uppercase`, `max_words`, `max_chars`, `max_lines`,
`animation`, `box`, `box_color`, `box_opacity`, `emphasis_words` (a list of strings) and
`emphasis_color`. Colours are RGB hex strings. A setting you leave out takes the `Preset`
default, which is the `shorts` look without the pop animation. Unknown keys and values of
the wrong type are errors.

`--preset` can be left out when the file defines only one preset. A preset named like a
built-in one replaces it, and flags such as `--font` still override the file. In Python,
use `get_preset("brand", load_presets("my.json"))`.

## Input formats

```jsonc
// Plain list ("word" or "text")
[{"word": "Hello", "start": 0.0, "end": 0.4}]

// Whisper
{"segments": [{"words": [{"word": " Hello", "start": 0.0, "end": 0.4}]}]}

// OpenAI API (response_format="verbose_json", timestamp_granularities=["word"]);
// any "segments" it also returns are ignored because they hold no words
{"task": "transcribe", "text": "Hello", "words": [{"word": "Hello", "start": 0.0, "end": 0.4}]}

// WhisperX (words it could not align, such as numbers, borrow their neighbours' times)
{"word_segments": [{"word": "Hello", "start": 0.0, "end": 0.4, "score": 0.93}]}

// ElevenLabs Scribe (spacing and audio events are skipped)
{"words": [{"text": "Hello", "start": 0.0, "end": 0.4, "type": "word"}]}

// Deepgram (first channel and alternative; "punctuated_word" is used when present)
{"results": {"channels": [{"alternatives": [{"words": [{"word": "hello", "punctuated_word": "Hello", "start": 0.0, "end": 0.4}]}]}]}}

// AssemblyAI (times in milliseconds; detected by "audio_duration", or "id" + "status")
{"id": "...", "status": "completed", "audio_duration": 3, "words": [{"text": "Hello", "start": 0, "end": 400}]}
```

When a word ends after the next one starts, as some ASR outputs do, its end is clamped to
the next word's start, so highlights and cues never overlap.

### Existing subtitles (SRT / WebVTT)

`convert` also takes `.srt` and `.vtt` files (a file that starts with `WEBVTT` is read as
WebVTT whatever its extension). Subtitles only time whole cues, so each cue's words are
spread across it with the same weighting `caption-forge script` uses: longer words get
more time, and punctuation adds a short pause. Formatting tags such as `<i>` and `{\an8}`
are removed. The highlight follows estimated times, so it can drift from the speech; use
real word timestamps when you have them.

### Standard input

Pass `-` as the input to read from stdin, as `script -` does. With no file extension to go
by, text that starts with `[` or `{` is read as JSON and anything else as subtitles (WebVTT
when it starts with `WEBVTT`, otherwise SRT).

## Correcting a transcription with your script

Speech recognition often misspells names and brands. If you wrote the script, pass it with
`--script`:

```bash
caption-forge convert words.json --script script.txt -o captions.ass
```

Transcribed words are matched to script words ignoring case and punctuation, and each takes
the script's spelling with the transcription's timing. Where they differ (`cap cut` for
`CapCut`), the script words share the time of the words they replace. A script word the
transcription missed goes into the silence where it belongs if there is room, otherwise it
shares a neighbouring word's time. Words you said that are not in the script, such as
ad-libs, are kept as transcribed. A script with no words in common with the transcription
is an error, so a wrong file does not go unnoticed. The script file is plain text: put only
the spoken words in it, without headings or stage directions. In Python, use
`apply_script(words, script_text)`.

## Chinese and Japanese

These languages are detected by their characters, so there is no flag to set:

```bash
caption-forge convert japanese.json --max-chars 9 -o captions.ass
```

- Words are joined without spaces, and `--max-chars` counts the characters shown. A Latin
  word next to them keeps its space; numbers and full-width punctuation do not.
- `。！？` end a sentence, and `--strip-punctuation` also removes CJK punctuation and brackets.
- Full-width characters are about twice as wide as Latin ones, so lower `--max-chars` for
  large fonts (around 9 for the vertical presets).
- `--max-words` still applies to each transcribed word, which is often one or two characters.
  Raise it if you want `--max-chars` alone to set the cue length.
- `script`, SRT/VTT input and `--script` have no spaces to split on, so every character is
  timed as a word (small kana and `ー` stay with the one before). With `--script`, a
  transcribed word of several characters is split the same way. `--emphasize` and
  `--mask-file` match one word at a time, so there they only match single characters.

Korean puts spaces between words and needs none of this.

## JSON output

`-f json` (or an `-o` file ending in `.json`) writes the grouped cues with their word
timings, so a web player can draw and animate the captions itself:

```json
[
  {
    "start": 0.0,
    "end": 1.25,
    "text": "HI THERE",
    "words": [
      {"text": "HI", "start": 0.0, "end": 0.5},
      {"text": "THERE", "start": 0.5, "end": 1.25}
    ]
  }
]
```

Times are seconds, rounded to milliseconds. The preset and `--case` set the casing, and the
grouping options decide the cues; `text` is the cue's words joined by single spaces (none between
Chinese or Japanese characters), with no line breaks. Style options such as `--font` and `--highlight-color` only affect ASS.

## Stats

`caption-forge stats words.json` groups the words like `convert` does and prints numbers
for tuning: words, cues, the spoken span, words per minute, the longest and shortest cue,
and every silence between cues over 1 s. It takes the same input and grouping options as
`convert` (`--preset`, `--max-words`, `--max-gap`, `--script`, `--offset` and so on);
`-o` writes the report to a file. In Python, use `compute_stats(cues)` and `format_stats()`.

## Python API

```python
from caption_forge import read_words, group_words, to_ass, get_preset

preset = get_preset("shorts", highlight_color="00E5FF")
cues = group_words(read_words("words.json"), max_words=preset.max_words, max_chars=preset.max_chars)
open("captions.ass", "w").write(to_ass(cues, preset))
```

## Contributing

Issues and PRs are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Run the tests with:

```bash
pip install -e ".[dev]" && pytest
```

## License

MIT
