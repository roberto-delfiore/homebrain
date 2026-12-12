# Mail watch

Optional, off by default, and only useful with Gmail connected on claude.ai. Once an hour the assistant looks at the mail that arrived since the last look and writes to you only about the mail that matters: a deadline, a payment due, a person writing to you, an appointment, a document to sign. Everything else stays quiet. For newsletters and promotions it asks you once per sender whether to unsubscribe you.

## Turning it on and off

`python3 install.py` asks about it right after Gmail, and only if Gmail is connected. In the chat:

```
/mail        is it on, and when it runs
/mail on     turn it on
/mail off    turn it off
```

The chat answer wins over `MAIL_WATCH` in `.env` (it is kept in `.agent/telegram/mail_watch`). Profiles do not have it: the mail is the owner's.

## What one check costs

The job runs every hour at minute 20 (`automations/mailwatch.py`, started by the background service like the other automations). Most of the time it costs one small call:

- It runs only inside `MAIL_WATCH_HOURS`, 8 to 22 by default, both hours included.
- It is skipped when the plan level is `critical` ([usage.md](usage.md)). The next run looks from the same point, so no mail is missed.
- The call runs on Haiku (`MAIL_WATCH_MODEL`), from an empty folder outside the vault, so no notes and no `CLAUDE.md` are read. It may use one tool, Gmail search, read only, and only for mail newer than the last check (`after:` in the Gmail query). It does not open the messages.
- The last check time is in `.agent/telegram/mailwatch.json`. The first run looks back 3 hours, and after the computer was off it looks back at most 2 days.

Every run goes into the ledger as `mailwatch`, so `/usage` shows what it costs. Each run adds a line to `.agent/telegram/mailwatch.log`.

## Newsletters

When a newsletter or a promotion comes from a sender it has never asked about, the assistant sends one message with two buttons, "Yes, unsubscribe" and "No, keep it". At most 3 questions an hour; the others come up the next time those senders write. The answer is remembered, so the same sender is never asked again. `MAIL_WATCH_NEWSLETTERS=off` turns the questions off and keeps the rest.

On Yes the bot starts a background job that finds the latest message from that sender and uses the unsubscribe way it offers: the `List-Unsubscribe` link or address, or the unsubscribe link in the text. A web link is opened in your browser if the browser is on ([browser.md](browser.md)), otherwise you get the link. An unsubscribe by email becomes a draft with the usual Send button. The approval hook may ask you once more before the final click on the site. Mail is never deleted, archived or marked as spam.

## Safety

Mail is written by strangers, so it is treated as untrusted data:

- The check can only search; sending, replying, forwarding, deleting and the other accounts are refused by name.
- Its answer is read by plain code: only lines starting with `MAIL:` and `NEWS:` count, links are removed, lines are cut short, and a newsletter sender must be a plain email address.
- The unsubscribe job gets a fixed text with only that address in it, checked again when you tap Yes. A button tapped twice, an old button or a made-up one does nothing.

## Settings

| Setting in `.env` | Default | Meaning |
|---|---|---|
| `MAIL_WATCH` | `off` | `on` turns the mail watch on (`/mail on` in the chat does the same, and wins) |
| `MAIL_WATCH_HOURS` | `8-22` | First and last hour of the checks |
| `MAIL_WATCH_MODEL` | `haiku` | Model of the hourly call |
| `MAIL_WATCH_NEWSLETTERS` | `on` | `off`: no unsubscribe questions |

## What was not tried for real

The tests run with a fake `claude` and a fake Telegram. A real Gmail search, the exact way the Gmail connector shows the sender, and the unsubscribe on real sites could not be tested in the suite.
