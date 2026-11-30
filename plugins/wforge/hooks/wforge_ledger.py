"""Every subagent Claude Code ran, read from Claude Code's own files.

Claude Code stores each subagent's transcript at
  <config>/projects/<project>/<session>/subagents/agent-<id>.jsonl
next to agent-<id>.meta.json (agentType, description, model asked for, finished flag). Reading those is
more complete than the SubagentStart/Stop hooks alone: it covers sessions that never loaded the hooks,
shows agents still running, and carries the task description. The hook ledger (agents.jsonl) only adds
the 5-hour window reading at start and stop.

Scans are incremental: a cache in <config>/wforge/transcripts.json remembers how far each file was read.
"""
import glob
import json
import os
import re
import time
from datetime import datetime, timezone

import wforge_common as W

TS_RE = re.compile(r'"timestamp":\s*"([^"]+)"')
ASSISTANT_MARKS = ('"type":"assistant"', '"type": "assistant"')
RUNNING_IDLE = 600          # an unfinished agent whose transcript stopped growing this long ago is abandoned
DEFAULT_DAYS = 7
CACHE_VERSION = 1


def projects_dir():
    return os.path.join(W.config_dir(), "projects")


def cache_path():
    return os.path.join(W.state_dir(), "transcripts.json")


def tier_of(model):
    rank = W.model_rank(model)
    return {1: "haiku", 2: "sonnet", 3: "opus", 4: "fable"}.get(rank, "?")


def parse_ts(s):
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp())
    except (ValueError, AttributeError):
        return None


def fresh_entry():
    return {"offset": 0, "size": 0, "mtime": 0, "stats": {
        "model": None, "requested_model": None, "effort": None, "turns": 0, "input": 0, "output": 0,
        "cache_read": 0, "cache_write": 0, "first_ts": None, "last_ts": None, "cwd": None, "branch": None, "session_id": None}}


def scan_file(path, entry):
    """Bring the cache entry for one transcript up to date. Reads only the bytes added since last time."""
    try:
        st = os.stat(path)
    except OSError:
        return entry
    size, mtime = st.st_size, int(st.st_mtime)
    if entry and entry.get("size") == size and entry.get("mtime") == mtime:
        return entry
    if not entry or size < entry.get("offset", 0):
        entry = fresh_entry()
    stats = entry["stats"]
    with open(path, "rb") as f:
        f.seek(entry["offset"])
        done = entry["offset"]
        for raw in f:
            if not raw.endswith(b"\n"):
                break                                   # a line still being written; pick it up next scan
            done += len(raw)
            line = raw.decode("utf-8", "replace")
            m = TS_RE.search(line, max(0, len(line) - 4000)) or TS_RE.search(line)
            if m:
                ts = parse_ts(m.group(1))
                if ts:
                    stats["first_ts"] = stats["first_ts"] or ts
                    stats["last_ts"] = ts
            if not any(k in line for k in ASSISTANT_MARKS):
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("type") != "assistant":
                continue
            msg = row.get("message") or {}
            if msg.get("model"):
                stats["model"] = msg["model"]
            if row.get("requestedModel"):
                stats["requested_model"] = row["requestedModel"]
            eff = row.get("effort")
            eff = eff.get("level") if isinstance(eff, dict) else eff
            if eff and not stats["effort"]:
                stats["effort"] = eff
            for k in ("cwd", "session_id", "branch"):
                src = {"cwd": "cwd", "session_id": "sessionId", "branch": "gitBranch"}[k]
                if row.get(src) and not stats[k]:
                    stats[k] = row[src]
            u = msg.get("usage") or {}
            stats["turns"] += 1
            stats["input"] += int(u.get("input_tokens") or 0)
            stats["output"] += int(u.get("output_tokens") or 0)
            stats["cache_read"] += int(u.get("cache_read_input_tokens") or 0)
            stats["cache_write"] += int(u.get("cache_creation_input_tokens") or 0)
        entry["offset"] = done
    entry["size"], entry["mtime"] = size, mtime
    return entry


def meta_files(days):
    cutoff = time.time() - days * 86400
    out = []
    for m in glob.glob(os.path.join(projects_dir(), "*", "*", "subagents", "**", "agent-*.meta.json"), recursive=True):
        t = m[:-len(".meta.json")] + ".jsonl"
        try:
            if os.path.getmtime(t) >= cutoff or os.path.getmtime(m) >= cutoff:
                out.append((m, t))
        except OSError:
            continue
    return out


def record(meta_path, tpath, entry, stamps, now):
    meta = W.read_json(meta_path, {}) or {}
    s = entry["stats"]
    parts = tpath.split(os.sep)
    try:
        i = parts.index("subagents")
        session_id, project = parts[i - 1], parts[i - 2]
    except ValueError:
        session_id, project = None, None
    agent_id = os.path.basename(tpath)[len("agent-"):-len(".jsonl")]
    finished = bool(meta.get("finished"))
    idle = now - entry["mtime"] if entry["mtime"] else None
    running = not finished and not meta.get("stoppedByUser") and idle is not None and idle < RUNNING_IDLE
    started, ended = s["first_ts"], s["last_ts"]
    stamp = stamps.get(agent_id) or {}
    return {
        "agent_id": agent_id, "session_id": s["session_id"] or session_id, "project": project,
        "cwd": s["cwd"] or stamp.get("cwd"), "branch": s["branch"],
        "agent_type": meta.get("agentType") or stamp.get("agent_type") or "", "description": meta.get("description") or "",
        "builtin": bool(meta.get("isBuiltIn")), "shape": meta.get("requestShape"),
        "worktree_branch": meta.get("worktreeBranch"), "stopped_by_user": bool(meta.get("stoppedByUser")),
        "requested_model": meta.get("model") or s["requested_model"], "picked_model": meta.get("pickedEffortModel"),
        "model": s["model"], "tier": tier_of(s["model"]), "effort": s["effort"] or meta.get("effort"),
        "turns": s["turns"], "input_tokens": s["input"], "output_tokens": s["output"],
        "cache_read_tokens": s["cache_read"], "cache_write_tokens": s["cache_write"],
        "started": started, "ended": ended, "t": ended or entry["mtime"] or None,
        "duration_s": (ended - started) if started and ended else None,
        "status": "running" if running else ("done" if finished else "abandoned"),
        "five_start": stamp.get("five_start"), "five_end": stamp.get("five_end"),
        "transcript": tpath,
    }


def scan(days=DEFAULT_DAYS, use_cache=True):
    """All subagents whose transcript changed in the last `days`, newest activity last."""
    now = time.time()
    cache = (W.read_json(cache_path(), None) if use_cache else None) or {}
    if cache.get("v") != CACHE_VERSION:
        cache = {"v": CACHE_VERSION, "files": {}}
    files = cache.setdefault("files", {})
    stamps = {}
    for r in W.read_jsonl(W.agents_path()):
        if r.get("agent_id"):
            stamps[r["agent_id"]] = r
    out, seen = [], set()
    for meta_path, tpath in meta_files(days):
        seen.add(tpath)
        entry = scan_file(tpath, files.get(tpath))
        if not entry:
            continue
        files[tpath] = entry
        out.append(record(meta_path, tpath, entry, stamps, now))
    for stale in [k for k in files if k not in seen]:
        del files[stale]
    if use_cache:
        try:
            W.write_json(cache_path(), cache)
        except OSError:
            pass
    out.sort(key=lambda r: r.get("t") or 0)
    return out
