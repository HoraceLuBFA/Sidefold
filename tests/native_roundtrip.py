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
from sidefold.storage import MoveRefused, SnapshotChanged, atomic, read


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
    print("Login items", len(app.run("list")), flush=True)
    subprocess.run(
        ["/usr/bin/open", "-g", "-a", "Finder", str(app.ROOT.parent)],
        timeout=15,
        check=True,
    )
    deadline = time.monotonic() + 12
    previous = signature(app.run("list"))
    consecutive = 0
    while time.monotonic() < deadline:
        time.sleep(1)
        current = signature(app.run("list"))
        consecutive = consecutive + 1 if current == previous else 0
        previous = current
        if consecutive == 2:
            print("Stable Finder snapshot", len(current), flush=True)
            return
    raise AssertionError("Finder snapshots did not stabilize on the temporary account")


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


def exercise_refusal(initial):
    """Inject one refusal on a disposable Mac. All other moves go to Finder."""
    d = check()
    original = signature(app.run("list"))
    folder = app.ROOT.parent / "Items" / "Other sample"
    folder.mkdir()
    header = d["groups"]["items"][1]["id"]
    d = app.dispatch("/add", dict(path=str(folder), header=header, rev=d["rev"]))
    entry = next(r for r in d["rows"] if r["path"] == str(folder))
    before = signature(app.run("list"))
    # The list has at least two disposable titles and the new sample.
    try:
        app.run(
            "move",
            order=[],
            id=entry["id"],
            old=next(data for uid, data, _ in before if uid == entry["id"]),
            after="",
        )
    except SnapshotChanged:
        assert signature(app.run("list")) == before
        print("PASS stale order rejected before native move", flush=True)
    else:
        raise AssertionError("Stale move accepted")
    native = app.run
    blocked = []

    def restricted(op, **kwargs):
        if op == "move" and kwargs["id"] == entry["id"]:
            blocked.append(entry["id"])
            raise MoveRefused("Injected refusal")
        return native(op, **kwargs)

    app.run = restricted
    try:
        change(draft(initial[::-1]))
        assert blocked == [entry["id"]]
        assert signature(app.run("list")) == before[:-4] + before[-2:] + before[-4:-2]
        undo()
        assert signature(app.run("list")) == before
    finally:
        app.run = native
    # The two disposable groups each have one member. Move just the first
    # member to the end as Finder would, then let Sidefold align the title.
    plan = app.dispatch("/groups/preview", draft(initial[::-1]))["movePlan"]
    assist = plan["assisted"]
    assert assist["drag"] == [before[-3][0]] and assist["before"] == "@end"
    native(
        "move",
        order=[r[0] for r in before],
        id=before[-3][0],
        old=before[-3][1],
        after=before[-1][0],
    )
    interim = before[:-3] + before[-2:] + before[-3:-2]
    assert signature(native("list")) == interim
    assert check()["groups"]["token"] == assist["draft"]["token"]
    change(assist["draft"])
    assert signature(native("list")) == before[:-4] + before[-2:] + before[-4:-2]
    undo()
    assert signature(native("list")) == interim
    native(
        "move",
        order=[r[0] for r in interim],
        id=before[-3][0],
        old=before[-3][1],
        after=before[-4][0],
    )
    assert signature(native("list")) == before
    print(
        "PASS native assisted title placement and rollback to interim order", flush=True
    )
    undo()
    assert signature(app.run("list")) == original
    assert folder.is_dir()
    print("PASS injected refusal, native alternate moves and undo", flush=True)


def exercise():
    assert not app.ROOT.exists()
    app.initialize()
    baseline = app.run("list")
    atomic(app.ROOT / "original.json", baseline)
    if os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted" and baseline:
        # Only on a disposable account: try placing a title before system items.
        suggestion = app.dispatch("/groups/suggest", {})["draft"]
        suggestion["root"] = str(app.ROOT.parent / "Dividers A")
        plan = app.dispatch("/groups/preview", suggestion)
        result = app.dispatch("/groups/apply", dict(suggestion, confirm=plan["token"]))
        headers = {g["id"] for g in result["groups"]["items"]}
        assert headers and result["rows"][0]["header"]
        assert signature(
            [r for r in app.run("list") if r["id"] not in headers]
        ) == signature(baseline)
        op = result["undo"]
        app.dispatch(
            "/undo", dict(id=op["id"], version=op["version"], rev=result["rev"])
        )
        assert signature(app.run("list")) == signature(baseline)
        print("PASS source suggestion before system favorites and undo", flush=True)
    initial = [("A", "Sidefold Test A"), ("B", "Sidefold Test B")]
    d = change(draft(initial))
    assert len(d["rows"]) == len(baseline) + 2
    folder = app.ROOT.parent / "Items" / "Sidefold sample"
    folder.mkdir(parents=True)
    group = d["groups"]["items"][0]["id"]
    d = app.dispatch("/add", dict(path=str(folder), header=group, rev=d["rev"]))
    assert check()["groups"]["items"][0]["count"] == 1
    assert app.ROOT.parent in folder.parents
    entry = next(r for r in d["rows"] if r["path"] == str(folder))
    before = signature(app.run("list"))
    q = draft(initial)
    q["starts"] = {"@A": entry["id"], "@B": entry["id"]}
    placed = change(q)
    assert [g["count"] for g in placed["groups"]["items"]] == [0, 1]
    assert placed["rows"][-1]["id"] == entry["id"]
    undo()
    assert signature(app.run("list")) == before
    print("PASS divider placement and one-step undo", flush=True)
    if os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted":
        exercise_refusal(initial)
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
