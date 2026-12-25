"""Tests for desk_kit.py, install.py and measure.py. Uses temporary folders only; never your real config.

Run: python tests/test_desk_kit.py
"""
import datetime as dt, json, os, subprocess, sys, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(ROOT, "hooks", "desk_kit.py")


def run(args, stdin="", **env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
    e.update(env)
    return subprocess.run([sys.executable, *args], input=stdin, capture_output=True, text=True, encoding="utf-8", env=e)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = self.tmp.name
        self.proj = os.path.join(self.d, "projects", "p")
        self.mem = os.path.join(self.proj, "memory")
        self.apps = os.path.join(self.d, "apps")
        os.makedirs(self.mem)
        os.makedirs(os.path.join(self.apps, "a", "b"))
        self.transcript = os.path.join(self.proj, "s1.jsonl")
        self.config()

    def config(self, **kw):
        self.put("config.json", json.dumps({"session_dirs": [self.apps], **kw}))

    def put(self, name, text):
        with open(os.path.join(self.d, name), "w", encoding="utf-8") as f:
            f.write(text)

    def size(self, n, model="claude-sonnet"):
        self.put(self.transcript, json.dumps({"type": "assistant", "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
                 "message": {"id": "m%d" % n, "model": model, "usage": {"input_tokens": 0, "cache_read_input_tokens": n}}}) + "\n")

    def session(self, sid, title, cwd="C:/work/proj", **kw):
        self.put(os.path.join(self.apps, "a", "b", "local_%s.json" % sid),
                 json.dumps({"sessionId": "local_" + sid, "cliSessionId": sid, "title": title, "cwd": cwd, **kw}))

    def hook(self, mode, env=None, **ev):
        ev = {"session_id": "s1", "transcript_path": self.transcript, "cwd": "C:/work/proj", **ev}
        r = run([KIT, mode], json.dumps(ev), DESK_KIT_CONFIG=os.path.join(self.d, "config.json"),
                DESK_KIT_STATE=os.path.join(self.d, "state.json"), **(env or {}))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.startswith("{") else r.stdout


class Handoff(Base):
    def test_loads_note_without_frontmatter(self):
        self.put(os.path.join(self.mem, "x-handoff.md"), "---\nname: x\n---\nNext: ship it")
        out = self.hook("session", source="startup")
        self.assertIn("Next: ship it", out)
        self.assertNotIn("name: x", out)

    def test_index_beats_newest(self):
        self.put(os.path.join(self.mem, "a-handoff.md"), "LINKED")
        self.put(os.path.join(self.mem, "b-handoff.md"), "NEWER")
        self.put(os.path.join(self.mem, "MEMORY.md"), "- [A](a-handoff.md): state")
        self.assertIn("LINKED", self.hook("session", source="startup"))

    def test_trims_the_middle(self):
        self.put(os.path.join(self.mem, "x-handoff.md"), "START" + "x" * 9000 + "END")
        out = self.hook("session", source="startup")
        self.assertTrue("START" in out and out.endswith("END") and "trimmed" in out and len(out) < 4500)

    def test_quiet_when_it_should_be(self):
        self.assertEqual(self.hook("session", source="startup"), "")
        self.put(os.path.join(self.mem, "x-handoff.md"), "note")
        self.assertEqual(self.hook("session", source="resume"), "")
        self.assertEqual(self.hook("session", source="startup", env={"CLAUDE_CODE_ENTRYPOINT": "sdk-py"}), "")
        self.config(skip_folders=["/work/proj"])
        self.assertEqual(self.hook("session", source="startup"), "")

    def test_compaction(self):
        self.assertIn("just compacted", self.hook("session", source="compact"))
        self.assertIn("next concrete step", self.hook("precompact"))


class Context(Base):
    def test_note_counts_from_session_start(self):
        self.size(80000)
        self.assertEqual(self.hook("prompt"), "")
        self.size(129000)
        self.assertEqual(self.hook("prompt"), "")
        self.size(131000)
        self.assertIn("131k", self.hook("prompt"))
        self.size(140000)
        self.assertEqual(self.hook("prompt"), "")

    def test_save_note_once(self):
        self.size(151000)
        self.assertIn("update the project's handoff note", self.hook("prompt"))
        self.size(160000)
        self.assertEqual(self.hook("prompt"), "")

    def test_counts_start_again_after_a_compaction(self):
        for n in (80000, 190000):
            self.size(n)
            self.hook("prompt")
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "system", "subtype": "compact_boundary"}) + "\n")
        self.hook("session", source="compact")
        self.assertEqual(self.hook("prompt"), "")            # the old 190k must not become the new starting size
        self.size(65000)
        self.assertEqual(self.hook("prompt"), "")
        self.size(116000)
        self.assertIn("116k", self.hook("prompt"))
        self.size(151000)
        self.assertIn("update the project's handoff note", self.hook("prompt"))

    def test_big_session_is_fine(self):
        self.size(80000)
        self.hook("prompt", prompt="A big session is fine for this one.")
        self.size(140000)
        self.assertEqual(self.hook("prompt"), "")
        self.size(151000)
        self.assertIn("handoff note", self.hook("prompt"))   # the save reminder stays
        self.size(200000)
        self.assertEqual(self.hook("prompt"), "")
        self.hook("session", source="compact")               # the choice outlives a compaction
        for n in (65000, 130000):
            self.size(n)
            self.assertEqual(self.hook("prompt"), "")
        self.size(170000)
        self.hook("prompt")
        self.size(201000)
        self.assertIn("201k", self.hook("prompt", prompt="size notes back on"))

    def test_only_a_plain_yes_counts_as_big_is_fine(self):
        for i, said in enumerate(("I don't think a big session is fine", "is it true that a long session is ok?")):
            for n in (80000, 131000):
                self.size(n)
                out = self.hook("prompt", session_id="q%d" % i, prompt=said)
            self.assertIn("131k", out)


