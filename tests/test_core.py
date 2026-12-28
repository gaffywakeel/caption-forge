import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from caption_forge import (
    Cue,
    Word,
    apply_script,
    compute_stats,
    estimate_words,
    get_preset,
    group_words,
    load_presets,
    mask_profanity,
    parse_subtitles,
    parse_words,
    remove_fillers,
    shift_words,
    strip_punctuation,
    to_ass,
    to_json,
    to_srt,
    to_vtt,
)
from caption_forge.cli import main
from caption_forge.readers import InputFormatError, read_words
from caption_forge.writers import split_lines

FIXTURES = Path(__file__).parent / "fixtures"


def words(*specs):
    return [Word(t, s, e) for t, s, e in specs]


class ReaderTests(unittest.TestCase):
    def test_plain_list_with_word_key(self):
        ws = parse_words([{"word": " hi ", "start": 0, "end": 0.3}])
        self.assertEqual(ws, [Word("hi", 0.0, 0.3)])

    def test_whisper_segments(self):
        data = json.loads((FIXTURES / "whisper.json").read_text())
        ws = parse_words(data)
        self.assertEqual([w.text for w in ws][:3], ["Welcome", "to", "caption-forge."])

    def test_elevenlabs_skips_spacing(self):
        data = json.loads((FIXTURES / "elevenlabs.json").read_text())
        ws = parse_words(data)
        self.assertEqual([w.text for w in ws], ["Hello", "there!"])

    def test_whisperx_word_segments(self):
        data = json.loads((FIXTURES / "whisperx.json").read_text())
        ws = parse_words(data)
        self.assertEqual(
            [w.text for w in ws],
            ["Caption", "forge", "turns", "2024", "timings", "into", "captions."],
        )
        # "2024" has no times: it borrows the gap between its neighbours.
        self.assertEqual(ws[3], Word("2024", 1.2, 1.84))

    def test_whisperx_untimed_first_and_last_words(self):
        ws = parse_words(
            {
                "word_segments": [
                    {"word": "1"},
                    {"word": "two", "start": 0.5, "end": 0.9},
                    {"word": "3", "start": 1.0},
                    {"word": "%"},
                ]
            }
        )
        self.assertEqual(
            ws,
            [Word("1", 0.5, 0.5), Word("two", 0.5, 0.9), Word("3", 1.0, 1.0), Word("%", 1.0, 1.0)],
        )

    def test_whisperx_without_any_timings_fails(self):
        with self.assertRaises(InputFormatError):
            parse_words({"word_segments": [{"word": "1"}, {"word": "2"}]})

    def test_deepgram_prefers_punctuated_word(self):
        data = json.loads((FIXTURES / "deepgram.json").read_text())
        ws = parse_words(data)
        self.assertEqual(
            [w.text for w in ws], ["Hello", "world.", "This", "is", "Deepgram!"]
        )
        self.assertEqual(ws[0], Word("Hello", 0.08, 0.4))

    def test_deepgram_falls_back_to_word(self):
        data = {
            "results": {
                "channels": [
                    {"alternatives": [{"words": [{"word": "hi", "start": 0, "end": 0.3}]}]}
                ]
            }
        }
        self.assertEqual(parse_words(data), [Word("hi", 0.0, 0.3)])

    def test_deepgram_without_words_fails(self):
        with self.assertRaises(InputFormatError):
            parse_words({"results": {"channels": []}})

    def test_assemblyai_milliseconds_become_seconds(self):
        data = json.loads((FIXTURES / "assemblyai.json").read_text())
        ws = parse_words(data)
        self.assertEqual(
            [w.text for w in ws], ["Captions", "from", "AssemblyAI,", "in", "milliseconds."]
        )
        self.assertEqual(ws[0], Word("Captions", 0.12, 0.56))
        self.assertEqual(ws[-1], Word("milliseconds.", 2.04, 2.88))

    def test_assemblyai_detected_by_id_and_status(self):
        data = {"id": "x", "status": "completed", "words": [{"text": "hi", "start": 0, "end": 400}]}
        self.assertEqual(parse_words(data), [Word("hi", 0.0, 0.4)])

    def test_words_without_assemblyai_markers_stay_in_seconds(self):
        ws = parse_words({"words": [{"text": "hi", "start": 1, "end": 2}]})
        self.assertEqual(ws, [Word("hi", 1.0, 2.0)])

    def test_openai_verbose_json_with_segments(self):
        data = json.loads((FIXTURES / "openai_verbose.json").read_text())
        ws = parse_words(data)
        self.assertEqual([w.text for w in ws], ["Captions", "straight", "from", "OpenAI."])
        self.assertEqual(ws[-1], Word("OpenAI.", 1.34, 2.2))

    def test_openai_verbose_json_words_only(self):
        data = json.loads((FIXTURES / "openai_verbose.json").read_text())
        del data["segments"]
        self.assertEqual(len(parse_words(data)), 4)

    def test_sorted_by_start(self):
        ws = parse_words([{"text": "b", "start": 1, "end": 2}, {"text": "a", "start": 0, "end": 1}])
        self.assertEqual([w.text for w in ws], ["a", "b"])

    def test_overlapping_words_are_clamped_to_the_next_start(self):
        ws = parse_words(
            [
                {"text": "one", "start": 0.0, "end": 0.6},
                {"text": "two", "start": 0.5, "end": 1.0},
                {"text": "three", "start": 1.0, "end": 1.4},
            ]
        )
        self.assertEqual(
            ws, [Word("one", 0.0, 0.5), Word("two", 0.5, 1.0), Word("three", 1.0, 1.4)]
        )

    def test_words_starting_together_are_clamped_to_zero_length(self):
        ws = parse_words(
            [{"text": "a", "start": 1.0, "end": 1.5}, {"text": "b", "start": 1.0, "end": 1.2}]
        )
        # Sorted by (start, end), so "b" comes first and is the one clamped.
        self.assertEqual(ws, [Word("b", 1.0, 1.0), Word("a", 1.0, 1.5)])

    def test_overlap_fixture_gives_no_overlapping_ass_events(self):
        ws = read_words(FIXTURES / "overlapping.json")
        for a, b in zip(ws, ws[1:]):
            self.assertLessEqual(a.end, b.start)
        ass = to_ass(group_words(ws, max_words=3))
        times = [
            line.split(",")[1:3] for line in ass.splitlines() if line.startswith("Dialogue:")
        ]
        for (_, end), (start, _) in zip(times, times[1:]):
            self.assertLessEqual(end, start)

    def test_bad_shapes(self):
        with self.assertRaises(InputFormatError):
            parse_words({"nope": 1})
        with self.assertRaises(InputFormatError):
            parse_words([{"text": "x", "start": "soon", "end": 1}])

    def test_negative_duration_rejected(self):
        with self.assertRaises(ValueError):
            Word("x", 2.0, 1.0)


class GroupingTests(unittest.TestCase):
    def test_max_words(self):
        ws = words(("a", 0, 1), ("b", 1, 2), ("c", 2, 3), ("d", 3, 4))
        cues = group_words(ws, max_words=2, max_chars=100)
        self.assertEqual([c.text for c in cues], ["a b", "c d"])

    def test_max_chars(self):
        ws = words(("hello", 0, 1), ("world", 1, 2))
        self.assertEqual(len(group_words(ws, max_words=5, max_chars=8)), 2)

    def test_gap_and_punctuation(self):
        ws = words(("one.", 0, 0.5), ("two", 0.5, 1), ("three", 3, 3.5))
        cues = group_words(ws, max_words=5, max_chars=100, max_gap=1.0)
        self.assertEqual([c.text for c in cues], ["one.", "two", "three"])

    def test_cue_times(self):
        cue = group_words(words(("a", 0.2, 0.5), ("b", 0.6, 0.9)), max_words=5)[0]
        self.assertEqual((cue.start, cue.end), (0.2, 0.9))


