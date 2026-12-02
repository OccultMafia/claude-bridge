# Claude Bridge

Lets a Claude Code session watch PureApi scripts and step in when something goes wrong.

## Parts

- `plugin/java/claudebridge/`: the Java package a script embeds (writes incidents, answers live queries, dumps the cache index).
- `plugin/server.py`: stdio MCP server (stdlib Python). Tools: `latest_incident`, `list_incidents`, `get_incident`, `resolve_incident`, `query_scene`, `query_var`, `game_state`, `query_widget`, `dump_cache`, `cache_search`, `cache_get`.
- `plugin/watch.py`: incident watcher for the Monitor tool.
- `plugin/commands`, `plugin/skills`: `/bridge-watch`, `/bridge-install`, and the `bridge-incident` skill.

Wiring a script: see [plugin/USAGE.md](plugin/USAGE.md).

`python` must be a real Python 3 on PATH, not the Microsoft Store stub; check with `python --version`.

## Tests

    cd plugin && python -m unittest discover -s tests -v
    mkdir -p out/test out/check
    javac -d out/test plugin/java/claudebridge/Json.java plugin/java/test/JsonTest.java && java -cp out/test JsonTest
    javac -d out/check -cp ~/.runelite/pureapi/lib/runelite-api-1.13.9.jar plugin/java/claudebridge/*.java
    rm -rf out
