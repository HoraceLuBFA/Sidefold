"""Offline source identity, stable boundaries and folder-name safety."""

import unittest

from sidefold.editor import HOME, source_identity
from sidefold.groups import MAX_GROUPS, place_dividers
from sidefold.storage import Problem
from sidefold.suggestions import propose


def fixture(sequence):
    rows = [dict(id=str(i), source=s, label=s) for i, s in enumerate(sequence)]
    view = dict(
        token="t",
        root="/Example",
        pattern="{name}",
        items=[],
        pending=False,
        issues=[],
        loose=len(rows),
    )
    return view, rows


class Suggestions(unittest.TestCase):
    def test_host_identity_ignores_share_user_and_display_alias(self):
        row = dict(device="Work", volume="Media")
        a = source_identity(row, "smb://one@studio.invalid/Media")
        b = source_identity(row, "smb://two@STUDIO.invalid/Projects")
        c = source_identity(row, "smb://two@other.invalid/Projects")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertNotEqual(a, source_identity(row, ""))
        self.assertNotIn("studio.invalid", str(a))

    def test_local_cloud_and_external_are_separate(self):
        def identity(path):
            return source_identity(
                dict(device="Local", volume="", path=str(HOME / path)), ""
            )[0]

        self.assertEqual(identity("Movies"), identity("Documents"))
        self.assertEqual(
            identity("Library/CloudStorage/Example-a/A"),
            identity("Library/CloudStorage/Example-a/B"),
        )
        self.assertEqual(
            len(
                {
                    identity(x)
                    for x in (
                        "Library/CloudStorage/Example-a",
                        "Library/CloudStorage/Example-b",
                        "Library/Mobile Documents/com~apple~CloudDocs",
                        "Desktop",
                    )
                }
            ),
            4,
        )

    def test_preserve_empty_and_explicit_groups_and_loose_prefix(self):
        view, rows = fixture("AAABAAB")
        view.update(
            loose=1,
            items=[
                dict(key="@source0", name="A", count=0),
                dict(key="@keep", name="Projects", count=4),
                dict(key="@next", name="Research", count=2),
                dict(key="@tail", name="Later", count=0),
            ],
        )
        regular = [r["id"] for r in rows]
        result, members = propose(view, rows)
        d = result["draft"]
        state = dict(
            order=regular,
            versions=dict.fromkeys(regular),
            config=dict(groups=view["items"]),
        )
        self.assertEqual(place_dividers(state, d["items"], d["starts"]), members)
        self.assertEqual(d["starts"]["@tail"], "@end")
        self.assertEqual(members["@source0"], [])
        self.assertEqual(members["@keep"], ["1", "2"])
        self.assertEqual(members["@next"], ["5"])
        merged, buckets = propose(view, rows, True)
        self.assertEqual(buckets["@keep"], ["1", "2", "4"])
        self.assertEqual(buckets["@next"], ["5"])
        self.assertEqual(merged["repeats"], 1)
        self.assertEqual(sorted(sum(buckets.values(), [])), regular)

    def test_reject_unready_and_oversized_layouts(self):
        for seq in ("", "AB" * (MAX_GROUPS // 2 + 1)):
            with self.assertRaises(Problem):
                propose(*fixture(seq))
        view, rows = fixture("AB")
        with self.assertRaises(Problem):
            propose(view, rows, True)
        with self.assertRaises(Problem):
            propose(dict(view, pending=True), rows)
        with self.assertRaises(Problem):
            propose(dict(view, issues=[dict(kind="missing")]), rows)

    def test_sanitize_labels_without_merging_homonyms(self):
        view, rows = fixture("ABCDEF")
        for row, label in zip(
            rows, ["..", "Work", "work", "a:b/c", "未分组", "卷" * 75]
        ):
            row["label"] = label
        r, _ = propose(view, rows)
        names = [s["name"] for s in r["sections"]]
        self.assertEqual(
            names[:5], ["待核对", "Work", "work (2)", "a b c", "未分组 (2)"]
        )
        self.assertLessEqual(len(names[-1].encode()), 120)