class StripPunctuationTests(unittest.TestCase):
    def test_strips_edges_but_keeps_inner_punctuation(self):
        cues = group_words(
            words(('"Hello,', 0, 0.4), ("don't", 0.4, 0.8), ("3.5.", 0.8, 1.2)),
            max_words=5,
            max_chars=100,
        )
        self.assertEqual([c.text for c in strip_punctuation(cues)], ["Hello don't 3.5"])

    def test_cue_still_breaks_at_a_full_stop(self):
        ws = words(
            ("Stop.", 0, 0.4), ("Then", 0.4, 0.8), ("go,", 0.8, 1.2), ("now.", 1.2, 1.6)
        )
        cues = strip_punctuation(group_words(ws, max_words=10, max_chars=100))
        self.assertEqual([c.text for c in cues], ["Stop", "Then go now"])

    def test_punctuation_only_words_and_cues_are_dropped(self):
        cues = [
            Cue(words(("Hello", 0, 0.4), ("—", 0.4, 0.6), ("world!", 0.6, 1.0))),
            Cue(words(("...", 1.0, 1.4))),
        ]
        stripped = strip_punctuation(cues)
        self.assertEqual([c.text for c in stripped], ["Hello world"])
        self.assertEqual((stripped[0].start, stripped[0].end), (0, 1.0))

    def test_leading_minus_and_apostrophe_are_kept(self):
        cues = group_words(
            words(("-5°C", 0, 0.4), ("in", 0.4, 0.8), ("the", 0.8, 1.2), ("'90s.", 1.2, 1.6)),
            max_words=5,
            max_chars=100,
        )
        self.assertEqual([c.text for c in strip_punctuation(cues)], ["-5°C in the '90s"])

    def test_leading_apostrophe_word_is_kept(self):
        cues = group_words(
            words(("rock", 0, 0.4), ("'n'", 0.4, 0.8), ("roll.", 0.8, 1.2)),
            max_words=5,
            max_chars=100,
        )
        self.assertEqual([c.text for c in strip_punctuation(cues)], ["rock 'n roll"])

    def test_dropped_word_time_goes_to_previous_word(self):
        cues = [Cue(words(("Hello", 0, 0.4), ("—", 0.4, 1.5)))]
        stripped = strip_punctuation(cues)
        self.assertEqual([c.text for c in stripped], ["Hello"])
        self.assertEqual((stripped[0].start, stripped[0].end), (0, 1.5))


class RemoveFillersTests(unittest.TestCase):
    def setUp(self):
        self.words = read_words(FIXTURES / "fillers.json")

    def test_default_list_ignores_case_and_punctuation(self):
        kept = remove_fillers(self.words)
        self.assertEqual([w.text for w in kept], ["So", "we", "won.", "Umbrellas", "help"])

    def test_remaining_times_are_unchanged(self):
        kept = remove_fillers(self.words)
        original = {(w.start, w.end) for w in self.words}
        self.assertTrue(all((w.start, w.end) in original for w in kept))
        self.assertEqual(kept[0].end, 0.3)  # not stretched over the "Um," that followed

    def test_custom_list_replaces_the_default(self):
        kept = remove_fillers(self.words, ["SO"])
        self.assertEqual(kept, self.words[1:])

    def test_existing_sentence_end_is_not_doubled(self):
        words = [Word("Yes!", 0.0, 0.4), Word("uh.", 0.5, 0.7)]
        self.assertEqual(remove_fillers(words), words[:1])

    def test_leading_filler_with_end_mark(self):
        words = [Word("Um.", 0.0, 0.4), Word("Yes", 0.5, 0.7)]
        self.assertEqual(remove_fillers(words), words[1:])


class MaskProfanityTests(unittest.TestCase):
    def mask(self, text, *extra):
        cues = group_words(words((text, 0, 1)))
        return mask_profanity(cues, *extra)[0].text

    def test_middle_letters_keeping_case_and_punctuation(self):
        self.assertEqual(self.mask("Shit!"), "S**t!")
        self.assertEqual(self.mask('"FUCKING,'), '"F*****G,')
        self.assertEqual(self.mask("'shit'"), "'s**t'")

    def test_whole_words_only(self):
        self.assertEqual(self.mask("Shitake"), "Shitake")
        self.assertEqual(self.mask("Scunthorpe"), "Scunthorpe")

    def test_hyphenated_parts_and_possessives(self):
        self.assertEqual(self.mask("bullshit-free"), "b******t-free")
        self.assertEqual(self.mask("shit's"), "s**t's")

    def test_custom_list_replaces_the_default(self):
        self.assertEqual(self.mask("heck", ["HECK"]), "h**k")
        self.assertEqual(self.mask("shit", ["heck"]), "shit")
        self.assertEqual(self.mask("ox", ["ox"]), "o*")

    def test_timings_are_unchanged(self):
        cues = group_words(words(("oh", 0, 0.5), ("shit", 0.5, 1.25)))
        masked = mask_profanity(cues)
        self.assertEqual(
            [(w.start, w.end) for w in masked[0].words], [(0, 0.5), (0.5, 1.25)]
        )


class OrphanTests(unittest.TestCase):
    def test_four_word_sentence_splits_two_and_two(self):
        ws = words(("We", 0, 0.2), ("ship", 0.2, 0.5), ("it", 0.5, 0.6), ("today.", 0.6, 1.0))
        self.assertEqual([c.text for c in group_words(ws, max_chars=100)], ["We ship", "it today."])

    def test_can_be_turned_off(self):
        ws = words(("We", 0, 0.2), ("ship", 0.2, 0.5), ("it", 0.5, 0.6), ("today.", 0.6, 1.0))
        cues = group_words(ws, max_chars=100, avoid_orphans=False)
        self.assertEqual([c.text for c in cues], ["We ship it", "today."])

    def test_last_word_of_the_input_counts_as_a_sentence_end(self):
        ws = words(("and", 0, 0.2), ("so", 0.2, 0.4), ("we", 0.4, 0.6), ("go", 0.6, 0.9))
        self.assertEqual([c.text for c in group_words(ws, max_chars=100)], ["and so", "we go"])

    def test_lone_word_mid_sentence_is_left_alone(self):
        ws = words(
            ("one", 0, 0.1), ("two", 0.1, 0.2), ("three", 0.2, 0.3),
            ("four", 0.3, 0.4),
            ("five", 2.0, 2.5),
        )
        # "four" is alone because of the silence after it, not a sentence end.
        cues = group_words(ws, max_chars=100)
        self.assertEqual([c.text for c in cues], ["one two three", "four", "five"])

    def test_not_when_the_new_cue_would_exceed_max_chars(self):
        ws = words(("a", 0, 0.1), ("b", 0.1, 0.2), ("extraordinary", 0.2, 0.6), ("end.", 0.6, 0.9))
        # "a b extraordinary" is 17 characters; "extraordinary end." would be 18.
        cues = group_words(ws, max_words=3, max_chars=17)
        self.assertEqual([c.text for c in cues], ["a b extraordinary", "end."])

    def test_not_across_a_silence(self):
        ws = words(("We", 0, 0.2), ("ship", 0.2, 0.5), ("it", 0.5, 0.6), ("today.", 2.0, 2.4))
        cues = group_words(ws, max_chars=100, max_gap=0.6)
        self.assertEqual([c.text for c in cues], ["We ship it", "today."])

    def test_not_when_the_lone_word_is_its_own_sentence(self):
        ws = words(("We", 0, 0.2), ("shipped", 0.2, 0.5), ("it.", 0.5, 0.6), ("Yes!", 0.7, 1.0))
        cues = group_words(ws, max_chars=100)
        self.assertEqual([c.text for c in cues], ["We shipped it.", "Yes!"])

    def test_not_when_the_cue_before_would_keep_one_word(self):
        ws = words(("Go", 0, 0.2), ("now", 0.2, 0.4), ("please.", 0.4, 0.8))
        cues = group_words(ws, max_words=2, max_chars=100)
        self.assertEqual([c.text for c in cues], ["Go now", "please."])

    def test_rebalanced_sentence_no_longer_needs_min_duration(self):
        ws = words(("one", 0.0, 0.3), ("two", 0.3, 0.6), ("three", 0.6, 0.9), ("four.", 1.0, 1.1))
        cues = group_words(ws, max_words=3, max_chars=100, min_duration=0.3)
        self.assertEqual([c.text for c in cues], ["one two", "three four."])
        self.assertEqual(cues[1].end, 1.1)


