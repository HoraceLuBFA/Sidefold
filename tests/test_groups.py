import copy
import itertools
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sidefold import editor
from sidefold.groups import DEFAULT, LOOSE, Groups, stable_subset
from sidefold.storage import MoveRefused, Problem, read


class NativeErrors(unittest.TestCase):
    @patch.object(editor, "DEMO", False)
    @patch.object(editor.subprocess, "run")
    def test_only_explicit_native_move_errors_are_retryable(self, run):
        for op, code, error in [
            ("move", 2, MoveRefused),
            ("move", 1, Problem),
            ("move", -9, Problem),
            ("update", 2, Problem),
        ]:
            run.return_value = subprocess.CompletedProcess(
                [], code, stderr=b"OSStatus -54"
            )
            with self.assertRaisesRegex(Problem, "OSStatus -54") as failure:
                editor.run(op)
            self.assertIs(type(failure.exception), error)


class FakeFinder:
    def __init__(self, count=5):
        self.num = 0
        self.rows = [self.make_row(f"/Example/Item {n}") for n in range(count)]
        self.calls = []
        self.moved = []
        self.fail = None
        self.on_write = None
        self.before_last = False

    def make_row(self, path):
        self.num += 1
        return dict(
            id=f"item-{self.num}", data=path, special="", hidden=False, props=""
        )

    def __call__(self, op, **q):
        if op == "list":
            return copy.deepcopy(self.rows)
        if op == "make":
            assert Path(q["path"]).is_dir()
            return dict(data=q["path"])
        self.calls.append(op)
        if self.fail == len(self.calls):
            raise Problem("injected failure")
        ids = [r["id"] for r in self.rows]
        if self.on_write:
            callback, self.on_write = self.on_write, None
            callback()
            ids = [r["id"] for r in self.rows]
        if op != "update" and ids != q["order"]:
            raise Problem("order changed")
        if op == "insert":
            r = self.make_row(q["data"])
            pos = q["index"]
            if self.before_last and pos == len(self.rows) and pos:
                pos -= 1
            self.rows.insert(pos, r)
            return r
        idx = ids.index(q["id"])
        r = self.rows[idx]
        assert r["data"] == q["old"]
        if op == "update":
            r["data"] = q["new"]
        elif op == "remove":
            self.rows.pop(idx)
        elif op == "move":
            self.moved.append(r["id"])
            assert not r["special"]
            self.rows.pop(idx)
            ids.pop(idx)
            self.rows.insert(ids.index(q["after"]) + 1 if q["after"] else 0, r)
        else:
            raise ValueError(op)
        return dict(ok=True)


