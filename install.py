"""Install, check or remove desk-kit in one Claude Code config folder.

  python install.py                    show what would change (writes nothing)
  python install.py --apply            install the hooks and rules
  python install.py --check            confirm an installation
  python install.py --uninstall        show what would be removed; add --apply to remove it

Options:
  --config-dir DIR     default: $CLAUDE_CONFIG_DIR, else ~/.claude
  --quiet-background   also turn off background model calls (recaps, prompt suggestions, idle compaction)
  --model NAME         also set the default model for new sessions, for example sonnet

Existing settings and rules are kept. A key you already set is never overwritten. Each changed file is backed up first.
Created with the assistance of Claude, Anthropic's AI assistant.
"""
import argparse, json, os, shutil, sys, time

ROOT = os.path.dirname(os.path.abspath(__file__))
BEGIN, END = "<!-- desk-kit:begin -->", "<!-- desk-kit:end -->"
EVENTS = [("SessionStart", "session", None), ("UserPromptSubmit", "prompt", None), ("PreCompact", "precompact", None),
          ("PostToolUseFailure", "failure", "*"), ("PostToolUse", "started", "mcp__ccd_session__start_session")]
QUIET = {"awaySummaryEnabled": False, "promptSuggestionEnabled": False, "idleCompaction": False,
         "precomputeCompactionEnabled": False}


def read(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def write(path, text):
    if os.path.exists(path):
        shutil.copy2(path, "%s.bak-deskkit-%s" % (path, time.strftime("%Y%m%d-%H%M%S")))
    tmp = path + ".deskkit.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def is_ours(hook):
    return "desk-kit/desk_kit.py" in (hook.get("command") or "").replace("\\", "/")


def without_ours(settings):
    hooks = settings.get("hooks") or {}
    for event in list(hooks):
        groups = []
        for g in hooks[event]:
            kept = [h for h in g.get("hooks", []) if not is_ours(h)]
            if kept or not g.get("hooks"):
                groups.append({**g, "hooks": kept})
        if groups:
            hooks[event] = groups
        else:
            del hooks[event]
    if not hooks:
        settings.pop("hooks", None)
    return settings


def strip_rules(text):
    if BEGIN in text and END in text:
        text = text[:text.index(BEGIN)].rstrip() + "\n\n" + text[text.index(END) + len(END):].lstrip()
    return text.strip() + "\n" if text.strip() else ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config-dir", default=os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--quiet-background", action="store_true")
    ap.add_argument("--model")
    a = ap.parse_args()
    cfg = os.path.abspath(os.path.expanduser(a.config_dir))
    if not os.path.isdir(cfg):
        sys.exit("No Claude config folder at %s. Run Claude Code once, or pass --config-dir." % cfg)
    kit, sp, rp = os.path.join(cfg, "desk-kit"), os.path.join(cfg, "settings.json"), os.path.join(cfg, "CLAUDE.md")
    script, manifest = os.path.join(kit, "desk_kit.py"), os.path.join(kit, "installed.json")
    old_settings, old_rules = read(sp), read(rp)
    try:
        settings = json.loads(old_settings or "{}")
    except ValueError as e:
        sys.exit("%s is not valid JSON (%s). Fix it first; nothing was changed." % (sp, e))
    added = json.loads(read(manifest) or "{}")

    if a.check:
        cmds = [h for gs in (settings.get("hooks") or {}).values() for g in gs for h in g.get("hooks", []) if is_ours(h)]
        checks = [("hook script present", os.path.isfile(script)),
                  ("hook script matches this copy", read(script) == read(os.path.join(ROOT, "hooks", "desk_kit.py"))),
                  ("%d hooks registered" % len(EVENTS), len(cmds) == len(EVENTS)),
                  ("rules present in CLAUDE.md", BEGIN in old_rules and END in old_rules)]
        for label, ok in checks:
            print("%s  %s" % ("PASS" if ok else "FAIL", label))
        sys.exit(0 if all(ok for _, ok in checks) else 1)

    settings, notes = without_ours(settings), []
    if a.uninstall:
        for k, v in added.items():
            if settings.get(k) == v:
                del settings[k]
                notes.append("remove setting %s" % k)
        rules = strip_rules(old_rules)
        notes += ["remove the desk-kit hooks from settings.json", "remove the desk-kit block from CLAUDE.md",
                  "delete %s" % kit]
    else:
        py = sys.executable.replace("\\", "/")
        for event, mode, matcher in EVENTS:
            entry = {"hooks": [{"type": "command", "timeout": 15,
                                "command": '"%s" -I "%s" %s' % (py, script.replace("\\", "/"), mode)}]}
            if matcher:
                entry = {"matcher": matcher, **entry}
            settings.setdefault("hooks", {}).setdefault(event, []).append(entry)
            notes.append("hook %s -> desk_kit.py %s" % (event, mode))
        extra = dict(QUIET) if a.quiet_background else {}
        if a.model:
            extra["model"] = a.model
        for k, v in extra.items():
            if k in settings:
                notes.append("setting %s left at %s" % (k, json.dumps(settings[k])))
            else:
                settings[k] = added[k] = v
                notes.append("setting %s = %s" % (k, json.dumps(v)))
        block = "%s\n%s\n%s\n" % (BEGIN, read(os.path.join(ROOT, "rules", "desk-kit-rules.md")).strip(), END)
        rules = (strip_rules(old_rules) + "\n" + block).lstrip()
        notes += ["rules block in CLAUDE.md (%d lines)" % block.count("\n"), "copy the hook script to %s" % kit]

    print("Config folder: %s" % cfg)
    for n in notes:
        print("  - " + n)
    if not a.apply:
        print("Nothing written. Add --apply to do it.")
        return
    if not a.uninstall:                          # the script must exist before settings point at it
        os.makedirs(kit, exist_ok=True)
        shutil.copy2(os.path.join(ROOT, "hooks", "desk_kit.py"), script)
        with open(manifest, "w", encoding="utf-8") as f:
            json.dump(added, f)
    new_settings = json.dumps(settings, indent=2, ensure_ascii=False) + "\n"
    if new_settings != old_settings:
        write(sp, new_settings)
    if rules != old_rules:
        write(rp, rules)
    if a.uninstall and os.path.isdir(kit):       # settings no longer point here, so the script can go
        for name in ("desk_kit.py", "installed.json", "state.json", "config.json"):
            if os.path.exists(os.path.join(kit, name)):
                os.remove(os.path.join(kit, name))
        if not os.listdir(kit):
            os.rmdir(kit)
    print("Done. Start a new session for it to take effect.")


if __name__ == "__main__":
    main()
