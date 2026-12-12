# Is this allowed?

This is my reading, not legal advice: it should be fine if you use it the way I do, one person, their own account, the official `claude` CLI. Please read the terms yourself, they have changed several times in 2026.

What this project does: it calls the unmodified `claude` binary in print mode (`claude -p`), which Anthropic documents for scripts and scheduled jobs. It runs on the account you're already logged into and counts against your plan's normal limits. The bot doesn't read or copy your Claude login. The optional long-lived login comes from `claude setup-token`, the official command for scripts, and stays in your `.env`. Each bot answers one Telegram chat id and ignores everything else.

What you should not do with it: resell it, or use it to get around usage limits. The terms restrict routing other people's requests through your plan credentials, and advertised limits assume ordinary individual use. Family profiles share the Claude login of the computer they run on. A plan is meant for one person, so several people on one plan may not fit the terms: check before you add profiles. This project does not decide that for you. The Usage Policy (version read on 2026-11-15) also forbids services that route requests through consumer subscriptions and any bypass of the sign-in process, so do not extract or reuse login tokens outside the CLI.

If the assistant writes to other people, those are your messages: you read the draft and you press Send. Do not use it to pose as someone else. If your vault holds health or money notes, remember that the assistant is not a doctor or an accountant.

The grey area is automation itself. The Consumer Terms forbid access by bot or script "except where we otherwise explicitly permit it". My reading is that the headless mode docs are that permission, but it's your call.

One practical warning: if `ANTHROPIC_API_KEY` is set in your environment, `claude` uses the API and you pay per token. Leave it unset if you want to stay on your subscription.

Sources:

- [Claude Code legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)
- [Consumer Terms of Service](https://www.anthropic.com/legal/consumer-terms)
- [Usage Policy](https://www.anthropic.com/legal/aup)
- [Headless mode (`claude -p`)](https://code.claude.com/docs/en/headless)
- [Using Claude Code with your Pro or Max plan](https://support.claude.com/en/articles/11145838-use-claude-code-with-your-pro-or-max-plan)

This is a personal project. It's not affiliated with or endorsed by Anthropic.
