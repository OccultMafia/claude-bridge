---
name: bridge-incident
description: Handle a Claude Bridge incident from a PureApi script - an INCIDENT line from the bridge watcher, or the user asking why a bridged script failed or got stuck. Reads the compact incident, checks names and ids against the live game and the cache index, fixes the script, commits, resolves the incident and tells the user what to do next.
---

# Handling a Claude Bridge incident

Tokens matter. Use the claude-bridge MCP tools; never Read or cat incident folders, cache TSV
files or whole logs.

1. **Read it.** `get_incident(file)` with the file from the INCIDENT line (or `latest_incident`). Note
   `trigger`, `summary`, `extra` (script context), `log`, `dialogue`, `player`, `inventory`,
   `scene`.
2. **Find the script.** The folder under `~/.runelite/pureapi/scripts/` whose code has
   `new ClaudeBridge("<script>"`. If it has a project skill for incidents (a
   `.claude/skills/*incident*/SKILL.md`), follow that skill from here instead.
3. **Diagnose.** Compare what the script tried with what the game shows:
   - wrong NPC, object or item name, or a wrong action: the incident's `scene`, then
     `query_scene(name=...)` and `cache_search(kind, pattern)`;
   - a wrong varbit or varp: `query_var`;
   - an unexpected dialogue: `dialogue.options` in the incident or `game_state`.
   Live tools need the game open with the script running. If they report "client not running",
   work from the incident alone.
4. **Fix the smallest thing that explains it.** With Hot Reload on, every save recompiles and
   restarts the script: finish a change before saving files that depend on each other.
5. **Check.** Run the script's own tests or checks if its README or AGENTS.md lists any.
6. **Commit and push** with a message that names the cause, following the user's git rules.
7. **Resolve.** `resolve_incident(file, note)` with a one-line cause and fix.
8. **Report** in 2 to 4 lines: the cause, the fix, and what the user should do now (for example
   press Resume). Don't claim it works in game: you can't run the game.

If the incident doesn't show the cause, say what you checked and ask for what would settle it (the
Scripter output, a screenshot, or the user doing the step by hand while you query the scene).
