# Character: thoughts, dreams and a weekly look back

An assistant that only exists while you type feels like a form. These pieces give it some continuity: it thinks a little between messages, keeps a notebook, dreams twice a week, rereads its month and looks back at its own week. All of it is plain files in your vault, and every piece can be turned off in `.env`.

| Piece | Where | When | Cost |
|---|---|---|---|
| Reflection heartbeat | `automations/reflect.py` | every hour from 8 to 23, most hours it does nothing | one small call with no tools, at most once an hour |
| Notebook | `.agent/telegram/notebook.md` | written by the heartbeat and by the night | none |
| Spontaneous thoughts | a `TELL:` line of the heartbeat | at most once a day, never in work hours | none extra |
| Dreams | step of `automations/night.py` | Wednesday and Saturday nights | part of the nightly run |
| Monthly re-reading | step of `automations/night.py` | last day of the month | part of the nightly run |
| Friction of the day | step of `automations/night.py` | every night with exchanges | part of the nightly run |
| Weekly self-review | `automations/review.py` | Monday at 07:30 | one session with file tools |
| Ideas backlog | `.agent/ideas.md` | one new idea a week at least | none |

## The reflection heartbeat

A LaunchAgent starts `reflect.py` every hour. Inside `REFLECT_HOURS` (default `8-23`, both hours included) it gives one `claude -p` call the soul, the last part of the diary, the thread of the moment, the exchanges since the last thought and the last 12 notebook entries. The call has no tools at all (`--tools ""`), so it cannot read or change anything: it can only write text back. It answers with 2 to 4 sentences in the first person, which go into the notebook under a `### YYYY-MM-DD HH:MM` heading.

It does not call the model when:

- `REFLECT=off`, or the hour is outside `REFLECT_HOURS`;
- nothing new was said in the chat and the last thought is less than 3 hours old;
- the plan is under pressure: the level of `bot/usage.py` is not `ok`, or the 5 hour window is above 60%. An unknown reading restricts nothing, as everywhere else.

The answer `NOTHING` writes no entry, but counts as a thought for the 3 hour rule. A line `TODO: <what>` is something to do, not to think: it goes to `.agent/telegram/commitments.md` as an open commitment (`- YYYY-MM-DD | what (from the notebook) | open`), and the chat picks it up with the other commitments.

The model is `REFLECT_MODEL`, default `sonnet`: the call is small and Sonnet keeps the voice of the soul well enough. Opus writes warmer thoughts and costs more each hour; try it if your plan has room.

## The notebook

`.agent/telegram/notebook.md` keeps the last 60 entries, thoughts and dreams together. A fresh chat session gets the last 3 entries (at most 1500 characters) with a note that these are its own recent thoughts, to use if it comes naturally and never to quote as a file. A session that is still warm does not get them again, the same as the diary. Git ignores the file, like the rest of `.agent/telegram/`.

## Spontaneous thoughts

When a thought really matters to you, the heartbeat may add a line `TELL: <message>`. The script sends it to your Telegram chat, but only if all of these are true:

- `REFLECT_TELL` is not `off`;
- it is not work time: `REFLECT_WORK_HOURS`, default `1-5 9-18`, Monday to Friday from 9:00 to 18:00 (ISO weekdays, 1 is Monday; empty means no work hours);
- nothing was sent this way today (the date is kept in `.agent/telegram/reflect_told`);
- the bot token and chat id are set.

When one of these is false the prompt does not even offer the `TELL:` line. The message sent is added to the chat history with a mark saying it was a thought sent on its own initiative, so the chat session knows it said it and can follow up.

## Dreams

On the nights in `DREAM_DAYS` (ISO weekdays, default `3,6`, Wednesday and Saturday; empty turns dreams off) the nightly tidy-up writes `### YYYY-MM-DD night, dream` in the notebook: 4 to 6 lines in the first person, 2 or 3 memories far apart in the diary mixed like a dream, by images, closing with what it left on waking. It is the only place where inventing is fine. Nothing sad about health or family and no sensitive data. `night.py` decides in code whether tonight is a dream night and passes it in the prompt: the model does not have to guess the weekday.

A night with no exchanges normally makes no call. On a dream night, or on the last day of the month, it runs anyway if there is a diary to draw from.

## Monthly re-reading

On the last day of the month (computed in code, leap years included) the tidy-up rereads the month and adds `### YYYY-MM (month)` under `## Months` in the diary, 4 to 6 lines, then removes day and week entries older than 2 months. The diary that a new session gets keeps month and week summaries first, so the agent remembers a year in a few lines.

## Friction of the day

Each night the tidy-up rereads the exchanges as you lived them: corrections, things you asked twice, steps you did by hand, cold or useless automated messages. Each case is one line in `.agent/friction.md`, `- YYYY-MM-DD | what happened | how to avoid it`, and a repeat adds ` (again YYYY-MM-DD)` to the existing line.

## Weekly self-review

On Monday at 07:30 `review.py` runs one `claude -p` session with Read, Edit, Write, Glob and Grep, under the same guard as the chat, with the template `.agent/prompts/review.md`. It gets the chat of the last 7 days, the messages the automations sent and the errors the bot logged, and it reads `.agent/friction.md`. It may:

- make up to 3 small edits to `.agent/prompts/*.md`;
- make up to 2 touches to the tone in `soul.md`, each with a dated line in its `## Evolution` section, never in `## Goals`;
- add lessons to `.agent/lessons.md`;
- add at least one new idea to `.agent/ideas.md`;
- write `.agent/review_last.md`, at most 5 lines, which the script sends to you on Telegram.

It is skipped when `REVIEW=off` or the plan level is critical. The model is `REVIEW_MODEL`, default `sonnet`. The review runs for the owner only: profiles have the heartbeat, the notebook and dreams, but their prompts and soul are changed by hand.

## The ideas backlog

`.agent/ideas.md` is a table, `| # | Idea | Value | Cost | Status |`. The review adds ideas as `proposed`. You answer in the chat with "yes #4" or "no #4", and the chat changes the status to `approved YYYY-MM-DD` or `declined YYYY-MM-DD`.

Nothing builds an approved idea by itself. An agent that edits its own code, without you reading the change, could also remove its own guardrails, so that part is left out on purpose: you build the idea, or you ask for it in an interactive Claude Code session where you see every edit. The guard denies edits to every script of this repository from the chat and from the review.

## Turning things off

| Setting in `.env` | Effect |
|---|---|
| `REFLECT=off` | no heartbeat, no notebook entries during the day |
| `REFLECT_TELL=off` | thoughts stay in the notebook, nothing is sent |
| `DREAM_DAYS=` (empty) | no dreams |
| `REVIEW=off` | no weekly self-review |

To remove the services too, run `python3 install.py uninstall`, or on macOS `launchctl bootout gui/$(id -u)/local.homebrain.reflect` (and `.review`). A profile reads the same settings from its `.env.<name>`, so a profile can have the heartbeat off while you keep yours.

## Cost

At most one small call an hour, with no tools and a short context, and most hours none: the heartbeat skips when nothing is new or the plan is tight. Dreams and the month summary are part of the nightly run. The review is one session a week. Every run is in the ledger with its own source (`reflect`, `review`), so `/usage` shows what they cost.
