"""Tests for bot/usage.py, bot/fillers.py and how the bot and night.py use them. Standard library only, no network,
no real claude: the limits come from tests/fake_claude.py.

Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

from test_bot import BotCase, load_bot

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


usage = load("agent_usage", "bot/usage.py")
fillers = load("agent_fillers", "bot/fillers.py")
night = load("agent_night", "automations/night.py")

NOW = datetime(2026, 11, 24, 15, 0)  # a Tuesday afternoon


def reading(**over):
    # A usage.json as read at NOW: 40% of the week gone with 62% of the week passed, window resets in an hour
    st = {"read": "2026-11-24 14:59", "t": NOW.timestamp() - 60, "session_pct": 20, "session_reset": "2026-11-24 16:00",
          "week_pct": 40, "week_reset": "2026-11-27 06:00", "projection_pct": 64, "level": "ok", "limits": []}
    st.update(over)
    return st


class TestParseAndLevel(unittest.TestCase):
    def test_reset_with_date_and_time(self):
        self.assertEqual(usage.parse_reset("Nov 26 at 6am", NOW), datetime(2026, 11, 26, 6, 0))
        self.assertEqual(usage.parse_reset("Dec 2 at 6:30pm", NOW), datetime(2026, 12, 2, 18, 30))
        self.assertEqual(usage.parse_reset("Nov 26, 6am", NOW), datetime(2026, 11, 26, 6, 0))

    def test_reset_with_only_a_time_is_the_next_one(self):
        self.assertEqual(usage.parse_reset("4pm", NOW), datetime(2026, 11, 24, 16, 0))
        self.assertEqual(usage.parse_reset("9am", NOW), datetime(2026, 11, 25, 9, 0))

    def test_noon_and_midnight(self):
        self.assertEqual(usage.parse_reset("12pm", NOW), datetime(2026, 11, 25, 12, 0))
        self.assertEqual(usage.parse_reset("12am", NOW), datetime(2026, 11, 25, 0, 0))

    def test_a_date_that_already_passed_is_next_year(self):
        self.assertEqual(usage.parse_reset("Jan 3 at 8am", NOW), datetime(2027, 1, 3, 8, 0))

    def test_text_that_is_not_a_time_gives_none(self):
        for s in ("", None, "soon", "Foo 3 at 9am", "Feb 31 at 9am"):
            self.assertIsNone(usage.parse_reset(s, NOW), s)

    def test_level_ok_watch_critical(self):
        reset = NOW + timedelta(days=3)  # a bit over half of the week has passed
        self.assertEqual(usage.level(10, 30, reset, NOW)[0], "ok")
        self.assertEqual(usage.level(75, 30, reset, NOW)[0], "watch")  # 5 hour window high
        self.assertEqual(usage.level(10, 76, NOW + timedelta(days=1), NOW)[0], "watch")  # week high
        self.assertEqual(usage.level(95, 30, reset, NOW)[0], "critical")
        self.assertEqual(usage.level(10, 91, reset, NOW)[0], "critical")

    def test_level_follows_the_pace_of_the_week(self):
        reset = NOW + timedelta(days=3.5)  # exactly half the week has passed
        self.assertEqual(usage.level(10, 52, reset, NOW), ("watch", 104))
        self.assertEqual(usage.level(10, 55, reset, NOW), ("critical", 110))

    def test_early_in_the_week_the_pace_is_not_trusted(self):
        reset = NOW + timedelta(days=6.5)  # 7% of the week
        self.assertEqual(usage.level(10, 20, reset, NOW), ("ok", None))


class StateCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = os.path.join(self.tmp.name, "vault", ".agent", "telegram")
        self.fake = os.path.join(self.tmp.name, "claude")
        with open(self.fake, "w") as f:
            f.write(f"#!/bin/sh\nexec {sys.executable} -I {HERE}/fake_claude.py \"$@\"\n")
        os.chmod(self.fake, 0o755)

    def put(self, name, data):
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, name), "w") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))


class TestReadingTheLimits(StateCase):
    TEXT = ("Current session: 28% used · resets 9pm\n"
            "Current week (all models): 51% used · resets Nov 26 at 6am\n")

    def test_reads_both_limits_and_writes_the_state(self):
        with mock.patch.dict(os.environ, {"FAKE_USAGE_TEXT": self.TEXT}):
            st = usage.read_limits(self.state, self.fake, now=NOW)
        self.assertEqual((st["session_pct"], st["week_pct"]), (28, 51))
        self.assertEqual(st["session_reset"], "2026-11-24 21:00")
        self.assertEqual(st["week_reset"], "2026-11-26 06:00")
        self.assertEqual(st["level"], "ok")
        self.assertEqual(usage.load(self.state)["week_pct"], 51)
        history = open(os.path.join(self.state, "usage_history.jsonl")).read().splitlines()
        self.assertEqual(json.loads(history[0])["week_pct"], 51)

    def test_the_state_file_is_replaced_whole(self):
        with mock.patch.dict(os.environ, {"FAKE_USAGE_TEXT": self.TEXT}):
            usage.read_limits(self.state, self.fake, now=NOW)
        self.assertEqual(sorted(os.listdir(self.state)), ["usage.json", "usage_history.jsonl"])

    def test_two_readers_at_once_do_not_trip_over_each_other(self):
        # Owner and a profile share the state folder (bug seen in the trial:
        # a fixed usage.json.tmp moved away by the other writer)
        import threading
        errors = []
        def run():
            try:
                for _ in range(5):
                    usage.read_limits(self.state, self.fake, now=NOW)
            except Exception as e:
                errors.append(e)
        with mock.patch.dict(os.environ, {"FAKE_USAGE_TEXT": self.TEXT}):
            ts = [threading.Thread(target=run) for _ in range(4)]
            for t in ts: t.start()
            for t in ts: t.join()
        self.assertEqual(errors, [])
        self.assertEqual(sorted(os.listdir(self.state)), ["usage.json", "usage_history.jsonl"])

    def test_an_unknown_format_raises_and_leaves_the_old_reading(self):
        self.put("usage.json", reading())
        with mock.patch.dict(os.environ, {"FAKE_USAGE_TEXT": "Please log in first"}):
            with self.assertRaises(RuntimeError) as cm:
                usage.read_limits(self.state, self.fake, now=NOW)
        self.assertIn("not recognised", str(cm.exception))
        self.assertEqual(usage.load(self.state)["week_pct"], 40)

    def flaky(self, bad_times, cost="Estimated cost:        $0.0000\nTotal duration (API):  0s\n"):
        # A claude that prints only the session cost (or another answer without limits) the first bad_times calls
        path, count = os.path.join(self.tmp.name, "flaky"), os.path.join(self.tmp.name, "count")
        with open(path, "w") as f:
            f.write(f"#!{sys.executable} -I\nimport json, os\n"
                    f"n = int(open({count!r}).read()) if os.path.exists({count!r}) else 0\n"
                    f"open({count!r}, 'w').write(str(n + 1))\n"
                    f"print(json.dumps({{'result': {cost!r} if n < {bad_times} else {self.TEXT!r}}}))\n")
        os.chmod(path, 0o755)
        return path, count

    def test_a_cost_only_answer_is_asked_again(self):
        path, count = self.flaky(1)
        st = usage.read_limits(self.state, path, now=NOW, wait=0)
        self.assertEqual(st["week_pct"], 51)
        self.assertEqual(open(count).read(), "2")

    def test_a_breakdown_without_current_lines_is_asked_again(self):
        # Seen on Windows, 2026-12-06: only the "What's contributing" part came back
        path, count = self.flaky(1, cost="You are currently using your subscription to power your Claude Code usage\n\n"
                                         "What's contributing to your usage?\nLast 24h · 170 requests\n")
        self.assertEqual(usage.read_limits(self.state, path, now=NOW, wait=0)["week_pct"], 51)
        self.assertEqual(open(count).read(), "2")

    def test_cost_only_every_time_raises_a_clear_error_and_keeps_the_old_reading(self):
        self.put("usage.json", reading())
        path, count = self.flaky(99)
        with self.assertRaises(RuntimeError) as cm:
            usage.read_limits(self.state, path, now=NOW, tries=3, wait=0)
        self.assertIn("not available right now", str(cm.exception))
        self.assertEqual(open(count).read(), "3")
        self.assertEqual(usage.load(self.state)["week_pct"], 40)

    def test_reads_the_reset_with_extra_parts_on_the_line(self):
        # Format seen on 2026-12-12: the elapsed window or day of the week sits between the percentage and the reset
        text = ("Current session: 86% used · 3h 11m of 5h · resets Nov 24 at 6:30pm (Europe/Rome)\n"
                "Current week (all models): 31% used · day 3 of 7 · resets Nov 26 at 6am (Europe/Rome)\n")
        with mock.patch.dict(os.environ, {"FAKE_USAGE_TEXT": text}):
            st = usage.read_limits(self.state, self.fake, now=NOW)
        self.assertEqual((st["session_pct"], st["week_pct"]), (86, 31))
        self.assertTrue(st["session_reset"] == "2026-11-24 18:30")
        self.assertTrue(st["week_reset"].endswith("06:00"))

    def test_the_long_lived_token_is_left_out_of_the_reading(self):
        # With CLAUDE_CODE_OAUTH_TOKEN, /usage gives only the cost: the reading must use the computer's login
        path = os.path.join(self.tmp.name, "tokencheck")
        with open(path, "w") as f:
            f.write(f"#!{sys.executable} -I\nimport json, os\n"
                    f"print(json.dumps({{'result': 'Estimated cost: $0' if os.environ.get('CLAUDE_CODE_OAUTH_TOKEN') "
                    f"else {self.TEXT!r}}}))\n")
        os.chmod(path, 0o755)
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-test"}):
            self.assertEqual(usage.read_limits(self.state, path, now=NOW, wait=0)["week_pct"], 51)
            self.assertEqual(os.environ["CLAUDE_CODE_OAUTH_TOKEN"], "sk-ant-test")

    def test_output_that_is_not_json_raises(self):
        broken = os.path.join(self.tmp.name, "broken")
        with open(broken, "w") as f:
            f.write("#!/bin/sh\necho 'not logged in'\n")
        os.chmod(broken, 0o755)
        with self.assertRaises(RuntimeError):
            usage.read_limits(self.state, broken, now=NOW)

    def test_an_old_reading_counts_as_unknown(self):
        self.put("usage.json", reading(t=time.time() - 4 * 3600))
        self.assertEqual(usage.current(self.state), {})
        self.assertEqual(usage.load(self.state)["week_pct"], 40)
        self.put("usage.json", reading(t=time.time() - 60))
        self.assertEqual(usage.current(self.state)["week_pct"], 40)

    def test_a_missing_or_broken_file_is_an_empty_reading(self):
        self.assertEqual(usage.load(self.state), {})
        self.put("usage.json", "{broken")
        self.assertEqual(usage.current(self.state), {})
        self.put("usage.json", "[1, 2]")
        self.assertEqual(usage.load(self.state), {})

    def test_summary_is_one_readable_sentence(self):
        line = usage.summary(reading())
        self.assertIn("5 hour window 20% (resets 24/11 16:00)", line)
        self.assertIn("week 40% (resets 27/11 06:00)", line)
        self.assertIn("on pace for 64%", line)
        self.assertIn("level ok", line)
        self.assertIn("unknown", usage.summary({}))

    def test_week_near_end(self):
        self.assertFalse(usage.week_near_end({}))
        self.assertFalse(usage.week_near_end(reading()))
        self.assertTrue(usage.week_near_end(reading(week_pct=91)))
        self.assertTrue(usage.week_near_end(reading(week_pct=60, projection_pct=120)))
        self.assertFalse(usage.week_near_end(reading(week_pct=40, projection_pct=120)))  # early: not yet


class TestChoosingTheModel(unittest.TestCase):
    NEAR_END = reading(week_pct=93, level="critical")

    def test_simple_messages(self):
        for t in ("done", "Thanks!", "ok", "remind me to call Bob", "yes", "good night"):
            self.assertTrue(usage.simple_message(t), t)

    def test_anything_with_substance_is_not_simple(self):
        for t in ("thanks, what is the car insurance renewal date?", "ok pay the bank transfer", "done\nand more",
                  "[voice transcript] ok", "ok " + "x" * 130, "thanks but explain the contract", "what's up"):
            self.assertFalse(usage.simple_message(t), t)

    def test_the_chat_keeps_its_model_when_the_week_is_fine(self):
        self.assertEqual(usage.pick_model("done", {}, "opus", False, "sonnet"), "opus")

    def test_auto_sends_what_matters_to_opus_and_the_rest_to_sonnet(self):
        for base in ("", "auto", "Auto"):
            self.assertEqual(usage.pick_model("done", reading(), base, False, "sonnet"), "sonnet")
            self.assertEqual(usage.pick_model("what is the weather tomorrow?", {}, base, False, "sonnet"), "sonnet")
            self.assertEqual(usage.pick_model("explain the contract", {}, base, False, "sonnet"), "opus")
            # important jobs stay on Opus even when the week is tight: a mistake there costs more than the tokens
            self.assertEqual(usage.pick_model("check the tax deadline", self.NEAR_END, base, True, "sonnet"), "opus")
            self.assertEqual(usage.pick_model("sort the old notes", {}, base, True, "same"), "sonnet")
            self.assertEqual(usage.pick_model("sort the old notes", {}, base, True, "haiku"), "haiku")
        self.assertFalse(usage.IMPORTANT.search("more information about the format"))

    def test_shopping_and_searches_in_the_background_stay_off_opus(self):
        saved = {k: getattr(usage, k) for k in ("SENSITIVE", "SIMPLE", "IMPORTANT", "JOB_IMPORTANT")}
        self.addCleanup(lambda: [setattr(usage, k, v) for k, v in saved.items()])
        usage.set_language("it")
        pick = lambda t: usage.pick_model(t, {}, "auto", True, "sonnet")
        for t in ("[filament] vuole una super offerta di filamento, massimo 20 euro",
                  "[browser] idee regalo da stampare, dai un consiglio e confronta i modelli. Guida: browser.md",
                  "[browser] find a good offer for a sofa and compare the prices",
                  "[browser] cerca un ristorante. " + "x " * 200 + "non firmare nessun contratto"):
            self.assertEqual(pick(t), "sonnet", t)
        for t in ("[browser] compila la pratica INPS", "[mail] controlla il contratto di affitto",
                  "[browser] prenota la visita: il medico chiede gli esami", "check the tax deadline"):
            self.assertEqual(pick(t), "opus", t)
        usage.add_words("sailing", jobs=True)  # the person's own words
        self.assertEqual(pick("[browser] renew the sailing licence"), "opus")

    def test_the_language_brings_its_own_words(self):
        saved = usage.SENSITIVE, usage.SIMPLE, usage.IMPORTANT
        job = usage.JOB_IMPORTANT
        self.addCleanup(lambda: setattr(usage, "JOB_IMPORTANT", job))
        self.addCleanup(lambda: (setattr(usage, "SENSITIVE", saved[0]), setattr(usage, "SIMPLE", saved[1]),
                                 setattr(usage, "IMPORTANT", saved[2])))
        self.assertEqual(usage.pick_model("fai la guida dei contributi", {}, "auto", True, "sonnet"), "sonnet")
        usage.set_language("it")
        self.assertEqual(usage.pick_model("fai la guida dei contributi", {}, "auto", True, "sonnet"), "opus")
        self.assertEqual(usage.pick_model("perché piove?", {}, "auto", False, "sonnet"), "sonnet")
        self.assertFalse(usage.simple_message("grazie, perché?"))
        self.assertEqual(usage.pick_model("grazie", self.NEAR_END, "opus", False, "sonnet"), "sonnet")

    def test_a_simple_message_goes_to_sonnet_only_when_the_week_is_nearly_used_up(self):
        self.assertEqual(usage.pick_model("done", self.NEAR_END, "opus", False, "sonnet"), "sonnet")
        self.assertEqual(usage.pick_model("explain the contract", self.NEAR_END, "opus", False, "sonnet"), "opus")

    def test_background_jobs_go_to_the_background_model(self):
        self.assertEqual(usage.pick_model("sort the old notes", reading(), "opus", True, "sonnet"), "sonnet")
        self.assertEqual(usage.pick_model("sort the old notes", {}, "", True, "haiku"), "haiku")

    def test_background_jobs_about_money_or_health_keep_the_chat_model(self):
        self.assertEqual(usage.pick_model("check the tax deadline", reading(), "opus", True, "sonnet"), "opus")
        # unless the week is nearly gone: then even those save
        self.assertEqual(usage.pick_model("check the tax deadline", self.NEAR_END, "opus", True, "sonnet"), "sonnet")

    def test_words_of_another_language(self):
        saved = usage.SENSITIVE, usage.SIMPLE, usage.IMPORTANT
        self.addCleanup(lambda: (setattr(usage, "SENSITIVE", saved[0]), setattr(usage, "SIMPLE", saved[1]),
                                 setattr(usage, "IMPORTANT", saved[2])))
        self.assertEqual(usage.pick_model("compila il modulo del comune", reading(), "opus", True, "sonnet"), "sonnet")
        usage.add_words(" modul | comune |", "fatto|grazie")
        self.assertEqual(usage.pick_model("compila il modulo del comune", reading(), "opus", True, "sonnet"), "opus")
        self.assertEqual(usage.pick_model("Fatto!", self.NEAR_END, "opus", False, "sonnet"), "sonnet")
        self.assertFalse(usage.simple_message("grazie, ma il modulo?"))
        self.assertTrue(usage.simple_message("done"))  # the English words stay
        usage.add_words("", "")  # nothing to add changes nothing
        self.assertTrue(usage.simple_message("grazie"))

    def test_same_keeps_the_chat_model_for_background_jobs(self):
        self.assertEqual(usage.pick_model("sort the old notes", reading(), "opus", True, "same"), "opus")

    def test_the_prompt_note_says_when_the_model_was_switched(self):
        self.assertEqual(usage.prompt_note({}, False), "")
        plain = usage.prompt_note(reading(), False)
        self.assertIn("week 40%", plain)
        self.assertNotIn("Sonnet", plain)
        self.assertIn("running on Sonnet", usage.prompt_note(reading(), True))


class TestLedger(StateCase):
    def run_row(self, who="chat", model="opus", tokens=100, cost=0.5, ts=None):
        usage.record(self.state, who, model, {"usage": {"input_tokens": tokens, "output_tokens": 10,
                                                        "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
                                              "total_cost_usd": cost})
        if ts:  # rewrite the timestamp of the last row
            path = os.path.join(self.state, "ledger.jsonl")
            lines = open(path).read().splitlines()
            row = json.loads(lines[-1])
            row["ts"] = ts
            lines[-1] = json.dumps(row)
            open(path, "w").write("\n".join(lines) + "\n")

    def test_a_row_has_who_model_tokens_and_weight(self):
        self.run_row(who="background", model="sonnet", tokens=2000, cost=0.25)
        (row,) = [json.loads(l) for l in open(os.path.join(self.state, "ledger.jsonl"))]
        self.assertEqual((row["who"], row["model"], row["tokens"], row["cost"]), ("background", "sonnet", 2010, 0.25))

    def test_the_default_model_is_named(self):
        self.run_row(model="")
        self.assertEqual(usage.rows(self.state, 1)[0]["model"], "default")

    def test_a_result_without_usage_still_records_a_row(self):
        usage.record(self.state, "chat", "opus", {"result": "hi"})
        self.assertEqual(usage.rows(self.state, 1)[0]["tokens"], 0)

    def test_report_by_source_and_model(self):
        self.run_row("chat", "opus", 2990)
        self.run_row("filler", "sonnet", 990)
        text = usage.report(self.state, 7)
        self.assertIn("2 runs", text)
        self.assertIn("chat 75%", text)
        self.assertIn("filler 25%", text)
        self.assertIn("opus 75%", text)
        self.assertIn("Heaviest runs", text)
        self.assertIn("Weight (list price): 1.0", text)

    def test_report_ignores_old_rows_and_broken_lines(self):
        self.run_row("chat", "opus", 3000, ts="2026-01-01 10:00")
        with open(os.path.join(self.state, "ledger.jsonl"), "a") as f:
            f.write("not json\n{\"ts\": \"x\"}\n")
        self.assertIn("No runs recorded", usage.report(self.state, 7))

    def test_report_ends_with_the_limits_when_they_are_known(self):
        self.run_row()
        self.put("usage.json", reading(t=time.time()))
        self.assertIn("level ok", usage.report(self.state, 7))

    def test_nothing_recorded_yet(self):
        self.assertIn("No runs recorded", usage.report(self.state, 7))


class TestRisingUsage(StateCase):
    def fill(self, old, new, k=2):
        # 5 older days with 5*k messages and the last 3 days with 3*k, so the rate per day only changes with the cost
        for i in range(5 * k):
            self.add("chat", old, NOW - timedelta(days=8) + timedelta(days=5) * i / (5 * k))
        for i in range(3 * k):
            self.add("chat", new, NOW - timedelta(days=3) + timedelta(days=3) * i / (3 * k))

    def add(self, who, cost, when):
        os.makedirs(self.state, exist_ok=True)
        row = {"ts": f"{when:%Y-%m-%d %H:%M}", "who": who, "key": "", "model": "opus", "tokens": 1, "cost": cost}
        with open(os.path.join(self.state, "ledger.jsonl"), "a") as f:
            f.write(json.dumps(row) + "\n")

    def test_a_jump_of_more_than_40_percent_is_reported(self):
        self.fill(0.50, 0.90)
        text = usage.rising(self.state, NOW)
        self.assertIn("+80% per chat message", text)
        self.assertIn("usage is going up", text)

    def test_a_small_change_is_not_reported(self):
        self.fill(0.50, 0.60)
        self.assertEqual(usage.rising(self.state, NOW), "")

    def test_too_few_messages_do_not_count_for_the_per_message_check(self):
        self.fill(0.50, 0.90, k=1)
        self.assertNotIn("per chat message", usage.rising(self.state, NOW))

    def test_no_history_means_no_report(self):
        self.assertEqual(usage.rising(self.state, NOW), "")
        self.add("chat", 0.5, NOW - timedelta(hours=3))  # only recent rows, nothing to compare with
        self.assertEqual(usage.rising(self.state, NOW), "")


class TestCommandLine(StateCase):
    def run_main(self, *argv):
        env = {"VAULT_DIR": os.path.join(self.tmp.name, "vault"), "CLAUDE_BIN": self.fake}
        with mock.patch("builtins.print") as out:
            code = usage.main(list(argv), env)
        return code, " ".join(str(c.args[0]) for c in out.call_args_list)

    def test_limits_reads_and_prints_one_line(self):
        with mock.patch.dict(os.environ, {"FAKE_USAGE_TEXT": TestReadingTheLimits.TEXT}):
            code, text = self.run_main("limits")
        self.assertEqual(code, 0)
        self.assertIn("week 51%", text)

    def test_report_takes_the_number_of_days(self):
        code, text = self.run_main("report", "3")
        self.assertEqual(code, 0)
        self.assertIn("last 3 days", text)

    def test_check_and_unknown_commands(self):
        self.assertEqual(self.run_main("check")[0], 0)
        self.assertEqual(self.run_main("nonsense")[0], 2)
        self.assertEqual(self.run_main()[0], 2)


class TestFillerList(StateCase):
    def test_valid_items_are_kept_in_order(self):
        self.put("f.json", [{"id": "tidy", "text": " Tidy the notes. ", "every_hours": 168}, {"id": "once", "text": "Do it"}])
        items = fillers.load_items(os.path.join(self.state, "f.json"))
        self.assertEqual([i["id"] for i in items], ["tidy", "once"])
        self.assertEqual(items[0]["text"], "Tidy the notes.")
        self.assertEqual(items[0]["every_hours"], 168)
        self.assertIsNone(items[1]["every_hours"])

    def test_broken_entries_are_skipped(self):
        self.put("f.json", [{"id": "bad id!", "text": "x"}, {"id": "ok", "text": "  "}, {"text": "no id"}, "str", 7,
                            {"id": "fine", "text": "go", "every_hours": "often"}, {"id": "neg", "text": "go", "every_hours": -2}])
        items = fillers.load_items(os.path.join(self.state, "f.json"))
        self.assertEqual([i["id"] for i in items], ["fine", "neg"])
        self.assertEqual([i["every_hours"] for i in items], [None, None])

    def test_missing_broken_or_wrong_shape_file_is_an_empty_list(self):
        path = os.path.join(self.state, "f.json")
        self.assertEqual(fillers.load_items(path), [])
        self.put("f.json", "{nope")
        self.assertEqual(fillers.load_items(path), [])
        self.put("f.json", {"id": "x", "text": "y"})
        self.assertEqual(fillers.load_items(path), [])

    def test_pick_takes_the_first_one_not_done_yet(self):
        items = [{"id": "a", "text": "A", "every_hours": None}, {"id": "b", "text": "B", "every_hours": 24}]
        self.assertEqual(fillers.pick(items, {"items": {}}, NOW)["id"], "a")
        self.assertEqual(fillers.pick(items, {"items": {"a": "2026-11-01 09:00"}}, NOW)["id"], "b")

    def test_a_repeating_item_comes_back_when_due(self):
        items = [{"id": "b", "text": "B", "every_hours": 24}]
        self.assertIsNone(fillers.pick(items, {"items": {"b": "2026-11-24 03:00"}}, NOW))
        self.assertEqual(fillers.pick(items, {"items": {"b": "2026-11-23 14:00"}}, NOW)["id"], "b")

    def test_an_item_without_repeat_runs_once(self):
        items = [{"id": "a", "text": "A", "every_hours": None}]
        self.assertIsNone(fillers.pick(items, {"items": {"a": "2025-01-01 00:00"}}, NOW))

    def test_a_garbled_date_in_the_state_makes_the_item_due(self):
        items = [{"id": "b", "text": "B", "every_hours": 24}]
        self.assertEqual(fillers.pick(items, {"items": {"b": "yesterday"}}, NOW)["id"], "b")

    def test_mark_started_keeps_what_ran_before(self):
        fillers.mark_started(self.state, {"id": "a"}, NOW)
        fillers.mark_started(self.state, {"id": "b"}, NOW + timedelta(hours=1))
        st = fillers.load_state(self.state)
        self.assertEqual(st["items"], {"a": "2026-11-24 15:00", "b": "2026-11-24 16:00"})
        self.assertEqual(st["last_start"], "2026-11-24 16:00")
        self.assertEqual(os.listdir(self.state), ["fillers_state.json"])

    def test_a_broken_state_file_starts_clean(self):
        self.put("fillers_state.json", "[[")
        self.assertEqual(fillers.load_state(self.state), {"items": {}})

    def test_the_job_text_names_the_filler_and_allows_silence(self):
        text = fillers.job_text({"id": "tidy", "text": "Tidy the notes."})
        self.assertTrue(text.startswith("[filler-tidy] "))
        self.assertIn("SILENCE", text)
        self.assertTrue(text.endswith("Tidy the notes."))


class TestFillerDecision(unittest.TestCase):
    def decide(self, st=None, now=NOW, **kw):
        args = dict(last_activity=None, busy=False, last_start=None, next_heavy=None, last_busy=0.0)
        args.update(kw)
        return fillers.decide(now, st if st is not None else reading(), **args)

    def test_room_under_the_line_starts_a_filler(self):
        self.assertEqual(self.decide(), (True, "room under the line"))

    def test_unknown_or_old_limits_never_start_one(self):
        self.assertEqual(self.decide(st={}), (False, "limits unknown"))
        self.assertEqual(self.decide(st=reading(t=NOW.timestamp() - 40 * 60)), (False, "limits not up to date"))
        self.assertEqual(self.decide(st=reading(session_reset="soon")), (False, "reset times unknown"))

    def test_limits_read_before_the_last_activity_do_not_count(self):
        why = self.decide(last_busy=NOW.timestamp() - 30)[1]
        self.assertIn("waiting for limits", why)

    def test_nothing_starts_while_something_runs_or_you_just_wrote(self):
        self.assertEqual(self.decide(busy=True), (False, "something else is running"))
        self.assertEqual(self.decide(last_activity=NOW.timestamp() - 10 * 60), (False, "you wrote recently"))
        self.assertTrue(self.decide(last_activity=NOW.timestamp() - 40 * 60)[0])

    def test_a_pause_between_fillers_and_a_heavy_task_coming(self):
        self.assertEqual(self.decide(last_start=NOW.timestamp() - 10 * 60), (False, "a filler has just started"))
        self.assertTrue(self.decide(last_start=NOW.timestamp() - 40 * 60)[0])
        self.assertEqual(self.decide(next_heavy=NOW.timestamp() + 20 * 60), (False, "a heavy task is coming"))
        self.assertTrue(self.decide(next_heavy=NOW.timestamp() + 60 * 60)[0])
        self.assertTrue(self.decide(next_heavy=NOW.timestamp() - 60)[0])  # already past

    def test_only_when_the_window_is_about_to_reset(self):
        st = reading(session_reset="2026-11-24 19:00")  # 4 hours away, in the afternoon
        self.assertEqual(self.decide(st=st), (False, "the window is not about to reset"))
        st = reading(session_reset="2026-11-24 14:00")  # already passed
        self.assertEqual(self.decide(st=st), (False, "the window is not about to reset"))

    def test_at_night_a_fresh_window_is_enough(self):
        night_now = datetime(2026, 11, 25, 2, 0)
        st = reading(t=night_now.timestamp() - 60, session_reset="2026-11-25 06:30", week_pct=50)
        self.assertEqual(self.decide(st=st, now=night_now), (True, "room under the line"))
        late = reading(t=night_now.timestamp() - 60, session_reset="2026-11-25 05:00", week_pct=50)
        self.assertFalse(self.decide(st=late, now=night_now)[0])

    def test_the_window_ceiling_is_lower_by_day_than_by_night(self):
        self.assertEqual(self.decide(st=reading(session_pct=60)), (False, "5 hour window above 70%"))
        night_now = datetime(2026, 11, 25, 2, 0)
        st = reading(t=night_now.timestamp() - 60, session_reset="2026-11-25 06:30", session_pct=70, week_pct=50)
        self.assertTrue(self.decide(st=st, now=night_now)[0])

    def test_the_week_must_be_under_the_ideal_line(self):
        why = self.decide(st=reading(week_pct=60))
        self.assertEqual(why[0], False)
        self.assertIn("week above the line (56%)", why[1])

    def test_in_the_last_24_hours_of_the_week_the_line_is_higher(self):
        now = datetime(2026, 11, 26, 20, 0)
        st = reading(t=now.timestamp() - 60, session_reset="2026-11-26 21:00", week_pct=85)
        self.assertEqual(self.decide(st=st, now=now), (True, "last 24 hours of the week"))
        self.assertFalse(self.decide(st=reading(t=now.timestamp() - 60, session_reset="2026-11-26 21:00",
                                                week_pct=94), now=now)[0])


class TestActivity(StateCase):
    def chat(self, user, t):
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, "chat.jsonl"), "a") as f:
            f.write(json.dumps({"t": t, "ts": "x", "user": user, "claude": "ok"}) + "\n")

    def test_the_last_real_message_counts_automatic_runs_do_not(self):
        self.chat("hello", 1000.0)
        self.chat("[scheduled task for 09:00] check the car", 2000.0)
        self.chat("[background job] [filler-tidy] tidy", 3000.0)
        self.chat("[I had started working on the message below and stopped] more", 4000.0)
        self.assertEqual(fillers.last_activity(self.state), 1000.0)

    def test_no_chat_yet_or_odd_lines(self):
        self.assertEqual(fillers.last_activity(self.state), 0.0)
        self.chat("hi", 5.0)
        with open(os.path.join(self.state, "chat.jsonl"), "a") as f:
            f.write("garbage\n[1]\n{\"t\": \"x\", \"user\": \"hi\"}\n")
        self.assertEqual(fillers.last_activity(self.state), 5.0)

    def test_only_the_end_of_a_big_file_is_read(self):
        for i in range(2000):
            self.chat("hello " * 10, float(i))
        self.assertEqual(fillers.last_activity(self.state), 1999.0)

    def test_next_heavy_task(self):
        tasks = [{"at": "2026-11-24 16:00", "text": "a"}, {"at": "2026-11-24 18:00", "text": "b", "heavy": True},
                 {"at": "2026-11-24 14:00", "text": "c", "heavy": True}, {"text": "no time", "heavy": True}, "x"]
        self.assertEqual(fillers.next_heavy(tasks, NOW), datetime(2026, 11, 24, 18, 0).timestamp())
        self.assertIsNone(fillers.next_heavy([], NOW))
        self.assertIsNone(fillers.next_heavy("nope", NOW))


class UsageBotCase(BotCase):
    def put_limits(self, **over):
        st = reading(**{"t": time.time() - 60, **over})
        with open(self.bot.STATE + "/usage.json", "w") as f:
            json.dump(st, f)

    def last_call(self):
        return self.fake_calls()[-1]["args"]

    def model_of(self, args):
        return args[args.index("--model") + 1] if "--model" in args else None


class TestModelInTheBot(UsageBotCase):
    # A fixed model (CLAUDE_MODEL=opus): the limits move only clearly simple messages to Sonnet
    def setUp(self):
        super().setUp()
        self.bot = load_bot(self.vault, self.fake, {"CLAUDE_MODEL": "opus"})
        self.bot.send = lambda text, **kw: self.sent.append((text, kw))
        self.bot.BUBBLES = False

    def test_auto_is_the_default_and_says_nothing_about_saving(self):
        bot = load_bot(self.vault, self.fake)
        bot.send = lambda text, **kw: None
        self.put_limits(week_pct=93, level="critical")
        bot.handle("how are the plants doing?")
        self.assertEqual(self.model_of(self.last_call()), "sonnet")
        self.assertNotIn("running on Sonnet", self.last_call()[1])
        bot.handle("explain the rent contract")
        self.assertEqual(self.model_of(self.last_call()), "opus")

    def test_a_normal_chat_message_uses_the_default_model(self):
        self.put_limits()
        self.bot.handle("how are the plants doing?")
        self.assertEqual(self.model_of(self.last_call()), "opus")
        self.assertIn("Plan usage", self.last_call()[1])

    def test_a_simple_message_goes_to_sonnet_when_the_week_is_nearly_used_up(self):
        self.put_limits(week_pct=93, level="critical")
        self.bot.handle("thanks")
        self.assertEqual(self.model_of(self.last_call()), "sonnet")
        self.assertIn("running on Sonnet", self.last_call()[1])

    def test_a_hard_message_stays_on_the_default_model_even_then(self):
        self.put_limits(week_pct=93, level="critical")
        self.bot.handle("why is the boiler making that noise?")
        self.assertEqual(self.model_of(self.last_call()), "opus")
        self.assertNotIn("running on Sonnet", self.last_call()[1])

    def test_the_model_you_pick_by_hand_wins(self):
        self.put_limits(week_pct=93, level="critical")
        self.bot.handle("/opus thanks")
        self.assertEqual(self.model_of(self.last_call()), "opus")
        self.assertNotIn("running on Sonnet", self.last_call()[1])

    def test_old_limits_restrict_nothing(self):
        self.put_limits(week_pct=93, level="critical", t=time.time() - 5 * 3600)
        self.bot.handle("thanks")
        self.assertEqual(self.model_of(self.last_call()), "opus")
        self.assertNotIn("Plan usage", self.last_call()[1])

    def test_background_jobs_use_the_background_model(self):
        self.bot.ask_claude("sort the old notes", background=True, key="sort")
        self.assertEqual(self.model_of(self.last_call()), "sonnet")

    def test_the_background_model_can_be_set_or_kept_the_same(self):
        bot = load_bot(self.vault, self.fake, {"BACKGROUND_MODEL": "haiku"})
        bot.ask_claude("sort the old notes", background=True, key="sort")
        self.assertEqual(self.model_of(self.last_call()), "haiku")
        bot = load_bot(self.vault, self.fake, {"BACKGROUND_MODEL": "same", "CLAUDE_MODEL": "opus"})
        bot.ask_claude("sort the old notes", background=True, key="sort")
        self.assertEqual(self.model_of(self.last_call()), "opus")

    def test_with_tracking_off_the_chat_is_never_switched_and_has_no_note(self):
        bot = load_bot(self.vault, self.fake, {"USAGE_CHECK": "0", "CLAUDE_MODEL": "opus"})
        self.put_limits(week_pct=93, level="critical")
        bot.send = lambda text, **kw: None
        bot.handle("thanks")
        self.assertEqual(self.model_of(self.last_call()), "opus")
        self.assertNotIn("Plan usage", self.last_call()[1])


class TestTheModelDecides(UsageBotCase):
    # On auto the model that understands the context decides, not only a list of words
    def model_calls(self):
        return [self.model_of(c["args"]) for c in self.fake_calls()]

    def test_a_job_marked_important_runs_on_opus(self):
        self.bot.bg_jobs[0] += 1
        self.bot.background("[browser] ! pay the pension contribution of November")
        args = self.last_call()
        self.assertEqual(self.model_of(args), "opus")
        self.assertIn("[browser] pay the pension", args[1])
        self.bot.bg_jobs[0] += 1
        self.bot.background("[browser] look for flights to Lisbon")
        self.assertEqual(self.model_of(self.last_call()), "sonnet")

    def test_the_chat_is_told_how_to_mark_a_job(self):
        self.bot.handle("hello")
        self.assertIn("`BACKGROUND: [key] ! <task>`", self.last_call()[1])

    def test_sonnet_can_pass_a_hard_message_to_opus(self):
        with mock.patch.dict(os.environ, {"FAKE_CLAUDE_SONNET_REPLY": "ESCALATE"}):
            self.bot.handle("which of the two sofas should we keep?")
        self.assertEqual(self.model_calls(), ["sonnet", "opus"])
        self.assertIn("reply with only the word ESCALATE", self.fake_calls()[0]["args"][1])
        self.assertNotIn("ESCALATE", self.fake_calls()[1]["args"][1])
        self.assertEqual([t for t, _ in self.sent], ["Hello from the fake claude."])
        self.assertNotIn("ESCALATE", open(self.bot.STATE + "/chat.jsonl").read())

    def test_a_fixed_model_is_never_escalated(self):
        bot = load_bot(self.vault, self.fake, {"CLAUDE_MODEL": "sonnet"})
        bot.send = lambda text, **kw: None
        bot.handle("should I keep paying it or stop?")
        self.assertNotIn("ESCALATE", self.last_call()[1])


class TestLedgerInTheBot(UsageBotCase):
    def rows(self):
        return [json.loads(l) for l in open(self.bot.STATE + "/ledger.jsonl")]

    def test_every_run_is_recorded_with_its_source(self):
        self.bot.handle("hello")
        self.bot.ask_claude("sort the old notes", background=True, key="sort")
        self.bot.ask_claude(self.bot.fillers_lib.job_text({"id": "tidy", "text": "Tidy"}), background=True,
                            key="filler-tidy")
        self.assertEqual([r["who"] for r in self.rows()], ["chat", "background", "filler"])
        self.assertEqual(self.rows()[1]["model"], "sonnet")
        self.assertEqual(self.rows()[0]["model"], "sonnet")  # auto, a plain hello
        self.assertEqual(self.rows()[0]["cost"], 0.01)

    def test_a_ledger_that_cannot_be_written_does_not_lose_the_reply(self):
        with mock.patch.object(self.bot.usage_lib, "record", side_effect=OSError("disk full")):
            reply, _ = self.bot.ask_claude("hello")
        self.assertEqual(reply, "Hello from the fake claude.")
        self.assertIn("ledger", open(self.bot.STATE + "/errors.log").read())

    def test_the_usage_command_answers_without_running_claude(self):
        self.bot.handle("hello")
        before = len(self.fake_calls())
        self.assertTrue(self.bot.handle("/usage"))
        self.assertEqual(len(self.fake_calls()), before)
        self.assertIn("1 runs", self.sent[-1][0])

    def test_the_usage_command_when_tracking_is_off(self):
        bot = load_bot(self.vault, self.fake, {"USAGE_CHECK": "0"})
        sent = []
        bot.send = lambda text, **kw: sent.append(text)
        bot.handle("/limits")
        self.assertIn("off", sent[0])
        self.assertEqual(self.fake_calls(), [])


class TestWatchingTheLimits(UsageBotCase):
    def test_a_stale_reading_is_read_again_in_the_background(self):
        self.put_limits(t=time.time() - 3600)
        with mock.patch.dict(os.environ, {"FAKE_USAGE_TEXT": TestReadingTheLimits.TEXT}):
            self.bot.limits_tick()
            for _ in range(100):
                if time.time() - json.load(open(self.bot.STATE + "/usage.json"))["t"] < 60:
                    break
                time.sleep(0.05)
        self.assertEqual(json.load(open(self.bot.STATE + "/usage.json"))["week_pct"], 51)

    def test_a_fresh_reading_is_left_alone(self):
        self.put_limits()
        with mock.patch.object(self.bot.threading, "Thread") as thread:
            self.bot.limits_tick()
        thread.assert_not_called()

    def test_a_failing_read_waits_an_hour_and_logs_once(self):
        with mock.patch.dict(os.environ, {"FAKE_USAGE_TEXT": "Please log in"}):
            self.bot.read_limits_now()
        self.assertIn("usage:", open(self.bot.STATE + "/errors.log").read())
        with mock.patch.object(self.bot.threading, "Thread") as thread:
            self.bot.limits_tick()
        thread.assert_not_called()
        self.assertFalse(self.bot.watch["reading"])

    def test_tracking_off_reads_nothing(self):
        bot = load_bot(self.vault, self.fake, {"USAGE_CHECK": "0"})
        with mock.patch.object(bot.threading, "Thread") as thread:
            bot.limits_tick()
        thread.assert_not_called()

    def test_the_daily_check_says_it_once_and_only_when_usage_rose(self):
        rows = []
        now = datetime.now()
        for i in range(6):
            for days, cost in ((8, 0.5), (2, 0.9)):
                when = now - timedelta(days=days, hours=-i)
                rows.append({"ts": f"{when:%Y-%m-%d %H:%M}", "who": "chat", "key": "", "model": "opus", "tokens": 1,
                             "cost": cost})
        with open(self.bot.STATE + "/ledger.jsonl", "w") as f:
            f.write("\n".join(json.dumps(r) for r in rows) + "\n")
        with mock.patch.object(self.bot, "datetime", wraps=datetime) as dt:
            dt.now.return_value = now.replace(hour=10)
            self.bot.daily_usage_check()
            self.bot.daily_usage_check()
        self.assertEqual(len(self.sent), 1)
        self.assertIn("usage is going up", self.sent[0][0])

    def test_the_daily_check_waits_until_9(self):
        with mock.patch.object(self.bot, "datetime", wraps=datetime) as dt:
            dt.now.return_value = datetime.now().replace(hour=7)
            self.bot.daily_usage_check()
        self.assertFalse(os.path.exists(self.bot.STATE + "/usage_check"))


class TestFillersInTheBot(UsageBotCase):
    def setUp(self):
        super().setUp()
        self.started = []
        self.real_background = self.bot.background
        self.bot.background = lambda task: (self.started.append(task), self.bot.bg_jobs.__setitem__(0, 0))
        os.makedirs(self.vault + "/.agent", exist_ok=True)
        with open(self.bot.FILLERS, "w") as f:
            json.dump([{"id": "tidy", "text": "Tidy the notes.", "every_hours": 24}], f)
        self.reset_soon = f"{datetime.now() + timedelta(minutes=60):%Y-%m-%d %H:%M}"

    def go(self, busy=False, **over):
        self.put_limits(session_reset=self.reset_soon, week_pct=1, week_reset=f"{datetime.now() + timedelta(days=3):%Y-%m-%d %H:%M}", **over)
        self.bot.watch["checked"] = 0.0
        self.bot.filler_tick(busy)
        for _ in range(50):
            if self.started:
                break
            time.sleep(0.02)

    def test_a_filler_starts_when_there_is_room(self):
        self.go()
        self.assertEqual(len(self.started), 1)
        self.assertTrue(self.started[0].startswith("[filler-tidy] "))
        self.assertEqual(self.bot.fillers_lib.load_state(self.bot.STATE)["items"].keys(), {"tidy"})
        self.assertIn("filler tidy", open(self.bot.STATE + "/runs.log").read())

    def test_it_is_not_started_twice_in_a_row(self):
        self.go()
        self.go()
        self.assertEqual(len(self.started), 1)

    def test_nothing_starts_while_the_bot_is_busy(self):
        self.go(busy=True)
        self.assertEqual(self.started, [])
        self.assertGreater(self.bot.watch["busy"], 0)

    def test_nothing_starts_without_a_list_or_with_tracking_off(self):
        os.remove(self.bot.FILLERS)
        self.go()
        self.assertEqual(self.started, [])

    def test_unknown_limits_start_nothing(self):
        self.bot.watch["checked"] = 0.0
        self.bot.filler_tick(False)
        self.assertEqual(self.started, [])

    def test_the_check_runs_at_most_every_five_minutes(self):
        self.go()
        self.started.clear()
        os.remove(self.bot.STATE + "/fillers_state.json")
        self.put_limits(session_reset=self.reset_soon, week_pct=1)
        self.bot.filler_tick(False)
        self.assertEqual(self.started, [])

    def test_limits_read_before_the_last_activity_are_read_again_first(self):
        self.put_limits(session_reset=self.reset_soon, week_pct=1)
        self.bot.watch["busy"] = time.time() - 120
        self.bot.watch["checked"] = 0.0
        with mock.patch.object(self.bot.threading, "Thread") as thread:
            self.bot.filler_tick(False)
        thread.assert_called_once()
        self.assertEqual(self.started, [])

    def test_a_failing_filler_is_logged_and_never_sent_to_the_user(self):
        self.bot.background = self.real_background
        with mock.patch.object(self.bot, "ask_claude", side_effect=RuntimeError("boom")):
            self.bot.bg_jobs[0] = 1
            self.bot.background("[filler-tidy] Tidy")
        self.assertEqual(self.sent, [])
        self.assertIn("boom", open(self.bot.STATE + "/errors.log").read())
        self.assertEqual(self.bot.bg_jobs[0], 0)

    def test_a_failing_normal_background_job_still_tells_the_user(self):
        self.bot.background = self.real_background
        with mock.patch.object(self.bot, "ask_claude", side_effect=RuntimeError("boom")):
            self.bot.bg_jobs[0] = 1
            self.bot.background("[report] Write the report")
        self.assertEqual(len(self.sent), 1)
        self.assertIn("technical error", self.sent[0][0])


class TestNightWithLimits(StateCase):
    def setUp(self):
        super().setUp()
        self.vault = os.path.join(self.tmp.name, "vault")
        os.makedirs(os.path.join(self.vault, ".agent", "prompts"), exist_ok=True)
        with open(os.path.join(self.vault, ".agent", "prompts", "night.md"), "w") as f:
            f.write("# Nightly tidy-up\nsteps")
        self.calls = os.path.join(self.tmp.name, "calls.jsonl")
        patcher = mock.patch.dict(os.environ, {"FAKE_CLAUDE_LOG": self.calls, "FAKE_CLAUDE_REPLY": "filed"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.put("chat.jsonl", json.dumps({"t": time.time(), "ts": "x", "user": "I paid", "claude": "ok"}) + "\n")

    def calls_made(self):
        try:
            return open(self.calls).read().splitlines()
        except OSError:
            return []

    def test_critical_limits_postpone_the_tidy_up_and_keep_the_exchanges(self):
        self.put("usage.json", reading(t=time.time(), week_pct=95, level="critical"))
        self.assertEqual(night.run(self.vault, self.fake, "sonnet"), 0)
        self.assertEqual(self.calls_made(), [])
        self.assertFalse(os.path.exists(os.path.join(self.state, "night_last")))
        self.assertIn("postponed", open(os.path.join(self.state, "night.log")).read())
        # the next night, with the limits back to normal, the same exchanges are used
        self.put("usage.json", reading(t=time.time()))
        self.assertEqual(night.run(self.vault, self.fake, "sonnet"), 0)
        self.assertEqual(len(self.calls_made()), 1)

    def test_old_critical_limits_do_not_block_the_tidy_up(self):
        self.put("usage.json", reading(t=time.time() - 5 * 3600, level="critical"))
        night.run(self.vault, self.fake, "sonnet")
        self.assertEqual(len(self.calls_made()), 1)

    def test_the_tidy_up_is_recorded_in_the_ledger(self):
        night.run(self.vault, self.fake, "sonnet")
        (row,) = usage.rows(self.state, 1)
        self.assertEqual((row["who"], row["model"], row["key"]), ("night", "sonnet", "night"))


if __name__ == "__main__":
    unittest.main()
