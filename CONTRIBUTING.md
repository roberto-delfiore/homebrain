# Contributing

Thanks for looking. This is a small personal project, so the rules are short.

Run `make test` before you open a pull request. It needs no network and no tokens. If you change the bot, the hook or the installer, add or update a test next to it.

Keep the dependencies at zero. The bot and the hook use only the Python standard library on purpose, so please don't add a package for something a few lines can do.

Never put personal data in a commit: real names, email addresses, chat ids, tokens, paths under your home folder. `tests/test_repo.py` checks for the common cases, and it is there to catch accidents, not to be gotten around. Examples should use invented people and numbers.

For prose in the README and docs, write plainly. Short sentences, concrete commands and numbers, no marketing words. The repo test rejects em dashes and bold text in markdown.

Good first contributions: another chat channel (Discord, Slack), testing on real Linux and Windows machines, more tests for the hook, and translations of the example vault (English and Italian exist).

One rule about the terms of use: this project is for one person on their own Claude account. Changes that make it easier to serve several people from one subscription, or that touch the Claude login, will not be merged.

Releases are signed: the steps are in [docs/release.md](docs/release.md).
