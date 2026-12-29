# Limits and usage

A Pro or Max plan has two limits that matter: a window of 5 hours and a weekly limit. Hitting the weekly one is the worst case, because everything stops until it resets. This page describes how the bot watches both without spending tokens, what it does when the week gets tight, and how it puts the unused room to work.

None of this needs setup. It runs from the first start. To switch it off, set `USAGE_CHECK=0` in `.env`. With family profiles ([profiles.md](profiles.md)) the limits are the subscription's: every profile reads the same usage files, and the ledger notes who spent what (`/usage` from the owner adds a line "By person", a profile sees only its own runs). Filler jobs and the daily warning belong to the owner.

## Reading the limits

Every 30 minutes the bot runs `claude -p /usage`. That is a local command of Claude Code: no model call, no tokens, no browser. It runs on the claude login of this computer, not on the long-lived token (`CLAUDE_CODE_OAUTH_TOKEN`): with the token, `/usage` shows only the cost of the session and not the plan limits. The result goes to `.agent/telegram/usage.json` (the last reading) and `usage_history.jsonl` (one line per reading). From the percentage of the week used and the part of the week that has passed, the bot works out the pace, "on pace for 78% by the end of the week", and a level:

| Level | When |
|---|---|
| ok | below the other two |
| watch | week at 75% or more, or on pace for 100% or more, or the 5 hour window at 70% or more |
| critical | week at 90% or more, or on pace for 110% or more after 30% of the week, or the 5 hour window at 90% or more |

A reading older than 3 hours counts as unknown, and unknown means no restriction. If the command fails (an API key instead of a plan, a change in its output), the bot logs it once in `errors.log` and waits an hour before trying again.

Every prompt the agent receives carries one line with the current numbers, so it can tell you where you stand, and plan a long job around the reset.

## Which model answers

By default (`CLAUDE_MODEL` empty or `auto`) the bot picks the model for each message. Most of a chat (a reminder, the weather, "thanks", a quick question) goes to Sonnet, which is fast and uses much less of the plan. A message or a job about money, health, a contract, a form or an official document, a CV or an interview, or one that asks for a decision, an explanation or an analysis, goes to Opus. Opus stays even when the week is tight: a wrong answer about a contract or a medicine costs more than the tokens saved. The model itself decides too, because it understands what a list of words cannot (a pension office abroad, a form with a name you never wrote down): when Sonnet sees that a message needs careful reasoning it answers only `ESCALATE` and the bot asks Opus the same message; when the chat starts a background job that touches money, health, a document, a form or a payment, it marks it with `!` and the job runs on Opus. The words are only a free first check, in English and in the language chosen at setup (Italian); you can add your own with `MODEL_SENSITIVE_WORDS` in `.env`.

With a model name in `CLAUDE_MODEL` (for example `opus`) every chat message uses it, and two things change when the week is tight:

- When the week is nearly used up (90% or more, or 50% or more used and on pace to run out), a clearly simple message such as "thanks", "done" or "remind me to call Bob" goes to Sonnet. Anything with a question mark, or a word about money, health, contracts, work documents or a decision, stays on the usual model. When it switches, the agent is told, and says so in half a sentence the first time.
- Background jobs and filler jobs run on `BACKGROUND_MODEL`, Sonnet by default, because they are long and rarely need the best model. A job that touches money, health, contracts or application documents keeps the chat model while the week has room; a job the chat marked with `!` keeps it always. Set `BACKGROUND_MODEL=same` to use the chat model for everything, or a model name to choose another one.

A model you pick by hand with `/opus`, `/sonnet` or `/haiku` always wins. The nightly tidy-up (`automations/night.py`) waits one more night when the level is critical: it keeps the exchanges, so nothing is lost. The weekly self-review (`automations/review.py`) waits a week. The reflection heartbeat (`automations/reflect.py`) is the most careful: it only runs when the level is `ok` and the 5 hour window is at 60% or less, and it is one small call with no tools ([character.md](character.md)).

## When the limit is reached

