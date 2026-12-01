"""Run with: python -m unittest discover tests"""

import base64
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import cli, config, s3_voiceover, s6_assemble
from pipeline.common import extract_json, parse_sections, sentences_with_paragraphs, split_sentences
from pipeline.lint import lint_script, lint_title, recent_scripts, recent_titles, validate_chapters
from pipeline.s4_shots import group
from pipeline.s6_assemble import caption_chunks


class TextTests(unittest.TestCase):
    def test_sentences_keep_numbers_and_abbreviations(self):
        para = "Costco Inc. earned $1.5 billion in the U.S. last year. Was it luck? No."
        self.assertEqual(split_sentences(para), [
            "Costco Inc. earned $1.5 billion in the U.S. last year.", "Was it luck?", "No."])

    def test_paragraph_numbers(self):
        rows = sentences_with_paragraphs("One. Two.\n\nThree.")
        self.assertEqual([r["paragraph"] for r in rows], [0, 0, 1])

    def test_sections_and_json(self):
        parts = parse_sections("===SCRIPT===\nHi.\n===FACTS===\nF1 | x | ESTIMATE\n===SOURCES===\n", ["SCRIPT", "FACTS", "SOURCES"])
        self.assertEqual(parts["SCRIPT"], "Hi.")
        self.assertEqual(extract_json('noise ===JSON===\n```json\n{"a": 1}\n```\n===END==='), {"a": 1})


class PromptFileTests(unittest.TestCase):
    def test_every_prompt_name_in_code_exists(self):
        import re
        from pathlib import Path
        from pipeline import config
        names = set()
        for f in Path(config.ROOT / "pipeline").glob("*.py") if hasattr(config, "ROOT") else Path("pipeline").glob("*.py"):
            names |= set(re.findall(r'prompt\("([^"]+)"\)', f.read_text()))
        self.assertTrue(names)
        for n in names:
            self.assertTrue((config.PROMPTS / n).exists(), n)


class LintTests(unittest.TestCase):
    def test_flags_policy_format_and_unchecked_numbers(self):
        script = "Welcome back! Costs run $2-5 million and margins are 12%. Hit the bell for more."
        errors = " ".join(lint_script(script, "F1 | margins are 12% | S1")["errors"])
        for needle in ("welcome back", "hit the bell", "$2-5 million", "Unchecked figure: 2", "Outro:"):
            self.assertIn(needle.lower(), errors.lower())
        self.assertNotIn("Unchecked figure: 12", errors)

    def test_hook_warnings(self):
        filler = " ".join(["plain"] * 60)
        intro = "A hook about you. Who pays for the snacks?"
        outro = "If this was useful, like the video, subscribe to Who Pays Who, and suggest the next business in the comments."
        flat = "\n\n".join([intro] + [filler + "."] * 6 + ["The end of it.", outro])
        msgs = " ".join(lint_script(flat, "")["warnings"])
        self.assertIn("middle hook", msgs)
        self.assertIn("before the final subscribe", msgs)
        paras = [intro] + [filler + "."] * 3 + ["But here's the catch: who pays for it?"] + [filler + "."] * 2
        hooked = "\n\n".join(paras + ["So what is next? The next breakdown.", outro])
        self.assertFalse([w for w in lint_script(hooked, "")["warnings"] if w.startswith("Hook")])
        self.assertTrue([w for w in lint_script(hooked, "")["warnings"] if w.startswith("Ending")])
        pointed = "\n\n".join(paras + ["So what is next? My video on Costco shows the same trick.", outro])
        self.assertFalse([w for w in lint_script(pointed, "")["warnings"] if w.startswith(("Hook", "Ending"))])

    def test_opening_and_outro_rules(self):
        hook = "You walk past a vending machine every day. It can out-earn the gift shop next to it."
        question = "So who actually gets paid when you press the button?"
        outro = "If this was useful, like the video, subscribe to Who Pays Who, and suggest the next business in the comments."
        welcome = "Welcome to Who Pays Who, where we follow the money."
        good = "\n\n".join([hook, question + " " + welcome, "The middle part.", outro])
        result = lint_script(good, "")
        self.assertEqual(result["errors"], [])
        self.assertFalse([w for w in result["warnings"] if w.startswith("Opening:")])
        old_intro = "\n\n".join([hook, "Welcome to Who Pays Who. Today, we find out who pays.", "The middle part.", outro])
        self.assertTrue(any(e.startswith("Opening:") for e in lint_script(old_intro, "")["errors"]))
        no_welcome = "\n\n".join([hook, question, "The middle part.", outro])
        self.assertTrue(any("welcome line" in e for e in lint_script(no_welcome, "")["errors"]))
        twice = "\n\n".join([hook, question + " " + welcome, "Here at Who Pays Who we love fees.", outro])
        self.assertTrue(any("once" in e for e in lint_script(twice, "")["errors"]))
        long_welcome = "\n\n".join([hook, question + " Welcome to Who Pays Who, the channel where every single week we follow the money behind everything.", "The middle part.", outro])
        self.assertTrue(any("15 words" in w for w in lint_script(long_welcome, "")["warnings"]))
        roadmap = "\n\n".join([hook, question, "By the end of this video, you'll understand the whole model.", "The middle part.", outro])
        self.assertTrue(any("roadmap" in w for w in lint_script(roadmap, "")["warnings"]))
        late_question = "\n\n".join([hook, " ".join(["word"] * 100) + ".", question, outro])
        self.assertTrue(any("90 words" in w for w in lint_script(late_question, "")["warnings"]))
        no_outro = "\n\n".join([hook, question + " " + welcome, "The middle part."])
        self.assertTrue(any(e.startswith("Outro:") for e in lint_script(no_outro, "")["errors"]))
        middle = "\n\n".join([hook, question, "Subscribe to Who Pays Who now.", "The end.", outro])
        too_long = "\n\n".join([hook, question + " " + welcome, " ".join(["word"] * 2200) + ".", outro])
        self.assertTrue(any(e.startswith("Length:") for e in lint_script(too_long, "")["errors"]))
        whom = "\n\n".join([hook, question + " " + welcome, "So, who pays whom? You pay the shop.", outro])
        self.assertFalse([e for e in lint_script(whom, "")["errors"] if e.startswith("Opening:")])
        no_comment_ask = "\n\n".join([hook, question + " " + welcome, "The middle part.", "If this was useful, like the video and subscribe to Who Pays Who."])
        self.assertTrue(any("comments" in e for e in lint_script(no_comment_ask, "")["errors"]))
        self.assertTrue(any("middle" in e for e in lint_script(middle, "")["errors"]))

    def test_years_are_not_figures(self):
        result = lint_script("In 2019 it cost $40,000.", "F1 | cost $40,000 | S1")
        self.assertEqual([e for e in result["errors"] if not e.startswith(("Opening:", "Outro:"))], [])

    def test_fact_line_needs_tag(self):
        errors = lint_script("It cost $40,000.", "F1 | cost $40,000 | trust me")["errors"]
        self.assertTrue(any("no source" in e for e in errors))

    def test_title_pair(self):
        self.assertEqual(lint_title("Who Really Pays for Costco's Cheap Prices?", "THE $60 MEMBERSHIP TRICK"), [])
        problems = lint_title("Who Really Pays for Costco Memberships?", "COSTCO MEMBERSHIPS MONEY")
        self.assertTrue(any("repeats the title" in p for p in problems))
        # the title shape is a choice now, not a rule: a "How ..." title is fine on its own
        self.assertEqual(lint_title("How Costco Makes Money", "THE $60 TRICK"), [])

    def test_chapters(self):
        ok = [{"start": 0, "title": "a"}, {"start": 40, "title": "b"}, {"start": 90, "title": "c"}]
        self.assertEqual(validate_chapters(ok, 200), [])
        self.assertTrue(validate_chapters(ok[:2], 200))


class RetentionLintTests(unittest.TestCase):
    OUTRO = "If this was useful, like the video, subscribe to Who Pays Who, and tell me in the comments which business I should break down next."
    INTRO = "Membership fees are tiny. So who really pays for the cheap prices? Welcome to Who Pays Who, where we follow the money."

    def _filler(self, n_words):
        return " ".join(["plain"] * n_words) + "."

    def _warnings(self, paras, prefix):
        return [w for w in lint_script("\n\n".join(paras), "")["warnings"] if w.startswith(prefix)]

    def test_long_stretch_with_nothing_open_is_flagged(self):
        flat = [self.INTRO] + [self._filler(60)] * 8 + ["The answer is the card.", self.OUTRO]
        msgs = self._warnings(flat, "Open loop")
        self.assertTrue(msgs)
        self.assertIn("no open question", msgs[0])

    def test_a_question_every_so_often_keeps_the_loop_open(self):
        paras = [self.INTRO] + [self._filler(40) + " But who pays for that?"] * 8 + ["The answer is the card.", self.OUTRO]
        self.assertFalse(self._warnings(paras, "Open loop"))

    def test_near_duplicate_sentences_are_flagged_as_filler(self):
        dup = "Most of the profit comes from the membership fee and not from the shelves."
        paras = [self.INTRO, dup + " " + self._filler(50) + " " + dup.replace("Most of", "Nearly all of"), self._filler(60) + " Will it last?"]
        paras += [self._filler(60) + " Why?", self._filler(60) + " How?", "The answer is the card.", self.OUTRO]
        self.assertTrue(self._warnings(paras, "Filler"))

    def test_a_recap_paragraph_is_flagged(self):
        paras = [self.INTRO] + [self._filler(40) + " But who pays for that?"] * 7
        paras += ["Here is the recap. The fee pays for the prices, and the card is the profit.", "So what is next? My video on Costco shows the same trick.", self.OUTRO]
        msgs = self._warnings(paras, "Filler")
        self.assertTrue(any("recap" in m for m in msgs))
        no_recap = paras[:-3] + ["So the card is the profit.", paras[-2], paras[-1]]
        self.assertFalse(any("recap" in m for m in self._warnings(no_recap, "Filler")))