class Cases(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name).resolve()
        self.root = self.dir / "Dividers"
        self.data = self.dir / "state"
        self.data.mkdir()
        self.f = FakeFinder()
        self.groups = Groups(self.data, self.f, lambda x: x, self.root)
        self.orig = self.f("list")

    def request(self, values, pattern=DEFAULT, **kwargs):
        return dict(
            token=self.groups.view(self.f.rows)["token"],
            items=[dict(key="@" + k, name=v) for k, v in values],
            root=str(self.root),
            pattern=pattern,
            **kwargs,
        )

    def commit(self, request):
        before = self.f("list")
        preview = self.groups.preview(before, request)
        assert before == self.f("list")
        return self.groups.apply(before, dict(request, confirm=preview["token"]))

    def undo(self):
        record = read(self.groups.history)[-1]
        self.assertTrue(self.groups.undoable(self.f.rows, record))
        return self.groups.undo(self.f("list"), record["id"])

    def setup_groups(self):
        self.commit(self.request([("a", "Alpha"), ("b", "Beta")], loose="@a"))

    def check_regular(self):
        self.assertEqual(
            sorted(
                (r for r in self.f.rows if r["id"] in {x["id"] for x in self.orig}),
                key=lambda r: r["id"],
            ),
            self.orig,
        )

    def swap_request(self):
        self.orig = self.f("list")
        self.commit(
            self.request(
                [("a", "Alpha"), ("b", "Beta")],
                starts={"@a": "item-1", "@b": "item-4"},
            )
        )
        self.f.moved.clear()
        return self.request([("b", "Beta"), ("a", "Alpha")])

    def reject_moves(self, blocked, callback=None):
        attempts = []

        def run(op, **kw):
            if op == "move":
                attempts.append(kw["id"])
                if kw["id"] in blocked:
                    if callback:
                        callback(kw)
                    raise MoveRefused("访达拒绝移动该收藏（OSStatus -54）。")
            return self.f(op, **kw)

        self.groups.run = run
        return attempts

    def test_prefer_stationary_remote_and_private_favorites(self):
        self.f.rows[3]["data"] = "/Volumes/Storage/Archive"
        self.f.rows[4]["data"] = str(Path.home() / "Documents" / "Notes")
        self.f.rows[4]["hidden"] = True
        request = self.swap_request()
        before = self.f("list")
        attempts = self.reject_moves({"item-4", "item-5"})
        plan = self.groups.preview(before, request)["movePlan"]
        self.assertEqual(plan["count"], 3)
        self.assertEqual(plan["risks"], [])
        self.assertIn("Alpha", plan["manual"])
        self.assertIn("末尾", plan["manual"])
        self.assertFalse(attempts)
        self.commit(request)
        self.assertEqual([r["id"] for r in self.f.rows], plan["order"])
        self.check_regular()
        self.undo()
        self.assertEqual(self.f.rows, before)
        self.assertFalse({"item-4", "item-5"}.intersection(attempts))

    def test_refusal_after_partial_move_replans_and_undoes(self):
        request = self.swap_request()
        before = self.f("list")
        attempts = self.reject_moves({"item-5"})
        plan = self.groups.preview(before, request)["movePlan"]
        self.assertEqual(plan["count"], 2)
        self.assertIn("Beta", plan["manual"])
        self.assertIn("上方", plan["manual"])
        self.assertIn("跳过 1 条", self.commit(request)[0])
        self.assertEqual(attempts.count("item-5"), 1)
        self.assertLess(attempts.index("item-4"), attempts.index("item-5"))
        self.assertEqual([r["id"] for r in self.f.rows], plan["order"])
        self.check_regular()
        self.undo()
        self.assertEqual(self.f.rows, before)
        self.assertFalse(self.groups.journal.exists())

    def test_undo_lost_reply_after_write_preserves_history_for_retry(self):
        request = self.swap_request()
        old = self.f("list")
        self.commit(request)
        applied = self.f("list")
        history = read(self.groups.history)

        def lost_reply(op, **kw):
            result = self.f(op, **kw)
            if op == "move" and kw["id"] in {"item-4", "item-5"}:
                self.groups.run = self.f
                raise Problem("timeout after write")
            return result

        self.groups.run = lost_reply
        with self.assertRaisesRegex(Problem, "timeout after write"):
            self.undo()
        self.assertEqual(self.f.rows, applied)
        self.assertEqual(read(self.groups.history), history)
        self.assertFalse(self.groups.journal.exists())
        self.undo()
        self.assertEqual(self.f.rows, old)

    def test_conflicting_refusals_rollback_only_our_moves(self):
        for row in self.f.rows:
            row["data"] = "/Volumes/Storage" + row["data"]
        request = self.swap_request()
        before = self.f("list")
        history = read(self.groups.history)
        attempts = self.reject_moves({"item-5", "item-1"})
        plan = self.groups.preview(before, request)["movePlan"]
        self.assertEqual([x["id"] for x in plan["risks"]], ["item-4", "item-5"])
        self.assertEqual(plan["risks"][0]["reason"], "外部卷")
        with self.assertRaises(Problem) as caught:
            self.commit(request)
        for part in (
            "已恢复原布局",
            "OSStatus -54",
            "Alpha / Item 0",
            "Beta / Item 4",
            plan["assisted"]["guide"],
        ):
            self.assertIn(part, str(caught.exception))
        self.assertNotIn("/Volumes", str(caught.exception))
        self.assertEqual(attempts.count("item-1"), 1)
        self.assertEqual(attempts.count("item-5"), 1)
        self.assertEqual(self.f.rows, before)
        self.assertEqual(read(self.groups.history), history)
        self.assertFalse(self.groups.journal.exists())

    def test_assisted_swap_after_both_sides_refuse_moves(self):
        q = self.swap_request()
        plan = self.groups.preview(self.f.rows, q)
        moves = plan["movePlan"]
        assist = moves["assisted"]
        self.assertEqual(assist["drag"], ["item-4", "item-5"])
        self.assertEqual(assist["before"], self.f.rows[0]["id"])
        next_draft = assist["draft"]
        blocked = {r["id"] for r in self.orig}
        attempts = self.reject_moves(blocked)
        with self.assertRaisesRegex(Problem, "已恢复原布局"):
            self.commit(q)
        attempts.clear()
        for uid in assist["drag"]:
            with self.assertRaisesRegex(Problem, "边栏已变化"):
                self.groups.preview(self.f.rows, next_draft)
            row = next(r for r in self.f.rows if r["id"] == uid)
            self.f.rows.remove(row)
            self.f.rows.insert(
                self.f.rows.index(
                    next(r for r in self.f.rows if r["id"] == assist["before"])
                ),
                row,
            )
        interim = self.f("list")
        self.assertEqual(self.groups.view(interim)["token"], next_draft["token"])
        reviewed = self.groups.preview(interim, next_draft)
        self.assertNotIn("movePlan", reviewed)
        self.assertEqual(reviewed["items"], plan["items"])
        with self.assertRaises(Problem):
            self.groups.apply(interim, dict(next_draft, confirm=plan["token"]))
        self.commit(next_draft)
        self.assertEqual([r["id"] for r in self.f.rows], moves["order"])
        self.undo()
        self.assertEqual(self.f.rows, interim)
        self.assertTrue(attempts and blocked.isdisjoint(attempts))
        self.check_regular()

    def test_assisted_downward_move_binds_versions_flags_and_empty_groups(self):
        groups = [("a", "Alpha"), ("b", "Beta"), ("c", "Empty")]
        self.commit(
            self.request(groups, starts={"@a": "item-1", "@b": "item-2", "@c": "@end"})
        )
        q = self.request([groups[1], groups[2], groups[0]])
        plan = self.groups.preview(self.f.rows, q)["movePlan"]
        assist = plan["assisted"]
        self.assertEqual(assist["before"], "@end")
        self.assertEqual(assist["drag"], ["item-1"])
        self.f.rows.append(self.f.rows.pop(1))
        d = assist["draft"]
        self.assertEqual(d["starts"], {"@b": "item-2", "@c": "item-1", "@a": "item-1"})
        for i, changes in [
            (0, dict(data="/changed")),
            (-1, dict(data="/changed")),
            (-1, dict(hidden=True)),
            (-1, dict(special="system")),
            (-1, dict(id="replacement")),
        ]:
            altered = self.f("list")
            altered[i].update(changes)
            with self.assertRaisesRegex(Problem, "边栏已变化"):
                self.groups.preview(altered, d)
        self.commit(d)
        self.assertEqual([r["id"] for r in self.f.rows], plan["order"])

    def title_stage(self):
        q = self.swap_request()
        assist = self.groups.preview(self.f.rows, q)["movePlan"]["assisted"]
        self.f.rows[:] = self.f.rows[-2:] + self.f.rows[:-2]
        self.groups.target = lambda value: value.split("#")[0]
        return assist["draft"]

    def test_title_stage_concurrent_same_path_bookmark_change(self):
        q = self.title_stage()
        old = self.f("list")
        title = self.f.rows[2]
        before = title["data"]
        base = self.f

        def replace_after_move(op, **kw):
            result = base(op, **kw)
            if op == "move":
                title["data"] = before + "#fresh"
                self.groups.run = base
            return result

        self.groups.run = replace_after_move
        with self.assertRaisesRegex(Problem, "暂停写入"):
            self.commit(q)
        self.groups.recover()
        old[2]["data"] += "#fresh"
        self.assertEqual(self.f.rows, old)

    def test_title_only_undo_requires_original_title_bookmarks(self):
        self.commit(self.title_stage())
        record = read(self.groups.history)[-1]
        self.assertTrue(self.groups.undoable(self.f.rows, record))
        self.f.rows[0]["data"] += "#fresh"
        self.assertFalse(self.groups.undoable(self.f.rows, record))

    def test_title_recovery_rechecks_review_and_readded_ids(self):
        q = self.title_stage()
        self.f.on_write = lambda: self.f.rows.pop(0)
        with self.assertRaisesRegex(Problem, "暂停写入"):
            self.commit(q)
        token = self.groups.view(self.f.rows)["token"]
        with self.assertRaises(Problem):
            self.groups.recover(reviewed=token)
        self.f.rows.insert(0, self.f.make_row(self.orig[3]["data"]))
        before = self.f("list")
        with self.assertRaisesRegex(Problem, "变化"):
            self.groups.recover(reviewed=token)
        self.f.rows[0]["data"] = "/Different/Item 3"
        with self.assertRaisesRegex(Problem, "原路径"):
            self.groups.recover(reviewed=self.groups.view(self.f.rows)["token"])
        self.f.rows = copy.deepcopy(before)
        self.groups.recover(reviewed=self.groups.view(before)["token"])
        self.assertEqual(self.f.rows, before)
        self.assertFalse(self.groups.journal.exists())

    def test_no_assist_for_hidden_members_or_renamed_titles(self):
        self.f.rows[0]["hidden"] = True
        self.f.rows[-1]["hidden"] = True
        q = self.swap_request()
        self.assertNotIn("assisted", self.groups.preview(self.f.rows, q)["movePlan"])
        for row in self.f.rows:
            row["hidden"] = False
        q = self.request([("b", "Renamed"), ("a", "Alpha")])
        self.assertNotIn("assisted", self.groups.preview(self.f.rows, q)["movePlan"])

    def test_refusal_with_concurrent_move_preserves_user_order(self):
        request = self.swap_request()

        def change(kw):
            # Even if the user's edit happens to match the in-flight move.
            self.f("move", **kw)

        attempts = self.reject_moves({"item-4"}, change)
        with self.assertRaisesRegex(Problem, "暂停写入"):
            self.commit(request)
        self.assertEqual(attempts[-1], "item-4")
        self.assertTrue(self.groups.journal.exists())
        current = [r for r in self.f.rows if r in self.orig]
        self.assertTrue(self.groups.recover())
        self.assertEqual([r for r in self.f.rows if r in self.orig], current)
        self.assertEqual(attempts.count("item-4"), 1)

    def test_native_stale_order_matching_intended_move_is_not_rolled_back(self):
        request = self.swap_request()

        def concurrent(op, **kw):
            if op == "move" and kw["id"] == "item-4":
                self.groups.run = self.f
                self.f(op, **kw)  # The user made the same move before the native call.
                stale = subprocess.CompletedProcess([], 3, stderr=b"stale")
                with (
                    patch.object(editor, "DEMO", False),
                    patch.object(editor.subprocess, "run", return_value=stale),
                ):
                    return editor.run(op, **kw)
            return self.f(op, **kw)

        self.groups.run = concurrent
        with self.assertRaisesRegex(Problem, "暂停写入"):
            self.commit(request)
        current = [r for r in self.f.rows if r in self.orig]
        self.assertEqual(current[0]["id"], "item-4")
        self.groups.recover()
        self.assertEqual([r for r in self.f.rows if r in self.orig], current)

    def test_refusal_and_failed_reread_never_claim_a_user_move(self):
        request = self.swap_request()
        failed = False

        def interrupted(op, **kw):
            nonlocal failed
            if failed and op == "list":
                self.groups.run = self.f
                raise Problem("timeout")
            if op == "move" and kw["id"] == "item-4":
                self.f(op, **kw)
                failed = True
                raise MoveRefused("refused")
            return self.f(op, **kw)

        self.groups.run = interrupted
        with self.assertRaisesRegex(Problem, "暂停写入"):
            self.commit(request)
        self.groups.recover()
        self.assertEqual(next(r for r in self.f.rows if r in self.orig)["id"], "item-4")

    def test_visibility_change_invalidates_review_and_final_check(self):
        request = self.swap_request()
        preview = self.groups.preview(self.f("list"), request)
        self.f.rows[1]["hidden"] = True
        with self.assertRaisesRegex(Problem, "变化|预览"):
            self.groups.apply(self.f("list"), dict(request, confirm=preview["token"]))
        self.assertFalse(self.f.moved)
        self.f.rows[1]["hidden"] = False

        def change_visibility():
            self.f.rows[1]["hidden"] = True

        self.f.on_write = change_visibility
        with self.assertRaisesRegex(Problem, "暂停写入"):
            self.commit(request)
        self.assertTrue(self.groups.journal.exists())
        self.groups.recover()
        self.assertTrue(next(r for r in self.f.rows if r["id"] == "item-1")["hidden"])

    def test_refusal_with_changed_bookmark_stops(self):
        request = self.swap_request()

        def change(kw):
            next(r for r in self.f.rows if r["id"] == "item-2")["data"] = "/Updated"

        attempts = self.reject_moves({"item-4"}, change)
        with self.assertRaisesRegex(Problem, "暂停写入"):
            self.commit(request)
        self.assertEqual(attempts[-1], "item-4")
        self.assertTrue(self.groups.journal.exists())
        self.assertIn("/Updated", [r["data"] for r in self.f.rows])

    def test_timeout_and_title_refusal_never_expand_to_favorites(self):
        request = self.swap_request()
        before = self.f("list")
        header = before[4]["id"]
        attempts = self.reject_moves({header})
        with self.assertRaisesRegex(Problem, "分隔标题"):
            self.commit(request)
        self.assertEqual(attempts, [header])

        def timeout(kw):
            raise Problem("timeout")

        attempts = self.reject_moves({"item-4"}, timeout)
        with self.assertRaisesRegex(Problem, "timeout"):
            self.commit(request)
        self.assertEqual(
            [x for x in attempts if x in {r["id"] for r in self.orig}], ["item-4"]
        )
        self.assertEqual(self.f.rows, before)

    def test_system_rows_fixed_before_preview_and_during_replan(self):
        self.f.rows[0]["pinned"] = True
        request = self.swap_request()
        before = self.f("list")
        attempts = self.reject_moves({"item-4"})
        with self.assertRaisesRegex(Problem, "系统入口"):
            self.commit(request)
        self.assertNotIn("item-1", attempts)
        self.assertEqual(self.f.rows, before)
        next(r for r in before if r["id"] == "item-5")["special"] = "system"
        with self.assertRaisesRegex(Problem, "边栏已变化"):
            self.groups.preview(before, request)
        request["token"] = self.groups.view(before)["token"]
        with self.assertRaisesRegex(Problem, "系统入口"):
            self.groups.preview(before, request)

    def test_order_and_undo(self):
        self.setup_groups()
        self.assertEqual(
            [g["count"] for g in self.groups.view(self.f.rows)["items"]], [5, 0]
        )
        self.commit(self.request([("b", "Second"), ("a", "First")], "{n} • {name}"))
        self.assertEqual(
            [p.name for p in sorted(self.root.iterdir())], ["01 • Second", "02 • First"]
        )
        self.check_regular()
        self.commit(self.request([("b", "Second")], routes={"@a": "@b"}))
        self.assertEqual(self.groups.view(self.f.rows)["items"][0]["count"], 5)
        self.commit(self.request([], routes={"@b": LOOSE}))
        self.assertEqual(self.f.rows, self.orig)
        for _ in range(4):
            self.undo()
        self.assertEqual(self.f.rows, self.orig)
        self.assertFalse(any(self.root.iterdir()))

    def test_dividers_only_setup_reposition_and_undo(self):
        self.f.rows[0]["special"] = "system"
        self.f.rows[1]["data"] = "/Volumes/Offline/Archive"
        self.f.rows[3]["data"] = "/Example/Archive"
        self.orig = self.f("list")
        self.f.before_last = True
        items = [("a", "Local"), ("b", "NAS"), ("c", "Later")]
        starts = {"@a": "item-1", "@b": "item-2", "@c": "@end"}
        req = self.request(items, starts=starts)
        preview = self.groups.preview(self.f.rows, req)
        self.assertEqual(preview["starts"], starts)
        self.assertEqual([g["count"] for g in preview["items"]], [1, 4, 0])
        self.assertFalse(self.f.calls)
        self.commit(req)
        initial = self.f("list")
        self.commit(
            self.request(items, starts={**starts, "@a": "item-2", "@c": "item-4"})
        )
        view = self.groups.view(self.f.rows)
        self.assertEqual(view["loose"], 1)
        self.assertEqual([g["count"] for g in view["items"]], [0, 2, 2])
        self.assertEqual(self.groups.load()["groups"][2]["next"], "item-4")
        self.check_regular()
        self.undo()
        self.assertEqual(self.f.rows, initial)
        self.undo()
        self.assertEqual(self.f.rows, self.orig)
        self.assertTrue(self.f.moved)
        self.assertTrue(set(self.f.moved).isdisjoint(r["id"] for r in self.orig))

    def test_bad_starts_and_conflicting_routes_are_read_only(self):
        self.setup_groups()
        before = self.f("list")
        self.f.calls.clear()
        items = [("a", "Alpha"), ("b", "Beta")]
        valid = {"@a": "item-1", "@b": "item-4"}
        for starts in (
            None,
            [],
            {},
            {"@a": "item-1"},
            {**valid, "@other": "@end"},
            {**valid, "@b": []},
            {**valid, "@b": "unknown"},
            {**valid, "@a": before[0]["id"]},
            {**valid, "@a": "item-5"},
        ):
            with self.subTest(starts=starts), self.assertRaises(Problem):
                self.commit(self.request(items, starts=starts))
        for conflict in (dict(loose="@a"), dict(routes={"@b": "@a"})):
            with self.assertRaises(Problem):
                self.commit(self.request(items, starts=valid, **conflict))
        with self.assertRaises(Problem):
            self.commit(self.request(items[:1], starts={"@a": "item-1"}))
        self.assertFalse(self.f.calls)
        self.assertEqual(self.f.rows, before)

    def test_divider_preview_expires_and_move_failure_rolls_back(self):
        items = [("a", "Alpha"), ("b", "Beta")]
        starts = {"@a": "item-1", "@b": "item-3"}
        req = self.request(items, starts=starts)
        token = self.groups.preview(self.f.rows, req)["token"]
        with self.assertRaises(Problem):
            self.groups.apply(
                self.f.rows, dict(req, confirm=token, starts={**starts, "@b": "item-4"})
            )
        self.f.rows.reverse()
        with self.assertRaises(Problem):
            self.groups.apply(self.f.rows, dict(req, confirm=token))
        self.f.rows.reverse()
        self.assertFalse(self.f.calls)
        self.f.fail = 4  # Two inserts, one successful move, then a refused move.
        with self.assertRaisesRegex(Problem, "已恢复原布局"):
            self.commit(req)
        self.assertEqual(self.f.rows, self.orig)
        self.assertFalse(self.groups.journal.exists())
        self.assertFalse(self.root.exists())

    def test_adoption_is_not_implicit(self):
        self.root.mkdir()
        (self.root / "━━ Alpha ━━").mkdir()
        with self.assertRaises(Problem):
            self.setup_groups()
        self.assertFalse(self.f.calls)

    def test_link_and_unlink_without_touching_finder_or_folders(self):
        self.root.mkdir()
        for name in ("01 A", "02 B", "Extra"):
            (self.root / name).mkdir()
        for j, name in [(0, "01 A"), (3, "02 B")]:
            self.f.rows.insert(j, self.f.make_row(str(self.root / name)))
        original = self.f("list")
        files = {f: f.stat().st_ino for f in self.root.iterdir()}
        req = self.request([], "{n} {name}")
        report = self.groups.discover(self.f.rows, req)[2]
        self.assertEqual([x["count"] for x in report["items"]], [2, 3])
        self.assertFalse(self.groups.cfg.exists())
        with self.assertRaises(Problem):
            self.groups.adopt(self.f.rows, req)
        self.groups.adopt(self.f.rows, dict(req, confirm=report["token"]))
        self.assertTrue(self.groups.load()["ready"])
        self.assertEqual(self.groups.view(self.f.rows)["issues"], [])
        with self.assertRaises(Problem):
            self.groups.discover(self.f.rows, req)
        self.undo()
        self.assertFalse(self.groups.load()["ready"])
        self.assertFalse(self.f.calls)
        self.assertEqual(original, self.f.rows)
        self.assertEqual(files, {f: f.stat().st_ino for f in self.root.iterdir()})

    def test_adoption_rechecks_content_and_identity(self):
        self.root.mkdir()
        path = self.root / "━━ Empty ━━"
        path.mkdir()
        self.f.rows.append(self.f.make_row(str(path)))
        req = self.request([])
        report = self.groups.discover(self.f.rows, req)[2]
        (path / "note.txt").write_text("note")
        with self.assertRaises(Problem):
            self.groups.adopt(self.f.rows, dict(req, confirm=report["token"]))
        path.rename(self.root / "kept")
        path.mkdir()
        with self.assertRaises(Problem):
            self.groups.adopt(self.f.rows, dict(req, confirm=report["token"]))
        self.assertFalse(self.groups.cfg.exists())
        self.assertFalse(self.f.calls)

    def test_undo_refuses_redirected_header(self):
        self.setup_groups()
        self.f.rows[0]["data"] = "/Example/Replaced"
        record = read(self.groups.history)[-1]
        self.assertFalse(self.groups.undoable(self.f.rows, record))
        with self.assertRaises(Problem):
            self.groups.undo(self.f.rows, record["id"])
        self.assertEqual(self.f.rows[0]["data"], "/Example/Replaced")

    def test_repair_uses_updated_membership(self):
        self.setup_groups()
        row = self.f.make_row("/Example/Added")
        self.f.rows.insert(1, row)
        self.groups.remember_order(self.f.rows)
        self.f.rows.pop(0)
        self.groups.repair(self.f("list"), self.groups.view(self.f.rows)["token"])
        self.assertEqual(self.f.rows[1], row)
        self.assertEqual(self.groups.view(self.f.rows)["items"][0]["count"], 6)
        self.assertFalse(self.groups.inspect(self.f.rows))

    def test_content_is_preserved(self):
        self.setup_groups()
        old = self.root / "━━ Alpha ━━"
        (old / "notes").write_text("safe")
        q = self.request([("a", "Rename")])
        self.assertIn(old.name, self.groups.preview(self.f.rows, q)["keep"])
        self.assertTrue(self.commit(q))
        self.assertEqual((old / "notes").read_text(), "safe")
        with self.assertRaises(Problem):
            self.undo()

    def test_move_parent(self):
        self.setup_groups()
        prior = self.root
        self.root = self.dir / "Other"
        self.commit(self.request([("a", "Alpha"), ("b", "Beta")]))
        self.assertFalse(list(prior.iterdir()))
        self.assertEqual(len(list(self.root.iterdir())), 2)
        self.undo()
        self.assertEqual(len(list(prior.iterdir())), 2)

    def test_retargeted_header_lost_after_retirement(self):
        self.setup_groups()
        original = self.f("list")
        original_cleanup = self.groups._cleanup

        def remove_header(old, new):
            result = original_cleanup(old, new)
            self.groups._cleanup = original_cleanup
            self.f.rows.pop(0)
            return result

        self.groups._cleanup = remove_header
        self.assertFalse(self.commit(self.request([("a", "A"), ("b", "B")])))
        self.assertNotEqual(self.f.rows[0]["id"], original[0]["id"])
        self.assertEqual(self.f.rows[1:-1], self.orig)
        self.assertFalse(self.groups.inspect(self.f.rows))
        self.undo()
        self.undo()
        self.assertEqual(self.f.rows, self.orig)

    def test_late_external_edits_are_preserved(self):
        self.setup_groups()
        original_cleanup = self.groups._cleanup

        def concurrent_edit(old, new):
            result = original_cleanup(old, new)
            self.f.rows.pop(0)
            self.f.rows[0]["data"] = "/Example/External"
            return result

        self.groups._cleanup = concurrent_edit
        self.assertTrue(self.commit(self.request([("a", "A"), ("b", "B")])))
        self.assertEqual(self.f.rows[0]["data"], "/Example/External")
        self.assertEqual(self.groups.inspect(self.f.rows)[0]["kind"], "missing")

    def test_case_only_rename_undo_and_rollback(self):
        self.setup_groups()
        old = self.root / "━━ Alpha ━━"
        new = self.root / "━━ ALPHA ━━"
        request = self.request([("a", "ALPHA"), ("b", "Beta")])
        self.f.fail = len(self.f.calls) + 1
        with self.assertRaises(Problem):
            self.commit(request)
        self.assertIn(old.name, [p.name for p in self.root.iterdir()])
        self.assertFalse(self.groups.journal.exists())
        self.f.fail = None
        self.commit(request)
        self.assertIn(new.name, [p.name for p in self.root.iterdir()])
        self.assertTrue(new.is_dir())
        self.undo()
        self.assertIn(old.name, [p.name for p in self.root.iterdir()])
        self.assertFalse(self.groups.inspect(self.f.rows))

    def test_detect_replaced_folder(self):
        self.setup_groups()
        folder = self.root / "━━ Beta ━━"
        folder.rename(self.dir / "detached")
        folder.mkdir()
        self.assertEqual(self.groups.view(self.f.rows)["issues"][0]["kind"], "conflict")
        with self.assertRaises(Problem):
            self.commit(self.request([("a", "Alpha")]))
        self.assertTrue(folder.is_dir())

    def test_repair_after_deleting_folder_and_header(self):
        self.setup_groups()
        self.f.rows.pop(0)
        (self.root / "━━ Beta ━━").rmdir()
        view = self.groups.view(self.f.rows)
        self.assertEqual(len(view["issues"]), 2)
        self.groups.repair(self.f("list"), view["token"])
        self.assertFalse(self.groups.view(self.f.rows)["issues"])
        self.check_regular()

    def test_unsafe_inputs(self):
        for value in (
            "..",
            "/tmp",
            "test/one",
            "a:b",
            "未分组",
            "ab\ncd",
            "",
            "a" * 65,
            ".hidden",
            "a\\x",
            "a\u202e",
        ):
            with self.assertRaises(Problem):
                self.commit(self.request([("a", value)]))
        for pattern in ("{name}{name}", "{name}/b", "../{name}", "{n}", "{name} {a}"):
            with self.assertRaises(Problem):
                self.commit(self.request([("a", "A")], pattern))
        with self.assertRaises(Problem):
            self.commit(self.request([("a", "Cafe\u0301"), ("b", "Café")]))
        with self.assertRaises(Problem):
            self.commit(self.request([("a", "A"), ("b", "a")]))
        self.root.symlink_to(self.dir)
        with self.assertRaises(Problem):
            self.setup_groups()
        self.assertFalse(self.f.calls)

    def test_fresh_account_inserts_before_final_default(self):
        self.f.before_last = True
        self.f.rows[-1]["special"] = "pinned"
        expected = self.f("list")
        self.commit(self.request([("a", "A"), ("b", "B")]))
        self.assertEqual(self.f.rows[:5], expected)
        self.assertEqual(self.groups.view(self.f.rows)["loose"], 5)
        self.undo()
        self.assertEqual(self.f.rows, expected)

    def test_empty_finder(self):
        self.f.rows = []
        self.setup_groups()
        self.assertEqual(len(self.f.rows), 2)
        self.undo()
        self.assertFalse(self.f.rows)

    def test_stale_or_incomplete_request(self):
        self.setup_groups()
        with self.assertRaises(Problem):
            self.commit(self.request([("b", "Beta")]))
        q = self.request([("a", "Gamma")])
        p = self.groups.preview(self.f.rows, q)
        with self.assertRaises(Problem):
            self.groups.apply(self.f("list"), q)
        self.f.rows[2]["data"] = "/Elsewhere"
        with self.assertRaises(Problem):
            self.groups.apply(self.f("list"), dict(q, confirm=p["token"]))

    def test_fault_during_new_layout(self):
        self.f.fail = 2
        with self.assertRaises(Problem):
            self.setup_groups()
        self.assertEqual(self.f.rows, self.orig)
        self.assertFalse(self.groups.journal.exists())
        self.assertFalse(self.root.exists())

    def test_rollback_after_remove(self):
        self.setup_groups()
        old = self.f("list")
        self.f.fail = len(self.f.calls) + 3
        with self.assertRaises(Problem):
            self.commit(self.request([("c", "Third")], routes={"@a": "@c", "@b": "@c"}))
        self.assertEqual([r["data"] for r in self.f.rows], [r["data"] for r in old])
        self.assertFalse(self.groups.journal.exists())
        self.undo()
        self.assertEqual(self.f.rows, self.orig)

    def test_external_reorder_during_placement_pauses_then_preserves_order(self):
        for step in (1, 2, 3):
            with self.subTest(step=step):
                self.f.calls.clear()
                self.f.moved.clear()
                original = self.f("list")

                def swap():
                    if len(self.f.calls) == step:
                        rows = self.f.rows
                        rows[1], rows[2] = rows[2], rows[1]
                    else:
                        self.f.on_write = swap

                self.f.on_write = swap
                req = self.request(
                    [("a", "Alpha"), ("b", "Beta")],
                    starts={"@a": original[0]["id"], "@b": original[2]["id"]},
                )
                with self.assertRaisesRegex(Problem, "暂停写入"):
                    self.commit(req)
                original[1], original[2] = original[2], original[1]
                self.assertTrue(self.groups.journal.exists())
                self.assertEqual(len(self.f.calls), step)
                self.assertEqual(self.f.rows[:5], original)
                self.assertTrue(self.groups.recover())
                self.assertEqual(self.f.rows, original)
                self.assertFalse(self.f.moved)
                self.assertFalse(self.groups.journal.exists())

    def test_recovery_retains_external_order_with_old_headers(self):
        self.setup_groups()
        old = self.f("list")

        def swap():
            rows = self.f.rows
            rows[1], rows[2] = rows[2], rows[1]

        self.f.on_write = swap
        req = self.request(
            [("a", "Alpha"), ("b", "Beta")],
            starts={"@a": "item-1", "@b": "item-3"},
        )
        with self.assertRaisesRegex(Problem, "暂停写入"):
            self.commit(req)
        old[1], old[2] = old[2], old[1]
        self.assertTrue(self.groups.recover())
        self.assertEqual(self.f.rows, old)
        self.assertEqual(self.groups.load()["groups"][0]["next"], old[1]["id"])

    def test_rollback_keeps_concurrent_edit(self):
        self.f.on_write = lambda: self.f.rows.append(self.f.make_row("/Other"))
        with self.assertRaises(Problem):
            self.setup_groups()
        self.assertEqual(self.f.rows[-1]["data"], "/Other")
        self.assertTrue(self.groups.journal.exists())
        self.f.rows.pop()
        self.groups.recover()
        self.assertEqual(self.f.rows, self.orig)

    def test_external_reorder_is_reflected(self):
        self.setup_groups()
        self.f.rows.insert(3, self.f.rows.pop())
        self.assertEqual(
            [i["count"] for i in self.groups.view(self.f.rows)["items"]], [2, 3]
        )
        self.commit(self.request([("b", "Beta"), ("a", "Alpha")]))
        self.assertEqual(
            [i["count"] for i in self.groups.view(self.f.rows)["items"]], [3, 2]
        )
        self.check_regular()

    def test_unchanged_preview_does_not_touch_files(self):
        q = self.request([("a", "Test")])
        self.groups.preview(self.f.rows, q)
        self.assertFalse(self.root.exists())
        self.assertFalse(list(self.data.iterdir()))

    def test_subsequence(self):
        order = list(range(7))
        for target in itertools.permutations(order):
            keep = stable_subset(order, target, set())
            current = list(order)
            for i, k in enumerate(target):
                if k in keep:
                    continue
                current.remove(k)
                current.insert(current.index(target[i - 1]) + 1 if i else 0, k)
            self.assertEqual(current, list(target))

    def test_multiple_changes_with_system_anchors(self):
        self.f.rows[0]["special"] = "system"
        self.setup_groups()
        self.f.rows.insert(3, self.f.rows.pop())
        self.commit(self.request([("b", "Beta"), ("a", "Alpha")]))
        self.assertEqual(self.f.rows[-2]["special"], "system")
        self.undo()
        self.assertEqual(self.f.rows[1]["special"], "system")
