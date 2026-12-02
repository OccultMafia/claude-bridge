#!/usr/bin/env python3
"""Claude Bridge MCP server: stdio JSON-RPC 2.0, Python stdlib only.

Reads incidents and the cache index written by the claudebridge Java package, and sends live
queries to a running script through request/response files.
"""
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

VERSION = "0.1.0"
PROTOCOL = "2025-06-18"
QUERY_TIMEOUT = 5.0
KINDS = {"item": "items", "items": "items", "npc": "npcs", "npcs": "npcs",
         "object": "objects", "objects": "objects"}


class ToolError(Exception):
    pass


def root():
    env = os.environ.get("CLAUDE_BRIDGE_DIR")
    return Path(env) if env else Path.home() / ".runelite" / "pureapi" / "claude-bridge" / "data"


def scripts():
    r = root()
    if not r.is_dir():
        return []
    return sorted(p.name for p in r.iterdir() if p.is_dir() and p.name != "cache")


def incident_files(script=None):
    files = []
    for s in ([script] if script else scripts()):
        d = root() / s / "incidents"
        if d.is_dir():
            files.extend(d.glob("*.json"))
    return sorted(files, key=lambda p: (p.stat().st_mtime, p.name))


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def write_atomic(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, p)


def default_script(script):
    if script:
        return script
    files = incident_files()
    if files:
        return files[-1].parent.parent.name
    s = scripts()
    if len(s) == 1:
        return s[0]
    raise ToolError("pass script: one of " + ", ".join(s) if s else "no script has used the bridge yet")


# ---------------------------------------------------------------- incidents

def latest_incident(script=None, include_resolved=False):
    for p in reversed(incident_files(script)):
        d = load(p)
        if include_resolved or not d.get("resolved"):
            d["file"] = str(p)
            return d
    return {"none": True}


def list_incidents(script=None, limit=10):
    out = []
    for p in reversed(incident_files(script)):
        d = load(p)
        out.append({"file": str(p), "script": d.get("script"), "trigger": d.get("trigger"),
                    "summary": d.get("summary"), "time": d.get("time"), "resolved": d.get("resolved", False)})
        if len(out) >= int(limit):
            break
    return out


def find_incident(file):
    p = Path(file)
    if p.is_file():
        return p
    for q in incident_files():
        if q.name == file or q.stem == file:
            return q
    raise ToolError("no incident " + str(file))


