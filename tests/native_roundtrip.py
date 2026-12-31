"""Opt-in, bounded Finder integration test. Creates two owned groups at the tail.

Run with SIDEFOLD_NATIVE_TEST=1 and SIDEFOLD_HOME pointing at a NEW scratch
directory inside a private test directory. The original UUIDs must stay in
the same order, with the original bookmark bytes, at each step.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

from sidefold import editor as app
from sidefold.groups import LOOSE
from sidefold.storage import atomic, read


def signature(rows):
    return [(row["id"], row["data"], row.get("special", "")) for row in rows]


def trace_native_writes():
    """Report positions only. Never emit a real bookmark, UUID or path."""
    run = app.run

    def traced(op, **kwargs):
        if op in ("list", "make"):
            return run(op, **kwargs)
        expected = kwargs.get("order", [])
        result = {}
        try:
            result = run(op, **kwargs)
            return result
        finally:
            actual = [row["id"] for row in run("list")]
            uid = result.get("id", kwargs.get("id"))
            print(
                "Native",
                op,
                "requested",
                kwargs.get("index"),
                "prior size",
                len(expected),
                "read size",
                len(actual),
                "position",
                actual.index(uid) if uid in actual else None,
                "other IDs stable",
                [i for i in actual if i != uid] == [i for i in expected if i != uid],
                flush=True,
            )

    app.run = traced


def prepare():
    """Test a disposable hosted desktop after its first actual Finder launch."""
    if os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise SystemExit("Only available on a temporary GitHub-hosted machine")
    assert not app.ROOT.exists()
    folder = Path.home() / "Library/Application Support/com.apple.sharedfilelist"

    def status(stage):
        one = app.run("list")
        two = app.run("list")
        on_disk = any(folder.glob("com.apple.LSSharedFileList.FavoriteItems.sfl*"))
        print(
            stage,
            "items",
            len(two),
            "stable",
            signature(one) == signature(two),
            "persisted",
            on_disk,
            flush=True,
        )
        return signature(one) == signature(two) and on_disk

    status("Login")
    subprocess.run(
        ["/usr/bin/open", "-g", "-a", "Finder", str(app.ROOT.parent)],
        timeout=15,
        check=True,
    )
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        time.sleep(1)
        if status("Finder"):
            return
    raise AssertionError("The temporary account has no persistent Finder list")


def check():
    expected = read(app.ROOT / "original.json")
    raw = app.run("list")
    assert signature(raw[: len(expected)]) == signature(expected)
    # Every other bookmark must be owned by this test.
    for row in raw[len(expected) :]:
        assert Path(app.target(row["data"])).parent in [
            app.ROOT.parent / "Dividers A",
            app.ROOT.parent / "Dividers B",
            app.ROOT.parent / "Items",
        ]
    return app.current()


def draft(items, group="A", style="━━ {name} ━━", routes=None):
    d = check()
    return dict(
        token=d["groups"]["token"],
        root=str(app.ROOT.parent / ("Dividers " + group)),
        pattern=style,
        items=[{"key": "@" + key, "name": value} for key, value in items],
        routes=routes or {},
        loose=LOOSE,
    )


def change(q):
    preview = app.dispatch("/groups/preview", q)
    check()
    d = app.dispatch("/groups/apply", dict(q, confirm=preview["token"]))
    assert not d["groups"]["issues"]
    return check()


def undo():
    d = check()
    op = d["undo"]
    assert op and op["op"] in ("add", "groups", "move", "remove", "save")
    app.dispatch("/undo", dict(id=op["id"], version=op["version"], rev=d["rev"]))
    return check()


def exercise():
    assert not app.ROOT.exists()
    app.initialize()
    baseline = app.run("list")
    atomic(app.ROOT / "original.json", baseline)
    initial = [("A", "Sidefold Test A"), ("B", "Sidefold Test B")]
    d = change(draft(initial))
    assert len(d["rows"]) == len(baseline) + 2
    folder = app.ROOT.parent / "Items" / "Sidefold sample"
    folder.mkdir(parents=True)
    group = d["groups"]["items"][0]["id"]
    d = app.dispatch("/add", dict(path=str(folder), header=group, rev=d["rev"]))
    assert check()["groups"]["items"][0]["count"] == 1
    assert app.ROOT.parent in folder.parents
    d = change(
        draft([("B", "Sidefold Bravo"), ("A", "Sidefold Alpha")], "B", "{n}  {name}")
    )
    assert [x["count"] for x in d["groups"]["items"]] == [0, 1]
    assert all(Path(r["path"]).is_dir() for r in d["rows"][-3:])
    assert not list((app.ROOT.parent / "Dividers A").iterdir())
    print(
        "PASS preview, insert, item, rename, style, root migration and order",
        flush=True,
    )
    print("Current test entries:", [r["name"] for r in d["rows"][-3:]])


def finish():
    d = check()
    assert d["groups"]["items"][1]["name"] == "Sidefold Alpha"
    d = change(draft([("B", "Sidefold Bravo")], "B", "{n}  {name}", {"@A": "@B"}))
    assert d["groups"]["items"][0]["count"] == 1
    # Undo deletion, style/rename/reorder, test favorite and initialization.
    restore()


def restore():
    check()
    for _ in range(12):
        if not app.history():
            break
        undo()
    original = read(app.ROOT / "original.json")
    assert signature(original) == signature(app.run("list"))
    assert not app.history() and not app.groups().journal.exists()
    for label in ("A", "B"):
        p = app.ROOT.parent / ("Dividers " + label)
        assert not p.exists() or not list(p.iterdir())
    assert (app.ROOT.parent / "Items" / "Sidefold sample").is_dir()
    print("PASS original order, UUIDs and bookmark data:", len(original))


if __name__ == "__main__":
    if (
        os.environ.get("SIDEFOLD_NATIVE_TEST") != "1"
        or "SIDEFOLD_HOME" not in os.environ
        or app.DEMO
        or app.ROOT.name != "Roundtrip"
    ):
        raise SystemExit("Explicit scratch directory and opt-in required.")
    if os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted":
        trace_native_writes()
    {"exercise": exercise, "finish": finish, "restore": restore, "prepare": prepare}[
        sys.argv[1]
    ]()