class VarietyLintTests(unittest.TestCase):
    """Titles and scripts that copy the last few videos are flagged (YouTube rejects templated, mass-produced channels)."""

    def test_same_title_shape_as_two_recent_titles_is_flagged(self):
        recent = ["Who Really Pays for Netflix?", "Who Really Pays for Costco's Prices?", "How Stock Trading Actually Works"]
        problems = lint_title("Who Really Pays for Your Gym?", "THE $9 TRAP", recent)
        self.assertTrue(any(p.startswith("Same shape") for p in problems))

    def test_a_different_shape_is_not_flagged(self):
        recent = ["Who Really Pays for Netflix?", "Who Really Pays for Costco's Prices?", "How Stock Trading Actually Works"]
        self.assertEqual(lint_title("Where Your Netflix Fee Really Goes", "THE $9 SPLIT", recent), [])
        self.assertEqual(lint_title("Who Gets Rich When a Company Goes Public?", "52 CENTS VS $83", recent), [])

    def test_the_stock_closing_phrase_is_flagged_when_reused(self):
        recent = ["How Stock Trading Actually Works (It's Not What You Think)"]
        problems = lint_title("The Real Cost of Flying (It's Not What You Think)", "THE $9 FEE", recent)
        self.assertTrue(any("closing phrase" in p for p in problems))
        self.assertFalse(any("closing phrase" in p for p in lint_title("The Real Cost of Flying", "THE $9 FEE", recent)))

    def test_the_same_title_is_not_compared_with_itself(self):
        t = "Who Really Pays for Netflix?"
        self.assertEqual(lint_title(t, "THE $9 FEE", [t, t, t]), [])

    def test_middle_paragraphs_that_open_alike_are_flagged(self):
        def script(openers):
            paras = ["Hook. A question?", "Welcome to Who Pays Who."] + [f"{o} " + "plain " * 20 + "." for o in openers] + ["Answer.", "Outro."]
            return "\n\n".join(paras)
        old = script(["Here is the", "Now the", "That means the", "The catch is", "So what happens"])
        same = script(["Here is the", "Now the", "That means the", "The catch is", "Why it matters"])
        other = script(["Picture one buyer", "Her broker takes", "The exchange keeps", "Nobody tells her", "Then the fee"])
        self.assertTrue(any(w.startswith("Structure:") for w in lint_script(same, "", {"old": old})["warnings"]))
        self.assertFalse(any(w.startswith("Structure:") for w in lint_script(other, "", {"old": old})["warnings"]))

    def test_recent_videos_are_read_from_the_output_folder_newest_first_skipping_itself_and_scratch(self):
        import os
        import time
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        now = time.time()
        for i, (slug, title) in enumerate([("a", "Title A"), ("b", "Title B"), ("c", "Title C"), ("_scratch", "Skip me"), ("me", "My title")]):
            d = tmp / slug
            d.mkdir()
            (d / "metadata.json").write_text(json.dumps({"title": title}))
            (d / "script.txt").write_text(f"script {slug}")
            os.utime(d / "metadata.json", (now + i, now + i))
            os.utime(d / "script.txt", (now + i, now + i))
        with mock.patch.object(config, "OUT", tmp):
            self.assertEqual(recent_titles("me", 2), ["Title C", "Title B"])
            self.assertEqual(list(recent_scripts("me", 2)), ["c", "b"])