class MinDurationTests(unittest.TestCase):
    def test_off_by_default_in_the_api(self):
        ws = words(("Go.", 0.0, 0.1), ("Now", 0.1, 0.5))
        cues = group_words(ws, max_words=3, max_chars=100)
        self.assertEqual([(c.text, c.end) for c in cues], [("Go.", 0.1), ("Now", 0.5)])

    def test_short_cue_merges_into_the_previous_one(self):
        ws = words(("I", 0.0, 0.4), ("agree.", 0.4, 0.9), ("Yes", 1.0, 1.1))
        plain = group_words(ws, max_words=3, max_chars=100)
        self.assertEqual([c.text for c in plain], ["I agree.", "Yes"])
        cues = group_words(ws, max_words=3, max_chars=100, min_duration=0.3)
        self.assertEqual([c.text for c in cues], ["I agree. Yes"])

    def test_short_cue_merges_into_the_next_one(self):
        ws = words(("Go.", 0.0, 0.1), ("we", 0.2, 0.5), ("win", 0.5, 0.9))
        plain = group_words(ws, max_words=3, max_chars=100)
        self.assertEqual([c.text for c in plain], ["Go.", "we win"])
        cues = group_words(ws, max_words=3, max_chars=100, min_duration=0.3)
        self.assertEqual([c.text for c in cues], ["Go. we win"])

    def test_merged_cue_that_is_still_short_keeps_merging(self):
        ws = words(("Go.", 0.0, 0.1), ("Now.", 0.1, 0.2), ("Run", 0.2, 0.6))
        self.assertEqual(len(group_words(ws, max_words=3, max_chars=100)), 3)
        cues = group_words(ws, max_words=3, max_chars=100, min_duration=0.3)
        self.assertEqual([c.text for c in cues], ["Go. Now. Run"])

    def test_cue_that_cannot_merge_is_held_until_the_next_cue(self):
        ws = words(
            ("one", 0.0, 0.3), ("two", 0.3, 0.6), ("three", 0.6, 0.9),
            ("four.", 1.0, 1.1),
            ("five", 1.2, 1.4), ("six", 1.4, 1.6), ("seven", 1.6, 1.9),
        )
        cues = group_words(
            ws, max_words=3, max_chars=100, min_duration=0.3, avoid_orphans=False
        )
        self.assertEqual([c.text for c in cues], ["one two three", "four.", "five six seven"])
        self.assertEqual(cues[1].end, 1.2)  # held until "five" starts, no overlap
        self.assertEqual(cues[2].start, 1.2)

    def test_merging_never_bridges_a_long_silence(self):
        ws = words(("well", 0.0, 0.1), ("then", 1.5, 2.0))
        cues = group_words(ws, max_words=3, max_chars=100, max_gap=0.6, min_duration=0.3)
        self.assertEqual([c.text for c in cues], ["well", "then"])
        self.assertAlmostEqual(cues[0].end, 0.3)  # extended only up to min_duration

    def test_last_cue_is_extended(self):
        ws = words(("Okay", 0.0, 0.6), ("bye.", 2.0, 2.1))
        cues = group_words(ws, max_words=3, max_chars=100, min_duration=0.3)
        self.assertEqual([c.text for c in cues], ["Okay", "bye."])
        self.assertAlmostEqual(cues[1].end, 2.3)

    def test_max_chars_limits_merging(self):
        ws = words(("Go.", 0.0, 0.1), ("onwards", 0.2, 0.9))
        cues = group_words(ws, max_words=3, max_chars=8, min_duration=0.3)
        self.assertEqual([c.text for c in cues], ["Go.", "onwards"])
        self.assertEqual(cues[0].end, 0.2)

    def test_negative_min_duration_is_rejected(self):
        with self.assertRaises(ValueError):
            group_words(words(("a", 0, 1)), min_duration=-1)


class ApplyScriptTests(unittest.TestCase):
    def heard(self, *items):
        return [Word(text, start, end) for text, start, end in items]

    def test_script_spelling_with_asr_timings(self):
        words = self.heard(("hello", 0.0, 0.4), ("jon", 0.5, 0.9))
        result = apply_script(words, "Hello, John!")
        self.assertEqual(result, self.heard(("Hello,", 0.0, 0.4), ("John!", 0.5, 0.9)))

    def test_split_and_merged_words_share_the_replaced_time(self):
        words = self.heard(("use", 0.0, 0.2), ("cap", 0.2, 0.5), ("cut", 0.5, 0.8))
        result = apply_script(words, "Use CapCut")
        self.assertEqual(result, self.heard(("Use", 0.0, 0.2), ("CapCut", 0.2, 0.8)))
        result = apply_script(self.heard(("a", 0.0, 0.2), ("gonna", 0.2, 1.0)), "a going to")
        self.assertEqual([w.text for w in result], ["a", "going", "to"])
        self.assertEqual((result[1].start, result[-1].end), (0.2, 1.0))
        self.assertEqual(result[1].end, result[2].start)

    def test_missed_word_goes_into_the_silence(self):
        words = self.heard(("we", 0.0, 0.3), ("won", 1.0, 1.4))
        result = apply_script(words, "we really won")
        self.assertEqual(result[1], Word("really", 0.3, 1.0))

    def test_missed_word_without_a_gap_shares_a_neighbours_time(self):
        words = self.heard(("we", 0.0, 0.6), ("won", 0.6, 1.0))
        for script in ("we all won", "so we won"):
            result = apply_script(words, script)
            self.assertEqual(" ".join(w.text for w in result), script)
            self.assertEqual((result[0].start, result[-1].end), (0.0, 1.0))
            for first, second in zip(result, result[1:]):
                self.assertEqual(first.end, second.start)

    def test_missed_word_at_the_end(self):
        result = apply_script(self.heard(("we", 0.0, 0.3), ("won", 0.3, 1.0)), "we won big")
        self.assertEqual((result[-1].text, result[-1].end), ("big", 1.0))

    def test_ad_libs_are_kept_and_lone_punctuation_stays_with_its_word(self):
        words = self.heard(("wait", 0.0, 0.3), ("um", 0.3, 0.5), ("what", 0.5, 0.9))
        result = apply_script(words, "Wait \u2014 what?")
        self.assertEqual([w.text for w in result], ["Wait \u2014", "um", "what?"])

    def test_wrong_or_empty_script_is_rejected(self):
        words = self.heard(("hello", 0.0, 0.4))
        with self.assertRaisesRegex(ValueError, "no words in common"):
            apply_script(words, "completely different")
        with self.assertRaisesRegex(ValueError, "no words"):
            apply_script(words, " -- ")


class AlignTests(unittest.TestCase):
    def test_spans_full_duration(self):
        ws = estimate_words("Hello there, how are you today?", 5.0, lead_in=0.5)
        self.assertEqual(ws[0].start, 0.5)
        self.assertAlmostEqual(ws[-1].end, 5.0, places=2)
        for a, b in zip(ws, ws[1:]):
            self.assertLessEqual(a.end, b.start + 1e-6)

    def test_longer_words_get_more_time(self):
        a, b = estimate_words("a extraordinarily", 2.0)
        self.assertGreater(b.end - b.start, a.end - a.start)

    def test_empty_and_invalid(self):
        self.assertEqual(estimate_words("   ", 3), [])
        with self.assertRaises(ValueError):
            estimate_words("hi", 0)


class ShiftTests(unittest.TestCase):
    def test_positive_offset_moves_words_later(self):
        shifted = shift_words(words(("a", 0.0, 0.5), ("b", 0.5, 1.0)), 1.5)
        self.assertEqual([(w.start, w.end) for w in shifted], [(1.5, 2.0), (2.0, 2.5)])

    def test_negative_offset_clamps_at_zero_and_drops_words_before_it(self):
        shifted = shift_words(
            words(("gone", 0.0, 0.4), ("edge", 0.4, 1.0), ("kept", 1.2, 1.6)), -0.5
        )
        self.assertEqual([w.text for w in shifted], ["edge", "kept"])
        self.assertEqual(shifted[0].start, 0.0)
        self.assertAlmostEqual(shifted[0].end, 0.5)
        self.assertAlmostEqual(shifted[1].start, 0.7)

    def test_zero_offset_keeps_every_word(self):
        ws = words(("a", 0.0, 0.0), ("b", 0.0, 0.3))
        self.assertEqual(shift_words(ws, 0), ws)