class Model(Base):
    def fail(self, cmd):
        return self.hook("failure", tool_name="Bash", tool_input={"command": cmd})

    def test_same_step_twice_then_quiet(self):
        self.size(1000)
        self.assertEqual([bool(self.fail("build")) for _ in range(3)], [False, True, False])

    def test_expected_failures_do_not_count(self):
        self.assertEqual([self.fail("grep x y") for _ in range(3)], ["", "", ""])

    def test_quiet_on_strong_model(self):
        self.size(1000, "claude-opus")
        self.assertEqual([self.fail("build") for _ in range(2)], ["", ""])

    def test_two_complaints(self):
        self.assertEqual(self.hook("prompt", prompt="still broken"), "")
        self.assertIn("stronger model", self.hook("prompt", prompt="that's wrong"))


class Desks(Base):
    def test_offer_once(self):
        self.session("s1", "Fix the thing")
        self.assertIn("no desk", self.hook("prompt"))
        self.assertEqual(self.hook("prompt"), "")

    def test_no_offer(self):
        self.session("s1", "Task")
        self.session("d", "Proj 00 · desk")
        self.assertEqual(self.hook("prompt"), "")
        self.session("s2", "Other 00 · desk", cwd="C:/work/other")
        self.assertEqual(self.hook("prompt", session_id="s2"), "")
        self.session("s3", "Third", cwd="C:/work/third", spawnedFrom="x")
        self.assertEqual(self.hook("prompt", session_id="s3"), "")
        self.assertEqual(self.hook("prompt", session_id="not-in-app"), "")

    def test_decline(self):
        self.session("s1", "Task")
        r = run([KIT, "decline", "C:\\work\\proj"], DESK_KIT_STATE=os.path.join(self.d, "state.json"))
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.hook("prompt"), "")

    def test_redirect_to_pinned_desk(self):
        self.session("s1", "Task")
        self.session("d1", "Proj 00 · desk", lastActivityAt=9)
        self.session("d2", "Proj 00 · desk", isStarred=True)
        self.assertEqual(self.hook("started", tool_input={"title": "Proj 01.a · piece"}), "")
        self.assertIn("#local_d2", self.hook("started", tool_input={"title": "Proj 02 · new"}))
        self.assertEqual(self.hook("started", tool_input={"title": "Proj 03 · new"}), "")


class Robust(Base):
    def test_bad_input_never_blocks(self):
        cases = [(m, s) for m in ("session", "prompt", "started", "failure", "nonsense", "") for s in ("", "not json", "[]", "{}")]
        with ThreadPoolExecutor(6) as ex:
            codes = list(ex.map(lambda c: run([KIT, c[0]], c[1], CLAUDE_CONFIG_DIR=self.d,
                                              DESK_KIT_STATE=os.path.join(self.d, "s.json")).returncode, cases))
        self.assertEqual(set(codes), {0})


class Install(Base):
    def setUp(self):
        super().setUp()
        self.cfg = os.path.join(self.d, "my config")
        os.makedirs(self.cfg)
        self.before = {"model": "opus", "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "mine"}]}]}}
        self.put("my config/settings.json", json.dumps(self.before))
        self.put("my config/CLAUDE.md", "# My rules\n")

    def install(self, *args, code=0):
        r = run([os.path.join(ROOT, "install.py"), "--config-dir", self.cfg, *args])
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout

    def read(self, name):
        with open(os.path.join(self.cfg, name), encoding="utf-8") as f:
            return f.read()

    def test_preview_writes_nothing(self):
        self.install()
        self.assertEqual(sorted(os.listdir(self.cfg)), ["CLAUDE.md", "settings.json"])

    def test_round_trip(self):
        self.install("--apply", "--quiet-background", "--model", "sonnet")
        self.install("--apply")                                  # a second install must not duplicate anything
        s = json.loads(self.read("settings.json"))
        self.assertEqual(s["model"], "opus")
        self.assertIs(s["idleCompaction"], False)
        self.assertEqual(len(s["hooks"]["SessionStart"]), 2)
        self.assertEqual(self.read("CLAUDE.md").count("desk-kit:begin"), 1)
        self.assertIn("·", self.read("CLAUDE.md"))
        self.install("--check")
        self.install("--uninstall", "--apply")
        self.assertEqual(json.loads(self.read("settings.json")), self.before)
        self.assertEqual(self.read("CLAUDE.md"), "# My rules\n")
        self.assertFalse(os.path.exists(os.path.join(self.cfg, "desk-kit")))
        self.install("--check", code=1)

    def test_installed_command_runs(self):
        self.install("--apply")
        cmd = json.loads(self.read("settings.json"))["hooks"]["PreCompact"][0]["hooks"][0]["command"]
        r = subprocess.run(cmd, shell=True, input="{}", capture_output=True, text=True)
        self.assertIn("Write the summary", r.stdout)

    def test_broken_settings_are_left_alone(self):
        self.put("my config/settings.json", "{oops")
        self.install("--apply", code=1)
        self.assertEqual(self.read("settings.json"), "{oops")


class Measure(Base):
    def test_totals(self):
        self.size(120000)
        r = run([os.path.join(ROOT, "tools", "measure.py"), "--config-dir", self.d])
        self.assertIn("1 sessions, 1 calls", r.stdout)
        self.assertIn("100-150k    100% of calls", r.stdout)


if __name__ == "__main__":
    unittest.main()
