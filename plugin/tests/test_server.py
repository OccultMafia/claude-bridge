import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402
import watch  # noqa: E402


def put(path, obj, mtime=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        os.environ["CLAUDE_BRIDGE_DIR"] = str(self.root)
        self.inc = self.root / "demo" / "incidents"

    def tearDown(self):
        os.environ.pop("CLAUDE_BRIDGE_DIR", None)
        self.tmp.cleanup()

    def two_incidents(self):
        put(self.inc / "20261202-100000-failed.json",
            {"script": "demo", "trigger": "failed", "summary": "step a", "resolved": False}, 1000)
        put(self.inc / "20261202-100100-stuck.json",
            {"script": "demo", "trigger": "stuck", "summary": "step b", "resolved": True}, 2000)

    def test_latest_skips_resolved(self):
        self.two_incidents()
        d = server.latest_incident()
        self.assertEqual("failed", d["trigger"])
        self.assertTrue(d["file"].endswith("failed.json"))
        self.assertEqual("stuck", server.latest_incident(include_resolved=True)["trigger"])

    def test_list_newest_first(self):
        self.two_incidents()
        rows = server.list_incidents()
        self.assertEqual(["stuck", "failed"], [r["trigger"] for r in rows])
        self.assertEqual(1, len(server.list_incidents(limit=1)))

    def test_resolve(self):
        self.two_incidents()
        server.resolve_incident("20261202-100000-failed", "fixed the NPC name")
        d = json.loads((self.inc / "20261202-100000-failed.json").read_text(encoding="utf-8"))
        self.assertTrue(d["resolved"])
        self.assertEqual("fixed the NPC name", d["resolvedNote"])
        self.assertEqual({"none": True}, server.latest_incident())

    def test_default_script_needs_a_script(self):
        with self.assertRaises(server.ToolError):
            server.default_script(None)
        (self.root / "a").mkdir()
        (self.root / "b").mkdir()
        with self.assertRaises(server.ToolError):
            server.default_script(None)
        self.assertEqual("x", server.default_script("x"))

    def test_query_timeout_removes_request(self):
        (self.root / "demo").mkdir()
        with self.assertRaises(server.ToolError) as cm:
            server.query("demo", {"type": "ping"}, timeout=0.3)
        self.assertIn("client not running", str(cm.exception))
        self.assertEqual([], list((self.root / "demo" / "requests").glob("*.json")))

    def test_query_answered(self):
        req_dir = self.root / "demo" / "requests"
        res_dir = self.root / "demo" / "responses"
        req_dir.mkdir(parents=True)

        def fake_client():
            for _ in range(50):
                reqs = list(req_dir.glob("*.json"))
                if reqs:
                    body = json.loads(reqs[0].read_text(encoding="utf-8"))
                    reqs[0].unlink()
                    put(res_dir / reqs[0].name, {"ok": True, "data": {"echo": body["type"]}})
                    return
                time.sleep(0.05)

        t = threading.Thread(target=fake_client)
        t.start()
        self.assertEqual({"echo": "ping"}, server.query("demo", {"type": "ping"}, timeout=3))
        t.join()
        self.assertEqual([], list(res_dir.glob("*.json")))

    def test_query_error_response(self):
        req_dir = self.root / "demo" / "requests"
        res_dir = self.root / "demo" / "responses"
        req_dir.mkdir(parents=True)

        def fake_client():
            for _ in range(50):
                reqs = list(req_dir.glob("*.json"))
                if reqs:
                    reqs[0].unlink()
                    put(res_dir / reqs[0].name, {"ok": False, "error": "unknown request type: x"})
                    return
                time.sleep(0.05)

        t = threading.Thread(target=fake_client)
        t.start()
        with self.assertRaises(server.ToolError) as cm:
            server.query("demo", {"type": "x"}, timeout=3)
        t.join()
        self.assertIn("unknown request type", str(cm.exception))

    def test_cache_search_and_get(self):
        f = self.root / "cache" / "items.tsv"
        f.parent.mkdir(parents=True)
        f.write_text("id\tname\tactions\tmembers\tnoted\tplaceholder\n"
                     "1265\tBronze pickaxe\tWield|Drop\tfalse\tfalse\tfalse\n"
                     "1267\tIron pickaxe\tWield|Drop\tfalse\tfalse\tfalse\n"
                     "1351\tBronze axe\tWield|Drop\tfalse\tfalse\tfalse\n", encoding="utf-8")
        rows = server.cache_search("item", "pickaxe")
        self.assertEqual(["1265", "1267"], [r["id"] for r in rows])
        self.assertEqual(1, len(server.cache_search("items", "pickaxe", limit=1)))
        self.assertEqual("Bronze axe", server.cache_get("item", 1351)["name"])
        with self.assertRaises(server.ToolError):
            server.cache_search("spell", "x")
        with self.assertRaises(server.ToolError):
            server.cache_search("npc", "x")  # no npcs.tsv yet
        with self.assertRaises(server.ToolError):
            server.cache_search("item", "(")  # bad regex

    def test_mcp_roundtrip(self):
        self.two_incidents()
        init = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                              "params": {"protocolVersion": "2025-06-18"}})
        self.assertEqual("2025-06-18", init["result"]["protocolVersion"])
        self.assertIsNone(server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        names = [t["name"] for t in server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]]
        self.assertIn("latest_incident", names)
        self.assertIn("cache_search", names)
        call = server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                              "params": {"name": "latest_incident", "arguments": {}}})
        self.assertEqual("failed", json.loads(call["result"]["content"][0]["text"])["trigger"])
        bad = server.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                             "params": {"name": "cache_search", "arguments": {"kind": "spell", "pattern": "x"}}})
        self.assertTrue(bad["result"]["isError"])
        self.assertEqual(-32601, server.handle({"jsonrpc": "2.0", "id": 5, "method": "nope"})["error"]["code"])

    def test_watch_scan_reports_new_unresolved_once(self):
        self.two_incidents()
        seen, out = set(), io.StringIO()
        watch.scan(seen, out)
        lines = out.getvalue().splitlines()
        self.assertEqual(1, len(lines))
        self.assertTrue(lines[0].startswith("INCIDENT demo "))
        self.assertIn("failed", lines[0])
        watch.scan(seen, out)
        self.assertEqual(1, len(out.getvalue().splitlines()))


    def test_incidents_ordered_by_name_not_mtime(self):
        put(self.inc / "20261202-100000-000-a.json", {"trigger": "old"}, 5000)
        put(self.inc / "20261202-100100-000-b.json", {"trigger": "new"}, 1000)
        self.assertEqual("new", server.latest_incident()["trigger"])
        server.resolve_incident("20261202-100000-000-a", "x")  # rewrites the older file
        self.assertEqual(["20261202-100000-000-a.json", "20261202-100100-000-b.json"],
                         [p.name for p in server.incident_files()])

    def test_non_dict_json_is_skipped(self):
        put(self.inc / "20261202-100000-a.json", {"trigger": "ok"})
        put(self.inc / "20261202-100100-b.json", [1, 2])
        self.assertEqual("ok", server.latest_incident()["trigger"])
        self.assertEqual(1, len(server.list_incidents()))

    def test_non_dict_response_is_tool_error(self):
        req_dir = self.root / "demo" / "requests"
        res_dir = self.root / "demo" / "responses"
        req_dir.mkdir(parents=True)

        def fake_client():
            for _ in range(50):
                reqs = list(req_dir.glob("*.json"))
                if reqs:
                    put(res_dir / reqs[0].name, [1])
                    return
                time.sleep(0.05)

        t = threading.Thread(target=fake_client)
        t.start()
        with self.assertRaises(server.ToolError):
            server.query("demo", {"type": "x"}, timeout=3)
        t.join()

    def test_handle_turns_any_exception_into_error_result(self):
        original = server.FUNCS["cache_get"]
        server.FUNCS["cache_get"] = lambda **kw: 1 / 0
        try:
            r = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": "cache_get", "arguments": {}}})
        finally:
            server.FUNCS["cache_get"] = original
        self.assertTrue(r["result"]["isError"])
        self.assertTrue(r["result"]["content"][0]["text"].startswith("internal error: ZeroDivisionError"))

    def run_main(self, text):
        class In(io.StringIO):
            def reconfigure(self, **kw):
                pass

        class Out(io.StringIO):
            def reconfigure(self, **kw):
                pass

        old = sys.stdin, sys.stdout
        sys.stdin, sys.stdout = In(text), Out()
        try:
            server.main()
            return [json.loads(x) for x in sys.stdout.getvalue().splitlines()]
        finally:
            sys.stdin, sys.stdout = old

    def test_main_never_dies(self):
        original = server.handle

        def boom(msg):
            if msg.get("method") == "boom":
                raise RuntimeError("bad")
            return original(msg)

        server.handle = boom
        try:
            replies = self.run_main("\n".join([
                '[{"jsonrpc":"2.0","id":1,"method":"ping"}]',
                'not json',
                '{"jsonrpc":"2.0","id":7,"method":"boom"}',
                '{"jsonrpc":"2.0","method":"boom"}',
                '{"jsonrpc":"2.0","id":8,"method":"ping"}']) + "\n")
        finally:
            server.handle = original
        self.assertEqual(-32600, replies[0]["error"]["code"])
        self.assertEqual(-32700, replies[1]["error"]["code"])
        self.assertIsNone(replies[1]["id"])
        self.assertEqual(-32603, replies[2]["error"]["code"])
        self.assertEqual(7, replies[2]["id"])
        self.assertEqual(8, replies[3]["id"])
        self.assertEqual(4, len(replies))

    def test_notifications_get_no_reply(self):
        self.assertIsNone(server.handle({"jsonrpc": "2.0", "method": "tools/call",
                                         "params": {"name": "latest_incident"}}))
        self.assertIsNone(server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_query_unknown_script_creates_nothing(self):
        with self.assertRaises(server.ToolError) as cm:
            server.query("typo", {"type": "state"}, timeout=0.1)
        self.assertIn("unknown script typo", str(cm.exception))
        self.assertFalse((server.root() / "typo").exists())

    def test_watch_scan_survives_cr_and_prunes_seen(self):
        put(self.inc / "20261202-100000-a.json", {"script": "demo", "trigger": "t", "summary": "a\r\nb"})
        seen, out = set(), io.StringIO()
        watch.scan(seen, out)
        self.assertEqual(1, len(out.getvalue().splitlines()))
        self.assertNotIn("\r", out.getvalue())
        (self.inc / "20261202-100000-a.json").unlink()
        watch.scan(seen, out)
        self.assertEqual(set(), seen)

    def test_query_deletes_old_responses(self):
        res_dir = self.root / "demo" / "responses"
        old = res_dir / "old.json"
        fresh = res_dir / "fresh.json"
        put(old, {"ok": True}, time.time() - 120)
        put(fresh, {"ok": True})
        with self.assertRaises(server.ToolError):
            server.query("demo", {"type": "ping"}, timeout=0.1)
        self.assertFalse(old.exists())
        self.assertTrue(fresh.exists())

    def test_cache_search_limit(self):
        f = self.root / "cache" / "items.tsv"
        f.parent.mkdir(parents=True)
        f.write_text("id\tname\tactions\n1\tAxe\tx\n2\tAxe2\tx\n", encoding="utf-8")
        self.assertEqual(1, len(server.cache_search("item", "axe", limit=0)))
        self.assertEqual(2, len(server.cache_search("item", "axe", limit=99)))
        for bad in ("5", 2.5, None, True):
            with self.assertRaises(server.ToolError):
                server.cache_search("item", "axe", limit=bad)

    def test_initialize_protocol_version(self):
        def init(v):
            return server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                  "params": {"protocolVersion": v}})["result"]["protocolVersion"]
        self.assertEqual("2024-11-05", init("2024-11-05"))
        self.assertEqual("2025-03-26", init("2025-03-26"))
        self.assertEqual(server.PROTOCOL, init("1999-01-01"))

    def test_query_var_both_is_error(self):
        with self.assertRaises(server.ToolError) as cm:
            server.query_var(varbit=1, varp=2)
        self.assertIn("not both", str(cm.exception))

    def test_resolve_only_known_incident_files(self):
        self.two_incidents()
        outside = self.root / "other.json"
        put(outside, {"trigger": "x"})
        for bad in (str(outside), "other", "../other"):
            with self.assertRaises(server.ToolError):
                server.resolve_incident(bad)
        self.assertNotIn("resolved", json.loads(outside.read_text(encoding="utf-8")))
        full = str(self.inc / "20261202-100000-failed.json")
        server.resolve_incident(full)
        self.assertTrue(json.loads(Path(full).read_text(encoding="utf-8"))["resolved"])

    def test_get_incident(self):
        self.two_incidents()
        for ref in ("20261202-100100-stuck", "20261202-100100-stuck.json", str(self.inc / "20261202-100100-stuck.json")):
            d = server.get_incident(ref)
            self.assertEqual("stuck", d["trigger"])
            self.assertTrue(d["file"].endswith("stuck.json"))
        with self.assertRaises(server.ToolError):
            server.get_incident("nope")
        self.assertIn("get_incident", server.FUNCS)
        self.assertIn("get_incident", [t["name"] for t in server.TOOLS])

    def test_tool_result_keeps_unicode(self):
        put(self.inc / "20261202-100000-a.json", {"trigger": "t", "summary": "café"})
        r = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "latest_incident", "arguments": {}}})
        self.assertIn("café", r["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
