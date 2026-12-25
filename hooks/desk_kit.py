"""desk-kit hooks for Claude Code: handoff notes, desk nudges, context notes and compaction instructions.

One script, one process per event. The first argument picks the job:

  session     SessionStart        load the project's handoff note; after a compaction, ask for it to be updated and
                                  start the size counts again
  prompt      UserPromptSubmit    offer a desk (once), note a long conversation, suggest a stronger model
  started     PostToolUse         after start_session (desktop app only): point back to the folder's desk
  failure     PostToolUseFailure  count repeated failures for the stronger-model suggestion
  precompact  PreCompact          say what a compaction summary must keep
  decline     run by hand: desk_kit.py decline <folder>   never offer a desk for that folder again

No model calls, no network, no third-party packages. It never blocks: errors are swallowed and the exit code is 0.
It reads the transcript's token counts and model name, the handoff note, and (desktop app) session titles and folders.
Settings can be overridden in config.json beside this file. State is kept in state.json beside this file.

Created with the assistance of Claude, Anthropic's AI assistant.
"""
import glob, hashlib, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS = {
    "nudge_above_start": 50000,   # tokens above the session's own starting size before the first note
    "nudge_every": 30000,         # then one more note each time it grows by this much
    "save_at": 150000,            # absolute size at which to ask for a handoff save; keep below your auto-compact window
    "handoff_max_chars": 4000,    # about 1k tokens
    "handoff_head_chars": 900,    # kept from the start when trimming; the rest comes from the end
    "desk_suffix": "desk",        # a session whose title ends with this is a desk
    "offer_desks": True,          # desktop app only
    "suggest_stronger_model": True,
    "strong_models": ["opus", "fable"],
    "skip_folders": [],           # folders whose path contains one of these get no handoff and no desk offer
    "session_dirs": ["~/AppData/Roaming/Claude/claude-code-sessions",
                     "~/Library/Application Support/Claude/claude-code-sessions"],
}
KEEP_DAYS = 14
CHILD = re.compile(r"\b\d\d\.[a-z]\b")           # "Project 03.a" is a piece of session 03's own task
EXPECTED_FAIL = re.compile(r"^\s*(grep|rg|findstr|select-string|test-path|pytest|python\S*\s+-m\s+(pytest|unittest)|npm\s+test"
                           r"|git\s+diff\s+--quiet|diff\b|cmp\b)|\btest_\w+\.py\b|\|\|\s*true", re.I)
COMPLAINT = re.compile(r"\b(still (broken|wrong|failing|not working|doesn'?t work)|that'?s (wrong|not right)|"
                       r"(didn'?t|doesn'?t|does not|did not) work|same (error|problem|bug)|not fixed|wrong again)\b", re.I)
# "A big session is fine" turns the size notes off for that session; "size notes on" turns them back on.
BIG_OK = re.compile(r"\b(big|long|large|huge) (session|conversation|chat)s? (is|are) (totally |perfectly )?(fine|ok|okay)\b"
                    r"|\b(fine|ok|okay) (for|if|to let) (this|the|it)( session| conversation| chat)? (to )?(gets?|be|goes|go|"
                    r"runs?|stays?) (big|long|large|huge)\b|\bsize notes off\b", re.I)
BIG_OFF = re.compile(r"\bsize notes (back )?on\b", re.I)
NEGATED = re.compile(r"\b(not|never|no|don'?t|isn'?t|doesn'?t)\b[^.!?\n]*$", re.I)

PRECOMPACT = (
    "Write the summary so the work can resume without the transcript. Keep, under clear headings: the user's current "
    "request in their own words; decisions made and why; files created or changed (paths); commands and tests run and "
    "their results; what is finished, what is half done, and the next concrete step; open questions for the user; any "
    "rules or preferences they stated this session. Leave out passwords, tokens and other secrets. Drop raw file "
    "contents and long tool output that were already acted on.")
