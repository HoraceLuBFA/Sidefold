"""Simulated mount table tests. No network or live volumes required."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sidefold import editor
from sidefold.storage import Problem


class Volumes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.table = {}
        self.url = "smb://member@storage.invalid/Media"
        self.vol = "Media"
        self.row = {
            "id": "abc",
            "version": "one",
            "volume": self.vol,
            "reason": "",
            "device": "Studio",
            "proto": "SMB",
            "status": "离线",
        }
        self.raw = [{"data": "example"}]
        self.replace("ROOT", Path(tmp.name))
        self.replace("PREF", Path(tmp.name) / "mount-prefs.json")
        self.replace("DEMO", False)
        self.replace("bookmark_meta", lambda x: ("", "" + self.url))
        self.replace("run", lambda op: self.raw)
        self.replace("describe", lambda raw: [self.row])
        self.replace("mounted", lambda: self.table)
        self.replace("pending", set())

    def replace(self, name, value):
        p = patch.object(editor, name, value)
        p.start()
        self.addCleanup(p.stop)

    def action(self, action, **kwargs):
        table, _ = editor.shares([self.row], self.raw, editor.preferences())
        item = next(iter(table.values()))
        return editor.volume_action(
            dict(key=item["key"], stamp=item["stamp"], action=action, **kwargs)
        )

    def test_refused_move_only_suggests_dividers_for_unchanged_list(self):
        row = dict(self.row, header=False, group="Studio")
        header = dict(header=True, id="dest")
        doc = {"rows": [row, header]}
        req = dict(id=row["id"], version=row["version"], header="dest")
        raw = [dict(id=row["id"], data="original"), dict(id="dest", data="title")]
        for current in (raw, [dict(raw[0], data="changed"), raw[1]]):
            with (
                patch.object(editor, "run", side_effect=[Problem("拒绝移动"), current]),
                self.assertRaises(Problem) as failure,
            ):
                editor.change_setting(req, "move", raw, doc, [], False)
            self.assertIn("拒绝移动", str(failure.exception))
            self.assertEqual("只移动标题" in str(failure.exception), current == raw)

    def test_volume_identity(self):
        source = ("smbfs", self.url)
        for table, state in [
            ({self.vol: source}, "已挂载"),
            ({"Media-1": source}, "待核对"),
            ({self.vol: source, "Media-1": source}, "待核对"),
            ({self.vol: ("apfs", "/dev/disk")}, "待核对"),
            ({self.vol: ("smbfs", "smb://other@storage.invalid/Media")}, "待核对"),
            ({self.vol: ("smbfs", "smb://member@other.invalid/Media")}, "待核对"),
            ({}, "离线"),
            (None, "待核对"),
        ]:
            self.assertEqual(editor.identify(self.url, self.vol, table), state)

    def test_recovery_distinguishes_share_and_account(self):
        def identity(url):
            with patch.object(
                editor, "bookmark_meta", return_value=("/Volumes/Media/Sample", url)
            ):
                return editor.recovery_identity("mark")

        self.assertIsNone(identity(""))
        self.assertNotEqual(
            identity(self.url), identity("smb://guest@storage.invalid/Media")
        )
        self.assertNotEqual(
            identity(self.url), identity("smb://member@elsewhere.invalid/Media")
        )

    def test_access_check_only_opens_current_mounted_target_after_consent(self):
        request = dict(
            id="abc", token="selected", share="share", version="one", confirm=True
        )
        row = dict(
            self.row, status="已挂载", path="/Volumes/Media/Album", share="share"
        )
        doc = dict(rows=[row], groups=dict(token="selected", pending=False))
        with (
            patch.object(editor, "current", return_value=doc),
            patch.object(editor, "run", return_value={"readable": True}) as run,
        ):
            for change in [
                dict(confirm=False),
                dict(confirm=1),
                dict(id="old"),
                dict(token="old"),
                dict(share="other"),
                dict(version="old"),
            ]:
                with self.assertRaises(Problem):
                    editor.dispatch("/groups/access", dict(request, **change))
            for key, value in [
                ("status", "离线"),
                ("status", "待核对"),
                ("reason", "系统入口"),
            ]:
                with patch.dict(row, {key: value}), self.assertRaises(Problem):
                    editor.check_access(request)
            with patch.dict(doc["groups"], pending=True), self.assertRaises(Problem):
                editor.check_access(request)
            run.assert_not_called()
            self.assertTrue(
                editor.check_access(dict(request, path="/tmp/ignored"))["readable"]
            )
            run.assert_called_once_with("checkAccess", path=row["path"])

    def test_access_during_external_edit_is_discarded(self):
        req = dict(
            id="abc", token="selected", share="share", version="one", confirm=True
        )
        doc = dict(
            rows=[
                dict(
                    self.row,
                    status="已挂载",
                    path="/Volumes/Media/Album",
                    share="share",
                )
            ],
            groups=dict(token="selected", pending=False),
        )
        with (
            patch.object(
                editor,
                "current",
                side_effect=[
                    doc,
                    dict(doc, groups=dict(token="changed", pending=False)),
                ],
            ),
            patch.object(editor, "run", return_value={"readable": True}),
            self.assertRaises(Problem),
        ):
            editor.check_access(req)
        self.assertFalse(editor.picker_lock.locked())

    def test_default_labels_group_shares_by_host_and_respect_aliases(self):
        marks = {
            "docs": ("/Volumes/Docs", "smb://studio.local/Docs"),
            "media": ("/Volumes/Media", "smb://studio.local/Media"),
            "a": ("/Volumes/Backup", "smb://192.0.2.11/Backup"),
            "b": ("/Volumes/Books", "smb://192.0.2.11/Books"),
        }
        self.replace("bookmark_meta", lambda key: marks[key])
        raw = [dict(data=key) for key in marks]
        labels = editor.source_labels(raw)
        studio = editor.alias_for(marks["docs"][1])
        numeric = editor.alias_for(marks["b"][1])
        self.assertEqual(labels[studio], "studio")
        self.assertEqual(labels[numeric], "网络主机 " + numeric[:6])
        self.assertEqual(len(labels), 2)
        self.replace("source_config", lambda: {studio: "Studio NAS"})
        self.assertEqual(editor.source_labels(raw)[studio], "Studio NAS")
        self.assertFalse((editor.ROOT / "sources.json").exists())

    def test_webdav_default_port(self):
        self.assertEqual(
            editor.identify(
                "https://storage.invalid/Data/",
                "Data",
                {"Data": ("webdav", "https://storage.invalid:443/Data")},
            ),
            "已挂载",
        )

    def test_auto_is_opt_in_and_backs_off_per_host(self):
        with patch.object(
            editor,
            "volume_run",
            side_effect=lambda *args: dict(outcome="failed", defer=True),
        ) as run:
            self.assertEqual(self.action("auto")["outcome"], "skipped")
            editor.volume_action(dict(action="global", enabled=True))
            self.assertEqual(self.action("auto")["outcome"], "failed")
            self.assertEqual(self.action("auto")["outcome"], "skipped")
            self.url = "smb://member@storage.invalid/Other"
            self.row["volume"] = "Other"
            self.assertEqual(self.action("auto")["outcome"], "skipped")
            self.assertEqual(run.call_count, 1)
            self.assertEqual(editor.pending, set())

    def test_unmount_confirmation_and_pause(self):
        self.table[self.vol] = ("smbfs", self.url)
        self.row["status"] = "已挂载"
        with patch.object(
            editor, "volume_run", return_value=dict(outcome="done")
        ) as run:
            with self.assertRaises(Problem):
                self.action("unmount")
            run.assert_not_called()
            self.assertEqual(self.action("unmount", confirm=True)["outcome"], "done")
            run.assert_called_once_with(self.url, self.vol, True)
            self.assertEqual(len(editor.preferences()["skip"]), 1)

    def test_skip_on_conflict_or_stale_stamp(self):
        self.table[self.vol] = ("apfs", "/dev/example")
        with patch.object(editor, "volume_run") as run:
            with self.assertRaises(Problem):
                self.action("mount")
            with self.assertRaises(Problem):
                editor.volume_action(
                    dict(action="unmount", confirm=True, key="x", stamp="stale")
                )
            run.assert_not_called()

    def test_timeout_is_bounded(self):
        with patch.object(
            editor.subprocess, "run", side_effect=subprocess.TimeoutExpired("helper", 8)
        ) as run:
            r = editor.volume_run(self.url, self.vol, False)
            self.assertTrue(r["defer"])
            self.assertEqual(run.call_args.kwargs["timeout"], 8)
            self.assertNotIn(self.url, str(run.call_args.args))

    def test_reject_unusable_targets(self):
        for url in (
            "smb://host.invalid/",
            "file:///Volumes/Media",
            "ssh://host.invalid/a",
            "smb://host.invalid/path?query",
            "smb://host.invalid/path#fragment",
            "https://host.invalid/%00",
        ):
            self.url = url
            self.assertEqual(editor.share_url(self.raw[0], self.vol), "")