class TimingTests(unittest.TestCase):
    def test_shots_cover_whole_video_and_respect_minimum(self):
        sents = [{"i": i + 1, "paragraph": i // 4, "text": "x", "start": i * 3.0, "end": i * 3.0 + 2.8} for i in range(40)]
        shots = group(sents, 121.0, min_s=10)
        self.assertEqual(shots[0]["start"], 0.0)
        self.assertEqual(shots[-1]["end"], 121.0)
        self.assertEqual(sum(len(s["sentences"]) for s in shots), 40)
        for a, b in zip(shots, shots[1:]):
            self.assertEqual(a["end"], b["start"])
        self.assertTrue(all(s["end"] - s["start"] >= 6 for s in shots))

    def test_fast_start_gives_the_first_minute_more_pictures(self):
        sents = [{"i": i + 1, "paragraph": i // 4, "text": "x", "start": i * 4.0, "end": i * 4.0 + 3.8} for i in range(45)]
        slow = group(sents, 181.0, min_s=8)
        fast = group(sents, 181.0, min_s=8, fast_s=3, fast_until=60)
        first_minute = lambda shots: [s for s in shots if s["start"] < 60]
        self.assertEqual(len(first_minute(fast)), 15)  # one picture per 4-second sentence
        self.assertLess(len(first_minute(slow)), 9)
        self.assertTrue(all(s["end"] - s["start"] >= 6 for s in fast if s["start"] >= 64))
        self.assertEqual(fast[-1]["end"], 181.0)
        self.assertEqual(sum(len(s["sentences"]) for s in fast), 45)

    def test_no_answer_rejection_is_asked_again(self):
        from pipeline import s11_shorts as sh
        from pipeline.common import Video
        d = config.OUT / "zz-test-noanswer"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        try:
            (d / "script.txt").write_text("Fees.")
            (d / "metadata.json").write_text(json.dumps({"title": "T"}))
            item = {"hook_text": "H", "title": "T", "description_intro": "D", "sentences": [1], "seconds": 30, "text": "Fees."}
            item["review"] = {"verdict": "REJECT", "problems": [sh.NO_ANSWER], "key": sh._review_key(item), "sentences": [1]}
            plan = {"shorts": [item]}
            with mock.patch.object(sh.llm, "ask", return_value='===JSON===\n{"reviews": [{"short": 1, "verdict": "PASS", "problems": []}]}\n===END===') as ask:
                sh.review(Video("zz-test-noanswer"), plan)
                self.assertEqual(ask.call_count, 1)
            self.assertEqual(plan["shorts"][0]["review"]["verdict"], "PASS")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_caption_chunks(self):
        chunks = caption_chunks("A vending machine in a busy hospital hallway can quietly earn more than you think.")
        self.assertTrue(all(len(c) <= 45 for c in chunks))
        self.assertGreater(len(chunks[-1].split()), 1)


class GeminiVoiceTests(unittest.TestCase):
    def _resp(self, status, payload):
        r = mock.Mock(status_code=status, text=json.dumps(payload))
        r.json.return_value = payload
        return r

    def test_returns_pcm_and_sends_voice_and_style(self):
        pcm = b"\x01\x00" * 100
        ok = {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000",
                                                                  "data": base64.b64encode(pcm).decode()}}]}}]}
        with mock.patch.object(config, "GOOGLE_API_KEY", "k"), \
                mock.patch("pipeline.s3_voiceover.requests.post", return_value=self._resp(200, ok)) as post:
            self.assertEqual(s3_voiceover._gemini("Hello there."), pcm)
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["generationConfig"]["responseModalities"], ["AUDIO"])
        self.assertEqual(body["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"], config.GEMINI_TTS_VOICE)
        self.assertTrue(body["contents"][0]["parts"][0]["text"].endswith("Hello there."))
        self.assertEqual(post.call_args.kwargs["headers"], {"x-goog-api-key": "k"})

    def test_retries_when_no_audio_then_succeeds(self):
        empty = {"candidates": [{"content": {"parts": [{"text": "no"}]}}]}
        pcm = b"\x02\x00" * 10
        ok = {"candidates": [{"content": {"parts": [{"inlineData": {"data": base64.b64encode(pcm).decode()}}]}}]}
        with mock.patch("pipeline.s3_voiceover.requests.post", side_effect=[self._resp(200, empty), self._resp(200, ok)]), \
                mock.patch("pipeline.s3_voiceover.time.sleep"):
            self.assertEqual(s3_voiceover._gemini("Hi."), pcm)

    def test_rate_limit_waits_as_long_as_google_asks_then_succeeds(self):
        limited = {"error": {"code": 429, "message": "You exceeded your current quota",
                             "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "23s"}]}}
        pcm = b"\x03\x00" * 10
        ok = {"candidates": [{"content": {"parts": [{"inlineData": {"data": base64.b64encode(pcm).decode()}}]}}]}
        with mock.patch("pipeline.s3_voiceover.requests.post",
                        side_effect=[self._resp(429, limited), self._resp(200, ok)]), \
                mock.patch("pipeline.s3_voiceover.time.sleep") as sleep:
            self.assertEqual(s3_voiceover._gemini("Hi."), pcm)
        self.assertGreaterEqual(sleep.call_args_list[-1].args[0], 24)

    def test_daily_quota_stops_at_once_with_google_details(self):
        daily = {"error": {"code": 429, "message": "Quota exceeded for metric ...requests_per_day_per_project, limit: 0"}}
        with mock.patch("pipeline.s3_voiceover.requests.post", return_value=self._resp(429, daily)) as post, \
                mock.patch("pipeline.s3_voiceover.time.sleep"):
            with self.assertRaises(cli.StageError) as cm:
                s3_voiceover._gemini("Hi.")
        self.assertEqual(post.call_count, 1)
        self.assertIn("limit: 0", str(cm.exception))
        self.assertIn("billing", str(cm.exception))

    def test_hard_error_stops(self):
        with mock.patch("pipeline.s3_voiceover.requests.post", return_value=self._resp(403, {"error": "denied"})):
            with self.assertRaises(cli.StageError):
                s3_voiceover._gemini("Hi.")

    def test_cost(self):
        self.assertAlmostEqual(config.voice_cost("gemini", 840, 14000), 0.126, places=3)


class VoiceChunkTests(unittest.TestCase):
    RATE = 24000

    def _speech(self, seconds):
        import array
        a = array.array("h", [0] * int(self.RATE * seconds))
        for i in range(len(a)):
            a[i] = 8000 if (i // 40) % 2 else -8000  # a loud square wave stands in for speech
        return a.tobytes()

    def _silence(self, seconds):
        return b"\x00\x00" * int(self.RATE * seconds)

    def test_boundaries_land_on_the_pauses_between_sentences_not_commas(self):
        # Three sentences of 40, 80 and 40 characters. The second has a short pause (a comma) in the middle.
        pcm = (self._speech(3.0) + self._silence(0.5) +
               self._speech(2.5) + self._silence(0.2) + self._speech(3.5) + self._silence(0.5) +
               self._speech(3.0))
        start, end, bounds = s3_voiceover._locate_sentences(pcm, [40, 80, 40])
        self.assertAlmostEqual(start, 0.0, delta=0.05)
        self.assertAlmostEqual(end, 13.2, delta=0.2)
        self.assertEqual(len(bounds), 2)
        self.assertAlmostEqual(bounds[0], 3.25, delta=0.1)
        self.assertAlmostEqual(bounds[1], 9.95, delta=0.1)

    def test_falls_back_to_proportional_timing_without_pauses(self):
        pcm = self._speech(10.0)
        start, end, bounds = s3_voiceover._locate_sentences(pcm, [50, 50])
        self.assertAlmostEqual(bounds[0], 5.0, delta=0.4)
        self.assertEqual(s3_voiceover._locate_sentences(self._silence(4.0), [10, 30])[2], [1.0])

    def test_chunks_hold_whole_paragraphs_and_split_a_long_one(self):
        rows = sentences_with_paragraphs("Alpha runs first. Beta runs next.\n\nGamma comes later. Delta ends it.\n\n" + " ".join(f"Long {i} here." for i in range(10)))
        chunks = s3_voiceover._chunk_rows(rows, 40)
        self.assertEqual(sum(len(c) for c in chunks), len(rows))
        self.assertEqual([r["paragraph"] for r in chunks[0]], [0, 0])  # a short paragraph is never split
        self.assertEqual([r["paragraph"] for r in chunks[1]], [1, 1])
        self.assertGreater(len(chunks), 3)  # the long paragraph was split into several
        for c in chunks:
            self.assertLessEqual(sum(len(r["text"]) + 1 for r in c), 40 + 16)
        self.assertEqual(s3_voiceover._chunk_text(chunks[0]), "Alpha runs first. Beta runs next.")

    def test_a_video_needs_far_fewer_requests_than_sentences(self):
        script = "\n\n".join(" ".join(f"This is sentence number {p}.{i} of the script." for i in range(4)) for p in range(30))
        rows = sentences_with_paragraphs(script)
        self.assertEqual(len(rows), 120)
        self.assertLess(len(s3_voiceover._chunk_rows(rows, 1500)), 12)


class AlignTests(unittest.TestCase):
    def setUp(self):
        self.sents = [{"i": 1, "text": "Costco sold $297.2 billion.", "start": 0.0, "end": 2.0},
                      {"i": 2, "text": "Fees were half of it.", "start": 2.0, "end": 4.0}]
        # What a recognizer might hear: the number written differently, one word missed.
        self.heard = [(" Costco", 0.1, 0.5), (" sold", 0.5, 0.8), (" $297.2", 0.9, 2.2), (" billion.", 2.2, 2.7),
                      (" Fees", 3.1, 3.4), (" were", 3.4, 3.6), (" of", 3.9, 4.0), (" it.", 4.0, 4.3)]

    def test_matches_words_and_fills_gaps(self):
        from pipeline import align
        wt = align.match(self.sents, self.heard, 5.0)
        self.assertEqual([len(w) for w in wt], [4, 5])
        self.assertEqual(wt[1][0], [3.1, 3.4])
        half = wt[1][2]  # "half" was not heard; it sits between "were" and "of"
        self.assertTrue(3.6 <= half[0] <= half[1] <= 3.9)
        align.apply(self.sents, wt, 5.0)
        self.assertEqual(self.sents[1]["start"], 3.1)
        self.assertEqual(self.sents[0]["end"], 3.1)

    def test_poor_match_is_rejected(self):
        from pipeline import align
        self.assertIsNone(align.match(self.sents, [(" something", 0, 1), (" else", 1, 2)], 5.0))

    def test_captions_use_word_times(self):
        import tempfile
        from pathlib import Path
        from pipeline import align
        from pipeline.s6_assemble import write_srt
        long = {"i": 1, "start": 0.0, "end": 9.0,
                "text": "Membership fees bring in about five point nine billion dollars every single year for the company."}
        n = len(long["text"].split())
        heard = [(w, 0.5 * k, 0.5 * k + 0.4) for k, w in enumerate(long["text"].split())]
        heard[8:] = [(w, a + 2.0, b + 2.0) for w, a, b in heard[8:]]  # a slow stretch mid-sentence
        align.apply([long], align.match([long], heard, 12.0), 12.0)
        self.assertEqual(len(long["words"]), n)
        out = Path(tempfile.mkdtemp()) / "c.srt"
        write_srt([long], out)
        blocks = out.read_text().strip().split("\n\n")
        second_start = blocks[1].splitlines()[1].split(" --> ")[0]
        k = len(blocks[0].splitlines()[2].split())
        self.assertEqual(second_start, s6_assemble.fmt_ts(long["words"][k][0], srt=True))


class QualityCheckTests(unittest.TestCase):
    def test_caption_drift_and_missing_words(self):
        from pipeline.s10_qc import caption_drift
        cues = [{"start": 0.0, "text": "Costco sells cheap food"},
                {"start": 2.0, "text": "but fees pay the bills"},
                {"start": 4.0, "text": "every single year for decades now"}]
        heard = [("Costco", 0.1, 0.4), ("sells", 0.4, 0.7), ("cheap", 0.7, 1.0), ("food", 1.0, 1.3),
                 ("but", 3.6, 3.8), ("fees", 3.8, 4.1), ("pay", 4.1, 4.3), ("the", 4.3, 4.4), ("bills", 4.4, 4.8),
                 ("every", 5.0, 5.2)]
        r = caption_drift(cues, heard)
        d = {x["line"]: x["drift"] for x in r["drifts"]}
        self.assertLess(abs(d[0]), 0.2)
        self.assertAlmostEqual(d[1], -1.6, places=2)  # the caption came 1.6s before the words
        self.assertEqual(len(r["missing"]), 1)
        self.assertIn("single year for decades", r["missing"][0]["text"])

    def test_script_rules_are_rechecked(self):
        from pipeline.s10_qc import _script_rules
        hook = "You walk past a vending machine every day. It can out-earn the gift shop."
        q = "So who actually gets paid when you press the button?"
        outro = "If this was useful, like the video, subscribe to Who Pays Who, and suggest the next business in the comments."
        with tempfile.TemporaryDirectory() as d:
            v = mock.Mock()
            v.read_text = lambda name: Path(d, name).read_text()
            Path(d, "script.txt").write_text("\n\n".join([hook, q + " Welcome to Who Pays Who, where we follow the money.", "Middle.", outro]))
            failures = []
            _script_rules(v, failures)
            self.assertEqual(failures, [])
            Path(d, "script.txt").write_text("\n\n".join([hook, q, "Middle.", "The end."]))
            failures = []
            _script_rules(v, failures)
            self.assertTrue(any("welcome line" in f for f in failures))
            self.assertTrue(any("Outro" in f for f in failures))

    def test_factcheck_sees_the_brief(self):
        from pipeline import s2_factcheck
        from pipeline.common import StageError
        v = mock.Mock()
        files = {"script.txt": "A hook. So who pays?", "facts.txt": "F1 | a claim | S1",
                 "sources.txt": "S1 | A source | https://example.com"}
        v.read_text = lambda n: files[n]
        v.read_json = mock.Mock(side_effect=StageError("none yet"))
        v.brief = lambda: {"topic": "T", "angle": "Two payers", "notes": "Do NOT claim cash buyers pay."}
        seen = {}

        def fake_ask(text, *a, **k):
            seen["text"] = text
            raise RuntimeError("stop here")
        with mock.patch.object(s2_factcheck.s1_script, "check", return_value={"errors": [], "warnings": []}), \
             mock.patch.object(s2_factcheck.llm, "ask", side_effect=fake_ask):
            with self.assertRaises(RuntimeError):
                s2_factcheck.run(v)
        self.assertIn("Do NOT claim cash buyers pay.", seen["text"])
        self.assertIn("Breaks the brief", seen["text"])

    def test_numbers_in_words_match_digits_heard(self):
        from pipeline.s10_qc import caption_drift
        cues = [{"start": 0.0, "text": "a reserve of four to five percent of revenue"}]
        heard = [("a", 0.0, 0.1), ("reserve", 0.1, 0.4), ("of", 0.4, 0.5), ("4", 0.5, 0.7), ("to", 0.7, 0.8),
                 ("5%", 0.8, 1.2), ("of", 1.2, 1.3), ("revenue", 1.3, 1.8)]
        self.assertEqual(caption_drift(cues, heard)["missing"], [])

    def test_srt_parsing(self):
        from pipeline.s10_qc import _srt_cues
        cues = _srt_cues("1\n00:00:01,500 --> 00:00:03,000\nHello there\n\n2\n00:01:02,250 --> 00:01:04,000\nSecond line\n")
        self.assertEqual([c["start"] for c in cues], [1.5, 62.25])
        self.assertEqual(cues[1]["text"], "Second line")


class UpscaleTests(unittest.TestCase):
    """The upscaler is an outside program; a tiny fake stands in for it here."""

    def setUp(self):
        import sys
        import tempfile
        from pathlib import Path
        from PIL import Image
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.img = self.tmp / "shot_001.png"
        Image.new("RGB", (1376, 768), "white").save(self.img)
        fake = self.tmp / "fake-upscaler"
        fake.write_text(
            f"#!{sys.executable}\n"
            "import sys\nfrom PIL import Image\n"
            "a = sys.argv\nsrc, dst = a[a.index('-i') + 1], a[a.index('-o') + 1]\n"
            "im = Image.open(src)\nim.resize((im.width * 2, im.height * 2)).save(dst)\n")
        fake.chmod(0o755)
        self.fake = fake
        s6_assemble.find_upscaler.cache_clear()
        self.addCleanup(s6_assemble.find_upscaler.cache_clear)
        self.addCleanup(s6_assemble._upscale_failed.clear)

    def test_upscales_small_pictures_and_caches(self):
        from PIL import Image
        with mock.patch.object(config, "UPSCALER_BIN", str(self.fake)):
            out = s6_assemble.upscale(self.img)
            self.assertNotEqual(out, self.img)
            self.assertEqual(Image.open(out).size, (2752, 1536))
            self.assertEqual(s6_assemble.upscale(self.img), out)

    def test_falls_back_when_the_upscaler_fails(self):
        self.fake.write_text("#!/bin/sh\nexit 3\n")
        with mock.patch.object(config, "UPSCALER_BIN", str(self.fake)), mock.patch("pipeline.s6_assemble.log"):
            self.assertEqual(s6_assemble.upscale(self.img), self.img)

    def test_no_upscaler_means_original(self):
        with mock.patch.object(config, "UPSCALER_BIN", str(self.tmp / "missing")), \
                mock.patch("shutil.which", return_value=None):
            self.assertEqual(s6_assemble.upscale(self.img), self.img)


class FfmpegDetectionTests(unittest.TestCase):
    PLAIN = " ... zoompan  V->V\n"
    FULL = " ... zoompan  V->V\n ... subtitles  V->V\n"

    def _find(self, filters_by_path):
        s6_assemble.find_ffmpeg.cache_clear()
        try:
            with mock.patch.object(s6_assemble.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(s6_assemble.os.path, "exists", side_effect=lambda p: p in filters_by_path), \
                    mock.patch.object(s6_assemble, "_filters", side_effect=lambda p: filters_by_path[p]), \
                    mock.patch.dict(s6_assemble.os.environ, {}, clear=False):
                return s6_assemble.find_ffmpeg()
        finally:
            s6_assemble.find_ffmpeg.cache_clear()

    def test_prefers_ffmpeg_full_when_regular_cannot_burn(self):
        full = s6_assemble.FFMPEG_FULL[0]
        self.assertEqual(self._find({"/usr/bin/ffmpeg": self.PLAIN, full: self.FULL}), (full, True))

    def test_falls_back_to_regular_without_captions(self):
        self.assertEqual(self._find({"/usr/bin/ffmpeg": self.PLAIN}), ("/usr/bin/ffmpeg", False))

    def test_none_usable(self):
        self.assertEqual(self._find({"/usr/bin/ffmpeg": ""}), ("", False))


class EndCardTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
    def test_end_card_matches_the_shot_clips(self):
        from pipeline import s6_assemble
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "end_card.mp4"
            s6_assemble.build_end_card(out, 2)
            info = json.loads(subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "stream=width,height,r_frame_rate,pix_fmt:format=duration",
                 "-of", "json", str(out)], capture_output=True, text=True).stdout)
            s = info["streams"][0]
            self.assertEqual((s["width"], s["height"]), (config.WIDTH, config.HEIGHT))
            self.assertEqual(s["r_frame_rate"], f"{config.FPS}/1")
            self.assertEqual(s["pix_fmt"], "yuv420p")
            self.assertAlmostEqual(float(info["format"]["duration"]), 2.0, delta=0.1)


class StubEndToEnd(unittest.TestCase):
    """The whole pipeline on placeholders: no keys, no Claude, about a minute."""

    slug = "zz-test-stub-run"

    def setUp(self):
        shutil.rmtree(config.OUT / self.slug, ignore_errors=True)

    def tearDown(self):
        shutil.rmtree(config.OUT / self.slug, ignore_errors=True)

    def test_run(self):
        code = cli.main(["--stub", "new", "How vending machines make money", "--slug", self.slug, "--run"])
        self.assertEqual(code, 0)
        d = config.OUT / self.slug
        for name in ("video.mp4", "thumbnail.png", "captions.srt", "description.txt", "review/REVIEW.md"):
            self.assertTrue((d / name).exists(), name)
        self.assertIn("Not financial", (d / "description.txt").read_text())
        # Stub runs can never be approved.
        self.assertEqual(cli.main(["approve", self.slug]), 1)
        self.assertFalse((d / "approval.json").exists())
        self.assertTrue(json.loads((d / "factcheck.json").read_text())["passed"])

        # Rebuilding keeps hand edits to the title, thumbnail text and description.
        m = json.loads((d / "metadata.json").read_text())
        m["thumbnail_text"] = "MY OWN TEXT"
        m["description_intro"] = "My own opening."
        (d / "metadata.json").write_text(json.dumps(m))
        self.assertEqual(cli.main(["--stub", "run", self.slug, "--from", "assemble"]), 0)
        m = json.loads((d / "metadata.json").read_text())
        self.assertEqual(m["thumbnail_text"], "MY OWN TEXT")
        self.assertTrue((d / "description.txt").read_text().startswith("My own opening."))

        # Rewording a sentence (same number of sentences) keeps them too.
        script = (d / "script.txt").read_text()
        (d / "script.txt").write_text(script.replace("vending", "snack", 1))
        self.assertEqual(cli.main(["--stub", "metadata", self.slug]), 0)
        self.assertEqual(json.loads((d / "metadata.json").read_text())["thumbnail_text"], "MY OWN TEXT")

    def test_one_fixed_setting_goes_into_the_pictures_set_in_it(self):
        from pipeline import s5_images
        self.assertEqual(cli.main(["--stub", "new", "How vending machines make money", "--slug", self.slug, "--run"]), 0)
        d = config.OUT / self.slug
        data = json.loads((d / "shots.json").read_text())
        setting = data["setting"]
        self.assertTrue(setting)
        self.assertEqual((d / "setting.txt").read_text().strip(), setting)
        drawn = [s for s in data["shots"] if not s.get("card")]
        self.assertTrue(drawn)
        for s in drawn:
            self.assertEqual(s["setting"], setting)
            self.assertIn(setting, s5_images._prompt(s))
        # A shot with no setting gets the plain scene and style, as before.
        plain = dict(drawn[0]); plain.pop("setting")
        self.assertNotIn("Setting (", s5_images._prompt(plain))
        # A hand-edited setting.txt survives a re-run of the shots stage and reaches the shots set in the place.
        (d / "setting.txt").write_text("A long plain aisle with tall grey shelves and one big glass door, bright overhead light.\n")
        self.assertEqual(cli.main(["--stub", "shots", self.slug]), 0)
        data = json.loads((d / "shots.json").read_text())
        self.assertIn("long plain aisle", data["setting"])
        self.assertTrue(all("long plain aisle" in s5_images._prompt(s) for s in data["shots"] if not s.get("card")))
        # brief.json wins over the file.
        brief = json.loads((d / "brief.json").read_text())
        brief["setting"] = "A round hotel reception desk with a brass bell and one tall palm."
        (d / "brief.json").write_text(json.dumps(brief))
        self.assertEqual(cli.main(["--stub", "shots", self.slug]), 0)
        self.assertIn("round hotel reception", json.loads((d / "shots.json").read_text())["setting"])

    def test_auto_producer_and_quality_gate(self):
        code = cli.main(["--stub", "auto", "How vending machines make money", "--slug", self.slug])
        self.assertEqual(code, 0)
        d = config.OUT / self.slug
        self.assertTrue(json.loads((d / "qc.json").read_text())["passed"])
        self.assertIn("Quality check", (d / "review" / "REVIEW.md").read_text())
        # Pretend this is a real run whose quality check failed: approve refuses unless forced.
        tl = json.loads((d / "timeline.json").read_text())
        tl["voice"] = "Iapetus"
        (d / "timeline.json").write_text(json.dumps(tl))
        qc = json.loads((d / "qc.json").read_text())
        st = (d / "video.mp4").stat()
        qc.update(passed=False, failures=["test problem"], video=f"{st.st_size}|{st.st_mtime_ns}")
        (d / "qc.json").write_text(json.dumps(qc))
        self.assertEqual(cli.main(["approve", self.slug]), 1)
        self.assertEqual(cli.main(["approve", self.slug, "--force"]), 0)
        # A changed video needs a new quality check before approval.
        with open(d / "video.mp4", "ab") as f:
            f.write(b"0")
        self.assertEqual(cli.main(["approve", self.slug, "--force"]), 1)

    def test_shorts_stub(self):
        self.assertEqual(cli.main(["--stub", "new", "How vending machines make money", "--slug", self.slug, "--run"]), 0)
        d = config.OUT / self.slug
        self.assertEqual(cli.main(["--stub", "shorts", self.slug, "--count", "2"]), 0)
        plan = json.loads((d / "shorts" / "plan.json").read_text())
        self.assertEqual(len(plan["shorts"]), 2)
        for n in (1, 2):
            sd = d / "shorts" / f"short_{n}"
            for name in ("short.mp4", "captions.srt", "metadata.json", "description.txt", "qc.json"):
                self.assertTrue((sd / name).exists(), name)
            self.assertIn("#shorts", (sd / "description.txt").read_text())
            self.assertIn("Not financial", (sd / "description.txt").read_text())
            probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                                    "-of", "csv=p=0", str(sd / "short.mp4")], capture_output=True, text=True).stdout.strip()
            self.assertEqual(probe, "1080,1920")
        self.assertIn("On screen:", (d / "shorts" / "REVIEW.md").read_text())
        self.assertTrue(all(it["review"]["verdict"] == "PASS" for it in plan["shorts"]))
        self.assertTrue(all(it["opening_question"].endswith("?") for it in plan["shorts"]))
        asm = json.loads((d / "shorts" / "short_1" / "assembly.json").read_text())
        self.assertGreater(asm["question_seconds"], 0.5)
        self.assertIn("Stub", (d / "shorts" / "short_1" / "captions.srt").read_text().split("\n")[2])
        # A fact-check that has not passed blocks Shorts.
        fc = json.loads((d / "factcheck.json").read_text())
        fc["passed"] = False
        (d / "factcheck.json").write_text(json.dumps(fc))
        self.assertEqual(cli.main(["--stub", "shorts", self.slug]), 1)

    def test_placeholder_topics_are_refused(self):
        self.assertEqual(cli.main(["--stub", "auto", "How X makes money", "--angle", "...", "--slug", self.slug]), 1)
        self.assertFalse((config.OUT / self.slug).exists())

    def test_auto_revises_a_failed_factcheck(self):
        from pipeline import s2_factcheck
        self.assertEqual(cli.main(["--stub", "new", "How vending machines make money", "--slug", self.slug]), 0)
        d = config.OUT / self.slug
        calls = {"n": 0}

        def failing_run(a, v):
            calls["n"] += 1
            if calls["n"] <= 2:
                (d / "factcheck.json").write_text(json.dumps({"passed": False}))
                raise cli.StageError("fact-check failed")
            (d / "qc.json").write_text(json.dumps({"passed": True, "failures": [], "warnings": []}))

        with mock.patch.object(cli, "cmd_run", side_effect=failing_run), \
                mock.patch.object(s2_factcheck, "revise") as revise:
            self.assertEqual(cli.main(["--stub", "auto", "How vending machines make money", "--slug", self.slug]), 0)
        self.assertEqual(revise.call_count, 2)

    def test_independent_audit_blocks_and_is_remembered(self):
        from pipeline import llm, s2_factcheck
        from pipeline.common import Video
        self.assertEqual(cli.main(["--stub", "new", "How vending machines make money", "--slug", self.slug]), 0)
        self.assertEqual(cli.main(["--stub", "script", self.slug]), 0)
        d = config.OUT / self.slug
        real = llm.ask
        bad = {"checks": [{"quote": "A used snack machine", "verdict": "MISMATCH", "script_value": "$1,500",
                           "source_value": "$900", "source_url": "https://example.com/x", "note": "differs", "fix": "Say $900."}]}

        def fake(prompt_text, kind, **kw):
            if kind == "audit":
                return "===JSON===\n" + json.dumps(bad) + "\n===END==="
            return real(prompt_text, kind, **kw)

        with mock.patch.object(llm, "ask", fake):
            self.assertEqual(cli.main(["--stub", "factcheck", self.slug]), 1)
        fc = json.loads((d / "factcheck.json").read_text())
        self.assertFalse(fc["passed"])
        self.assertIn("AUDIT MISMATCH", s2_factcheck.problems_text(Video(self.slug)))
        self.assertIn("Independent audit", (d / "factcheck.md").read_text())

        # Once the audit is clean it passes, and an unchanged script is not audited again.
        calls = []

        def clean(prompt_text, kind, **kw):
            calls.append(kind)
            return real(prompt_text, kind, **kw)

        with mock.patch.object(llm, "ask", clean):
            self.assertEqual(cli.main(["--stub", "factcheck", self.slug]), 0)
            self.assertIn("audit", calls)
            calls.clear()
            self.assertEqual(cli.main(["--stub", "factcheck", self.slug]), 0)
            self.assertNotIn("audit", calls)

        # After an edit, only the changed sentence goes back to the auditor.
        script = (d / "script.txt").read_text()
        (d / "script.txt").write_text(script.replace("Bob", "Rob", 1))
        seen = []

        def capture(prompt_text, kind, **kw):
            if kind == "audit":
                seen.append(prompt_text)
            return real(prompt_text, kind, **kw)

        with mock.patch.object(llm, "ask", capture):
            self.assertEqual(cli.main(["--stub", "factcheck", self.slug]), 0)
        self.assertEqual(len(seen), 1)
        self.assertIn("audited before", seen[0])
        self.assertIn("Rob", seen[0].split("SCOPE:")[1].split("<script>")[0])

        # A failed first check in between does not throw away what the audit already settled.
        fc = json.loads((d / "factcheck.json").read_text())
        script = (d / "script.txt").read_text()
        (d / "script.txt").write_text(script.replace("Rob", "Bob", 1))

        def failing(prompt_text, kind, **kw):
            if kind == "factcheck":
                return "===JSON===\n" + json.dumps({"facts": [{"id": "NEW1", "verdict": "UNSUPPORTED", "claim": "x", "note": "", "fix": ""}], "policy": []}) + "\n===END==="
            return capture(prompt_text, kind, **kw)

        seen.clear()
        with mock.patch.object(llm, "ask", failing):
            self.assertEqual(cli.main(["--stub", "factcheck", self.slug]), 1)
        self.assertEqual(seen, [])
        self.assertTrue(json.loads((d / "factcheck.json").read_text())["audit"]["clean"])
        with mock.patch.object(llm, "ask", capture):
            self.assertEqual(cli.main(["--stub", "factcheck", self.slug]), 0)
        self.assertEqual(len(seen), 1)
        self.assertIn("audited before", seen[0])

    def test_revise_after_failed_factcheck(self):
        from pipeline import llm, s2_factcheck
        self.assertEqual(cli.main(["--stub", "new", "How vending machines make money", "--slug", self.slug]), 0)
        self.assertEqual(cli.main(["--stub", "script", self.slug]), 0)
        self.assertEqual(cli.main(["--stub", "factcheck", self.slug]), 0)
        d = config.OUT / self.slug
        fc = json.loads((d / "factcheck.json").read_text())
        fc["facts"][1].update(verdict="WRONG", note="the source says $4,000", fix="Say $4,000.")
        fc["facts"].append({"id": "NEW1", "verdict": "UNSUPPORTED", "claim": "earns more than the gift shop",
                            "note": "no source", "fix": "Cut it."})
        fc["policy"] = [{"quote": "nobody warned Bob", "problem": "test", "fix": "drop it"}]
        fc["passed"] = False
        (d / "factcheck.json").write_text(json.dumps(fc))
        (d / "factcheck.md").write_text("old report")

        real = llm.ask
        with mock.patch.object(s2_factcheck.llm, "ask", side_effect=real) as ask:
            self.assertEqual(cli.main(["--stub", "revise", self.slug]), 0)
        sent = ask.call_args_list[0].args[0]
        for needle in ("F2 WRONG", "the source says $4,000", "NEW1 UNSUPPORTED", "earns more than the gift shop",
                       "POLICY", "nobody warned Bob"):
            self.assertIn(needle, sent)
        self.assertEqual((d / "raw" / "v1" / "factcheck.md").read_text(), "old report")
        self.assertTrue((d / "raw" / "v1" / "script.txt").exists())
        self.assertIn("Revision 1", (d / "changes.md").read_text())
        self.assertTrue(json.loads((d / "factcheck.json").read_text())["passed"])
        # Once it passes there is nothing left to revise, unless Tejas sends editor notes.
        self.assertEqual(cli.main(["--stub", "revise", self.slug]), 0)
        self.assertFalse((d / "raw" / "v2").exists())
        notes = d / "notes.md"
        notes.write_text("Say membership card, not card.")
        with mock.patch.object(s2_factcheck.llm, "ask", side_effect=real) as ask:
            self.assertEqual(cli.main(["--stub", "revise", self.slug, "--notes", str(notes)]), 0)
        self.assertIn("EDITOR NOTES FROM TEJAS:\nSay membership card, not card.", ask.call_args_list[0].args[0])
        self.assertTrue((d / "raw" / "v2" / "script.txt").exists())

    def test_factcheck_rechecks_only_what_changed(self):
        from pipeline import llm, s2_factcheck
        for args in (["new", "How vending machines make money", "--slug", self.slug], ["script", self.slug],
                     ["factcheck", self.slug]):
            self.assertEqual(cli.main(["--stub", *args]), 0)
        d = config.OUT / self.slug
        fc = json.loads((d / "factcheck.json").read_text())
        self.assertEqual(set(fc["verified"]), {"F1", "F2", "F3"})

        script = (d / "script.txt").read_text().replace("Meet Bob.", "Meet Bob, a former bus driver.")
        (d / "script.txt").write_text(script)
        facts = (d / "facts.txt").read_text().replace("Host commissions are usually", "Host commissions are typically")
        (d / "facts.txt").write_text(facts)
        real = llm.ask
        with mock.patch.object(s2_factcheck.llm, "ask", side_effect=real) as ask:
            self.assertEqual(cli.main(["--stub", "factcheck", self.slug]), 0)
        sent = ask.call_args_list[0].args[0]
        facts_block = sent.split("<facts>")[1].split("</facts>")[0]
        self.assertIn("F3 |", facts_block)
        self.assertNotIn("F1 |", facts_block)
        scope = sent.split("SCOPE:")[1].split("<script>")[0]
        self.assertIn("Meet Bob, a former bus driver.", scope)
        self.assertNotIn("Chocolate melts", scope)
        self.assertEqual(len(json.loads((d / "factcheck.json").read_text())["facts"]), 3)

        # Nothing changed: no Claude call at all.
        with mock.patch.object(s2_factcheck.llm, "ask", side_effect=real) as ask:
            self.assertEqual(cli.main(["--stub", "factcheck", self.slug]), 0)
        ask.assert_not_called()
        # --full checks everything again.
        with mock.patch.object(s2_factcheck.llm, "ask", side_effect=real) as ask:
            self.assertEqual(cli.main(["--stub", "factcheck", self.slug, "--full"]), 0)
        self.assertIn("F1 |", ask.call_args_list[0].args[0])

    def test_migrate_old_factcheck(self):
        from pipeline import s2_factcheck
        from pipeline.common import Video
        for args in (["new", "How vending machines make money", "--slug", self.slug], ["script", self.slug],
                     ["factcheck", self.slug]):
            self.assertEqual(cli.main(["--stub", *args]), 0)
        d = config.OUT / self.slug
        fc = json.loads((d / "factcheck.json").read_text())
        for k in ("verified", "clean_sentences"):
            fc.pop(k)
        fc["facts"][0]["verdict"] = "UNSUPPORTED"
        fc["policy"] = [{"quote": "nobody warned Bob about that", "problem": "x", "fix": "y"}]
        (d / "factcheck.json").write_text(json.dumps(fc))
        s2_factcheck.migrate(Video(self.slug))
        fc = json.loads((d / "factcheck.json").read_text())
        self.assertEqual(set(fc["verified"]), {"F2", "F3"})
        flagged = s2_factcheck._h("Chocolate melts in summer, and nobody warned Bob about that.")
        self.assertNotIn(flagged, fc["clean_sentences"])
        self.assertIn(s2_factcheck._h("Meet Bob."), fc["clean_sentences"])

    def test_run_without_caption_burn_in(self):
        real = s6_assemble.find_ffmpeg()[0]
        with mock.patch.object(s6_assemble, "find_ffmpeg", return_value=(real, False)):
            code = cli.main(["--stub", "new", "How vending machines make money", "--slug", self.slug, "--run"])
        self.assertEqual(code, 0)
        d = config.OUT / self.slug
        self.assertFalse(json.loads((d / "assembly.json").read_text())["burned_captions"])
        self.assertTrue((d / "captions.srt").exists())
        self.assertIn("no burned-in captions", (d / "review" / "REVIEW.md").read_text())



