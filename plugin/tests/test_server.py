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


if __name__ == "__main__":
    unittest.main()
