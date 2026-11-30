#!/usr/bin/env python3
"""SessionStart: tell Claude where the usage windows stand and which lane applies.

Also remembers which repo this session opened in (for the board's project picker) and, unless the
board_autostart option is off, makes sure the local web board is up at http://127.0.0.1:<board_port>.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wforge_common as W  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def crew_note(root):
    """One clause about the local crew backlog when the repo has one; empty otherwise."""
    data = W.read_json(os.path.join(root, ".wforge", "crew.json"), None)
    if not data:
        return ""
    counts = {}
    for t in data.get("tasks") or []:
        counts[t.get("state")] = counts.get(t.get("state"), 0) + 1
    live = {k: v for k, v in counts.items() if k in ("ready", "held", "running")}
    if not live:
        return ""
    return " Crew backlog here: " + ", ".join("%d %s" % (v, k) for k, v in sorted(live.items())) + " (wforge-crew list)."


def ensure_board(root):
    """Start the web board in the background if it is not already serving. Never blocks the session on failure."""
    if not W.option_bool("board_autostart", True):
        return False
    try:
        subprocess.run([sys.executable, os.path.join(HERE, "..", "bin", "wforge-board"), "--ensure", "--quiet", "--root", root],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def main():
    hook = W.read_stdin_json()
    root = W.git_root(hook.get("cwd") or None)
    W.register_root(root)
    board = ensure_board(root)
    th = W.thresholds()
    snap = W.snapshot()
    lvl = W.level(snap, th)
    where = W.summary_line(snap)
    lane = {
        "ok": "normal: subagents and workflows allowed within the tier table",
        "soft": "lean: subagents run on sonnet at low effort, workflows kept small",
        "hard": "inline only: workflows blocked, only haiku subagents",
        "unknown": "passive: window not known yet",
    }[lvl]
    api = "set" if os.environ.get("ANTHROPIC_API_KEY") else "unset"
    board_note = (" Live board: http://127.0.0.1:%d (wforge:board explains how to open it as a tab)." % W.board_port()) if board else ""
    ctx = (
        "wforge %s. Window: %s. Lane: %s. API key in env: %s (bulk work on the API lane uses "
        "bin/wforge-bulk and never touches the subscription window). Thresholds: soft %d%%, hard %d%%, "
        "weekly %d%%, max %d subagent launches per 10 min. For any multi-step build request, use the "
        "wforge:forge skill before spawning anything. Several tasks or work while the user is away: "
        "wforge:crew. The user returning or asking where things stand: wforge:bearings. Wrapping up: wforge:stow.%s%s"
        % (W.plugin_version(), where, lane, api, th["soft"], th["hard"], th["weekly"], th["max_agents"], board_note, crew_note(root))
    )
    W.emit({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": ctx}})


if __name__ == "__main__":
    main()