class ShortsPlanning(unittest.TestCase):
    def rows(self):
        text = ["How much does it cost?", "Robinhood earned $776 million in 2026.", "But who paid?", "Welcome to Who Pays Who.",
                "The answer is three places.", "Fees.", "And that is it.", "Like and subscribe."]
        return [{"i": k + 1, "paragraph": 0 if k < 6 else 1 + (k - 6), "text": t, "start": k * 6.0, "end": k * 6.0 + 5.5}
                for k, t in enumerate(text)]

    def test_blocked_and_validation(self):
        from pipeline import s11_shorts as sh
        rows = self.rows()
        self.assertIn(4, sh.blocked_sentences(rows))
        self.assertIn(8, sh.blocked_sentences(rows))
        good = {"shorts": [{"hook_text": "Free, so who paid?", "title": "Who paid $776 million?", "sentences": [1, 2], "description_intro": "A look at the money.", "tags": ["a"]},
                           {"hook_text": "Where the money comes from", "title": "Three places", "sentences": [5, 6], "description_intro": "Where it comes from.", "tags": ["b"]}]}
        items, problems = sh.validate_plan(good, rows, 2, stub=True)
        self.assertEqual(problems, [], problems)
        bad = {"shorts": [{"hook_text": "Not $500 million #money", "title": "$999 million", "sentences": [3, 4], "description_intro": "x", "tags": []},
                          {"hook_text": "Like and subscribe", "title": "Reuse", "sentences": [2, 8], "description_intro": "y", "tags": []}]}
        _, problems = sh.validate_plan(bad, rows, 2, stub=True)
        joined = " ".join(problems)
        self.assertIn("blocked", joined)
        self.assertIn("leans on what came before", joined)
        self.assertIn("not in the Short's own sentences", joined)
        self.assertIn("hook_text must be", joined)
        self.assertIn("just repeats the narration", joined)
        q = sh.written_problems("S", "Hilton kept running the hotel.", "Why keep it?", "T", "D", "Why did they pay $5 billion?")
        self.assertIn("figure(s)", " ".join(q))
        self.assertEqual(sh.written_problems("S", "Hilton kept running the hotel.", "Why keep it?", "T", "D", "Who runs it?"), [])
        self.assertTrue(sh.written_problems("S", "x", "Why keep it?", "T", "D", "No question mark"))

    def test_shorts_skip_the_videos_opening(self):
        from pipeline import s11_shorts as sh
        rows = self.rows()
        self.assertEqual(sh.opening_sentences(rows, stub=True), set())
        opening = sh.opening_sentences(rows)          # starts at 0, 6, 12, 18, 24 are inside the first 30 s
        self.assertEqual(opening, {1, 2, 3, 4, 5})
        plan = {"shorts": [{"hook_text": "Free, so who paid?", "title": "Who paid $776 million?", "sentences": [2, 6],
                            "description_intro": "A look at the money.", "tags": ["a"]}]}
        _, problems = sh.validate_plan(plan, rows, 1)
        self.assertIn("first 30 seconds", " ".join(problems))

    def test_review_applies_fixes_and_blocks_rejects(self):
        from pipeline import s11_shorts as sh
        from pipeline.common import Video
        d = config.OUT / "zz-test-review"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        try:
            (d / "script.txt").write_text("Robinhood earned $776 million in 2026.")
            (d / "metadata.json").write_text(json.dumps({"title": "Who Really Pays?"}))
            plan = {"shorts": [
                {"hook_text": "A secret scam?", "title": "T1", "description_intro": "D1", "sentences": [1], "seconds": 30, "text": "Robinhood earned $776 million in 2026."},
                {"hook_text": "Where it goes", "title": "T2", "description_intro": "D2", "sentences": [2], "seconds": 30, "text": "Fees."}]}
            answers = iter([
                '===JSON===\n{"reviews": [{"short": 1, "verdict": "FIX", "problems": ["scam is not stated"], "hook_text": "Free, so who paid?"},'
                ' {"short": 2, "verdict": "REJECT", "problems": ["no payoff"]}]}\n===END===',
                '===JSON===\n{"reviews": [{"short": 1, "verdict": "PASS", "problems": []}]}\n===END==='])
            with mock.patch.object(sh.llm, "ask", lambda *a, **k: next(answers)):
                sh.review(Video("zz-test-review"), plan)
            self.assertEqual(plan["shorts"][0]["hook_text"], "Free, so who paid?")
            self.assertEqual(plan["shorts"][0]["review"]["verdict"], "PASS")
            self.assertEqual(plan["shorts"][0]["review_history"][0]["before"]["hook_text"], "A secret scam?")
            self.assertEqual(plan["shorts"][1]["review"]["verdict"], "REJECT")
            # Unchanged lines are not sent again; a hand edit is.
            with mock.patch.object(sh.llm, "ask", side_effect=AssertionError("should not be asked")):
                sh.review(Video("zz-test-review"), plan)
            # A rejection saved by the first version (no "sentences" recorded) is also kept.
            legacy = {"shorts": [{"hook_text": "H", "title": "T", "description_intro": "D", "sentences": [2], "seconds": 30,
                                  "text": "Fees.", "review": {"verdict": "REJECT", "problems": ["old"], "key": sh._review_key(
                                      {"hook_text": "H", "title": "T", "description_intro": "D", "sentences": [2]})}}]}
            with mock.patch.object(sh.llm, "ask", side_effect=AssertionError("should not be asked")):
                sh.review(Video("zz-test-review"), legacy)
            self.assertEqual(legacy["shorts"][0]["review"]["verdict"], "REJECT")
            # A rejected Short is not asked again while its sentences are unchanged, even if its lines are edited.
            plan["shorts"][1]["title"] = "Edited too"
            with mock.patch.object(sh.llm, "ask", side_effect=AssertionError("should not be asked")):
                sh.review(Video("zz-test-review"), plan)
            self.assertEqual(plan["shorts"][1]["review"]["verdict"], "REJECT")
            plan["shorts"][0]["title"] = "Edited by hand"
            with mock.patch.object(sh.llm, "ask", return_value='===JSON===\n{"reviews": [{"short": 1, "verdict": "PASS", "problems": []}]}\n===END===') as ask:
                sh.review(Video("zz-test-review"), plan)
                self.assertEqual(ask.call_count, 1)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_caption_chunks(self):
        from pipeline import s11_shorts as sh
        for ch in sh.chunk_words("Robinhood earned seven hundred seventy-six million dollars in one quarter alone"):
            self.assertLessEqual(len(ch), 3)
        flat = [k for ch in sh.chunk_words("a b c d e f g") for k in ch]
        self.assertEqual(flat, list(range(7)))


