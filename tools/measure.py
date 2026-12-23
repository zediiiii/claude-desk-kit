"""Where your Claude Code tokens go: model mix, conversation size, and cost of resuming idle sessions.

  python tools/measure.py [--days 14] [--config-dir ~/.claude]

Reads token counts, model names and timestamps from local transcripts. Prints totals only, never content, and sends
nothing anywhere. Created with the assistance of Claude, Anthropic's AI assistant.
"""
import argparse, collections, datetime as dt, glob, json, os, statistics, time

BANDS = [(100000, "under 100k"), (150000, "100-150k"), (200000, "150-200k"), (300000, "200-300k"), (10**12, "over 300k")]


def when(s):
    try:
        return dt.datetime.fromisoformat((s or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0


def calls(path, cut):
    """{message id: (time, context, cache read, cache write, output, model)}"""
    out = {}
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            if '"usage"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            t = when(d.get("timestamp"))
            if d.get("type") != "assistant" or t < cut:
                continue
            m = d.get("message") or {}
            u = m.get("usage") or {}
            r, w = (int(u.get(k) or 0) for k in ("cache_read_input_tokens", "cache_creation_input_tokens"))
            n = int(u.get("input_tokens") or 0) + r + w
            if n:
                out[m.get("id")] = (t, n, r, w, int(u.get("output_tokens") or 0), m.get("model") or "?")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=float, default=14)
    ap.add_argument("--config-dir", default=os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"))
    a = ap.parse_args()
    cut = time.time() - a.days * 86400
    root = os.path.join(glob.escape(os.path.expanduser(a.config_dir)), "projects", "*", "*.jsonl")
    sessions = [c for c in (calls(f, cut) for f in glob.glob(root) if os.path.getmtime(f) > cut) if c]
    sessions.sort(key=lambda c: min(v[0] for v in c.values()))
    seen, band, bread, models = set(), collections.Counter(), collections.Counter(), collections.Counter()
    first, peak, cold, coldw, write, output = [], [], 0, 0, 0, 0
    for c in sessions:
        rows = sorted(v for k, v in c.items() if k not in seen)     # forked sessions repeat earlier messages
        seen.update(c)
        if not rows:
            continue
        first.append(rows[0][1])
        peak.append(max(r[1] for r in rows))
        for i, (t, n, r, w, o, m) in enumerate(rows):
            b = next(name for top, name in BANDS if n < top)
            band[b] += 1; bread[b] += r; models[m] += 1; write += w; output += o
            if i and t - rows[i - 1][0] > 3600 and w > 40000:
                cold += 1; coldw += w
    total = sum(band.values())
    if not total:
        print("No calls found in the last %g days." % a.days)
        return
    reads = sum(bread.values())
    print("Last %g days: %d sessions, %d calls" % (a.days, len(peak), total))
    print("Cache read %.1fM, cache write %.1fM, output %.2fM tokens" % (reads / 1e6, write / 1e6, output / 1e6))
    print("Median session: starts at %dk, peaks at %dk" % (statistics.median(first) / 1000, statistics.median(peak) / 1000))
    print("Context size of each call:")
    for _, b in BANDS:
        print("  %-11s %3.0f%% of calls, %3.0f%% of cache reads" % (b, 100 * band[b] / total, 100 * bread[b] / (reads or 1)))
    print("Resumed after an hour idle: %d times, %.0f%% of cache writes" % (cold, 100 * coldw / (write or 1)))
    print("Calls by model: " + ", ".join("%s %.0f%%" % (m, 100 * n / total) for m, n in models.most_common(6)))


if __name__ == "__main__":
    main()
