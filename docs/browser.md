# Browser (Claude in Chrome)

With the [Claude in Chrome](https://chromewebstore.google.com/detail/claude/fcoeoabgfenejglbffodgkkbkcdhcgfn) extension the assistant can use your own Chrome: look things up, fill in forms, use the sites where you are already logged in. It is optional and off until you turn it on.

## Set it up

The installer has a step for it, on macOS, Linux and Windows. It checks that Google Chrome is installed (if not, it says where to get it: https://www.google.com/chrome/), and if you say yes it opens the extension page in Chrome. There:

1. click "Add to Chrome", then "Add extension";
2. click the puzzle icon at the top right and pin Claude;
3. click the Claude icon and log in with the same Claude account the bot uses.

Press Enter in the installer and it writes `BROWSER=1` in `.env`. To do it later, run the installer again after deleting the `BROWSER` line, or follow the three steps by hand, set `BROWSER=1` and run `python3 install.py restart`.

The browser is on by default when Chrome is installed (Enter at the question means yes); unattended installs (`--yes`) turn it on too, unless `HOMEBRAIN_BROWSER=0` is set. A profile gets the browser only with `PROFILE_BROWSER=1` or `PROFILE_MCP=1` (see [profiles.md](profiles.md)).

## How the assistant uses it

Before a browser task the assistant runs `bot/browser.py open`, which starts Chrome with your usual profile only if it is closed, and `bot/browser.py close` at the end, which quits Chrome only if `open` started it. A Chrome you opened yourself stays open. The guard lets the agent run this script and not change it.

It is told to work in one tab, to open another only for a different site or to compare two pages, and to close the tabs it opened when it is done, except a page you still have to finish.

| System | Opens Chrome with | Closes it with |
|---|---|---|
| macOS | `open -a "Google Chrome" --args --profile-directory=Default` | `osascript -e 'quit app "Google Chrome"'` |
| Windows | `chrome.exe --profile-directory=Default` | `taskkill /IM chrome.exe` (no `/F`: like closing the window) |
| Linux | `google-chrome` (or `chromium`) `--profile-directory=Default` | `pkill -TERM -x chrome` |

Claude in Chrome does not work when claude runs on the long-lived token (`CLAUDE_CODE_OAUTH_TOKEN`): with the browser on, the bot leaves that token out and its claude runs use the claude login of the computer. If that login answers "Not logged in" (another claude process is renewing it) even after two retries, the bot answers that one message on the token with the browser off, instead of failing.

The Chrome tools are loaded by name in one call, `ToolSearch "select:mcp__claude-in-chrome__tabs_context_mcp,mcp__claude-in-chrome__navigate,..."`: a search by words does not find them.

### More than one computer

When Claude in Chrome is connected on more than one computer (say a Mac and a Windows PC), the assistant calls `list_connected_browsers` first. With more than one browser and no preferred one saved, it asks in the chat which one to use, one question, then whether to remember it. If you say yes it writes a line `Preferred browser: <name>` in `.agent/memory.md` (the notes every new session reads; for a profile, its own), and from then on it picks that one with `select_browser` without asking. To change it, tell the assistant or edit that line.

If Chrome or the extension is still not connected, the assistant walks you through it in the chat, one step per message and in your language: open Chrome, check that the extension is installed and enabled, open it and log in.

Final clicks (send, buy, confirm) still go through the approval hook: you get Yes and No buttons first. See [security.md](security.md) for what it can and cannot catch in a browser.