The bot says when the limit resets and keeps what you asked in `.agent/telegram/waiting.json`: chat messages, scheduled tasks and background jobs. Two minutes after the reset it takes them up again by itself. The messages get one answer together, and each job starts again from its progress note. Between 23:00 and 7:00 it waits for the morning, unless you write first. If the limit is still reached, it waits for the next reset. `stop` in the chat drops everything that is waiting. Filler jobs are not kept.

## The ledger

Each run is one line in `.agent/telegram/ledger.jsonl`: time, source (chat, background, filler, night, reflect or review), model, tokens and weight. The weight is the list price of the run. Cache reads weigh little, cache writes and Opus weigh a lot, so it follows the plan limits better than a plain token count.

Ask for it in the chat with `/usage` (answered by the bot itself, no model run) or run:

```
python3 bot/usage.py report 7     the last 7 days by source and model, heaviest runs, current limits
python3 bot/usage.py limits       read the limits now and print one line
python3 bot/usage.py check        print the rising-usage warning if there is one
```

Once a day after 9:00 the bot compares the last 3 days with the 7 before. If the weight per chat message, or per day overall, went up by more than 40%, it writes you one message. Otherwise it stays quiet.

## Filler jobs

Your window resets every 5 hours. If it is about to reset and the week is under its ideal line, the room left would be wasted. A filler job is a task from your own list that the bot starts in that room.

The list is `.agent/fillers.json` in the vault, in priority order. Copy `.agent/fillers.example.json` to start:

```json
[
  {"id": "tidy-notes", "text": "Look through the notes for old or contradicting lines and fix them. Report only what you changed.", "every_hours": 168},
  {"id": "weekly-ideas", "text": "Write three small improvements to my routines into 02_ops/ideas.md."}
]
```

Without `every_hours` an item runs once. With it, the item comes back after that many hours. What already ran is in `.agent/telegram/fillers_state.json`. The agent can edit the list when you ask, like `scheduled.json`; the jobs still run under the approval hook.

A filler starts only when all of these are true. The decision is plain code in `bot/fillers.py` and costs no tokens.

- The limits were read in the last 35 minutes, and after the last activity.
- Nothing else is running, you have not written for 30 minutes, and the last filler started more than 30 minutes ago.
- No task marked `"heavy": true` in `scheduled.json` is due in the next 45 minutes.
- The 5 hour window resets within 90 minutes, or it is night (1:00 to 6:00) and the window has just started.
- The window is below 70% by day, or 90% at night, counting what a filler can use.
- The week is under the ideal line, which rises from 0% to 90% over the week, and to 95% in the last 24 hours before the reset.

Each filler job ends by answering `SILENCE` unless it has something worth telling you. If one fails, the error goes to `errors.log` and you are not bothered.

## Settings

| Setting in `.env` | Default | Meaning |
|---|---|---|
| `USAGE_CHECK` | `1` | `0` turns off the readings, the model switch, the daily check and the filler jobs |
| `CLAUDE_MODEL` | `auto` | `auto` (or empty): Sonnet for the chat, Opus for what matters. A model name fixes it |
| `BACKGROUND_MODEL` | `sonnet` | Model for background and filler jobs that are not important, or `same` |
| `SESSION_MAX_TOKENS` | `120000` | The chat resumes its session (55 minutes, 20 turns) only while its context is below this many tokens; then a fresh session starts with the recent exchanges. `0` means no limit |
| `MODEL_SENSITIVE_WORDS`, `MODEL_SIMPLE_WORDS` | empty | More words, separated by a vertical bar, that make a message important or clearly simple |

## Limits of this

- The numbers come from `claude -p /usage`. If Anthropic changes its output, the reader stops with a clear line in `errors.log` and nothing else breaks. The test suite has the format it expects.
- The weight is a list price estimate, not a measure of your plan. It is good for comparing days with each other.
- With `ANTHROPIC_API_KEY` set, Claude bills the API and the plan limits mean nothing. The bot already warns about that at start. Set `USAGE_CHECK=0` in that case.
