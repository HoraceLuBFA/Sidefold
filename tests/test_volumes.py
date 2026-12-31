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
