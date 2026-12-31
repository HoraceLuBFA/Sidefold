"""Build read-only source suggestions. A saved title is always a hard boundary."""

import re
from itertools import groupby
from operator import itemgetter

from .groups import LOOSE, MAX_GROUPS, UNASSIGNED, validate_entries
from .storage import Problem, fingerprint, norm


def unique_name(label, reserved):
    name = re.sub(r"[/\\:\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]+", " ", norm(label))
    name = " ".join(name.split()).lstrip(". ").strip() or "待核对"
    # Leave room for the template and an occurrence suffix on disk.
    name = name.encode()[:120].decode("utf-8", "ignore")[:48].rstrip()
    candidate = name
    n = 1
    while candidate.casefold() in reserved:
        n += 1
        candidate = f"{name} ({n})"
    reserved.add(candidate.casefold())
    return candidate


def propose(view, rows, combine=False):
    """Rows are regular favorites in Finder order, with local-only source IDs."""
    if not rows:
        raise Problem("请先在访达添加收藏。")
    if view["pending"] or any(i["kind"] != "content" for i in view["issues"]):
        raise Problem("请先核对现有分组并完成修复。")
    existing = view["items"]
    reserved = {UNASSIGNED.casefold(), *(g["name"].casefold() for g in existing)}
    used = {g["key"] for g in existing}
    groups = []
    members = {LOOSE: []}
    ids = [r["id"] for r in rows]
    offset = repeats = 0
    for old in [None, *existing]:
        count = old["count"] if old else view["loose"]
        block = rows[offset : offset + count]
        seen = {}
        if old and not block:
            groups.append(
                dict(key=old["key"], name=old["name"], ranges=[], start=offset)
            )
            members[old["key"]] = []
        for source, run in groupby(block, itemgetter("source")):
            chunk = list(run)
            if source in seen:
                repeats += 1
            if combine and source in seen:
                group = seen[source]
            else:
                if len(groups) >= MAX_GROUPS:
                    raise Problem(f"建议超过 {MAX_GROUPS} 组，请手动选择起点。")
                if old and not seen:
                    key, name = old["key"], old["name"]
                else:
                    n = len(groups)
                    key = f"@source{n}"
                    while key in used:
                        n += 1
                        key = f"@source{n}"
                    used.add(key)
                    name = unique_name(chunk[0]["label"], reserved)
                group = dict(key=key, name=name, ranges=[], start=offset)
                groups.append(group)
                seen[source] = group
                members[key] = []
            group["ranges"].append([offset + 1, offset + len(chunk)])
            members[group["key"]].extend(r["id"] for r in chunk)
            offset += len(chunk)
    if offset != len(ids) or len(set(ids)) != len(ids):
        raise Problem("收藏清单已变化，请刷新后重试。")
    draft = {k: view[k] for k in ("root", "pattern", "token")}
    draft["items"] = [dict(key=g["key"], name=g["name"]) for g in groups]
    validate_entries(draft["items"], draft["pattern"])
    if combine:
        if not repeats:
            raise Problem("每个来源已经连续排列。")
        draft["combineSources"] = fingerprint([view["token"], groups, members])
    else:
        positions = ids + ["@end"]
        draft["starts"] = {g["key"]: positions[g["start"]] for g in groups}
    for g in groups:
        g["count"] = len(members[g["key"]])
        del g["start"]
    return dict(draft=draft, sections=groups, repeats=repeats), members