class SubtitleInputTests(unittest.TestCase):
    EXPECTED = ["Hello", "there,", "friend.", "Fish", "&", "chips!"]

    def test_srt_words_spread_across_each_cue(self):
        ws = read_words(FIXTURES / "sample.srt")
        self.assertEqual([w.text for w in ws], self.EXPECTED)
        self.assertEqual(ws[0].start, 0.5)
        self.assertEqual(ws[2].end, 2.0)
        self.assertEqual(ws[3].start, 3.0)
        self.assertEqual(ws[5].end, 4.25)
        # Same weighting as the script estimator: longer words get more time.
        self.assertGreater(ws[0].end - ws[0].start, ws[4].end - ws[4].start)

    def test_vtt_matches_srt(self):
        self.assertEqual(read_words(FIXTURES / "sample.vtt"), read_words(FIXTURES / "sample.srt"))

    def test_vtt_detected_by_header_without_extension(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "captions.txt"
            path.write_text((FIXTURES / "sample.vtt").read_text(encoding="utf-8"), encoding="utf-8")
            self.assertEqual([w.text for w in read_words(path)], self.EXPECTED)

    def test_zero_length_cue_keeps_its_words(self):
        ws = parse_subtitles("1\n00:00:01,000 --> 00:00:01,000\nquick one\n")
        self.assertEqual(ws, [Word("quick", 1.0, 1.0), Word("one", 1.0, 1.0)])

    def test_cue_ending_before_it_starts_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.srt"
            path.write_text("1\n00:00:02,000 --> 00:00:01,000\nbackwards\n", encoding="utf-8")
            with self.assertRaises(InputFormatError):
                read_words(path)

    def test_empty_file_has_no_words(self):
        self.assertEqual(parse_subtitles("WEBVTT\n"), [])


class TwoLineTests(unittest.TestCase):
    SENTENCE = "This sentence is long enough to wrap onto two lines"

    def cue(self, text=SENTENCE):
        tokens = text.split()
        return group_words(
            words(*[(t, i, i + 1) for i, t in enumerate(tokens)]),
            max_words=len(tokens),
            max_chars=100,
        )

    def test_balanced_split(self):
        texts = self.SENTENCE.split()
        lines = split_lines(texts, max_lines=2, max_chars=42)
        top, bottom = (" ".join(texts[i] for i in line) for line in lines)
        self.assertEqual((top, bottom), ("This sentence is long enough", "to wrap onto two lines"))

    def test_short_cue_stays_on_one_line(self):
        # 21 characters is exactly half of 42: not over it, so no break.
        texts = "Short and sweet, okay".split()
        self.assertEqual(len(" ".join(texts)), 21)
        self.assertEqual(split_lines(texts, max_lines=2, max_chars=42), [[0, 1, 2, 3]])

    def test_top_line_is_the_shorter_one_on_a_tie(self):
        lines = split_lines(["aaaa", "bb", "cccc"], max_lines=2, max_chars=10)
        self.assertEqual(lines, [[0], [1, 2]])

    def test_single_word_and_one_line_presets_never_break(self):
        self.assertEqual(split_lines(["Supercalifragilistic"], 2, 10), [[0]])
        self.assertEqual(split_lines(["a", "long", "cue", "here"], 1, 4), [[0, 1, 2, 3]])

    def test_youtube_srt_and_vtt_use_a_newline(self):
        yt = get_preset("youtube")
        self.assertEqual(yt.max_lines, 2)
        expected = "This sentence is long enough\nto wrap onto two lines\n"
        self.assertIn(expected, to_srt(self.cue(), yt))
        self.assertIn(expected, to_vtt(self.cue(), yt))

    def test_youtube_ass_uses_backslash_n_in_every_highlight_event(self):
        out = to_ass(self.cue(), get_preset("youtube", highlight_color="FFE000"))
        dialogues = [ln for ln in out.splitlines() if ln.startswith("Dialogue:")]
        self.assertEqual(len(dialogues), 10)
        for line in dialogues:
            self.assertEqual(line.count("\\N"), 1)
        self.assertIn("{\\c&H0000E0FF}This{\\r} sentence is long enough\\Nto wrap", dialogues[0])

    def test_youtube_ass_without_highlight(self):
        out = to_ass(self.cue(), get_preset("youtube"), highlight=False)
        dialogues = [ln for ln in out.splitlines() if ln.startswith("Dialogue:")]
        self.assertEqual(len(dialogues), 1)
        self.assertTrue(
            dialogues[0].endswith("This sentence is long enough\\Nto wrap onto two lines")
        )

    def test_shorts_preset_keeps_one_line(self):
        self.assertNotIn("enough\nto", to_srt(self.cue(), get_preset("shorts")))

    def test_max_lines_is_validated(self):
        with self.assertRaises(ValueError):
            get_preset("shorts", max_lines=3)


class WriterTests(unittest.TestCase):
    def setUp(self):
        self.cues = group_words(
            words(("hi", 0, 0.5), ("there", 0.5, 1.25), ("friend", 61.0, 3725.5)),
            max_words=2,
        )

    def test_srt(self):
        out = to_srt(self.cues)
        self.assertIn("1\n00:00:00,000 --> 00:00:01,250\nhi there\n", out)
        self.assertIn("2\n00:01:01,000 --> 01:02:05,500\nfriend\n", out)

    def test_srt_uppercase_preset(self):
        self.assertIn("HI THERE", to_srt(self.cues, get_preset("shorts")))

    def test_vtt(self):
        out = to_vtt(self.cues)
        self.assertTrue(out.startswith("WEBVTT\n\n"))
        self.assertIn("00:00:00.000 --> 00:00:01.250\nhi there", out)

    def test_ass_highlight_events(self):
        out = to_ass(self.cues, get_preset("shorts"))
        self.assertIn("PlayResY: 1920", out)
        dialogues = [ln for ln in out.splitlines() if ln.startswith("Dialogue:")]
        self.assertEqual(len(dialogues), 3)  # one per word
        self.assertIn("0:00:00.00,0:00:00.50", dialogues[0])
        self.assertIn("{\\c&H0000E0FF}HI{\\r} THERE", dialogues[0])

    def test_ass_no_highlight(self):
        out = to_ass(self.cues, get_preset("shorts"), highlight=False)
        dialogues = [ln for ln in out.splitlines() if ln.startswith("Dialogue:")]
        self.assertEqual(len(dialogues), 2)

    def test_ass_escapes_braces(self):
        out = to_ass(group_words(words(("{x}", 0, 1))), get_preset("youtube"))
        self.assertIn("\\{x\\}", out)

    def test_unknown_preset(self):
        with self.assertRaises(ValueError):
            get_preset("nope")

    def test_json_shape(self):
        data = json.loads(to_json(self.cues))
        self.assertEqual(
            data[0],
            {
                "start": 0,
                "end": 1.25,
                "text": "hi there",
                "words": [
                    {"text": "hi", "start": 0, "end": 0.5},
                    {"text": "there", "start": 0.5, "end": 1.25},
                ],
            },
        )
        self.assertEqual(data[1]["start"], 61.0)
        self.assertEqual(data[1]["end"], 3725.5)
        self.assertEqual(len(data), 2)

    def test_json_rounds_to_milliseconds(self):
        data = json.loads(to_json(group_words(words(("a", 0.12345, 0.98765)))))
        self.assertEqual((data[0]["start"], data[0]["end"]), (0.123, 0.988))
        self.assertEqual(data[0]["words"][0]["start"], 0.123)

    def test_json_follows_preset_casing_without_line_breaks(self):
        cue = group_words(
            words(("Never", 0, 0.4), ("gonna", 0.4, 0.8), ("stop", 0.8, 1.2), ("now", 1.2, 1.5)),
            max_words=4,
            max_chars=60,
        )
        data = json.loads(to_json(cue, get_preset("shorts", max_chars=10, max_lines=2)))
        self.assertEqual(data[0]["text"], "NEVER GONNA STOP NOW")
        self.assertEqual([w["text"] for w in data[0]["words"]], ["NEVER", "GONNA", "STOP", "NOW"])
        kept = json.loads(to_json(cue, get_preset("shorts", uppercase=False)))
        self.assertEqual(kept[0]["text"], "Never gonna stop now")

    def test_json_keeps_non_ascii_text(self):
        out = to_json(group_words(words(("café", 0, 0.5))))
        self.assertIn('"café"', out)
        self.assertTrue(out.endswith("]\n"))

    def test_json_empty(self):
        self.assertEqual(json.loads(to_json([])), [])


class PopAnimationTests(unittest.TestCase):
    def setUp(self):
        self.cues = group_words(
            words(("hi", 0, 0.5), ("there", 0.5, 0.55), ("friend", 0.55, 1.0)),
            max_words=3,
        )

    def dialogues(self, preset, **kwargs):
        out = to_ass(self.cues, preset, **kwargs)
        return [ln for ln in out.splitlines() if ln.startswith("Dialogue:")]

    def test_shorts_pops_the_active_word(self):
        self.assertEqual(get_preset("shorts").animation, "pop")
        first = self.dialogues(get_preset("shorts"))[0]
        self.assertTrue(
            first.endswith(
                "{\\t(0,80,\\fscx115\\fscy115)\\t(80,160,\\fscx100\\fscy100)}"
                "{\\c&H0000E0FF}HI{\\r} THERE FRIEND"
            ),
            first,
        )

    def test_short_word_squeezes_the_pop_into_its_event(self):
        second = self.dialogues(get_preset("shorts"))[1]
        self.assertIn("\\t(0,25,\\fscx115\\fscy115)\\t(25,50,\\fscx100\\fscy100)", second)

    def test_only_the_active_word_is_scaled(self):
        for line in self.dialogues(get_preset("shorts")):
            self.assertEqual(line.count("\\fscx115"), 1)
            self.assertEqual(line.count("{\\r}"), 1)

    def test_other_presets_do_not_pop(self):
        for name in ("reels-lower", "youtube"):
            self.assertEqual(get_preset(name).animation, "none")
        out = to_ass(self.cues, get_preset("reels-lower"))
        self.assertNotIn("\\fscx", out)
        self.assertIn("{\\c&H0000E0FF}HI{\\r} THERE", out)

    def test_pop_without_a_highlight_colour_still_animates_each_word(self):
        # youtube highlights in the text colour, so normally it writes one event per cue.
        lines = self.dialogues(get_preset("youtube", animation="pop"))
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].endswith("\\fscx100\\fscy100)}hi{\\r} there friend"), lines[0])
        self.assertNotIn("\\c&H", lines[0])

    def test_no_highlight_turns_the_pop_off(self):
        lines = self.dialogues(get_preset("shorts"), highlight=False)
        self.assertEqual(len(lines), 1)
        self.assertNotIn("\\t(", lines[0])

    def test_animation_is_validated(self):
        with self.assertRaises(ValueError):
            get_preset("shorts", animation="bounce")

    def test_cli_animate_option(self):
        src = str(FIXTURES / "whisper.json")
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "out.ass"
            self.assertEqual(main(["convert", src, "-o", str(dest)]), 0)
            self.assertIn("\\fscx115", dest.read_text())
            self.assertEqual(main(["convert", src, "-o", str(dest), "--animate", "none"]), 0)
            self.assertNotIn("\\fscx", dest.read_text())
            args = ["convert", src, "-o", str(dest), "--preset", "reels-lower", "--animate", "pop"]
            self.assertEqual(main(args), 0)
            self.assertIn("\\fscx115", dest.read_text())


