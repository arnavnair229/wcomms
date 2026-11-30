---
name: board
description: The live wforge board as a web page: usage window, every subagent running now, finished agents with the model, effort, tokens and time each actually used, tokens by tier, crew backlog. Use when the user asks what the agents are doing, wants the board, dashboard or UI, or asks how to open it as a tab.
---

# board

A local web server (`bin/wforge-board`) serves the board at **http://127.0.0.1:7433** (port from the `board_port`
option). The SessionStart hook starts it in the background whenever a session opens, so it is normally already up.
It reads only the files wforge writes on this machine and makes no API calls.

Confirm it is up before pointing the user at it:

```
python3 "${CLAUDE_PLUGIN_ROOT}/bin/wforge-board" --status
```

If it is down, start it with `--ensure`. Never run the server in the foreground from this session; it does not exit.

How the user opens it, in this order of preference:

1. **As a VS Code tab**: `Cmd+Shift+P`, type `Simple Browser: Show`, paste `http://127.0.0.1:7433`. The tab sits
   next to the editor above the terminal and keeps refreshing. VS Code also lists the port under the Ports tab of the
   panel, with a "Preview in Editor" action that does the same.
2. **Default browser**: `python3 "${CLAUDE_PLUGIN_ROOT}/bin/wforge-board" --open`.
3. **Terminal**, if they prefer: `wforge:watch`.

Expand `${CLAUDE_PLUGIN_ROOT}` to the real path before showing any command; the user's shell does not know it.

Other commands: `--stop` stops the background server; `--port N` uses another port (the hook reads `WFORGE_BOARD_PORT`
or the plugin option). Set the `board_autostart` option to false to stop sessions starting it.

What the page shows, if asked:
- **running agents**: transcripts still growing and not marked finished, with the task description and a live timer.
- **finished**: one row per subagent from its own transcript: the model that actually answered (so a guard downshift is
  visible), effort, turns, input tokens including cache reads and writes, output tokens, wall time.
- **last 24h by tier**: where the tokens went. More opus-class agents than haiku means the tier table is not being followed.
- **crew backlog**: the repo picker in the header switches between repos sessions have opened.

The board reads Claude Code's own subagent transcripts and meta files under `~/.claude/projects/<project>/<session>/subagents/`,
so it covers every session on the machine, including ones started before wforge was installed. The hooks only add the
5-hour window reading at an agent's start and stop. "Abandoned" means the agent never finished and its transcript stopped
growing (usually the session was closed mid-run).
