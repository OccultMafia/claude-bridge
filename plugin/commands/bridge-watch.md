---
description: Watch PureApi scripts for Claude Bridge incidents and handle each one as it arrives
---

Start the incident watcher with the Monitor tool, as a persistent monitor (it runs until the
session ends):

    python "${CLAUDE_PLUGIN_ROOT}/watch.py"

The first line, `watching <folder>`, is startup output. Every later line has the form
`INCIDENT <script> <file> <trigger> <summary>`: a script went wrong. For each one, use the
`bridge-incident` skill to handle it.

Between incidents do nothing and write nothing: waiting costs no tokens. Tell the user in one line
that the watcher is running.