class BoxStyleTests(unittest.TestCase):
    def setUp(self):
        self.cues = group_words(words(("hi", 0, 0.5), ("there", 0.5, 1.0)), max_words=3)

    def style(self, preset):
        out = to_ass(self.cues, preset)
        return next(ln for ln in out.splitlines() if ln.startswith("Style: ")).split(",")

    def test_presets_keep_the_outline_by_default(self):
        for name in ("shorts", "reels-lower", "youtube"):
            preset = get_preset(name)
            self.assertFalse(preset.box)
            fields = self.style(preset)
            self.assertEqual(fields[15], "1")  # BorderStyle
            self.assertEqual(fields[5], "&H00000000")  # OutlineColour: opaque black

    def test_box_uses_border_style_3_with_a_translucent_colour(self):
        fields = self.style(get_preset("shorts", box=True))
        self.assertEqual(fields[15], "3")
        # 60 % opacity -> alpha 0x66 (102 of 255 transparent).
        self.assertEqual(fields[5], "&H66000000")
        self.assertEqual(fields[16], "6")  # the outline width pads the box

    def test_box_colour_and_opacity(self):
        fields = self.style(get_preset("shorts", box=True, box_color="#1E90FF", box_opacity=100))
        self.assertEqual(fields[5], "&H00FF901E")
        fields = self.style(get_preset("shorts", box=True, box_opacity=0))
        self.assertEqual(fields[5], "&HFF000000")

    def test_box_keeps_the_highlight_events(self):
        out = to_ass(self.cues, get_preset("reels-lower", box=True))
        self.assertIn("{\\c&H0000E0FF}HI{\\r} THERE", out)

    def test_box_opacity_is_validated(self):
        for bad in (-1, 101):
            with self.assertRaises(ValueError):
                get_preset("shorts", box=True, box_opacity=bad)

    def test_bad_box_colour_is_an_error(self):
        with self.assertRaises(ValueError):
            to_ass(self.cues, get_preset("shorts", box=True, box_color="black"))

    def test_cli_box_options(self):
        src = str(FIXTURES / "whisper.json")
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "out.ass"
            args = ["convert", src, "-o", str(dest), "--box"]
            self.assertEqual(main(args), 0)
            self.assertIn(",&H66000000,&H80000000,-1,0,0,0,100,100,0,0,3,", dest.read_text())
            args += ["--box-color", "FFFFFF", "--box-opacity", "80"]
            self.assertEqual(main(args), 0)
            self.assertIn(",&H33FFFFFF,", dest.read_text())
            self.assertEqual(main(["convert", src, "-o", str(dest), "--no-box"]), 0)
            self.assertIn(",0,0,1,", dest.read_text())
            err = io.StringIO()
            with redirect_stderr(err):
                code = main(["convert", src, "-o", str(dest), "--box", "--box-opacity", "150"])
            self.assertEqual(code, 2)
            self.assertIn("box_opacity", err.getvalue())


