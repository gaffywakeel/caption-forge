# Changelog

## Unreleased

- WebVTT output escapes `&`, `<` and `>` so literal text like `<b>` survives a round trip (#55)
- Pushing a `v*` tag builds the package and publishes it to PyPI with trusted publishing; the one-time PyPI setup and release steps are in CONTRIBUTING.md (#26)
- CI type-checks `src/` with mypy in strict mode (`mypy`, configured in `pyproject.toml` and included in the `dev` extra) (#25)
- CI lints the code with ruff (`ruff check .`, configured in `pyproject.toml` and included in the `dev` extra) (#24)
- `docs/usage.md` covers ffmpeg burn-in (fonts dir, paths, SRT/VTT, soft subtitles), importing SRT into CapCut, Premiere and DaVinci Resolve, and Blender's VSE; linked from the README (#23)
- `caption-forge stats words.json` prints word and cue counts, words per minute, the longest and shortest cue and gaps over 1 s, using the same grouping options as `convert`; `compute_stats()` in the API (#22)
- `--preset-file my.json` loads custom presets (any `Preset` field) for `convert`, `script` and `presets`; `load_presets()` in the API (#21)
- Chinese and Japanese are joined without spaces (also when counting `max_chars`), `。！？` end a sentence, and `script`, SRT/VTT input and `--script` split their text into characters (#20)
- `convert --script script.txt` corrects the transcription's spelling and punctuation from the script while keeping its timings; `apply_script()` in the API (#19)
- `--mask-profanity` replaces the middle letters of swear words with `*`, and `--mask-file PATH` adds words to the built-in list; `mask_profanity()` in the API (#18)
- `--remove-fillers` drops filler words (um, uh, erm) before grouping, and `--fillers WORDS` sets the list; `remove_fillers()` in the API (#17)
- ASS: `--emphasize money,free` and `--emphasize-file words.txt` draw matching words (case and edge punctuation ignored) in `--emphasis-color` (default `FF3B30`) and upper case; preset fields `emphasis_words` and `emphasis_color` (#15)
- `--strip-punctuation` strips leading and trailing punctuation from displayed words after grouping, so cues still break at sentence ends (#16)
- ASS: `--box` (preset field `box`) draws a semi-transparent background box behind the text with `BorderStyle=3`; `--box-color` and `--box-opacity` set its colour and opacity (default black at 60%) (#14)
- ASS: `--animate pop` (preset field `animation`) scales the active word to 115% and back; the `shorts` preset pops by default, `--animate none` turns it off (#13)
- `-f json` (or `-o captions.json`) writes cues with per-word timings, `[{start, end, text, words: [{text, start, end}]}]`, for web players; `to_json()` in the API (#12)
- Overlapping word timings in JSON input are clamped so each word ends where the next starts; ASS output no longer shows two highlights at once (#11)
- Presets have `max_lines`; the `youtube` preset breaks long cues into two balanced lines (`\N` in ASS, a newline in SRT/VTT), and `--max-lines` overrides it (#10)
- `convert -` reads word-timing JSON, SRT or WebVTT from stdin (#6)
- Grouping no longer ends a sentence on a lone word: 3 + 1 is rebalanced to 2 + 2 when it fits `max_chars` (`group_words(avoid_orphans=False)` keeps the old split) (#9)
- `--min-duration SECONDS` (default 0.3) merges or extends cues too short to read; `group_words(min_duration=...)` in the API, off by default (#8)
- `convert` reads existing `.srt` and `.vtt` files, estimating word times within each cue (#5)
- OpenAI `verbose_json` word timestamps are read even when the response also has `segments` (#4)
- Read AssemblyAI transcript JSON, converting its millisecond `start`/`end` to seconds (#3)
- `--offset SECONDS` shifts every caption later or earlier (#7)
- Read WhisperX `word_segments` output; words without timings borrow their neighbours' times (#1)
- Read Deepgram JSON (`results.channels[0].alternatives[0].words`), preferring `punctuated_word` (#2)

## 0.1.0 (unreleased)

- First release: Whisper, ElevenLabs Scribe and plain-list readers
- SRT, WebVTT and ASS writers with per-word highlighting
- Cue grouping by words, characters, silence and punctuation
- `script` command that estimates timings from plain text
- Presets: `shorts`, `reels-lower`, `youtube`
