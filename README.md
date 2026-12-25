# claude-desk-kit

A small setup for Claude Code that keeps sessions short, carries context between them in handoff notes, and makes
compaction safe when it does happen. One Python script, one block of rules, one installer. No packages, no network
calls, no extra model calls.

## Set it up with Claude

Clone or download this repo, open Claude Code in the folder, and say:

> Read SETUP-FOR-CLAUDE.md and set this up for me.

Claude shows what it will change and waits for your yes. To do it by hand, run `python install.py` to preview and
`python install.py --apply` to install. You need Python 3.8 or later.

## Why

Every time Claude calls a tool or answers, the model re-reads the whole conversation. A session at 200k tokens costs
about four times as much per step as one at 50k, whatever the step is. On a subscription the prompt cache lasts about
an hour, so coming back to a big session the next morning pays for all of it again. Most of the savings come from two
habits: one task per session, and starting fresh instead of resuming.

Those habits only work if nothing is lost between sessions. That is what the rest of the kit is for.

## What's in it

| Piece | What it does |
|---|---|
| Handoff note | One short note per project: what was done, what was decided, what comes next. A hook loads it into every new session, so a fresh start isn't a cold start. |
| Desk | One small pinned session per project. You always go back to it, and it starts a fresh session for each task instead of doing the work itself. Claude desktop app only. |
| Context notes | When a session has grown 50k tokens past its start, Claude gets a short note that a fresh session may be cheaper once the task is done. It is advice, not a limit. Say "a big session is fine" and those notes stop for that session ("size notes on" brings them back). At 150k Claude is reminded to save the handoff note either way. After a compaction the counts start again. |
| Compaction | A hook tells the summary what to keep (your request in your words, decisions, files, next step). Afterwards Claude updates the handoff note before carrying on. |
| Model note | If the same step fails twice, or you say twice that it's still wrong, Claude suggests a stronger model once. |
| Background calls | Optional. Turns off recaps, prompt suggestions and idle compaction. |
| `tools/measure.py` | Shows where your tokens go: session sizes, idle resumes, model mix. Totals only, all local. |

The rules Claude follows are in [rules/desk-kit-rules.md](rules/desk-kit-rules.md). They are plain text, so read and
change them.

## What it touches

In your Claude config folder (`~/.claude` unless you use another):

- `settings.json`: five hook entries, plus the optional settings if you ask for them
- `CLAUDE.md`: one block between `desk-kit` markers
- `desk-kit/`: the script and its small state file

Your existing settings and rules stay, and each changed file is backed up beside the original. To remove everything:
`python install.py --uninstall --apply`. Don't delete the `desk-kit` folder by hand: Claude Code treats a missing hook
script as a block, so your messages would be refused until the hook entries were gone too.

## What it reads

The hooks read token counts and the model name from the current session's local transcript, your message (to spot
"still wrong" or "a big session is fine"), the handoff note, and, in the desktop app, session titles and folders. Nothing leaves your computer.
A handoff note does become part of the conversation, like anything Claude reads, so keep secrets and other people's
private data out of it. Folders listed under `skip_folders` get no handoff loading and no desk offers.

## Settings you can change

Put a `config.json` beside the installed script with any of these:

```json
{
  "nudge_above_start": 50000,
  "nudge_every": 30000,
  "save_at": 150000,
  "handoff_max_chars": 4000,
  "offer_desks": true,
  "suggest_stronger_model": true,
  "skip_folders": ["/private-records"]
}
```

Keep `save_at` below your auto-compact window, or the save comes too late.

## Limits

- Desk offers and links read the desktop app's own session files, which are not a documented interface. If an update
  changes them, those two notes go quiet and everything else keeps working. This has been used on Windows. The macOS
  path is a best guess and hasn't been tested.
- The notes are advice to Claude. Nothing forces a session to end.

## Test it

```
python tests/test_desk_kit.py
```

## License

Free for noncommercial use under the [PolyForm Noncommercial License 1.0.0](LICENSE.md). You can use, change and share it
for any noncommercial purpose. Commercial use is not covered; open an issue to ask about it.

Created with the assistance of Claude, Anthropic's AI assistant.
