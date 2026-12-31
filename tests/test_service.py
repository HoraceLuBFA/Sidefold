"""End-to-end service and JSON-RPC tests in a private demo profile."""

import http.client
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from sidefold.client import call
from sidefold.storage import Problem, read


class Service(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sidefold testing ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "Profile 用户"
        self.env = dict(
            os.environ,
            HOME=str(self.base),
            SIDEFOLD_HOME=str(self.root),
            SIDEFOLD_DEMO="1",
            PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"),
        )
        for key in (
            "SIDEFOLD_MANAGED",
            "SIDEFOLD_VISIBILITY_AGENT",
            "SIDEFOLD_BIN_DIR",
        ):
            self.env.pop(key, None)
        app = os.environ.get("SIDEFOLD_TEST_BINARY")
        self.cli = [app] if app else [sys.executable, "-s", "-m", "sidefold"]
        self.addCleanup(self.stop)
        self.start()

    def start(self):
        self.proc = subprocess.Popen(
            self.cli + ["serve"],
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        until = time.monotonic() + 20
        while not (self.root / "service.json").exists():
            if self.proc.poll() is not None or time.monotonic() > until:
                self.fail("Demo service did not start")
            time.sleep(0.04)
        self.state = read(self.root / "service.json")
        self.assertEqual(self.state["pid"], self.proc.pid)
        self.assertTrue(self.api("/list")["demo"])

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.communicate(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.communicate()
                self.fail("Shutdown blocked")
            self.assertEqual(self.proc.returncode, 0)
        self.assertFalse((self.root / "service.json").exists())

    def api(self, path, body=None):
        return call(path, body, root=self.root)

    def request(self, path, body="{}", method="POST", **headers):
        port = self.state["port"]
        host = "127.0.0.1:" + str(port)
        default = {
            "Origin": "http://" + host,
            "X-Finder-Key": self.state["key"],
            "Content-Type": "application/json",
        }
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
        try:
            client.request(method, path, body=body, headers={**default, **headers})
            response = client.getresponse()
            return response.status, response.read(), dict(response.getheaders())
        finally:
            client.close()

    def test_auth_and_static(self):
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.root / "service.json").stat().st_mode & 0o777, 0o600)
        for path in ("/", "/main.js", "/groups.js", "/icon.svg", "/ui.css"):
            code, body, headers = self.request(path, None, method="GET")
            self.assertEqual(code, 200)
            self.assertNotIn(self.state["key"].encode(), body)
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
            self.assertEqual(headers["Cache-Control"], "no-store")
        for headers in [
            {"Host": "other.invalid"},
            {"Origin": "https://other.invalid"},
            {"X-Finder-Key": "invalid"},
            {"Content-Type": "text/plain"},
        ]:
            self.assertEqual(self.request("/list", **headers)[0], 403)
        self.assertEqual(self.request("/service.json", None, method="GET")[0], 404)
        self.assertEqual(self.request("/list", "[]")[0], 409)
        # A server that rejects just the length can close a connection while
        # the client is still writing. Test the two sides of the limit directly.
        self.assertEqual(self.request("/list", "{}".ljust(131072))[0], 200)
        status, error, _ = self.request("/list", b"", **{"Content-Length": "131073"})
        self.assertEqual(status, 409)
        self.assertIn("长度", json.loads(error)["error"])
        with self.assertRaises(Problem):
            self.api("/volume", {"action": "global", "enabled": True})
        with self.assertRaises(Problem):
            self.api("/groups/access", {"confirm": True})
        self.assertFalse(self.api("/list")["autoMount"])

    def setup_groups(self):
        g = self.api("/list")["groups"]
        draft = dict(
            token=g["token"],
            root=g["root"],
            pattern="{n}  {name}",
            items=[dict(key="@a", name="Plans"), dict(key="@b", name="资料")],
            loose="@a",
        )
        preview = self.api("/groups/preview", draft)
        self.assertFalse(Path(g["root"]).exists())
        with self.assertRaises(Problem):
            self.api("/groups/apply", dict(draft, confirm="stale"))
        doc = self.api("/groups/apply", dict(draft, confirm=preview["token"]))
        self.assertEqual([g["count"] for g in doc["groups"]["items"]], [8, 0])
        self.assertTrue((Path(g["root"]) / "01  Plans").is_dir())
        return doc

    def undo(self, doc):
        return self.api("/undo", dict(doc["undo"], rev=doc["rev"]))

    def test_item_lifecycle_then_undo_to_first_run(self):
        original = self.api("/list")
        self.assertFalse(original["groups"]["ready"])
        doc = self.setup_groups()
        one, two = doc["groups"]["items"]
        a, b = self.base / "First", self.base / "Second"
        a.mkdir()
        b.mkdir()
        doc = self.api("/add", dict(path=str(a), header=two["id"], rev=doc["rev"]))
        row = doc["rows"][-1]
        self.assertEqual(row["group"], two["name"])
        identity = dict(id=row["id"], version=row["version"])
        with self.assertRaises(Problem):
            self.api("/save", dict(identity, rev=original["rev"], path=str(b)))
        doc = self.api("/save", dict(identity, rev=doc["rev"], path=str(b)))
        self.assertEqual(doc["rows"][-1]["path"], str(b))
        identity["version"] = doc["rows"][-1]["version"]
        doc = self.api("/move", dict(identity, rev=doc["rev"], header=one["id"]))
        self.assertEqual(doc["rows"][-2]["group"], one["name"])
        doc = self.api("/remove", dict(identity, rev=doc["rev"]))
        self.assertTrue(a.exists() and b.exists())
        for op in ("remove", "move", "save", "add", "groups"):
            self.assertEqual(doc["undo"]["op"], op)
            doc = self.undo(doc)
        self.assertEqual(original["rows"], doc["rows"])
        self.assertFalse(doc["groups"]["ready"])
        self.assertIsNone(doc["undo"])

    def test_source_proposals_are_read_only_and_bound_to_their_mode(self):
        original = self.api("/list")
        keep = self.api("/groups/suggest", {})
        merge = self.api("/groups/suggest", {"combine": True})
        self.assertEqual(merge["sections"][1]["ranges"], [[4, 5], [8, 8]])
        self.assertEqual(keep["sections"][-1]["name"], "Studio (2)")
        self.assertEqual(self.api("/list"), original)
        draft = merge["draft"]
        for bad in (
            dict(draft, starts=keep["draft"]["starts"]),
            dict(draft, combineSources="expired"),
            dict(draft, items=draft["items"][::-1]),
        ):
            with self.assertRaises(Problem):
                self.api("/groups/preview", bad)
        plan = self.api("/groups/preview", keep["draft"])
        with self.assertRaises(Problem):
            self.api("/groups/apply", dict(draft, confirm=plan["token"]))
        self.assertFalse(Path(draft["root"]).exists())
        doc = self.api("/groups/apply", dict(keep["draft"], confirm=plan["token"]))
        self.assertEqual(
            [r["id"] for r in doc["rows"] if not r["header"]],
            [r["id"] for r in original["rows"]],
        )
        same = self.api("/groups/suggest", {})
        self.assertEqual(same["draft"]["items"], keep["draft"]["items"])
        self.assertEqual(same["repeats"], 0)
        with self.assertRaises(Problem):
            self.api("/groups/preview", draft)
        self.assertEqual(self.undo(doc)["rows"], original["rows"])

    def test_restart_with_fresh_key(self):
        doc = self.setup_groups()
        first = self.state
        second = subprocess.run(
            self.cli + ["serve"], env=self.env, timeout=15, capture_output=True
        )
        self.assertEqual(second.returncode, 0)
        self.assertEqual(self.state, read(self.root / "service.json"))
        self.stop()
        self.start()
        self.assertNotEqual(first["key"], self.state["key"])
        self.assertEqual(
            self.request("/list", **{"X-Finder-Key": first["key"]})[0], 403
        )
        self.assertEqual(doc["groups"], self.api("/list")["groups"])
        self.assertEqual(self.undo(doc)["groups"]["items"], [])

    def test_group_relink(self):
        doc = self.setup_groups()
        (self.root / "groups.json").rename(self.root / "backup.json")
        old = self.api("/list")
        req = dict(
            token=old["groups"]["token"],
            root=doc["groups"]["root"],
            pattern=doc["groups"]["pattern"],
        )
        preview = self.api("/groups/discover", req)
        self.assertEqual(len(preview["items"]), 2)
        new = self.api("/groups/adopt", dict(req, confirm=preview["token"]))
        self.assertEqual(new["rows"], doc["rows"])
        self.assertTrue(new["undo"]["metadataOnly"])
        self.assertEqual(self.undo(new)["rows"], old["rows"])

    def test_mcp_stdio(self):
        def rpc(method, **params):
            return dict(jsonrpc="2.0", method=method, id=77, params=params)

        items = [
            rpc("tools/list"),
            rpc("initialize", protocolVersion="2025-11-25"),
            dict(jsonrpc="2.0", method="notifications/initialized"),
            rpc("tools/list"),
            rpc("tools/call", name="groups"),
            rpc("tools/call", name="favorites", arguments={"query": "Archive"}),
            rpc("tools/call", name="favorites", arguments={"unsupported": 1}),
            rpc("tools/call", name="undo", arguments={}),
        ]
        r = subprocess.run(
            self.cli + ["mcp"],
            env=self.env,
            capture_output=True,
            timeout=15,
            text=True,
            input="\n".join(json.dumps(i) for i in items) + "\n",
            check=True,
        )
        self.assertNotIn(self.state["key"], r.stdout)
        out = [json.loads(line) for line in r.stdout.splitlines()]
        self.assertEqual(len(out), 7)
        self.assertEqual(out[0]["error"]["code"], -32002)
        self.assertEqual(out[1]["result"]["protocolVersion"], "2025-11-25")
        self.assertEqual(
            {x["name"] for x in out[2]["result"]["tools"]},
            {"groups", "favorites", "shares", "preview_groups", "suggest_groups"},
        )
        self.assertFalse(out[3]["result"]["isError"])
        self.assertEqual(
            len(json.loads(out[4]["result"]["content"][0]["text"])["items"]), 2
        )
        self.assertTrue(out[5]["result"]["isError"])
        self.assertEqual(out[6]["error"]["code"], -32602)