AFTER_COMPACT = (
    "This conversation was just compacted. Before anything else, save the summary's details in this project's handoff "
    "note (date, what was done, decisions, files changed, next concrete step, open questions; no secrets). Then carry "
    "on with the task. If this folder has no project memory, skip the save.")


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def config():
    return {**DEFAULTS, **load_json(os.environ.get("DESK_KIT_CONFIG") or os.path.join(HERE, "config.json"), {})}


def state_path():
    return os.environ.get("DESK_KIT_STATE") or os.path.join(HERE, "state.json")


def load_state():
    st = load_json(state_path(), {})
    old = time.time() - KEEP_DAYS * 86400
    st["sessions"] = {k: v for k, v in (st.get("sessions") or {}).items() if v.get("t", 0) > old}
    st.setdefault("declined", [])
    return st


def save_state(st):
    tmp = "%s.%d.tmp" % (state_path(), os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f)
        os.replace(tmp, state_path())
        return True
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def norm(p):
    return (p or "").replace("\\", "/").rstrip("/").lower()


def skipped(folder, cfg):
    return any(norm(m) and norm(m) in norm(folder) + "/" for m in cfg["skip_folders"])


def headless():
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")


# ---- handoff note ------------------------------------------------------------------------------------------------
def memory_dir(ev):
    t = ev.get("transcript_path") or ""
    if t and os.path.isdir(os.path.join(os.path.dirname(t), "memory")):
        return os.path.join(os.path.dirname(t), "memory")
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    d = os.path.join(base, "projects", re.sub(r"[^A-Za-z0-9]", "-", ev.get("cwd") or os.getcwd()), "memory")
    return d if os.path.isdir(d) else ""


def handoff_file(mem):
    try:
        with open(os.path.join(mem, "MEMORY.md"), encoding="utf-8") as f:
            index = f.read()
    except OSError:
        index = ""
    for name in re.findall(r"\]\(([^)\s]*handoff[^)\s]*\.md)\)", index, re.I):
        p = os.path.join(mem, os.path.basename(name))
        if os.path.isfile(p):
            return p
    found = sorted(glob.glob(os.path.join(glob.escape(mem), "*handoff*.md")), key=os.path.getmtime, reverse=True)
    return found[0] if found else ""


def handoff_text(path, cfg):
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    if text.startswith("---"):
        end = text.find("\n---", 3)
        text = text[end + 4:] if end != -1 else text
    text, cap, head = text.strip(), cfg["handoff_max_chars"], cfg["handoff_head_chars"]
    if len(text) > cap:
        text = (text[:head].rstrip() + "\n\n[... middle trimmed; read the file for it ...]\n\n"
                + text[-(cap - head):].lstrip())
    return text


def on_session(ev, cfg):
    parts = [AFTER_COMPACT] if ev.get("source") == "compact" else []
    if ev.get("source") != "resume" and not headless() and not skipped(ev.get("cwd"), cfg):
        mem = memory_dir(ev)
        path = handoff_file(mem) if mem else ""
        text = handoff_text(path, cfg) if path else ""
        if text:
            parts.append("HANDOFF NOTE (loaded automatically from %s). You have already read this project's handoff "
                         "note; open the file only if it says it was trimmed.\n\n%s" % (os.path.basename(path), text))
    return parts


# ---- transcript: size and model of the last main call ---------------------------------------------------------------
def last_call(path, tail=3 * 1024 * 1024):
    """(tokens, model) of the last main call. Tokens are 0 when a compaction came after it: that size is gone."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - tail))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return 0, ""
    compacted = False
    for ln in reversed(lines):
        if '"usage"' not in ln and '"compact_boundary"' not in ln:
            continue
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if d.get("type") == "system" and d.get("subtype") == "compact_boundary":
            compacted = True
        if d.get("type") != "assistant" or d.get("isSidechain"):
            continue
        m = d.get("message") or {}
        u = m.get("usage") or {}
        n = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        if n:
            return 0 if compacted else n, m.get("model") or ""
    return 0, ""


def big_session(me, prompt):
    """The user's own word on size, remembered for this session."""
    if BIG_OFF.search(prompt):
        me.pop("big", None)
        return
    m = BIG_OK.search(prompt)
    if m and not NEGATED.search(prompt[:m.start()]) and not re.match(r"[^.!\n]*\?", prompt[m.end():]):
        me["big"] = True


