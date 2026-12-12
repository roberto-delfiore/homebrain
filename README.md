<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
    <img alt="homebrain" src="docs/assets/banner-light.svg" width="100%">
  </picture>
</p>

<p align="center">
  <img alt="python" src="https://img.shields.io/badge/python-3.9%2B-blue">
  <img alt="dependencies" src="https://img.shields.io/badge/dependencies-none-brightgreen">
  <img alt="platforms" src="https://img.shields.io/badge/macOS%20%7C%20Windows%20%7C%20Linux-lightgrey">
  <a href="LICENSE"><img alt="license" src="https://img.shields.io/badge/license-MIT-green"></a>
</p>

Claude Code as a personal assistant for everyday life. You chat with it on Telegram; it runs on your own computer, on your Claude subscription, keeps its memory in plain markdown notes that stay with you, and never sends, buys or pays without your Yes.

<p align="center">
  <img alt="A real chat with the assistant on Telegram, with made-up notes: a voice note asks when the car insurance is due, it answers with the date and the price, then sets a reminder for Friday" src="docs/assets/chat-example.png" width="420">
</p>

## Why homebrain

- Runs on the plan you already have. No API key, no pay-per-use: a Claude Pro plan is enough for everyday use. It keeps the cost low by design: it picks the right Claude model for each job, reuses cached instructions, starts long chats afresh, and runs routine chores (backups, reminders, checks) without any model.
- Never runs out on you by surprise. It reads your plan limits for free, slows down when the week gets tight, and `/usage` shows where the tokens went.
- Private by design. The assistant, its notes and the transcription of your voice notes stay on your computer. You can also stop Claude from using your chats for training ([how](https://code.claude.com/docs/en/data-usage)).
- Nothing happens without your Yes. Sending, buying or paying always waits for a tap on Telegram.
- Small and readable. Python standard library and the official `claude` CLI, nothing else, with around 700 tests.

## What it does

- Remembers what you tell it, and every night files the day into your notes.
- Reminders, deadlines, and a morning or weekly summary if you want one.
- Voice notes in and out, photos and documents read and filed.
- Mail, calendar and drive through Claude's connectors: drafts, never sent without your Yes. Optionally it tells you only about the mail that matters.
- Websites through Chrome: forms, bookings, check-ins, with your Yes before the final click.
- Prints a ticket or a label, and on a Mac finds a photo in your library.

## Install

macOS or Linux, in a terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/roberto-delfiore/homebrain/main/scripts/get.sh | bash
```

Windows, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/roberto-delfiore/homebrain/main/scripts/get.ps1 | iex
```

One command installs what is missing, logs you in to Claude, helps you create your Telegram bot and starts the assistant. Never used a terminal? The [step-by-step guide](https://roberto-delfiore.github.io/homebrain/) explains every screen, in English and Italian. Updates install themselves, only when signed by the project.

macOS is in daily use; Windows and Linux are new, and [reports](https://github.com/roberto-delfiore/homebrain/issues) are very welcome.

## How it works

A small Python service listens to your Telegram bot and hands each message to `claude -p`, the official Claude Code CLI, running in a folder of markdown notes. Those notes are the assistant's memory, kept in git; a `CLAUDE.md` tells it where things are, and short guides are read only when a task needs them. A hook checks every tool call before it runs and asks you on Telegram before anything final. Details: [how it works](docs/how-it-works.md), [security](docs/security.md).

## Ideas it builds on

- [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) (Anthropic): start simple, add complexity only when it pays.
- [Effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) (Anthropic): context is finite, load details just in time.
- [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) (Andrej Karpathy): an LLM that maintains a markdown wiki instead of searching raw files.
- [Claude Code in headless mode](https://code.claude.com/docs/en/headless): the official CLI as the engine.

## Good to know

One person, their own Claude login, the official CLI: please read the [terms](docs/terms.md) before you use it. Telegram chats with bots are not end-to-end encrypted, so keep passwords and documents out of the chat. The hook is a safety net, not a sandbox.

Personal project, not affiliated with Anthropic. MIT license.
