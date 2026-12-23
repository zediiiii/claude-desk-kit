# Setup instructions for Claude

You are reading this because the user asked you to set up desk-kit from this repo. Work through the steps in order.
The user decides each change to their configuration: show the preview, then wait for a clear yes.

## What you are setting up

| Term | Meaning |
|---|---|
| Config folder | Where Claude Code keeps `settings.json` and the user's global `CLAUDE.md`. `$CLAUDE_CONFIG_DIR` if set, else `~/.claude`. |
| Handoff note | `<config>/projects/<project>/memory/<project>-handoff.md`, linked from `MEMORY.md` in the same folder. |
| Desk | A small pinned session per project folder that starts other sessions and does no work itself. Desktop app only. |

`hooks/desk_kit.py` runs on five events: SessionStart, UserPromptSubmit, PostToolUse (only after `start_session`),
PostToolUseFailure and PreCompact. `rules/desk-kit-rules.md` goes into the user's `CLAUDE.md`. `install.py` does both.

## Step 1. Look first

1. Run `python --version` (or `python3`). It must be 3.8 or later. Use that same command below; the installer records
   the full path of the Python that runs it.
2. Read `hooks/desk_kit.py`, `install.py` and `rules/desk-kit-rules.md`, so you can answer questions about them.
3. Read the user's current `CLAUDE.md` and `settings.json` in the config folder. Look for:
   - rules that conflict with the desk-kit rules, such as "always keep one long session" or a different handoff scheme
   - hooks that already do the same job on the same events
   - an auto-compact window (`autoCompactWindow`, or per model under `modelSettings`) at or below 150000
4. Work out whether this is the desktop app: you have a `start_session` tool there. In a terminal you don't.
5. Run `python tests/test_desk_kit.py`. If anything fails, stop and show the user.

## Step 2. Ask the user

Ask these together, with your recommendation:

1. Turn off background model calls (`--quiet-background`)? This stops session recaps, prompt suggestions, idle
   compaction and precomputed compaction. Recommend yes if they run into usage limits.
2. Set a default model for new sessions (`--model sonnet`)? Recommend it if most of their work is routine. They can
   still switch any session with `/model`.
3. Are there folders with private records where nothing should be loaded automatically? These go in `skip_folders`.

Also tell them about any conflict from step 1 and propose how to settle it. Don't edit their own rules without a yes.

## Step 3. Preview, then install

1. Run `python install.py` with the chosen options. It writes nothing. Show the user the list.
2. After a clear yes, run the same command with `--apply`.
3. If they named private folders, or their auto-compact window is 150000 or lower, write `<config>/desk-kit/config.json`.
   Use forward slashes and part of the path. Set `save_at` about 50000 below the window. Example:
   `{"skip_folders": ["/private-records"], "save_at": 100000}`
4. Run `python install.py --check`. Every line should say PASS.

If the user has more than one config folder, repeat this step for each with `--config-dir`.

If something blocks a write to `settings.json` or `CLAUDE.md`, don't look for another way in. Give the user the
command to run themselves.

## Step 4. Write the first handoff note

Offer to do this for the project the user cares about most, in a session opened in that project's folder. The note
belongs to that project, not to this repo. In that project's memory folder:

1. Create `<project>-handoff.md`:

   ```markdown
   ---
   name: <project>-handoff
   description: Current state and next step for <project>
   metadata:
     type: project
   ---

   # <Project> handoff

   What this project is, in one or two sentences.

   ## <YYYY-MM-DD>
   - Done:
   - Decided, and why:
   - Files changed:
   - Next step:
   - Open questions:
   ```

2. Add a line to `MEMORY.md` in the same folder (create it if needed):
   `- [<Project> handoff](<project>-handoff.md): current state and next step`

Fill it in from what you can see in the project and what the user tells you. Leave a line out if you don't know. The
file name must contain `handoff`, or the hook won't find it. No passwords, tokens or private data about other people.

## Step 5. Make a desk (desktop app only)

Skip this in a terminal. Offer one desk, for the user's busiest project. More can come later, since the hook offers
one the first time they start a session in a folder without a desk.

1. Start a session in the project's folder with a fresh context and no worktree. Give it the strongest model the user
   works with, because a session can only start others on its own model or a cheaper one.
   - Title: `<Project> 00 · desk`
   - Prompt: "You are this project's desk session. Do no work now and call no tools. Reply 'Desk ready.' and the first
     line of any HANDOFF NOTE in your context, or 'no handoff loaded'. Then wait."
2. Pin it. If it was nested under this session, detach it first. If you put it in a sidebar group, pin it afterwards,
   because moving a session can unpin it.
3. Tell the user: open the desk whenever you have something new, and say what you want.

If a tool for any of this is missing, tell the user which part to do by hand.

## Step 6. Confirm it works

Hooks load when a session starts, so this session won't show them. Ask the user to open a new session in the project
from step 4 and ask: "Quote the first line of any HANDOFF NOTE in your context." It should quote the note.

Then offer to run `python tools/measure.py`, and explain the result in a few plain sentences. Suggest running it again
in two weeks. The numbers to watch are the share of calls over 150k and the idle resumes.

Finish with a short report: what was installed, which options, where the backups are, and what wasn't done.

## If something goes wrong

| Symptom | Cause and fix |
|---|---|
| Every message is blocked with a Python "can't open file" error | The `desk-kit` folder was deleted or moved while the hooks still point at it. Run `python install.py --apply` from this repo in a terminal, or remove the entries that mention `desk_kit.py` from `settings.json`. |
| Hooks stop after a Python upgrade | The recorded Python path is gone. Run `python install.py --apply` again. |
| No handoff note loads | The file name lacks `handoff`, it is in another project's memory folder, the session was resumed instead of new, or the folder matches `skip_folders`. |
| No desk offers | Expected in a terminal and in folders where the user said no. Otherwise check that `session_dirs` in `config.json` matches where the desktop app keeps `claude-code-sessions`. |

## Update or remove

- Update: pull the repo, then `python install.py --apply`. It replaces its own entries and leaves the rest alone.
- Remove: `python install.py --uninstall` to preview, then add `--apply`. Handoff notes stay.

Created with the assistance of Claude, Anthropic's AI assistant.