class EmphasisTests(unittest.TestCase):
    RED = "{\\c&H00303BFF}"
    YELLOW = "{\\c&H0000E0FF}"

    def setUp(self):
        self.cues = group_words(
            words(("Get", 0, 0.3), ("it", 0.3, 0.5), ("FREE!", 0.5, 1.0)), max_words=3
        )

    def events(self, preset, **kwargs):
        out = to_ass(self.cues, preset, **kwargs)
        return [ln.split(",", 9)[9] for ln in out.splitlines() if ln.startswith("Dialogue:")]

    def test_matching_ignores_case_and_punctuation(self):
        preset = get_preset("reels-lower", emphasis_words=["free"])
        texts = self.events(preset)
        self.assertEqual(texts[0], self.YELLOW + "GET{\\r} IT " + self.RED + "FREE!{\\r}")
        # The spoken word takes the highlight colour, even when it is emphasised.
        self.assertEqual(texts[2], "GET IT " + self.YELLOW + "FREE!{\\r}")

    def test_emphasised_words_stay_upper_case_in_sentence_case_presets(self):
        preset = get_preset("youtube", emphasis_words=["get"], emphasis_color="00FF00")
        self.assertEqual(self.events(preset), ["{\\c&H0000FF00}GET{\\r} it FREE!"])

    def test_no_highlight_keeps_the_emphasis(self):
        preset = get_preset("shorts", emphasis_words=["it"])
        self.assertEqual(
            self.events(preset, highlight=False), ["GET " + self.RED + "IT{\\r} FREE!"]
        )

    def test_pop_without_highlight_colour_keeps_the_emphasis_on_the_active_word(self):
        preset = get_preset("youtube", animation="pop", emphasis_words=["it"])
        active = self.events(preset)[1]
        self.assertIn(")}" + self.RED + "IT{\\r}", active)

    def test_no_emphasis_words_leaves_output_unchanged(self):
        self.assertEqual(
            to_ass(self.cues, get_preset("shorts")),
            to_ass(self.cues, get_preset("shorts", emphasis_words=[" ", ""])),
        )

    def test_emphasis_only_affects_ass(self):
        preset = get_preset("youtube", emphasis_words=["get"])
        self.assertIn("Get it FREE!", to_srt(self.cues, preset))

    def test_preset_stores_a_tuple_and_rejects_a_string(self):
        self.assertEqual(get_preset("shorts", emphasis_words=["a", " b "]).emphasis_words,
                         ("a", "b"))
        with self.assertRaises(ValueError):
            get_preset("shorts", emphasis_words="free")

    def test_bad_emphasis_colour_is_an_error(self):
        with self.assertRaises(ValueError):
            to_ass(self.cues, get_preset("shorts", emphasis_words=["it"], emphasis_color="red"))

    def test_cli_emphasize_options(self):
        src = str(FIXTURES / "whisper.json")
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "out.ass"
            args = ["convert", src, "-o", str(dest), "--preset", "youtube"]
            self.assertEqual(main(args + ["--emphasize", "pop,Time", "--emphasize", "welcome"]), 0)
            out = dest.read_text()
            self.assertIn(
                "Captions that {\\c&H00303BFF}POP,{\\r}\\None word at a "
                "{\\c&H00303BFF}TIME.{\\r}",
                out,
            )
            self.assertIn("{\\c&H00303BFF}WELCOME{\\r} to", out)
            file_args = ["--emphasize-file", str(FIXTURES / "emphasis.txt")]
            self.assertEqual(main(args + file_args + ["--emphasis-color", "00FF00"]), 0)
            out = dest.read_text()
            self.assertIn("{\\c&H0000FF00}CAPTION-FORGE.{\\r}", out)
            self.assertIn("{\\c&H0000FF00}POP,{\\r}", out)
            self.assertNotIn("WORDS", out)  # the comment line is ignored
            err = io.StringIO()
            with redirect_stderr(err):
                code = main(args + ["--emphasize-file", str(Path(tmp) / "missing.txt")])
            self.assertEqual(code, 2)


class PresetFileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "my.json"

    def write(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8")
        return str(self.path)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def convert(self, *argv):
        return self.run_cli("convert", str(FIXTURES / "whisper.json"), "-f", "ass", *argv)

    def test_example_fixture_loads(self):
        loaded = load_presets(FIXTURES / "presets.json")
        self.assertEqual(list(loaded), ["brand", "podcast"])
        self.assertEqual(loaded["brand"].name, "brand")
        self.assertEqual(loaded["brand"].emphasis_words, ("free",))
        self.assertFalse(loaded["podcast"].uppercase)
        preset = get_preset("brand", loaded, font_size=50)
        self.assertEqual((preset.font, preset.font_size), ("Montserrat", 50))

    def test_cli_uses_a_preset_from_the_file(self):
        code, out, _ = self.convert(
            "--preset-file", str(FIXTURES / "presets.json"), "--preset", "brand"
        )
        self.assertEqual(code, 0)
        self.assertIn("Style: Default,Montserrat,88,", out)

    def test_flags_override_the_file(self):
        path = self.write({"one": {"font": "Impact"}})
        _, out, _ = self.convert("--preset-file", path, "--font", "Verdana")
        self.assertIn("Style: Default,Verdana,", out)

    def test_single_preset_needs_no_name_and_built_ins_still_work(self):
        path = self.write({"one": {"font": "Impact"}})
        _, out, _ = self.convert("--preset-file", path)
        self.assertIn("Style: Default,Impact,", out)
        code, out, _ = self.convert("--preset-file", path, "--preset", "youtube")
        self.assertEqual(code, 0)
        self.assertIn("PlayResX: 1920", out)

    def test_file_preset_replaces_a_built_in_one(self):
        path = self.write({"shorts": {"font": "Impact"}})
        _, out, _ = self.convert("--preset-file", path, "--preset", "shorts")
        self.assertIn("Style: Default,Impact,", out)

    def test_several_presets_need_a_name(self):
        code, _, err = self.convert("--preset-file", str(FIXTURES / "presets.json"))
        self.assertEqual(code, 2)
        self.assertIn("pick one with --preset (brand, podcast)", err)

    def test_unknown_preset_name(self):
        code, _, err = self.convert("--preset", "nope")
        self.assertEqual(code, 2)
        self.assertIn("unknown preset 'nope'", err)

    def test_presets_command_lists_file_presets(self):
        code, out, _ = self.run_cli("presets", "--preset-file", str(FIXTURES / "presets.json"))
        self.assertEqual(code, 0)
        for name in ("shorts", "youtube", "brand", "podcast"):
            self.assertIn(name, out)

    def test_invalid_style_flags_do_not_write_captions(self):
        for flag, value in [
            ("--highlight-color", "zzzzzz"), ("--box-color", "##112233"),
            ("--emphasis-color", "12345"), ("--font-size", "0"), ("--font-size", "-5"),
            ("--max-gap", "-1"), ("--max-gap", "nan"), ("--max-gap", "inf"),
        ]:
            with self.subTest(flag=flag, value=value):
                code, out, err = self.convert(flag, value)
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertIn(flag[2:], err.replace("_", "-"))

    def test_invalid_preset_styles_name_the_setting(self):
        for key, value in [
            ("primary_color", "12345G"), ("highlight_color", "#12345"),
            ("outline_color", "##FFFFFF"), ("box_color", "00000Z"),
            ("emphasis_color", "1234567"), ("font_size", -1), ("width", 0),
            ("height", -1), ("outline", -1), ("shadow", -1), ("margin_v", -1),
        ]:
            with self.subTest(key=key):
                path = self.write({"brand": {key: value}})
                code, out, err = self.convert("--preset-file", path)
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertIn(key, err)

    def test_zero_gap_and_padding_and_mixed_case_colour(self):
        path = self.write({"brand": {"outline": 0, "shadow": 0, "margin_v": 0}})
        code, out, err = self.convert(
            "--preset-file", path, "--max-gap", "0", "--highlight-color", "#aAbB01",
        )
        self.assertEqual(code, 0, err)
        self.assertIn("&H0001BBAA", out)

    def test_bad_files_give_clear_errors(self):
        cases = [
            ({"a": {"fnt": "x"}}, "unknown key 'fnt'"),
            ({"a": {"name": "b"}}, "unknown key 'name'"),
            ({"a": {"font_size": "big"}}, "'font_size' must be a whole number"),
            ({"a": {"outline": True}}, "'outline' must be a whole number"),
            ({"a": {"bold": 1}}, "'bold' must be true or false"),
            ({"a": {"emphasis_words": "free"}}, "must be a list of strings"),
            ({"a": {"max_lines": 3}}, "max_lines must be 1 or 2"),
            ({"a": []}, "must be an object of settings"),
            ([], "must be an object of preset names"),
            ({}, "must be an object of preset names"),
        ]
        for data, message in cases:
            with self.subTest(data=data):
                code, _, err = self.run_cli("presets", "--preset-file", self.write(data))
                self.assertEqual(code, 2)
                self.assertIn(message, err)

    def test_invalid_json_and_missing_file(self):
        self.path.write_text("{oops", encoding="utf-8")
        code, _, err = self.convert("--preset-file", str(self.path))
        self.assertEqual(code, 2)
        self.assertIn("is not valid JSON", err)
        code, _, err = self.convert("--preset-file", str(self.path) + ".missing")
        self.assertEqual(code, 2)
        self.assertIn("caption-forge: error:", err)


class CliTests(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_convert_to_stdout(self):
        code, out, _ = self.run_cli("convert", str(FIXTURES / "whisper.json"), "-f", "srt")
        self.assertEqual(code, 0)
        self.assertIn("WELCOME TO", out)

    def test_format_from_extension(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "out.ass"
            code, _, _ = self.run_cli("convert", str(FIXTURES / "whisper.json"), "-o", str(dest))
            self.assertEqual(code, 0)
            self.assertTrue(dest.read_text().startswith("[Script Info]"))

    def test_json_format_flag(self):
        code, out, _ = self.run_cli(
            "convert", str(FIXTURES / "whisper.json"), "-f", "json", "--case", "keep"
        )
        self.assertEqual(code, 0)
        data = json.loads(out)
        source = read_words(FIXTURES / "whisper.json")
        self.assertEqual(
            [w["text"] for cue in data for w in cue["words"]], [w.text for w in source]
        )
        for cue in data:
            self.assertEqual(cue["text"], " ".join(w["text"] for w in cue["words"]))
            self.assertEqual(cue["start"], cue["words"][0]["start"])
            self.assertEqual(cue["end"], cue["words"][-1]["end"])

    def test_json_format_from_extension(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "out.json"
            code, _, _ = self.run_cli("convert", str(FIXTURES / "whisper.json"), "-o", str(dest))
            self.assertEqual(code, 0)
            self.assertIsInstance(json.loads(dest.read_text(encoding="utf-8")), list)

    def test_script_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "s.txt"
            src.write_text("This is a short test script.")
            code, out, _ = self.run_cli(
                "script", str(src), "-d", "3", "-f", "vtt", "--case", "keep"
            )
            self.assertEqual(code, 0)
            self.assertIn("This is a", out)

    def test_offset_shifts_the_output(self):
        code, plain, _ = self.run_cli("convert", str(FIXTURES / "whisper.json"), "-f", "srt")
        self.assertEqual(code, 0)
        code, shifted, _ = self.run_cli(
            "convert", str(FIXTURES / "whisper.json"), "-f", "srt", "--offset", "2"
        )
        self.assertEqual(code, 0)
        self.assertNotEqual(plain, shifted)
        self.assertIn("00:00:02,", shifted.split("\n")[1])

    def test_offset_must_be_finite(self):
        for value in ("inf", "-inf", "nan"):
            with self.assertRaises(SystemExit) as caught, redirect_stderr(io.StringIO()) as err:
                main(["convert", str(FIXTURES / "whisper.json"), f"--offset={value}"])
            self.assertEqual(caught.exception.code, 2)
            self.assertIn("finite", err.getvalue())

    def test_huge_offset_is_an_error_not_a_traceback(self):
        code, _, err = self.run_cli(
            "convert", str(FIXTURES / "whisper.json"), "-f", "srt", "--offset", "1e308"
        )
        self.assertEqual(code, 2)
        self.assertIn("caption-forge: error:", err)

    def test_offset_that_removes_every_word_is_an_error(self):
        code, _, err = self.run_cli(
            "convert", str(FIXTURES / "whisper.json"), "--offset", "-9999"
        )
        self.assertEqual(code, 1)
        self.assertIn("--offset", err)

    def test_convert_restyles_an_srt(self):
        code, out, _ = self.run_cli("convert", str(FIXTURES / "sample.srt"), "-f", "vtt")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("WEBVTT"))
        self.assertIn("FISH & CHIPS!", out)

    def test_min_duration_option(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "words.json"
            path.write_text(
                json.dumps(
                    [
                        {"word": "Stop.", "start": 0.0, "end": 0.1},
                        {"word": "Then", "start": 2.0, "end": 2.5},
                    ]
                ),
                encoding="utf-8",
            )
            code, out, _ = self.run_cli("convert", str(path), "-f", "srt")
            self.assertEqual(code, 0)
            self.assertIn("00:00:00,000 --> 00:00:00,300", out)
            code, out, _ = self.run_cli("convert", str(path), "-f", "srt", "--min-duration", "0")
            self.assertIn("00:00:00,000 --> 00:00:00,100", out)
            code, _, err = self.run_cli("convert", str(path), "--min-duration", "-1")
            self.assertEqual(code, 2)
            self.assertIn("min_duration", err)

    def run_cli_stdin(self, text, *argv):
        with mock.patch("sys.stdin", io.StringIO(text)):
            return self.run_cli(*argv)

    def test_convert_reads_json_from_stdin(self):
        fixture = FIXTURES / "whisper.json"
        _, from_file, _ = self.run_cli("convert", str(fixture), "-f", "srt")
        code, from_stdin, _ = self.run_cli_stdin(
            fixture.read_text(encoding="utf-8"), "convert", "-", "-f", "srt"
        )
        self.assertEqual(code, 0)
        self.assertEqual(from_stdin, from_file)

    def test_convert_reads_subtitles_from_stdin(self):
        for name in ("sample.srt", "sample.vtt"):
            fixture = FIXTURES / name
            _, from_file, _ = self.run_cli("convert", str(fixture), "-f", "vtt")
            code, from_stdin, _ = self.run_cli_stdin(
                fixture.read_text(encoding="utf-8"), "convert", "-", "-f", "vtt"
            )
            self.assertEqual(code, 0, name)
            self.assertEqual(from_stdin, from_file, name)

    def test_convert_stdin_writes_output_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "out.srt"
            code, _, _ = self.run_cli_stdin(
                "\ufeff" + (FIXTURES / "whisper.json").read_text(encoding="utf-8"),
                "convert", "-", "-o", str(dest),
            )
            self.assertEqual(code, 0)
            self.assertIn("WELCOME TO", dest.read_text(encoding="utf-8"))

    def test_convert_bad_stdin_names_stdin(self):
        code, _, err = self.run_cli_stdin("{not json", "convert", "-")
        self.assertEqual(code, 2)
        self.assertIn("<stdin>: not valid JSON", err)

    def test_max_lines_option(self):
        args = ("convert", str(FIXTURES / "whisper.json"), "-f", "srt", "--preset", "youtube")
        code, two, _ = self.run_cli(*args)
        self.assertEqual(code, 0)
        code, one, _ = self.run_cli(*args, "--max-lines", "1")
        self.assertEqual(code, 0)
        self.assertGreater(two.count("\n"), one.count("\n"))
        self.assertEqual(two.replace("\n", " ").split(), one.replace("\n", " ").split())

    def test_strip_punctuation_option(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "words.json"
            path.write_text(
                json.dumps(
                    [
                        {"word": "Hello,", "start": 0.0, "end": 0.4},
                        {"word": "world.", "start": 0.4, "end": 0.8},
                        {"word": "Again!", "start": 0.8, "end": 1.2},
                    ]
                ),
                encoding="utf-8",
            )
            code, out, _ = self.run_cli(
                "convert", str(path), "-f", "srt", "--case", "keep", "--strip-punctuation"
            )
            self.assertEqual(code, 0)
            # The full stop still breaks the cue, it just is not shown.
            self.assertIn("Hello world\n", out)
            self.assertIn("Again\n", out)
            self.assertNotIn("world.", out)
            code, out, _ = self.run_cli(
                "convert", str(path), "-f", "ass", "--strip-punctuation"
            )
            self.assertEqual(code, 0)
            dialogues = [ln for ln in out.splitlines() if ln.startswith("Dialogue:")]
            self.assertEqual(len(dialogues), 3)  # one highlight event per word
            self.assertIn("{\\c&H0000E0FF}HELLO{\\r} WORLD", dialogues[0])
            self.assertNotIn("WORLD.", out)
            self.assertNotIn("AGAIN!", out)

    def test_remove_fillers_option(self):
        args = ("convert", str(FIXTURES / "fillers.json"), "-f", "srt", "--case", "keep")
        code, out, _ = self.run_cli(*args)
        self.assertEqual(code, 0)
        self.assertIn("Um,", out)
        code, out, _ = self.run_cli(*args, "--remove-fillers")
        self.assertEqual(code, 0)
        self.assertNotIn("Um,", out)
        self.assertNotIn("uh", out)
        self.assertIn("won.\n", out)

    def test_fillers_option_replaces_the_default_list(self):
        args = ("convert", str(FIXTURES / "fillers.json"), "-f", "srt", "--case", "keep")
        code, out, _ = self.run_cli(*args, "--fillers", "so")
        self.assertEqual(code, 0)
        self.assertNotIn("So", out)
        self.assertIn("Um,", out)
        code, _, err = self.run_cli(*args, "--fillers", " , ")
        self.assertEqual(code, 2)
        self.assertIn("--fillers needs at least one word", err)

    def test_only_fillers_is_reported(self):
        code, _, err = self.run_cli_stdin(
            '[{"word": "um", "start": 0, "end": 1}]', "convert", "-", "--remove-fillers"
        )
        self.assertEqual(code, 1)
        self.assertIn("every word was removed as a filler", err)

    def test_mask_profanity_option(self):
        data = (
            '[{"word": "Holy", "start": 0, "end": 0.4},'
            ' {"word": "shit,", "start": 0.4, "end": 0.8},'
            ' {"word": "heck", "start": 0.8, "end": 1.2}]'
        )
        args = ("convert", "-", "-f", "srt", "--case", "keep")
        code, out, _ = self.run_cli_stdin(data, *args)
        self.assertEqual(code, 0)
        self.assertIn("shit,", out)
        code, out, _ = self.run_cli_stdin(data, *args, "--mask-profanity")
        self.assertEqual(code, 0)
        self.assertIn("Holy s**t, heck", out)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mask.txt"
            path.write_text("# mild\nheck\n", encoding="utf-8")
            code, out, _ = self.run_cli_stdin(data, *args, "--mask-file", str(path))
            self.assertEqual(code, 0)
            self.assertIn("Holy s**t, h**k", out)
            code, _, err = self.run_cli_stdin(
                data, *args, "--mask-file", str(path.with_name("missing.txt"))
            )
            self.assertEqual(code, 2)
            self.assertIn("missing.txt", err)

    def test_script_option(self):
        fixtures = Path(__file__).parent / "fixtures"
        args = (
            "convert", str(fixtures / "misheard.json"), "--case", "keep",
            "--script", str(fixtures / "misheard.txt"),
        )
        code, out, _ = self.run_cli(*args)
        self.assertEqual(code, 0)
        self.assertIn("Meet Siobhan.", out)
        self.assertIn("in CapCut.", out)
        self.assertNotIn("shivon", out)
        code, _, err = self.run_cli(*args[:-1], str(fixtures / "missing.txt"))
        self.assertEqual(code, 2)
        self.assertIn("missing.txt", err)

    def test_bad_input_returns_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json")
            code, _, err = self.run_cli("convert", str(bad))
            self.assertEqual(code, 2)
            self.assertIn("not valid JSON", err)


class CJKTests(unittest.TestCase):
    def setUp(self):
        self.words = read_words(FIXTURES / "japanese.json")

    def test_join_rules(self):
        def text(*parts):
            return Cue([Word(p, 0, 1) for p in parts]).text

        self.assertEqual(text("你", "好,", "世界。"), "你好,世界。")
        self.assertEqual(text("2024", "年"), "2024年")
        self.assertEqual(text("使用", "CapCut", "剪辑"), "使用 CapCut 剪辑")
        self.assertEqual(text("CapCut", "。"), "CapCut。")
        self.assertEqual(text("Hello,", "world"), "Hello, world")
        self.assertEqual(text("안녕", "하세요"), "안녕 하세요")

    def test_max_chars_counts_characters_without_spaces(self):
        cues = group_words(self.words, max_words=10, max_chars=7)
        self.assertEqual([c.text for c in cues], ["今日はいい", "天気です。", "散歩しよう！"])

    def test_writers_add_no_spaces(self):
        cues = group_words(self.words, max_words=10, max_chars=18)
        self.assertIn("今日はいい天気です。", to_srt(cues))
        self.assertIn("今日はいい天気です。", to_vtt(cues))
        self.assertEqual(json.loads(to_json(cues))[0]["text"], "今日はいい天気です。")
        ass = to_ass(cues, get_preset("youtube", max_chars=12), highlight=False)
        self.assertIn(",,今日はいい\\N天気です。", ass)
        highlighted = to_ass(cues)
        self.assertIn("今日{\\r}はいい天気です。", highlighted)

    def test_strip_punctuation(self):
        cues = strip_punctuation([Cue(words(("「今日", 0, 1), ("です。」", 1, 2)))])
        self.assertEqual(cues[0].text, "今日です")

    def test_script_is_split_into_characters(self):
        ws = estimate_words("ちょっと「待って」。OK、CapCutで", 6.0)
        self.assertEqual(
            [w.text for w in ws],
            ["ちょっ", "と", "「待っ", "て」。", "OK、", "CapCut", "で"],
        )
        self.assertEqual(ws[-1].end, 6.0)

    def test_subtitle_input(self):
        ws = parse_subtitles("1\n00:00:00,000 --> 00:00:02,000\n你好\n世界\n")
        self.assertEqual([w.text for w in ws], ["你", "好", "世", "界"])
        self.assertEqual(group_words(ws, max_words=10)[0].text, "你好世界")

    def test_apply_script(self):
        fixed = apply_script(self.words, "今日はいい天気だ。散歩しよう！")
        self.assertEqual("".join(w.text for w in fixed), "今日はいい天気だ。散歩しよう！")
        self.assertEqual((fixed[0].start, fixed[-1].end), (0.0, 2.8))


class StatsTests(unittest.TestCase):
    def test_compute_stats(self):
        cues = [
            Cue(words(("a", 0, 1), ("b", 1, 2))),
            Cue(words(("c", 4, 4.5))),
            Cue(words(("d", 5, 6), ("e", 6, 8))),
        ]
        st = compute_stats(cues)
        self.assertEqual((st.words, st.cues, st.duration), (5, 3, 8))
        self.assertEqual(st.words_per_minute, 37.5)
        self.assertEqual(st.longest.text, "d e")
        self.assertEqual(st.shortest.text, "c")
        self.assertEqual(st.gaps, [(2, 2)])

    def test_no_cues(self):
        with self.assertRaises(ValueError):
            compute_stats([])

    def test_cli_stats(self):
        out, err = io.StringIO(), io.StringIO()
        fixture = str(Path(__file__).parent / "fixtures" / "whisper.json")
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["stats", fixture, "--max-words", "2"])
        self.assertEqual(code, 0, err.getvalue())
        text = out.getvalue()
        for label in ("Words", "Cues", "Pace", "Longest", "Shortest", "Gaps over 1 s"):
            self.assertIn(label, text)


class TestUsageGuide(unittest.TestCase):
    ROOT = Path(__file__).parent.parent
    GUIDE = ROOT / "docs" / "usage.md"

    def test_readme_links_guide(self):
        self.assertTrue(self.GUIDE.is_file())
        self.assertIn("docs/usage.md", (self.ROOT / "README.md").read_text())

    def test_guide_covers_topics(self):
        text = self.GUIDE.read_text()
        for topic in ("fontsdir", "CapCut", "Premiere", "DaVinci Resolve", "Blender"):
            self.assertIn(topic, text)

    def test_relative_links_resolve(self):
        import re

        text = self.GUIDE.read_text()
        for target in re.findall(r"\]\((\.\./[^)#]+)", text):
            self.assertTrue((self.GUIDE.parent / target).exists(), target)

    def test_guide_commands_run(self):
        # The caption-forge commands shown in the guide must work as written.
        fixture = str(FIXTURES / "whisper.json")
        with tempfile.TemporaryDirectory() as tmp:
            for extra, name in (
                ([], "captions.ass"),
                (["--font", "Montserrat ExtraBold"], "captions.ass"),
                (["--offset", "-1.5"], "captions.srt"),
                ([], "captions.json"),
            ):
                out = Path(tmp) / name
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    code = main(["convert", fixture, *extra, "-o", str(out)])
                self.assertEqual(code, 0, extra)
                self.assertTrue(out.read_text().strip())


if __name__ == "__main__":
    unittest.main()
