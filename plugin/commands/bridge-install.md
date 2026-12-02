---
description: Copy or update the Claude Bridge Java package in a PureApi script folder
argument-hint: <script folder name>
---

Install or update the `claudebridge` package in the PureApi script folder "$ARGUMENTS".

1. Source: `${CLAUDE_PLUGIN_ROOT}/../java/claudebridge/` (read its `VERSION`). Target:
   `~/.runelite/pureapi/scripts/$ARGUMENTS/claudebridge/`. If the script folder doesn't exist,
   list the folders in `~/.runelite/pureapi/scripts/` and ask which one.
2. If the target's `VERSION` equals the source's, say it is up to date and stop. Otherwise copy
   every file from the source over the target and report `old -> new` (or `new install`).
3. If no `.java` file in the script folder creates `new ClaudeBridge(`, show the wiring from the
   "Use from a script" section of `${CLAUDE_PLUGIN_ROOT}/../README.md`, adapted to that script's
   main class (its `onStart`, `onLoop`, `onStop`), and offer to add it. The script must be marked
   Trusted on its Scripter page.
4. If the script folder is a git repository, commit `Update claudebridge to <version>` and push.
