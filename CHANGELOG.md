# Changelog

## Unreleased

- Read WhisperX `word_segments` output; words without timings borrow their neighbours' times (#1)
- `convert -` reads the word-timing JSON from standard input (#6)

## 0.1.0 (unreleased)

- First release: Whisper, ElevenLabs Scribe and plain-list readers
- SRT, WebVTT and ASS writers with per-word highlighting
- Cue grouping by words, characters, silence and punctuation
- `script` command that estimates timings from plain text
- Presets: `shorts`, `reels-lower`, `youtube`