def context_note(me, n, cfg):
    if not n:
        return None
    base = me.setdefault("base", n)
    save = n >= cfg["save_at"] and not me.get("saved")
    if not save and (n - base < cfg["nudge_above_start"] and n < cfg["save_at"]
                     or n < me.get("noted", 0) + cfg["nudge_every"] or me.get("big")):
        return None
    me["noted"] = n
    if save:
        me["saved"] = True
        return ("CONTEXT NOTE: this conversation is at about %dk tokens. At the next good stopping point, update the "
                "project's handoff note (date, what was done, decisions, files changed, next concrete step, open "
                "questions) and tell the user in one line. Then keep working; the size itself is not a problem."
                % (n // 1000))
    return ("CONTEXT NOTE (advice, not a limit): every model call now re-reads about %dk tokens. Some tasks need that, so "
            "keep going if this one does. If the task is finished and the next one is unrelated, a fresh session is "
            "usually cheaper. No need to mention this mid-task." % (n // 1000))


# ---- stronger-model suggestion ---------------------------------------------------------------------------------------
def escalate(me, why, model, cfg):
    if not why or me.get("escalated") or not cfg["suggest_stronger_model"]:
        return None
    me["escalated"] = True
    if any(s in model for s in cfg["strong_models"]):
        return None
    return ("MODEL NOTE: this session has %s. Tell the user in one line that a stronger model may be worth it here "
            "(they can switch with /model), then carry on." % why)


def on_failure(ev, cfg, st, me):
    ti = ev.get("tool_input") or {}
    cmd = str(ti.get("command") or "")
    if cmd and EXPECTED_FAIL.search(cmd):
        return []
    what = cmd or ti.get("file_path") or ti.get("pattern") or json.dumps(ti, sort_keys=True)[:200]
    sig = hashlib.sha256(("%s|%s" % (ev.get("tool_name"), re.sub(r"\s+", " ", str(what))[:200])).encode()).hexdigest()[:12]
    sigs = me.setdefault("fails", {})
    sigs[sig] = sigs.get(sig, 0) + 1
    total = sum(sigs.values())
    why = "failed twice on the same step" if sigs[sig] >= 2 else "had %d failed tool calls" % total if total >= 5 else ""
    return [escalate(me, why, last_call(ev.get("transcript_path") or "")[1] if why else "", cfg)]


# ---- desks (desktop app) ---------------------------------------------------------------------------------------------
def app_sessions(cfg):
    for d in cfg["session_dirs"]:
        for f in glob.glob(os.path.join(os.path.expanduser(d), "*", "*", "local_*.json")):
            s = load_json(f, {})
            if s:
                yield s


def folder_of(s):
    return norm(s.get("originCwd") or s.get("cwd"))


def is_desk(s, cfg):
    return (s.get("title") or "").rstrip().lower().endswith(cfg["desk_suffix"].lower())


def find_me(all_s, sid):
    host = os.environ.get("CLAUDE_CODE_HOST_SESSION_ID")
    return (next((s for s in all_s if sid in (s.get("cliSessionId"), s.get("lastAssistantCliSessionId"))), None)
            or next((s for s in all_s if host and s.get("sessionId") == host), None))


def find_desk(all_s, mine, cfg):
    desks = [s for s in all_s if is_desk(s, cfg) and not s.get("isArchived") and folder_of(s) == folder_of(mine)
             and s.get("sessionId") != mine.get("sessionId")]
    return min(desks, key=lambda s: (not s.get("isStarred"), -(s.get("lastActivityAt") or 0)), default=None)


def desk_offer(ev, cfg, st, me):
    """First message in a folder with no desk: offer one, once."""
    if me.get("desk_checked") or not cfg["offer_desks"]:
        return None
    me["desk_checked"] = True
    all_s = list(app_sessions(cfg))
    mine = find_me(all_s, ev["session_id"])
    if not mine:
        return None
    folder = folder_of(mine)
    if (not folder or is_desk(mine, cfg) or CHILD.search(mine.get("title") or "") or mine.get("completedTurns")
            or mine.get("spawnedFrom") or mine.get("scheduledTaskId") or skipped(folder, cfg)
            or folder in st["declined"] or find_desk(all_s, mine, cfg)):
        return None
    me["desk_told"] = True
    return ("DESK NOTE: this folder has no desk session yet. After answering, offer in one line to make one (see 'Desks' "
            "in the desk-kit rules). If the user says no, run: \"%s\" -I \"%s\" decline \"%s\""
            % tuple(x.replace("\\", "/") for x in (sys.executable, os.path.abspath(__file__),
                                                    mine.get("originCwd") or mine.get("cwd"))))


def on_started(ev, cfg, st, me):
    """A session that is not a desk started another task's session: point to the desk, once."""
    if me.get("desk_told") or not cfg["offer_desks"] or CHILD.search((ev.get("tool_input") or {}).get("title") or ""):
        return []
    all_s = list(app_sessions(cfg))
    mine = find_me(all_s, ev["session_id"])
    if not mine or is_desk(mine, cfg) or skipped(folder_of(mine), cfg):
        return []
    desk = find_desk(all_s, mine, cfg)
    if not desk and folder_of(mine) in st["declined"]:
        return []
    me["desk_told"] = True
    if desk:
        return ["DESK NOTE: tell the user in one line, once: \"Next time, start tasks from the desk: [%s](#%s).\" Then "
                "carry on." % (desk.get("title"), desk.get("sessionId"))]
    return ["DESK NOTE: this folder has no desk session. Offer in one line, once, to make one."]


def on_prompt(ev, cfg, st, me):
    n, model = last_call(ev.get("transcript_path") or "")
    big_session(me, ev.get("prompt") or "")
    if COMPLAINT.search(ev.get("prompt") or ""):
        me["complaints"] = me.get("complaints", 0) + 1
    why = "been told twice that the result is still wrong" if me.get("complaints", 0) >= 2 else ""
    return [desk_offer(ev, cfg, st, me), context_note(me, n, cfg), escalate(me, why, model, cfg)]


def decline(args):
    if len(args) != 1 or not norm(args[0]):
        print("usage: desk_kit.py decline <folder>")
        return 2
    st = load_state()
    st["declined"] = sorted(set(st["declined"]) | {norm(args[0])})
    ok = save_state(st)
    print("No desk offers for %s" % args[0] if ok else "could not write %s" % state_path())
    return 0 if ok else 1


HANDLERS = {"prompt": (on_prompt, "UserPromptSubmit"), "started": (on_started, "PostToolUse"),
            "failure": (on_failure, "PostToolUseFailure")}


def main(mode):
    ev = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
    if mode == "precompact":
        print(PRECOMPACT)
        return
    cfg = config()
    if mode == "session":
        parts, event = on_session(ev, cfg), "SessionStart"
        if ev.get("source") == "compact" and ev.get("session_id"):
            st = load_state()
            me = st["sessions"].get(ev["session_id"])
            if me:                               # the conversation is small again: count, and remind, from here
                for k in ("base", "noted", "saved"):
                    me.pop(k, None)
                save_state(st)
    elif mode in HANDLERS and ev.get("session_id") and not headless():
        handler, event = HANDLERS[mode]
        st = load_state()
        me = st["sessions"].setdefault(ev["session_id"], {})
        me["t"] = time.time()
        parts = handler(ev, cfg, st, me)
        if not save_state(st):                   # can't remember what was said: stay quiet instead of repeating it
            return
    else:
        return
    text = "\n\n".join(p for p in parts if p)
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))


if __name__ == "__main__":
    job = (sys.argv[1:] or [""])[0]
    if job == "decline":
        sys.exit(decline(sys.argv[2:]))
    try:
        main(job)
    except Exception:
        pass
    sys.exit(0)