def resolve_incident(file, note=""):
    p = find_incident(file)
    d = load(p)
    d["resolved"] = True
    d["resolvedNote"] = note
    d["resolvedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    write_atomic(p, d)
    return {"resolved": str(p)}


# ---------------------------------------------------------------- live queries

def query(script, body, timeout=None):
    s = default_script(script)
    base = root() / s
    rid = uuid.uuid4().hex[:12]
    req = base / "requests" / (rid + ".json")
    res = base / "responses" / (rid + ".json")
    write_atomic(req, body)
    wait = QUERY_TIMEOUT if timeout is None else timeout
    deadline = time.time() + wait
    while time.time() < deadline:
        if res.is_file():
            try:
                data = load(res)
            except (ValueError, OSError):
                time.sleep(0.05)
                continue
            res.unlink(missing_ok=True)
            if not data.get("ok"):
                raise ToolError(data.get("error", "request failed"))
            return data.get("data")
        time.sleep(0.05)
    req.unlink(missing_ok=True)
    raise ToolError("client not running or script stopped (no answer from %s in %gs)" % (s, wait))


def query_scene(name=None, kind="all", radius=15, limit=20, script=None):
    return query(script, {"type": "scene", "name": name or "", "kind": kind, "radius": radius, "limit": limit})


def query_var(varbit=None, varp=None, script=None):
    if varbit is None and varp is None:
        raise ToolError("pass varbit or varp")
    body = {"type": "var"}
    if varbit is not None:
        body["varbit"] = varbit
    else:
        body["varp"] = varp
    return query(script, body)


def game_state(script=None):
    return query(script, {"type": "state"})


def query_widget(group, child, script=None):
    return query(script, {"type": "widget", "group": group, "child": child})


def dump_cache(script=None):
    return query(script, {"type": "dump_cache"})


# ---------------------------------------------------------------- cache index

def cache_file(kind):
    k = KINDS.get(str(kind).lower())
    if not k:
        raise ToolError("kind is item, npc or object")
    f = root() / "cache" / (k + ".tsv")
    if not f.is_file():
        raise ToolError("no cache index yet: run dump_cache with the game open")
    return f


def rows(f):
    with f.open(encoding="utf-8") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        for line in fh:
            yield dict(zip(header, line.rstrip("\n").split("\t")))


def cache_search(kind, pattern, limit=30):
    f = cache_file(kind)
    try:
        rx = re.compile(pattern, re.I)
    except re.error as e:
        raise ToolError("bad pattern: %s" % e)
    cap = max(1, min(int(limit), 30))
    out = []
    for r in rows(f):
        if rx.search(r.get("name", "")) or rx.search(r.get("actions", "")):
            out.append(r)
            if len(out) >= cap:
                break
    return out


def cache_get(kind, id):
    want = str(int(id))
    for r in rows(cache_file(kind)):
        if r.get("id") == want:
            return r
    raise ToolError("no %s with id %s" % (kind, want))


# ---------------------------------------------------------------- MCP

def _schema(props, required=()):
    return {"type": "object", "properties": props, "required": list(required)}


S = {"type": "string"}
I = {"type": "integer"}
B = {"type": "boolean"}
SCRIPT = {"type": "string", "description": "script id, e.g. quest-speedrunning; default: newest incident's"}

TOOLS = [
    {"name": "latest_incident", "description": "Newest unresolved incident (compact JSON: trigger, summary, extra, log, dialogue, player, inventory, equipment, scene).",
     "inputSchema": _schema({"script": SCRIPT, "include_resolved": B})},
    {"name": "list_incidents", "description": "Incident summaries, newest first.",
     "inputSchema": _schema({"script": SCRIPT, "limit": I})},
    {"name": "resolve_incident", "description": "Mark an incident resolved with a one-line note (file path or name).",
     "inputSchema": _schema({"file": S, "note": S}, ["file"])},
    {"name": "query_scene", "description": "Live: nearest NPCs/objects/ground items (id, name, actions, tile, distance). kind: npc, object, ground or all.",
     "inputSchema": _schema({"name": S, "kind": S, "radius": I, "limit": I, "script": SCRIPT})},
    {"name": "query_var", "description": "Live: a varbit or varp value.",
     "inputSchema": _schema({"varbit": I, "varp": I, "script": SCRIPT})},
    {"name": "game_state", "description": "Live: player, inventory, equipment, dialogue, script state and recent log.",
     "inputSchema": _schema({"script": SCRIPT})},
    {"name": "query_widget", "description": "Live: a widget's text, actions and visibility.",
     "inputSchema": _schema({"group": I, "child": I, "script": SCRIPT}, ["group", "child"])},
    {"name": "dump_cache", "description": "Live: start dumping item/NPC/object definitions to the cache index (takes ~30 s in game).",
     "inputSchema": _schema({"script": SCRIPT})},
    {"name": "cache_search", "description": "Search the cache index by regex on name or actions. kind: item, npc or object. Max 30 rows.",
     "inputSchema": _schema({"kind": S, "pattern": S, "limit": I}, ["kind", "pattern"])},
    {"name": "cache_get", "description": "One cache index row by id.",
     "inputSchema": _schema({"kind": S, "id": I}, ["kind", "id"])},
]

FUNCS = {
    "latest_incident": latest_incident, "list_incidents": list_incidents, "resolve_incident": resolve_incident,
    "query_scene": query_scene, "query_var": query_var, "game_state": game_state, "query_widget": query_widget,
    "dump_cache": dump_cache, "cache_search": cache_search, "cache_get": cache_get,
}


def _result(mid, result):
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid, code, message):
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def handle(msg):
    method = msg.get("method")
    mid = msg.get("id")
    if method == "initialize":
        version = (msg.get("params") or {}).get("protocolVersion", PROTOCOL)
        return _result(mid, {"protocolVersion": version, "capabilities": {"tools": {}},
                             "serverInfo": {"name": "claude-bridge", "version": VERSION}})
    if method == "tools/list":
        return _result(mid, {"tools": TOOLS})
    if method == "tools/call":
        params = msg.get("params") or {}
        fn = FUNCS.get(params.get("name"))
        if fn is None:
            return _error(mid, -32602, "unknown tool %s" % params.get("name"))
        try:
            data = fn(**(params.get("arguments") or {}))
            text = json.dumps(data, separators=(",", ":"))
            return _result(mid, {"content": [{"type": "text", "text": text}]})
        except (ToolError, TypeError, ValueError, OSError) as e:
            return _result(mid, {"content": [{"type": "text", "text": str(e)}], "isError": True})
    if method == "ping":
        return _result(mid, {})
    if mid is None:
        return None  # notification
    return _error(mid, -32601, "method not found: %s" % method)


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        reply = handle(msg)
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