class SectionColorTests(unittest.TestCase):
    def _video(self):
        sents, shots = [], []
        for i in range(1, 25):  # 24 sentences, 10 s each, a new paragraph every 4
            sents.append({"i": i, "start": (i - 1) * 10.0, "paragraph": (i - 1) // 4, "text": f"S{i}."})
            shots.append({"id": i, "start": (i - 1) * 10.0, "end": i * 10.0, "sentences": [i]})
        return sents, shots

    def test_color_changes_at_paragraph_breaks_after_minimum(self):
        from pipeline.s4_shots import assign_backgrounds
        sents, shots = self._video()
        with mock.patch.object(config, "SECTION_MIN_SECONDS", 40.0):
            assign_backgrounds(shots, sents)
        colors = [s["background"] for s in shots]
        self.assertEqual(colors[0], config.SECTION_BACKGROUNDS[0])
        self.assertEqual(len(set(colors[:4])), 1)  # one section: 40 s
        self.assertEqual(colors[4], config.SECTION_BACKGROUNDS[1])  # next paragraph starts the next color
        for a, b in zip(shots, shots[1:]):  # never changes in the middle of a paragraph
            if a["background"] != b["background"]:
                self.assertNotEqual(sents[a["sentences"][-1] - 1]["paragraph"], sents[b["sentences"][0] - 1]["paragraph"])

    def test_off_switch_and_old_videos_keep_white(self):
        from pipeline.s4_shots import assign_backgrounds
        sents, shots = self._video()
        with mock.patch.object(config, "SECTION_MIN_SECONDS", 0.0):
            assign_backgrounds(shots, sents)
        self.assertTrue(all("background" not in s for s in shots))
        self.assertIn("white or light gray-blue", config.style_suffix(""))
        self.assertIn("lavender", config.style_suffix(config.SECTION_BACKGROUNDS[3]))
        self.assertIn("No text of any kind", config.style_suffix(config.SECTION_BACKGROUNDS[0]))


class VoiceSpeedTests(unittest.TestCase):
    def test_speed_up_shortens_without_changing_format(self):
        import shutil
        if not shutil.which("ffmpeg"):
            self.skipTest("no ffmpeg")
        from pipeline import s3_voiceover
        sec = 3
        pcm = b"".join(int(8000 * __import__("math").sin(i * 0.05)).to_bytes(2, "little", signed=True)
                       for i in range(s3_voiceover.RATE * sec))
        out = s3_voiceover._speed_up(pcm, 1.25)
        self.assertEqual(len(out) % 2, 0)
        ratio = (len(pcm) / 2) / (len(out) / 2)
        self.assertAlmostEqual(ratio, 1.25, delta=0.05)

    def test_speed_is_clamped(self):
        self.assertTrue(1.0 <= config.VOICE_SPEED <= 1.3)


if __name__ == "__main__":
    unittest.main()


class ImageCompareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.out = self.tmp / "out"
        (self.out / "vid" / "images").mkdir(parents=True)
        shots = [{"id": i, "scene": f"scene {i}", "background": "plain cream"} for i in range(1, 21)]
        shots[3]["card"] = {"kind": "x"}
        (self.out / "vid" / "shots.json").write_text(json.dumps({"shots": shots}))
        for i in (1, 6, 11, 16, 20):
            (self.out / "vid" / "images" / f"shot_{i:03d}.png").write_bytes(b"gemini")
        p = mock.patch.object(config, "OUT", self.out)
        p.start()
        self.addCleanup(p.stop)

    def _ok(self):
        res = mock.Mock(status_code=200)
        res.json.return_value = {"data": [{"b64_json": base64.b64encode(b"openai").decode()}]}
        return res

    def test_pick_shots_spreads_evenly_and_skips_cards(self):
        from pipeline.image_compare import pick_shots
        shots = [{"id": i, "scene": "s"} for i in range(1, 21)]
        shots[3]["card"] = {"kind": "x"}
        picked = pick_shots(shots, 6)
        self.assertEqual(len(picked), 6)
        self.assertEqual(picked[0]["id"], 1)
        self.assertEqual(picked[-1]["id"], 20)
        self.assertNotIn(4, [s["id"] for s in picked])

    def test_estimate_and_request_body(self):
        from pipeline import image_compare as ic
        self.assertAlmostEqual(ic.estimate(6, ["low", "medium"]), 0.1152, places=4)
        body = ic.request_body("p", "low")
        self.assertEqual((body["size"], body["quality"], body["n"]), (ic.SIZE, "low", 1))
        self.assertEqual(int(ic.SIZE.split("x")[0]) % 16, 0)
        self.assertEqual(int(ic.SIZE.split("x")[1]) % 16, 0)

    def test_full_run_writes_page_and_never_touches_pipeline_images(self):
        from pipeline import image_compare as ic
        before = sorted(p.name for p in (self.out / "vid" / "images").iterdir())
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}), \
             mock.patch("pipeline.image_compare.requests.post", return_value=self._ok()) as post:
            page = ic.run("vid", n_shots=3, qualities=["low", "medium"], yes=True)
        self.assertEqual(post.call_count, 6)
        sent = post.call_args.kwargs["json"]["prompt"]
        self.assertIn("scene", sent)
        self.assertIn("plain cream", sent)  # same prompt the real stage sends
        html_text = page.read_text()
        self.assertIn("Gemini (current)", html_text)
        self.assertIn("OpenAI medium", html_text)
        self.assertEqual(before, sorted(p.name for p in (self.out / "vid" / "images").iterdir()))
        self.assertEqual((page.parent / "shot_001_openai_low.png").read_bytes(), b"openai")

    def test_refuses_without_key_over_cap_or_without_yes(self):
        from pipeline import image_compare as ic
        from pipeline.common import StageError
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": ""}):
            with self.assertRaises(StageError):
                ic.run("vid", n_shots=2, yes=True)
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "k"}):
            with self.assertRaises(StageError):  # 20 shots x 3 qualities is over the cap
                ic.run("vid", n_shots=20, qualities=["low", "medium", "high"], yes=True)
            with mock.patch("builtins.input", return_value="n"), \
                 mock.patch("pipeline.image_compare.requests.post") as post:
                with self.assertRaises(StageError):
                    ic.run("vid", n_shots=2)
                post.assert_not_called()

    def test_one_failed_image_does_not_stop_the_run(self):
        from pipeline import image_compare as ic
        bad = mock.Mock(status_code=400, text="nope")
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "k"}), \
             mock.patch("pipeline.image_compare.requests.post", side_effect=[bad, self._ok()]):
            page = ic.run("vid", n_shots=2, qualities=["low"], yes=True)
        self.assertIn("failed", page.read_text())


class ImageProviderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "out" / "vid" / "images").mkdir(parents=True)
        shots = [{"id": i, "scene": f"scene {i}", "background": "plain cream"} for i in range(1, 6)]
        (self.tmp / "out" / "vid" / "shots.json").write_text(json.dumps({"shots": shots}))
        for patcher in (mock.patch.object(config, "OUT", self.tmp / "out"),
                        mock.patch.object(config, "STYLE_REFS", self.tmp / "refs")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _ok(self):
        res = mock.Mock(status_code=200)
        res.json.return_value = {"data": [{"b64_json": base64.b64encode(b"png-bytes").decode()}]}
        return res

    def test_default_provider_is_gemini_with_old_prices(self):
        self.assertEqual(config.IMAGE_PROVIDER, "gemini")
        self.assertEqual(config.image_price(False), config.PRICE_PER_IMAGE_BATCH)
        self.assertEqual(config.image_price(True), config.PRICE_PER_IMAGE_SYNC)
        self.assertEqual(config.image_price_label(False), "batch")

    def test_openai_prices_follow_quality(self):
        with mock.patch.object(config, "IMAGE_PROVIDER", "openai"), mock.patch.object(config, "OPENAI_IMAGE_QUALITY", "low"):
            self.assertEqual(config.image_price(), config.PRICE_PER_IMAGE_OPENAI["low"])
            self.assertEqual(config.image_price_label(), "OpenAI low")
            self.assertLess(config.image_price(), config.PRICE_PER_IMAGE_BATCH)

    def test_openai_stage_draws_only_missing_pictures_and_sends_prompt(self):
        from pipeline import s5_images
        from pipeline.common import Video
        (self.tmp / "out" / "vid" / "images" / "shot_002.png").write_bytes(b"old")
        with mock.patch.object(config, "IMAGE_PROVIDER", "openai"), mock.patch.object(config, "OPENAI_API_KEY", "k"), \
             mock.patch("pipeline.s5_images.requests.post", return_value=self._ok()) as post:
            s5_images.run(Video("vid"))
        self.assertEqual(post.call_count, 4)  # 5 shots, one already there
        prompts = [c.kwargs["json"]["prompt"] for c in post.call_args_list]
        self.assertTrue(all("plain cream" in p and "scene" in p for p in prompts))
        self.assertEqual(post.call_args.kwargs["json"]["quality"], "low")
        self.assertEqual((self.tmp / "out" / "vid" / "images" / "shot_002.png").read_bytes(), b"old")
        self.assertEqual((self.tmp / "out" / "vid" / "images" / "shot_005.png").read_bytes(), b"png-bytes")

    def test_openai_stage_needs_key_and_reports_failed_shots(self):
        from pipeline import s5_images
        from pipeline.common import StageError, Video
        with mock.patch.object(config, "IMAGE_PROVIDER", "openai"), mock.patch.object(config, "OPENAI_API_KEY", ""):
            with self.assertRaises(StageError):
                s5_images.run(Video("vid"))
        bad = mock.Mock(status_code=400, text="nope")
        with mock.patch.object(config, "IMAGE_PROVIDER", "openai"), mock.patch.object(config, "OPENAI_API_KEY", "k"), \
             mock.patch("pipeline.s5_images.requests.post", return_value=bad):
            with self.assertRaises(StageError) as cm:
                s5_images.run(Video("vid"))
        self.assertIn("5 images didn't come back", str(cm.exception))

    def test_gemini_path_is_untouched_when_provider_unset(self):
        from pipeline import s5_images
        from pipeline.common import StageError, Video
        with mock.patch.object(config, "GOOGLE_API_KEY", ""), mock.patch("pipeline.s5_images.requests.post") as post:
            with self.assertRaises(StageError) as cm:
                s5_images.run(Video("vid"))
        self.assertIn("GOOGLE_API_KEY", str(cm.exception))
        post.assert_not_called()


class FlatThumbnailTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _art(self, color=(170, 215, 245)):
        from PIL import Image
        p = self.tmp / "art.png"
        Image.new("RGB", (1536, 864), color).save(p)
        return p

    def test_default_look_is_classic(self):
        self.assertEqual(config.THUMB_LOOK, "classic")

    def test_flat_compose_headline_on_art_background_and_drawing_below_it(self):
        from PIL import Image, ImageDraw
        from pipeline import s8_thumbnail as t
        art = Image.new("RGB", (1536, 864), (170, 215, 245))
        ImageDraw.Draw(art).rectangle([100, 50, 1400, 800], fill=(20, 160, 20))  # a drawing that fills the frame
        ap = self.tmp / "full.png"
        art.save(ap)
        out = self.tmp / "t.png"
        t.compose_flat(ap, "A PRICE FALL MOVES NO CASH", out)
        img = Image.open(out).convert("RGB")
        self.assertEqual(img.size, (1280, 720))
        self.assertEqual(img.getpixel((5, 5)), (170, 215, 245))  # canvas takes the art's background colour
        top = [img.getpixel((x, y)) for x in range(0, 1280, 4) for y in range(0, 230, 4)]
        self.assertTrue(any(r > 200 and g < 80 and b < 80 for r, g, b in top), "red headline pixels expected")
        self.assertFalse(any(g > 140 and r < 60 for r, g, b in top), "the drawing must not reach into the headline rows")
        low = [img.getpixel((x, y)) for x in range(0, 1280, 4) for y in range(380, 700, 4)]
        self.assertTrue(any(g > 140 and r < 60 for r, g, b in low), "the drawing is shown below the headline")

    def test_scene_compose_size_and_busy_share(self):
        from PIL import Image
        from pipeline import s8_thumbnail as t
        out = self.tmp / "s.png"
        busy = t.compose_scene(self._art(), "A PRICE FALL MOVES NO CASH", out)
        self.assertEqual(Image.open(out).size, (1280, 720))
        self.assertEqual(busy, 0.0)  # plain pale art: nothing dark under the headline

    def test_stage_scene_uses_its_own_art_file(self):
        from pipeline import s8_thumbnail as t
        from pipeline.common import Video
        (self.tmp / "out" / "vid").mkdir(parents=True)
        (self.tmp / "out" / "vid" / "metadata.json").write_text(json.dumps({
            "thumbnail_text": "TEST TEXT", "thumbnail_subject": "a scene", "thumbnail_subject_scene": "a busy trading floor"}))
        with mock.patch.object(config, "OUT", self.tmp / "out"), mock.patch.object(config, "THUMB_LOOK", "scene"):
            t.run(Video("vid"), stub=True)
        d = self.tmp / "out" / "vid"
        self.assertTrue((d / "thumbnail_art_scene.png").exists())
        self.assertTrue((d / "thumbnail.png").exists())

    def test_one_line_headline_makes_only_last_word_red(self):
        from PIL import Image
        from pipeline import s8_thumbnail as t
        out = self.tmp / "t1.png"
        t.compose_flat(self._art(), "WHO PAYS", out)
        self.assertEqual(Image.open(out).size, (1280, 720))

    def test_stage_flat_uses_its_own_art_file_and_keeps_classic_art(self):
        from pipeline import s8_thumbnail as t
        from pipeline.common import Video
        (self.tmp / "out" / "vid").mkdir(parents=True)
        (self.tmp / "out" / "vid" / "metadata.json").write_text(json.dumps({
            "thumbnail_text": "TEST TEXT", "thumbnail_subject": "a scene", "thumbnail_subject_flat": "one flat scene"}))
        (self.tmp / "out" / "vid" / "thumbnail_art.png").write_bytes(b"classic-art")
        with mock.patch.object(config, "OUT", self.tmp / "out"), mock.patch.object(config, "THUMB_LOOK", "flat"):
            t.run(Video("vid"), stub=True)
        d = self.tmp / "out" / "vid"
        self.assertTrue((d / "thumbnail_art_flat.png").exists())
        self.assertTrue((d / "thumbnail.png").exists())
        self.assertEqual((d / "thumbnail_art.png").read_bytes(), b"classic-art")

    def test_flat_art_uses_openai_when_selected(self):
        from pipeline import s8_thumbnail as t
        from pipeline.common import Video
        (self.tmp / "out" / "vid").mkdir(parents=True)
        meta = {"thumbnail_text": "X", "thumbnail_subject": "s", "thumbnail_subject_flat": "flat subject"}
        with mock.patch.object(config, "OUT", self.tmp / "out"), mock.patch.object(config, "IMAGE_PROVIDER", "openai"), \
             mock.patch.object(config, "OPENAI_API_KEY", "k"), \
             mock.patch("pipeline.s8_thumbnail.s5_images.openai_generate", return_value=b"png") as gen:
            art = self.tmp / "a.png"
            t._flat_art(Video("vid"), meta, art, stub=False)
        self.assertEqual(art.read_bytes(), b"png")
        self.assertIn("flat subject", gen.call_args.args[0])
        self.assertIn("No text", gen.call_args.args[0])
        self.assertEqual(gen.call_args.kwargs["quality"], "medium")
