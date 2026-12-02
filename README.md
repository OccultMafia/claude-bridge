# Claude Bridge

Lets a Claude Code session watch PureApi scripts and step in when something goes wrong.

## Parts

- `plugin/java/claudebridge/`: the Java package a script embeds (writes incidents, answers live queries, dumps the cache index).
- `plugin/server.py`: stdio MCP server (stdlib Python). Tools: `latest_incident`, `list_incidents`, `get_incident`, `resolve_incident`, `query_scene`, `query_var`, `game_state`, `query_widget`, `dump_cache`, `cache_search`, `cache_get`.
- `plugin/watch.py`: incident watcher for the Monitor tool.
- `plugin/commands`, `plugin/skills`: `/bridge-watch`, `/bridge-install`, and the `bridge-incident` skill.

Wiring a script: see [plugin/USAGE.md](plugin/USAGE.md).

`python` must be a real Python 3 on PATH, not the Microsoft Store stub; check with `python --version`.

## Install the plugin

It's a Claude Code plugin, not a RuneLite one: nothing shows up in the client until a script
embeds the Java package. In Claude Code:

    /plugin marketplace add C:\Users\Lenny\.runelite\pureapi\claude-bridge
    /plugin install claude-bridge@claude-bridge

Restart Claude Code; `/mcp` then lists `claude-bridge`. For one session only:
`claude --plugin-dir C:\Users\Lenny\.runelite\pureapi\claude-bridge\plugin`.

## Use

1. `/bridge-install "<Script folder>"` copies the Java package into a script; mark the script
   **Trusted** on its Scripter page and wire it (see [plugin/USAGE.md](plugin/USAGE.md)).
2. `/bridge-watch` in a Claude Code session waits, at no token cost, until a script writes an
   incident; Claude then reads it, queries the live game and the cache index, fixes the script and
   tells you what to do. It never resumes runs or clicks in the game.

## Data

`~/.runelite/pureapi/claude-bridge/data/` (the MCP server reads `CLAUDE_BRIDGE_DIR` instead when set):

- `<script>/incidents/*.json`: one file per problem.
- `<script>/requests`, `<script>/responses`: live queries, answered on the client thread and
  dropped after 30 s (no answer while the script isn't running).
- `cache/items.tsv`, `npcs.tsv`, `objects.tsv`, `meta.json`: the definition index, dumped on the
  first login after a game update or on request.

## Tests

    cd plugin && python -m unittest discover -s tests -v
    mkdir -p out/test out/check
    javac -d out/test plugin/java/claudebridge/Json.java plugin/java/test/JsonTest.java && java -cp out/test JsonTest
    javac -d out/check -cp ~/.runelite/pureapi/lib/runelite-api-1.13.9.jar plugin/java/claudebridge/*.java
    rm -rf out
