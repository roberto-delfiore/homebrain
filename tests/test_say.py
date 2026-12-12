"""Tests for bot/say.py, the short progress line sent before a long job. No network: Telegram is mocked."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot"))
import say  # noqa: E402


class TestSay(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = {"TELEGRAM_BOT_TOKEN": "123:secret", "TELEGRAM_CHAT_ID": "42", "AGENT_STATE_DIR": self.tmp.name,
                    "AGENT_TURN": "turn-1"}

    def run_say(self, argv, env=None):
        out = io.StringIO()
        with mock.patch.object(say, "send", return_value=True) as sent, redirect_stdout(out):
            code = say.main(argv, self.env if env is None else env)
        return code, sent, out.getvalue()

    def test_sends_one_short_line_to_the_bots_own_chat(self):
        code, sent, out = self.run_say(["Opening the airline site,\n a few minutes."])
        self.assertEqual(code, 0)
        sent.assert_called_once_with("123:secret", "42", "Opening the airline site, a few minutes.")
        self.assertNotIn("secret", out)

    def test_long_text_is_cut_and_the_token_never_goes_out(self):
        _, sent, _ = self.run_say(["x" * 500 + " 123:secret"])
        text = sent.call_args[0][2]
        self.assertLessEqual(len(text), say.MAX_CHARS)
        _, sent, _ = self.run_say(["token 123:secret here"], dict(self.env, AGENT_TURN="turn-2"))
        self.assertEqual(sent.call_args[0][2], "token [token] here")

    def test_at_most_four_per_reply_then_a_new_reply_starts_again(self):
        for _ in range(say.MAX_PER_REPLY):
            self.assertTrue(self.run_say(["working"])[1].called)
        code, sent, out = self.run_say(["once more"])
        self.assertFalse(sent.called)
        self.assertIn("nothing sent", out)
        self.assertTrue(self.run_say(["next reply"], dict(self.env, AGENT_TURN="turn-2"))[1].called)

    def test_without_a_turn_the_count_lasts_an_hour(self):
        for _ in range(say.MAX_PER_REPLY):
            self.assertTrue(say.take_slot(self.tmp.name, "", now=1000))
        self.assertFalse(say.take_slot(self.tmp.name, "", now=2000))
        self.assertTrue(say.take_slot(self.tmp.name, "", now=1000 + say.WINDOW + 1))

    def test_refuses_without_the_bot_settings_or_with_more_arguments(self):
        for env in ({}, dict(self.env, TELEGRAM_CHAT_ID="0"), dict(self.env, AGENT_STATE_DIR="")):
            with mock.patch("sys.stderr", io.StringIO()):
                code, sent, _ = self.run_say(["hi"], env)
            self.assertEqual(code, 1)
            self.assertFalse(sent.called)
        with mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(self.run_say(["a", "b"])[0], 2)
            self.assertEqual(self.run_say(["  "])[0], 2)

    def test_network_error_is_reported_without_the_url(self):
        out = io.StringIO()
        err = OSError("https://api.telegram.org/bot123:secret/sendMessage failed")
        with mock.patch.object(say.urllib.request, "urlopen", side_effect=err), redirect_stdout(out):
            self.assertEqual(say.main(["hi"], self.env), 0)
        self.assertNotIn("secret", out.getvalue())
        self.assertIn("not sent", out.getvalue())

    def test_count_file_is_small_json(self):
        say.take_slot(self.tmp.name, "t")
        with open(os.path.join(self.tmp.name, "say_count.json")) as f:
            self.assertEqual(json.load(f)["n"], 1)


if __name__ == "__main__":
    unittest.main()
