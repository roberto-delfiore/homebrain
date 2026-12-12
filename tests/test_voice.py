"""Tests for bot/voice.py and the voice parts of the bot. Standard library only, no audio, no network.

`say`, Piper and whisper are replaced with small recorders or fake programs.
Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bot"))

import voice  # noqa: E402
from test_bot import BotCase  # noqa: E402


def tokens(*pairs):
    return {"transcription": [{"text": "", "tokens": [{"text": t, "p": p} for t, p in pairs]}]}


class TestSpecs(unittest.TestCase):
    def test_valid_specs(self):
        self.assertEqual(voice.parse("Samantha"), ("say", "Samantha", 1.0))
        self.assertEqual(voice.parse("say:Alice/1.15"), ("say", "Alice", 1.15))
        self.assertEqual(voice.parse("piper:it_IT-serena-medium/1.3"), ("piper", "it_IT-serena-medium", 1.3))
        self.assertEqual(voice.parse("Eddy (Italian (Italy))"), ("say", "Eddy (Italian (Italy))", 1.0))

    def test_invalid_specs(self):
        for bad in ("", "piper:", "say:a;rm -rf /", "../../etc/passwd", "piper:../x", "Alice/9.99", "Alice/0.1",
                    "$(whoami)", "a" * 80, "x\nlinebreak"):
            self.assertIsNone(voice.parse(bad), bad)

    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(voice.load(tmp, "Fred"), "Fred")
            voice.save(tmp, "Samantha/1.1")
            self.assertEqual(voice.load(tmp, "Fred"), "Samantha/1.1")
            with open(tmp + "/voice.json", "w") as f:
                json.dump({"voice": "x; rm -rf /"}, f)  # a damaged or hand-edited file falls back
            self.assertEqual(voice.load(tmp, "Fred"), "Fred")

    def test_check_say_voice_against_the_list(self):
        listing = "Alice               it_IT    # Ciao\nSamantha            en_US    # Hello\n"
        run = lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=listing, stderr="")
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertEqual(voice.say_voices(run), [("Alice", "it_IT"), ("Samantha", "en_US")])
            self.assertEqual(voice.check("Samantha", run), "")
            self.assertIn("no system voice", voice.check("Nobody", run))
            self.assertIn("not a voice", voice.check("a;b", run))

    def test_check_piper_model_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("did not find", voice.check("piper:ana", piper_models=tmp))
            open(tmp + "/ana.onnx", "w").close()
            self.assertEqual(voice.check("piper:ana", piper_models=tmp), "")


class TestSpeakable(unittest.TestCase):
    def test_links_code_and_marks_are_removed(self):
        text = "See [the docs](https://example.com/a) or https://example.com/b.\n- first\n- second\n`ls -la` and **bold** ~/notes/a.md"
        out = voice.speakable(text)
        for gone in ("http", "**", "`", "~/notes", "- first"):
            self.assertNotIn(gone, out)
        self.assertIn("the docs", out)
        self.assertIn("first", out)
        self.assertIn("ls -la", out)

    def test_code_blocks_and_emoji_go(self):
        out = voice.speakable("Done \U0001F389\n```\nprint(1)\n```\nBye")
        self.assertNotIn("print", out)
        self.assertNotIn("\U0001F389", out)
        self.assertIn("Done", out)
        self.assertIn("Bye", out)

    def test_is_short(self):
        self.assertTrue(voice.is_short("one two three"))
        self.assertFalse(voice.is_short("word " * 200))


class TestSynthesize(unittest.TestCase):
    def test_say_with_name_and_speed(self):
        calls = []
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(sys, "platform", "darwin"):
                voice.synthesize("Hello", "Alice/1.25", tmp + "/v.aiff", tmp, run=lambda cmd, **k: calls.append(cmd))
            self.assertEqual(open(tmp + "/t.txt").read(), "Hello")
        cmd = calls[0]
        self.assertEqual(cmd[:2], ["say", "-f"])
        self.assertEqual(cmd[cmd.index("-v") + 1], "Alice")
        self.assertEqual(cmd[cmd.index("-r") + 1], str(int(175 / 1.25)))

    def test_default_voice_has_no_flags(self):
        calls = []
        with tempfile.TemporaryDirectory() as tmp:
            voice.synthesize("Hi", "", tmp + "/v.aiff", tmp, run=lambda cmd, **k: calls.append(cmd))
        self.assertNotIn("-v", calls[0])
        self.assertNotIn("-r", calls[0])

    def test_piper_gets_text_on_stdin_and_a_model_path(self):
        calls = []
        with tempfile.TemporaryDirectory() as tmp:
            voice.synthesize("Ciao", "piper:ana/1.15", tmp + "/v.wav", tmp, "/bin/piper", "~/models",
                             run=lambda cmd, **k: calls.append((cmd, k)))
        cmd, kw = calls[0]
        self.assertEqual(cmd[0], "/bin/piper")
        self.assertTrue(cmd[cmd.index("-m") + 1].endswith("/models/ana.onnx"))
        self.assertNotIn("~", cmd[cmd.index("-m") + 1])
        self.assertEqual(cmd[cmd.index("--length-scale") + 1], "1.15")
        self.assertEqual(kw["input"], "Ciao")


class TestDoubtfulWords(unittest.TestCase):
    def test_low_probability_words_are_listed(self):
        data = tokens((" Call", 0.99), (" Da", 0.3), ("na", 0.9), (" on", 0.95), (" Tuesday", 0.97), (".", 0.9),
                      ("[_TT_50]", 0.1))
        self.assertEqual(voice.doubtful_words(data), ["Dana"])

    def test_figures_and_dedupe_and_cap(self):
        data = tokens((" pay", 0.9), (" 3", 0.2), ("80", 0.4), (" euro", 0.9), (" 3", 0.2), ("80", 0.4))
        self.assertEqual(voice.doubtful_words(data), ["380"])
        many = tokens(*[(f" w{i}", 0.1) for i in range(30)])
        self.assertEqual(len(voice.doubtful_words(many)), voice.MAX_DOUBTFUL)

    def test_odd_input_gives_nothing(self):
        for data in ({}, [], {"transcription": []}, {"transcription": [{"tokens": []}]}):
            self.assertEqual(voice.doubtful_words(data), [])

    def test_transcript_format(self):
        self.assertEqual(voice.transcript("hello  there", []), "[voice transcript] hello there")
        out = voice.transcript("hi", ["Dana"])
        self.assertTrue(out.startswith("[voice transcript] hi\n"))
        self.assertIn("Dana", out)
        self.assertEqual(voice.transcript("  ", []), "[empty or unintelligible voice message]")


class TestWhisperRun(unittest.TestCase):
    def fake_whisper(self, tmp, body):
        path = tmp + "/whisper-cli"
        with open(path, "w") as f:
            f.write(f"#!{sys.executable} -I\nimport sys, json\nargs = sys.argv\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        return path

    def test_json_gives_text_and_doubts(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = {"transcription": [{"text": " Call Dana", "tokens": [
                {"text": " Call", "p": 0.9}, {"text": " Da", "p": 0.2}, {"text": "na", "p": 0.9}]}]}
            exe = self.fake_whisper(tmp, f"open(args[args.index('-of') + 1] + '.json', 'w').write(json.dumps({data!r}))\n"
                                         "print('ignored')\n")
            text, doubtful = voice.run_whisper("x.wav", exe, "m.bin", "en", "hint", tmp)
        self.assertEqual((text, doubtful), ("Call Dana", ["Dana"]))

    def test_without_json_the_stdout_text_is_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = self.fake_whisper(tmp, "print('  just   text ')\n")
            self.assertEqual(voice.run_whisper("x.wav", exe, "m.bin", "en", "hint", tmp), ("just text", []))

    def test_vocabulary_becomes_a_hint(self):
        with tempfile.TemporaryDirectory() as vault:
            self.assertNotIn("Names", voice.whisper_prompt(vault))
            os.makedirs(vault + "/.agent")
            with open(vault + "/.agent/vocabulary.txt", "w") as f:
                f.write("# names\nDana\n\nSpringfield\n")
            prompt = voice.whisper_prompt(vault)
            self.assertIn("Dana, Springfield", prompt)
            self.assertNotIn("# names", prompt)


class TestPiperVoices(unittest.TestCase):
    def test_table_filters_by_gender(self):
        females = [v["model"] for v in voice.piper_voices("it_IT", "female")]
        self.assertEqual(females, ["it_IT-serena-medium", "it_IT-paola-medium"])
        self.assertEqual([v["gender"] for v in voice.piper_voices("en", "male")], ["male", "male"])
        self.assertEqual(len(voice.piper_voices("it", "neutral")), len(voice.piper_voices("it")))
        self.assertEqual(voice.piper_voices("xx"), [])
        for lang in voice.PIPER_VOICES:  # every language has both genders
            self.assertEqual({v["gender"] for v in voice.piper_voices(lang)}, {"female", "male"})

    def test_defaults_and_urls(self):
        self.assertEqual(voice.default_voice("it"), "piper:it_IT-serena-medium/1.15")
        self.assertTrue(voice.default_voice("en").startswith("piper:en_US-lessac-medium/"))
        self.assertEqual(voice.model_url("en_US-hfc_male-medium"), voice.PIPER_HF +
                         "en/en_US/hfc_male/medium/en_US-hfc_male-medium.onnx")
        self.assertEqual(voice.system_gender("Luca"), "male")
        self.assertEqual(voice.system_gender("Microsoft Elsa Desktop"), "female")
        self.assertEqual(voice.system_gender("Eddy (Italian (Italy))"), "male")
        self.assertEqual(voice.system_gender("Nobody"), "")

    def test_fetch_checks_the_table_and_the_checksum(self):
        good = b"model"
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(voice.PIPER_VOICES, {"xx": [("xx_XX-ana-medium", "female", "medium",
                                                             voice.hashlib.md5(good).hexdigest())]}):
            self.assertIn("not one of", voice.fetch_model("it_IT-other-medium", tmp, get=lambda *a, **k: good))
            self.assertIn("checksum", voice.fetch_model("xx_XX-ana-medium", tmp, get=lambda *a, **k: b"bad"))
            self.assertFalse(os.path.exists(tmp + "/xx_XX-ana-medium.onnx"))
            self.assertEqual(voice.fetch_model("xx_XX-ana-medium", tmp, get=lambda *a, **k: good), "")
            self.assertTrue(os.path.isfile(tmp + "/xx_XX-ana-medium.onnx.json"))
            self.assertEqual(voice.check("piper:xx_XX-ana-medium", piper_models=tmp), "")


class TestBotVoice(BotCase):
    def setUp(self):
        super().setUp()
        self.spoken = []
        self.real_send_voice = self.bot.send_voice
        self.bot.send_voice = lambda text, spec=None: self.spoken.append((spec, text) if spec else text)

    def texts(self):
        return [t for t, _ in self.sent]

    def test_short_answer_to_a_voice_note_comes_back_as_voice(self):
        self.bot.deliver("Sure, the meeting is at 10.", 1, voice_in=True)
        self.assertEqual(self.spoken, ["Sure, the meeting is at 10."])
        self.assertEqual(self.sent, [])

    def test_typed_message_gets_text(self):
        self.bot.deliver("Sure, the meeting is at 10.", 1)
        self.assertEqual(self.spoken, [])
        self.assertEqual(self.texts(), ["Sure, the meeting is at 10."])

    def test_long_answer_stays_text(self):
        self.bot.deliver("word " * 200, 1, voice_in=True)
        self.assertEqual(self.spoken, [])
        self.assertEqual(len(self.texts()), 1)

    def test_files_and_drafts_stay_text(self):
        self.bot.send_file = lambda path, photo=False: ""
        self.bot.deliver("Here it is.\nFILE: /tmp/a.pdf", 1, voice_in=True)
        self.bot.deliver("Draft ready.\nDRAFT_TO_SEND: r-1 reply", 1, voice_in=True)
        self.assertEqual(self.spoken, [])
        self.assertEqual(len(self.texts()), 2)

    def test_can_be_turned_off(self):
        self.bot.VOICE_REPLY = "off"
        self.bot.deliver("Short.", 1, voice_in=True)
        self.assertEqual(self.spoken, [])
        self.assertEqual(self.texts(), ["Short."])

    def test_explicit_voice_block_is_kept(self):
        self.bot.deliver("Text part.\nVOICE: spoken part", 1, voice_in=True)
        self.assertEqual(self.spoken, ["spoken part"])
        self.assertEqual(self.texts(), ["Text part."])

    def test_voice_set_line_changes_the_voice(self):
        with mock.patch.object(self.bot.voice_lib, "say_voices", return_value=[("Alice", "it_IT")]):
            self.bot.deliver("Done.\nVOICE_SET: Alice/1.15", 1)
        self.assertEqual(voice.load(self.bot.STATE), "Alice/1.15")
        self.assertIn("Voice changed to Alice/1.15.", self.texts()[0])

    def test_voice_set_with_a_bad_name_changes_nothing(self):
        with mock.patch.object(self.bot.voice_lib, "say_voices", return_value=[("Alice", "it_IT")]):
            self.bot.deliver("Ok.\nVOICE_SET: Nobody", 1)
        self.assertEqual(voice.load(self.bot.STATE, "none"), "none")
        self.assertIn("no system voice", self.texts()[0])

    def test_voice_command_shows_menu_and_sets_without_a_model(self):
        self.bot.WHISPER_LANG = "it"
        with mock.patch.object(self.bot.voice_lib, "say_voices", return_value=[("Alice", "it_IT"), ("Fred", "en_US")]):
            self.bot.handle("/voice")
            self.bot.handle("/voice Alice")
        self.assertIn("Alice", self.texts()[0])
        self.assertNotIn("Fred", self.texts()[0])
        self.assertIn("Voice changed to Alice", self.texts()[1])
        self.assertEqual(self.fake_calls(), [])  # no tokens used

    def test_menu_lists_curated_piper_voices_and_system_voices(self):
        self.bot.WHISPER_LANG = "it"
        self.bot.system_voices.cache_clear()
        with mock.patch.object(self.bot.voice_lib, "say_voices", return_value=[("Luca", "it_IT")]), \
                mock.patch.object(self.bot, "piper_ready", return_value=True):
            menu = self.bot.voice_menu()
        self.bot.system_voices.cache_clear()
        self.assertIn("piper:it_IT-serena-medium/1.15 (female, medium quality, downloadable)", menu)
        self.assertIn("it_IT-riccardo-x_low", menu)
        self.assertIn("Luca (system voice, male)", menu)

    def test_first_meeting_offers_gender_coherent_voices_after_mixed_names(self):
        self.bot.WHISPER_LANG = "it"
        self.bot.system_voices.cache_clear()
        with mock.patch.object(self.bot.voice_lib, "say_voices", return_value=[("Alice", "it_IT")]), \
                mock.patch.object(self.bot, "piper_ready", return_value=True):
            note = self.bot.first_meeting_note()
        self.bot.system_voices.cache_clear()
        self.assertIn("one female, one male and one neutral name, never only female", note)
        self.assertIn("female name gets female voices, a male name male voices, a neutral name both", note)
        self.assertIn("voice.py\" fetch <model>", note)
        self.assertIn("VOICE_SAMPLE:", note)
        self.assertIn("Alice (system voice, female)", note)

    def test_voice_sample_lines_are_spoken_with_that_voice(self):
        with mock.patch.object(self.bot.voice_lib, "say_voices", return_value=[("Alice", "it_IT")]):
            self.bot.deliver("Here they are.\nVOICE_SAMPLE: Alice | Ciao, sono io.\nVOICE_SAMPLE: Nobody | x", 1)
        self.assertEqual(self.spoken, [("Alice", "Ciao, sono io.")])
        self.assertEqual(self.texts()[0], "Here they are.")
        self.assertIn("could not play a sample of Nobody", self.texts()[1])

    def test_handle_marks_voice_input(self):
        seen = []
        self.bot.ask_claude = lambda text, **k: ("Yes.", 1)
        self.bot.deliver = lambda reply, tok, voice_in=False, chat=False: seen.append(voice_in)
        self.bot.handle("[voice transcript] is it today")
        self.bot.handle("is it today")
        self.assertEqual(seen, [True, False])

    def test_note_about_doubtful_words_does_not_break_send_detection(self):
        text = "[voice transcript] send\n[whisper was unsure about: Dana, invoice, tomorrow. If one of these matters.]"
        self.assertTrue(self.bot.is_send(text))

    def test_send_voice_uses_the_saved_voice(self):
        bot = self.bot
        voice.save(bot.STATE, "Alice")
        calls = []

        def fake_run(cmd, **k):
            calls.append(cmd)
            if cmd[0].endswith("ffmpeg"):
                open(cmd[-1], "wb").write(b"ogg")
            return subprocess.CompletedProcess(cmd, 0)
        posted = []
        bot.post_file = lambda *a, **k: posted.append((a, k))
        bot.tool = lambda name: "/tools/" + name
        with mock.patch.object(bot.subprocess, "run", fake_run), mock.patch.object(sys, "platform", "darwin"):
            self.real_send_voice("Hello **there** https://example.com")
        say = [c for c in calls if c[0] == "say"][0]
        self.assertEqual(say[say.index("-v") + 1], "Alice")
        self.assertEqual(posted[0][0][0], "sendVoice")
        self.assertEqual(posted[0][1]["caption"], "Hello there")


if __name__ == "__main__":
    unittest.main()
