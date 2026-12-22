#!/usr/bin/env python3
"""A stand-in for the `claude` binary, used by the tests so nothing touches a real account or uses any tokens.

It understands the few flags the bot passes, records the call in FAKE_CLAUDE_LOG (one JSON line per call) and
prints a JSON result like `claude -p --output-format json` does. The reply comes from FAKE_CLAUDE_REPLY.
`claude -p /usage` answers with FAKE_USAGE_TEXT, the way the real command prints the plan limits.
"""
import json
import os
import sys

args = sys.argv[1:]
log = os.environ.get("FAKE_CLAUDE_LOG")
if log:
    # What the model reads: the bot sends the fixed instructions with --append-system-prompt and the message with
    # -p. The log puts both in the place of the -p text, so the tests check what the model sees, wherever it goes.
    seen = list(args)
    if "--append-system-prompt" in args and len(args) > 1 and args[0] == "-p":
        seen[1] = args[args.index("--append-system-prompt") + 1] + "\n\n" + args[1]
    with open(log, "a") as f:
        f.write(json.dumps({"args": seen, "system": "--append-system-prompt" in args, "cwd": os.getcwd(),
                            "state_dir": os.environ.get("AGENT_STATE_DIR", ""),
                            "turn": os.environ.get("AGENT_TURN", ""),
                            "chat_id": os.environ.get("TELEGRAM_CHAT_ID", ""),
                            "has_token": bool(os.environ.get("TELEGRAM_BOT_TOKEN")),
                            "extra_rules": os.environ.get("AGENT_EXTRA_RULES", ""),
                            "profile_env": {k: v for k, v in os.environ.items()
                                            if k.startswith("AGENT_PROFILE") or k == "AGENT_VAULT_DIR"}}) + "\n")
if args[:2] == ["-p", "/usage"]:
    print(json.dumps({"result": os.environ.get("FAKE_USAGE_TEXT", "Current session: 10% used"),
                      "session_id": "usage"}))
    sys.exit(0)
if os.environ.get("FAKE_CLAUDE_NO_LOGIN") and not os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
    print(json.dumps({"result": "Not logged in · Please run /login", "is_error": True, "session_id": "x"}))
    sys.exit(1)
reply = os.environ.get("FAKE_CLAUDE_REPLY", "Hello from the fake claude.")
if "--model" in args and args[args.index("--model") + 1] == "sonnet" and os.environ.get("FAKE_CLAUDE_SONNET_REPLY"):
    reply = os.environ["FAKE_CLAUDE_SONNET_REPLY"]  # the small model answers differently (ESCALATE)
usage = json.loads(os.environ.get("FAKE_CLAUDE_USAGE") or '{"input_tokens": 10, "output_tokens": 5}')
print(json.dumps({"result": reply, "session_id": "fake-session-1", "usage": usage,
                  "is_error": bool(os.environ.get("FAKE_CLAUDE_ERROR")),
                  "num_turns": int(os.environ.get("FAKE_CLAUDE_TURNS") or 1),
                  "total_cost_usd": float(os.environ.get("FAKE_CLAUDE_COST") or 0.01)}))
