"""Sidefold's group model.

A group is one *owned* empty folder plus the consecutive favorites after
its header. A regular item is never removed by a group operation. Projection
and preview are read-only. Mutations are serialized by the editor.
"""

import os
import re
import stat
import time
import uuid
from pathlib import Path

from .storage import (
    MoveRefused,
    Problem,
    SnapshotChanged,
    atomic,
    digest,
    fingerprint,
    norm,
    read,
)

DEFAULT = "━━ {name} ━━"
STYLES = [
    ("横线", DEFAULT),
    ("细线", "── {name} ──"),
    ("方括号", "【{name}】"),
    ("菱形", "◆  {name}"),
    ("圆点", "●  {name}"),
    ("序号", "{n}  {name}"),
    ("短划", "▍ {name}"),
    ("极简", "{name}"),
]
LOOSE = "@loose"
UNASSIGNED = "未分组"
MAX_GROUPS = 100


def clean(value, limit, desc):
    if not isinstance(value, str):
        raise Problem(f"请填写{desc}。")
    s = norm(value.strip())
    if not s or len(s) > limit or s.startswith(".") or s in (".", ".."):
        raise Problem(f"{desc}请用 1 至 {limit} 个字符，首字符请避开句点。")
    if any(
        c in "/:\\"
        or ord(c) < 32
        or ord(c) == 127
        or c in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
        for c in s
    ):
        raise Problem(f"{desc}中含有路径分隔符或控制字符。")
    return s


def canonical_style(pattern):
    style = clean(pattern, 80, "样式")
    rest = style.replace("{name}", "").replace("{n}", "")
    if (
        style.count("{name}") != 1
        or style.count("{n}") > 1
        or "{" in rest
        or "}" in rest
    ):
        raise Problem("样式需要一个 {name}，可另加一个 {n} 作为序号。")
    return style


def filename(pattern, name, position):
    text = pattern.replace("{n}", f"{position:02d}").replace("{name}", name)
    if len(text.encode("utf-8")) > 245:
        raise Problem("分隔符文件夹的名称过长，请缩短组名或样式。")
    return clean(text, 160, "分隔符")


def validate_entries(entries, pattern):
    if not isinstance(entries, list) or len(entries) > MAX_GROUPS:
        raise Problem(f"最多支持 {MAX_GROUPS} 个分组。")
    names, keys, files = {UNASSIGNED.casefold()}, set(), set()
    result = []
    for i, row in enumerate(entries, 1):
        if not isinstance(row, dict):
            raise Problem("分组格式有误。")
        name = clean(row.get("name"), 64, "组名")
        key = row.get("key")
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"@[a-zA-Z0-9_-]{1,64}", key)
            or key == LOOSE
            or key in keys
        ):
            raise Problem("请重新选择要修改的分组。")
        file = filename(pattern, name, i)
        if name.casefold() in names or file.casefold() in files:
            raise Problem("请使用不同的分组名称，并保留系统的“未分组”名称。")
        keys.add(key)
        names.add(name.casefold())
        files.add(file.casefold())
        result.append(dict(key=key, name=name, file=file))
    return result


def folder_identity(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise Problem(f"请核对“{path.name}”，需要本人拥有的实际文件夹。")
    return [info.st_dev, info.st_ino]


def empty(path):
    with os.scandir(path) as listing:
        return next(listing, None) is None


def harmless_cleanup(path, identity):
    """Never follow links or recursively remove a directory. rmdir rejects contents."""
    try:
        if identity and folder_identity(path) == identity:
            path.rmdir()
            return True
        return not os.path.lexists(path)
    except (Problem, OSError):
        return False


def respell(source, dest, identity):
    """A case-only rename on a case-insensitive volume must still address one folder."""
    if (
        source.parent != dest.parent
        or any(folder_identity(p) != identity for p in (source, dest))
        or not empty(source)
    ):
        raise Problem("更名涉及的目录已变化，请核对内容。")
    source.rename(dest)
    if folder_identity(dest) != identity or not any(
        norm(p.name) == norm(dest.name) for p in dest.parent.iterdir()
    ):
        raise Problem("请核对分隔符名称的大小写。")


def paths(cfg):
    return {item["key"]: Path(cfg["root"]) / item["file"] for item in cfg["groups"]}


def remap_history(stack, old, new, version=None):
    """An undo-insert gives the re-created bookmark a fresh Finder UUID."""
    if old == new:
        return
    for rec in stack:
        for field in ("id", "prev", "next", "placed", "placedNext", "header"):
            if rec.get(field) == old:
                rec[field] = new
        if rec.get("op") != "groups":
            continue
        for side in ("prior", "result"):
            state = rec[side]
            state["order"] = [new if uid == old else uid for uid in state["order"]]
            if old in state["versions"]:
                previous = state["versions"].pop(old)
                state["versions"][new] = version or previous
            for item in state["config"]["groups"]:
                if item.get("id") == old:
                    item["id"] = new


def logical(state):
    cfg = state["config"]
    return (
        state["order"],
        state["versions"],
        cfg["root"],
        cfg["pattern"],
        cfg["ready"],
        {g["key"]: (g["name"], g["file"]) for g in cfg["groups"]},
    )


def stable_subset(order, target, pinned, preferred=()):
    """Lexicographic LCS: all fixed rows, then risky rows, then total length."""
    index = {k: i for i, k in enumerate(target)}
    scores = []
    parents = []
    for i, item in enumerate(order):
        candidates = (j for j in range(i) if index[order[j]] < index[item])
        j = max(candidates, key=scores.__getitem__, default=-1)
        parents.append(j)
        fixed, risky, size = scores[j] if j >= 0 else (0, 0, 0)
        scores.append((fixed + (item in pinned), risky + (item in preferred), size + 1))
    result = set()
    j = max(range(len(scores)), key=scores.__getitem__, default=-1)
    while j >= 0:
        result.add(order[j])
        j = parents[j]
    return result


def move_risk(path):
    """Hints only. Never resolve a bookmark or probe a potentially offline share."""
    if path.startswith("/Volumes/"):
        return "外部卷"
    home = Path.home()
    if any(
        home / name in Path(path).parents
        for name in ("Desktop", "Documents", "Downloads")
    ):
        return "本机受保护目录"
    return ""


def fixed_rows(raw):
    return {r["id"] for r in raw if r.get("special") or r.get("pinned")}


def row_flags(raw):
    return {r["id"]: (r.get("hidden"), r.get("special"), r.get("pinned")) for r in raw}


def flags_changed(before, after):
    # A group edit may legitimately insert or retire titles.
    old, new = row_flags(before), row_flags(after)
    return any(old[k] != new[k] for k in old.keys() & new.keys())


def same_relative_order(order, target, keys):
    return [k for k in order if k in keys] == [k for k in target if k in keys]


def keep_favorites(order, target, regular, fixed, risks):
    """Choose the same stable favorites in preview and execution, independent of titles."""
    a = [k for k in order if k in regular]
    b = [k for k in target if k in regular]
    if a == b:
        return set(a)
    return stable_subset(a, b, fixed, risks)


def group_drag_plan(state, desired, raw):
    """Describe a single whole-group drag only when it reproduces the entire layout."""
    old = split_order(state["order"])
    new = split_order(desired["order"])
    if (
        old != new
        or paths(state["config"]) != paths(desired["config"])
        or state["config"]["pattern"] != desired["config"]["pattern"]
    ):
        return dict(manual="")
    hidden = {r["id"] for r in raw if r.get("hidden")}
    fixed = fixed_rows(raw) | hidden
    titles = {g["key"]: g["file"] for g in state["config"]["groups"]}
    if any(g["id"] in hidden for g in state["config"]["groups"]):
        return dict(manual="")
    ids = {g["key"]: g["id"] for g in state["config"]["groups"]}
    a, b = list(old)[1:], list(new)[1:]
    for key in sorted(a, key=lambda k: len(old[k])):
        if not old[key] or fixed.intersection(old[key]):
            continue
        if [k for k in a if k != key] != [k for k in b if k != key]:
            continue
        i = b.index(key) + 1
        dest = f"“{titles[b[i]]}”上方" if i < len(b) else "个人收藏末尾"
        # A second path keeps every title in place during the Finder drags.
        # Bind the follow-up preview to precisely that intermediate snapshot.
        drag = old[key]
        moving = set(drag)
        interim = [k for k in state["order"] if k not in moving]
        anchor = b[i] if i < len(b) else None
        pos = interim.index(anchor) if anchor else len(interim)
        interim[pos:pos] = drag
        starts = {}
        first = "@end"
        for uid in reversed(desired["order"]):
            if uid in ids:
                starts[uid] = first
            else:
                first = uid
        cfg = desired["config"]
        followup = dict(
            token=fingerprint(dict(state, order=interim)),
            root=cfg["root"],
            pattern=cfg["pattern"],
            items=[dict(key=g["key"], name=g["name"]) for g in cfg["groups"]],
            starts=starts,
        )
        return dict(
            manual=f"在访达侧边栏，先把“{titles[key]}”拖到{dest}，再按原顺序将组内 {len(drag)} 条收藏逐一拖到{dest}。完成后刷新核对。",
            order=[ids.get(k, k) for k in desired["order"]],
            assisted=dict(
                drag=drag,
                before=ids.get(anchor, "@end"),
                guide=f"保留所有标题原位。在访达侧边栏，按原顺序将“{titles[key]}”下的 {len(drag)} 条收藏逐一拖到{dest}。在行间插入线出现时松手。",
                draft=followup,
            ),
        )
    return dict(manual="")


def split_order(order):
    buckets = {LOOSE: []}
    key = LOOSE
    for uid in order:
        if uid.startswith("@"):
            key = uid
            buckets[key] = []
        else:
            buckets[key].append(uid)
    return buckets


def place_dividers(state, entries, starts):
    """Cut the current sequence into runs without reordering any favorites."""
    keys = [entry["key"] for entry in entries]
    if not isinstance(starts, dict) or set(starts) != set(keys):
        raise Problem("请为每个分组选择起始收藏。")
    if any(g["key"] not in starts for g in state["config"]["groups"]):
        raise Problem("请先单独处理需要移除的标题，再按原顺序分组。")
    regular = [uid for uid in state["order"] if uid in state["versions"]]
    positions = {uid: i for i, uid in enumerate(regular)}
    positions["@end"] = len(regular)
    buckets = {}
    previous, cursor = LOOSE, 0
    for key in keys:
        uid = starts[key]
        if not isinstance(uid, str) or uid not in positions:
            raise Problem("请从当前普通收藏中选择起始项，或选择列表末尾。")
        index = positions[uid]
        if index < cursor:
            raise Problem("各组起始收藏应按访达中的先后顺序排列。")
        buckets[previous] = regular[cursor:index]
        previous, cursor = key, index
    buckets[previous] = regular[cursor:]
    return buckets


class Groups:
    def __init__(
        self,
        data,
        run,
        target,
        default_root=None,
        *,
        native=False,
        suggest=None,
        identity=None,
    ):
        self.data = data
        self.cfg = data / "groups.json"
        self.journal = data / "group-recovery.json"
        self.history = data / "undo.json"
        self.default_root = default_root or Path.home() / "Sidefold Dividers"
        self.run = run
        self.target = target
        self.identity = identity or target
        self.native = native
        self.suggest = suggest

    def root(self, value, existing=False):
        if (
            not isinstance(value, str)
            or len(value) > 4096
            or any(ord(c) < 32 for c in value)
        ):
            raise Problem("请选择本机的分隔符目录。")
        path = Path(
            value.replace("~/", str(Path.home()) + "/", 1)
            if value.startswith("~/")
            else value
        )
        if (
            os.environ.get("SIDEFOLD_DEMO") == "1"
            and self.data.parent not in path.parents
        ):
            raise Problem("演示模式仅使用临时工作目录。")
        if not path.is_absolute() or ".." in path.parts or value.startswith("//"):
            raise Problem("请填写本机完整路径，或使用 ~/ 开头的路径。")
        if (
            len(path.parts) < 3
            or path in (Path.home(), self.data)
            or self.data in path.parents
        ):
            raise Problem("请为分隔符单独指定一个目录。")
        if path.parts[1] in ("Volumes", "net", "Network", "System", "dev"):
            raise Problem("请将分隔符放在本机磁盘上，便于离线使用。")
        if path.is_symlink() or path.resolve() != path:
            raise Problem("请选择实际目录，避开符号链接。")
        if not path.parent.is_dir():
            raise Problem("请先创建上级目录，或点“选择文件夹”。")
        identity = folder_identity(path)
        if existing and not identity:
            raise Problem("分隔符目录已移动，请先检查原目录。")
        if not os.access(path if identity else path.parent, os.W_OK | os.X_OK):
            raise Problem("请选用当前用户可写的本机目录。")
        return path

    def load(self):
        obj = read(self.cfg)
        if obj is None:
            return dict(
                schema=1,
                root=str(self.default_root),
                pattern=DEFAULT,
                groups=[],
                ready=False,
            )
        try:
            if obj["schema"] != 1 or not isinstance(obj["groups"], list):
                raise ValueError
            canonical_style(obj["pattern"])
            if not Path(obj["root"]).is_absolute():
                raise ValueError
            validate_entries(obj["groups"], obj["pattern"])
            seen = set()
            for item in obj["groups"]:
                if (
                    clean(item["file"], 160, "文件夹") != item["file"]
                    or item["id"] in seen
                ):
                    raise ValueError
                seen.add(item["id"])
            return obj
        except (KeyError, ValueError, TypeError) as exc:
            raise Problem("分组配置格式有误，请从本地备份恢复。") from exc

    def capture(self, raw, cfg=None):
        cfg = cfg if cfg is not None else self.load()
        map_id = {g["id"]: g["key"] for g in cfg["groups"]}
        return dict(
            config=cfg,
            # Bind review to visibility and system status without changing
            # logical equality for pre-existing undo records.
            flags=fingerprint(row_flags(raw)),
            titleVersions=fingerprint(
                {r["id"]: digest(r["data"]) for r in raw if r["id"] in map_id}
            ),
            order=[map_id.get(r["id"], r["id"]) for r in raw],
            versions={r["id"]: digest(r["data"]) for r in raw if r["id"] not in map_id},
        )

    def inspect(self, raw, cfg=None):
        cfg = cfg if cfg is not None else self.load()
        by_id = {x["id"]: x for x in raw}
        expected = paths(cfg)
        issues = []
        if cfg["groups"]:
            try:
                root = self.root(cfg["root"])
                if cfg.get("rootIdentity") and folder_identity(root) not in (
                    None,
                    cfg["rootIdentity"],
                ):
                    raise Problem("原分隔符目录已被替换，请先检查目录。")
            except (Problem, OSError) as e:
                return [dict(reason=str(e), kind="conflict", key="")]
        for item in cfg["groups"]:
            key = item["key"]
            row = by_id.get(item["id"])
            dest = expected[key]

            def issue(kind, message):
                issues.append(
                    dict(kind=kind, key=key, reason=item["name"] + " · " + message)
                )

            if row is None:
                issue("missing", "边栏标题缺失")
            elif self.target(row["data"]) != norm(str(dest)):
                issue("conflict", "标题书签已改指其他路径")
            try:
                identity = folder_identity(dest)
                if not identity:
                    issue("missing", "分隔符目录缺失")
                elif identity != item["identity"]:
                    issue("conflict", "同名目录已被替换")
                elif not empty(dest):
                    issue("content", "目录有内容，保留原目录")
            except (Problem, OSError):
                issue("conflict", "目录权限或类型已变化")
        return issues

    def view(self, raw, cfg=None):
        cfg = cfg if cfg is not None else self.load()
        state = self.capture(raw, cfg)
        items = {i["key"]: i for i in cfg["groups"]}
        buckets = split_order(state["order"])
        result = [
            {
                **{k: items[key][k] for k in ("name", "key", "id", "file")},
                "count": len(members),
            }
            for key, members in buckets.items()
            if key != LOOSE
        ]
        return dict(
            root=cfg["root"],
            pattern=cfg["pattern"],
            ready=cfg["ready"],
            items=result,
            loose=len(buckets[LOOSE]),
            issues=self.inspect(raw, cfg),
            pending=self.journal.exists(),
            styles=STYLES,
            token=fingerprint(state),
            limit=MAX_GROUPS,
        )

    def discover(self, raw, q):
        """Recognize explicitly selected, already favorited dividers on first setup."""
        prior = self.capture(raw)
        if (
            self.journal.exists()
            or prior["config"]["ready"]
            or prior["config"]["groups"]
        ):
            raise Problem("仅可在首次设置时关联已有的分隔符。")
        if q.get("token") != fingerprint(prior):
            raise Problem("访达已变化，请重新打开设置。")
        root = self.root(q.get("root"), existing=True)
        pattern = canonical_style(q.get("pattern"))
        expression = re.compile(
            re.escape(pattern)
            .replace(re.escape("{name}"), r"(?P<name>.+?)")
            .replace(re.escape("{n}"), r"[0-9]{2,3}")
        )
        selected = []
        for r in raw:
            path = Path(self.target(r["data"]))
            if r.get("special") or norm(str(path.parent)) != norm(str(root)):
                continue
            match = expression.fullmatch(norm(path.name))
            if not match:
                continue
            identity = folder_identity(path)
            if not identity or not empty(path):
                raise Problem(f"请检查“{path.name}”，关联需要已存在的空文件夹。")
            selected.append(
                dict(
                    key="@" + digest(r["id"])[:32],
                    name=match.group("name"),
                    file=norm(path.name),
                    id=r["id"],
                    identity=identity,
                )
            )
        if not selected:
            raise Problem("所选目录下没有与当前样式匹配的访达标题，请核对目录和样式。")
        checked = validate_entries(selected, pattern)
        if any(a["file"] != b["file"] for a, b in zip(checked, selected)):
            raise Problem("标题名称或编号与当前样式有差异，请先核对访达顺序。")
        cfg = dict(
            schema=1,
            root=str(root),
            rootIdentity=folder_identity(root),
            pattern=pattern,
            ready=True,
            groups=selected,
        )
        state = self.capture(raw, cfg)
        self.anchors(cfg, state["order"])
        result = self.view(raw, cfg)
        return (
            prior,
            state,
            dict(
                root=str(root),
                items=result["items"],
                loose=result["loose"],
                count=len(state["versions"]),
                token=fingerprint([prior, state]),
            ),
        )

    def adopt(self, raw, q):
        prior, result, preview = self.discover(raw, q)
        if q.get("confirm") != preview["token"]:
            raise Problem("请先核对将要关联的标题。")
        stack = read(self.history, [])
        record = dict(
            op="groups",
            id=uuid.uuid4().hex,
            metadataOnly=True,
            prior=prior,
            result=result,
        )
        self._metadata(prior, result, stack, stack + [record])
        return []

    def _metadata(self, prior, result, before, after):
        tx = dict(metadataOnly=True, old=prior, stack=before)
        atomic(self.journal, tx)
        self._finish(tx, result, after)

    @staticmethod
    def anchors(cfg, order):
        """Record actual successors for repairing missing headers after item edits."""
        successors = dict(zip(order, order[1:] + [None]))
        for group in cfg["groups"]:
            group["next"] = successors[group["key"]]
        cfg["groups"].sort(key=lambda g: order.index(g["key"]))

    def remember_order(self, raw):
        cfg = self.load()
        if not cfg["groups"] or self.journal.exists():
            return
        order = self.capture(raw, cfg)["order"]
        if any(g["key"] not in order for g in cfg["groups"]):
            return
        token = fingerprint(cfg)
        self.anchors(cfg, order)
        if token != fingerprint(cfg):
            atomic(self.cfg, cfg)

    def plan(self, raw, q):
        """Translate user intent to a complete order. Ordinary favorites can never vanish."""
        state = self.capture(raw)
        cfg = state["config"]
        if self.journal.exists():
            raise Problem("上次提交尚待恢复，请先完成恢复。")
        if q.get("token") != fingerprint(state):
            raise Problem("边栏已变化，请重新载入分组。")
        if any(i["kind"] != "content" for i in self.inspect(raw, cfg)):
            raise Problem("分隔符需要核对，请先修复缺失项或恢复原目录。")
        root = self.root(q.get("root"))
        pattern = canonical_style(q.get("pattern"))
        entries = validate_entries(q.get("items"), pattern)
        older = {g["key"]: g for g in cfg["groups"]}
        newer = {g["key"]: g for g in entries}
        before = split_order(state["order"])
        after = {key: list(before.get(key, [])) for key in [LOOSE, *newer]}
        routes = q.get("routes", {})
        if not isinstance(routes, dict):
            raise Problem("请核对收藏去向。")
        assign = q.get("loose", LOOSE)
        if assign not in after:
            raise Problem("请选择现有收藏的去向。")
        if "combineSources" in q:
            if "starts" in q or routes or assign != LOOSE or not self.suggest:
                raise Problem("归并来源时请单独使用归并建议。")
            proposal, after = self.suggest(raw, True)
            suggested = proposal["draft"]
            if (
                q["combineSources"] != suggested["combineSources"]
                or list(newer) != [g["key"] for g in suggested["items"]]
                or not set(older).issubset(newer)
            ):
                raise Problem("来源建议已变化，请重新获取并检查。")
        elif "starts" in q:
            if routes or assign != LOOSE:
                raise Problem("按原顺序分组时，请只指定起始收藏。")
            after = place_dividers(state, entries, q["starts"])
        elif assign != LOOSE:
            after[assign] = after[LOOSE] + after[assign]
            after[LOOSE] = []
        removed = []
        for key, group in before.items():
            if key in after:
                continue
            dest = routes.get(key, LOOSE if not group else None)
            if dest not in after:
                raise Problem("请指定“" + older[key]["name"] + "”中收藏的去向。")
            after[dest].extend(group)
            removed.append(
                dict(
                    name=older[key]["name"],
                    count=len(group),
                    into=UNASSIGNED if dest == LOOSE else newer[dest]["name"],
                )
            )
        order = list(after[LOOSE])
        for g in entries:
            key = g["key"]
            order.extend([key, *after[key]])
        desired = dict(
            config=dict(
                schema=1, root=str(root), pattern=pattern, groups=entries, ready=True
            ),
            order=order,
            versions=state["versions"],
        )
        if logical(desired) == logical(state):
            raise Problem("当前设置与访达一致。")
        audit = self.audit(state, desired, raw)
        if not same_relative_order(state["order"], order, state["versions"]):
            fixed = fixed_rows(raw)
            risks = self._risks(raw, state["versions"])
            keep = keep_favorites(
                state["order"], order, state["versions"], fixed, risks
            )
            audit["movePlan"] = dict(
                count=len(state["versions"]) - len(keep),
                risks=[
                    dict(group=g["name"], reason=risks[uid], id=uid)
                    for g in [dict(key=LOOSE, name=UNASSIGNED), *entries]
                    for uid in after[g["key"]]
                    if uid in risks and uid not in keep
                ],
                **group_drag_plan(state, desired, raw),
            )
        preview = dict(
            items=[
                dict(name=g["name"], file=g["file"], count=len(after[g["key"]]))
                for g in entries
            ],
            root=str(root),
            removed=removed,
            loose=len(after[LOOSE]),
            added=len(set(newer) - set(older)),
            renamed=sum(
                g["key"] in older and g["name"] != older[g["key"]]["name"]
                for g in entries
            ),
            create=audit["create"],
            respell=audit["respell"],
            retire=audit["retire"],
            keep=audit["keep"],
            count=len(state["versions"]),
            token=fingerprint([state, desired, audit]),
        )
        if "movePlan" in audit:
            preview["movePlan"] = audit["movePlan"]
        if "starts" in q:
            preview["starts"] = q["starts"]
            # Bind the explicit placement mode as well as the resulting layout.
            preview["token"] = fingerprint([preview["token"], q["starts"]])
        if "combineSources" in q:
            preview["combineSources"] = q["combineSources"]
            preview["sections"] = proposal["sections"]
            preview["token"] = fingerprint([preview["token"], q["combineSources"]])
        return state, desired, preview

    def _risks(self, raw, regular):
        return {
            row["id"]: risk
            for row in raw
            if row["id"] in regular and (risk := move_risk(self.target(row["data"])))
        }

    def audit(self, state, desired, raw, recovering=False):
        old = state["config"]
        new = desired["config"]
        root = self.root(new["root"])
        old_paths = paths(old)
        old_folders = {norm(str(old_paths[g["key"]])): g for g in old["groups"]}
        if not same_relative_order(state["order"], desired["order"], fixed_rows(raw)):
            raise Problem("请保持访达系统入口之间的相对顺序。")
        if any(p == root or p in root.parents for p in old_paths.values()):
            raise Problem("分隔符的总目录应位于各分组文件夹之外。")
        if len(new["groups"]) > MAX_GROUPS:
            raise Problem("分组数量超过上限。")
        regular = {
            norm(self.target(r["data"])) for r in raw if r["id"] in state["versions"]
        }
        create = []
        retire = []
        keep = []
        reuse = {}
        respellings = {}
        next_paths = paths(new)
        names = set()
        for dest in next_paths.values():
            name = norm(str(dest))
            if name in regular:
                raise Problem("目标文件夹已有普通收藏，请另选名称。")
            if name.casefold() in names:
                raise Problem("样式生成了同名目录。")
            names.add(name.casefold())
            identity = folder_identity(dest)
            if identity:
                if name not in old_folders:
                    # APFS commonly resolves a new spelling to the same inode.
                    match = next(
                        (
                            p
                            for p, g in old_folders.items()
                            if g["identity"] == identity
                            and p.casefold() == name.casefold()
                            and Path(p).parent == dest.parent
                        ),
                        None,
                    )
                    if match and empty(dest):
                        respellings[match] = name
                        reuse[name] = identity
                        continue
                if name not in old_folders or identity != old_folders[name]["identity"]:
                    raise Problem(f"已存在“{dest.name}”，请另选名称或目录。")
                reuse[name] = identity
            else:
                create.append(dest.name)
        for name, item in old_folders.items():
            if name in reuse or name in respellings:
                continue
            p = old_paths[item["key"]]
            if not os.path.lexists(p):
                continue
            if folder_identity(p) != item["identity"]:
                if recovering:
                    continue
                raise Problem("发现已被替换的同名目录，请先核对。")
            (retire if empty(p) else keep).append(p.name)
        return dict(
            create=create,
            retire=retire,
            keep=keep,
            reuse=reuse,
            respell=respellings,
            rootIdentity=folder_identity(root),
        )

    def preview(self, raw, q):
        return self.plan(raw, q)[2]

    def apply(self, raw, q):
        old, new, preview = self.plan(raw, q)
        if not q.get("confirm") or q["confirm"] != preview["token"]:
            raise Problem("请先核对最新预览，再应用分组。")
        return self.commit(raw, old, new, mode="apply")

    def undoable(self, raw, record):
        actual = self.capture(raw)
        result = record["result"]
        return (
            not self.journal.exists()
            and not any(i["kind"] != "content" for i in self.inspect(raw))
            and logical(actual) == logical(result)
            and (
                not record.get("titlesOnly")
                or actual["titleVersions"] == result.get("titleVersions")
            )
        )

    def undo(self, raw, expected):
        stack = read(self.history, [])
        if (
            not stack
            or stack[-1].get("op") != "groups"
            or stack[-1].get("id") != expected
        ):
            raise Problem("撤销历史已更新，请刷新。")
        entry = stack[-1]
        if not self.undoable(raw, entry):
            raise Problem("边栏已变化，请先核对当前收藏。")
        state = self.capture(raw)
        if entry.get("metadataOnly"):
            self._metadata(state, entry["prior"], stack, stack[:-1])
            return []
        self.audit(state, entry["prior"], raw)
        return self.commit(raw, state, entry["prior"], mode="undo")

    def repair(self, raw, token):
        """Recreate missing managed dividers, preserving the relative order of all regular rows."""
        cfg = self.load()
        state = self.capture(raw, cfg)
        if token != fingerprint(state):
            raise Problem("边栏已变化，请刷新后重试。")
        issues = self.inspect(raw, cfg)
        if any(i["kind"] == "conflict" for i in issues):
            raise Problem("请先核实目录或书签冲突。")
        if not any(i["kind"] == "missing" for i in issues):
            raise Problem("目前没有缺失的分隔符。")
        order = list(state["order"])
        items = cfg["groups"]
        for idx in reversed(range(len(items))):
            item = items[idx]
            if item["key"] in order:
                continue
            anchor = item.get("next")
            if anchor not in order:
                anchor = next(
                    (g["key"] for g in items[idx + 1 :] if g["key"] in order), None
                )
            order.insert(order.index(anchor) if anchor else len(order), item["key"])
        desired = dict(config=cfg, order=order, versions=state["versions"])
        self.audit(state, desired, raw)
        return self.commit(raw, state, desired, mode="repair")

    def _prepare(self, transaction, desired, raw):
        """Create new targets first. Existing folders survive until the commit finishes."""
        state = transaction["old"]
        new = desired["config"]
        audit = self.audit(state, desired, raw)
        root = self.root(new["root"])
        if not new["ready"] and not new["groups"]:
            return new
        if not audit["rootIdentity"]:
            root.mkdir(mode=0o700)
            transaction["created"].append([str(root), folder_identity(root)])
            atomic(self.journal, transaction)
        if root.is_symlink():
            raise Problem("总目录发生变化，请核对。")
        root_token = folder_identity(root)
        if audit["rootIdentity"] and audit["rootIdentity"] != root_token:
            raise Problem("总目录已变化。")
        for source, target in audit["respell"].items():
            token = audit["reuse"][target]
            transaction.setdefault("respell", []).append([source, target, token])
            atomic(self.journal, transaction)
            respell(Path(source), Path(target), token)
        groups = []
        for entry in new["groups"]:
            if folder_identity(root) != root_token:
                raise Problem("总目录已变化。")
            path = root / entry["file"]
            token = audit["reuse"].get(norm(str(path)))
            if not token:
                path.mkdir(mode=0o700)
                token = folder_identity(path)
                transaction["created"].append([str(path), token])
                atomic(self.journal, transaction)
            if folder_identity(path) != token:
                raise Problem("分隔符目录已变化。")
            groups.append(
                dict(
                    key=entry["key"],
                    name=entry["name"],
                    file=entry["file"],
                    identity=token,
                )
            )
        return {**new, "groups": groups, "rootIdentity": root_token}

    def _make(self, path):
        result = self.run("make", path=str(path))["data"]
        if self.target(result) != norm(str(path)):
            raise Problem("实际书签路径与预览不一致。")
        return result

    def _sync(self, raw, transaction, desired, undoing=False):
        """Update only headers, then apply a stable permutation of existing UUIDs."""
        state = transaction["old"]
        old = state["config"]
        new = desired["config"]
        before = {g["key"]: g for g in old["groups"]}
        by_key = {g["key"]: g for g in new["groups"]}
        # Recover a just-inserted header even if the process died before recording its UUID.
        acceptable = {k: {norm(str(p))} for k, p in paths(old).items()}
        for k, path in paths(transaction["target"]["config"]).items():
            acceptable.setdefault(k, set()).add(norm(str(path)))
        ids = {g["id"]: g["key"] for g in before.values()}
        ids.update(transaction["inserted"])
        regular = state["versions"]
        if set(regular) != set(desired["versions"]):
            raise Problem("普通收藏清单有变化。")
        order = [r["id"] for r in raw]
        if len(set(order)) != len(order):
            raise Problem("存在重复的收藏标识。")
        data = {r["id"]: r["data"] for r in raw}
        inflight = transaction.get("inserting")
        extra = set(order).difference(inflight["order"]) if inflight else set()
        if (
            inflight
            and undoing
            and len(extra) == 1
            and [uid for uid in order if uid not in extra] == inflight["order"]
            and digest(data[next(iter(extra))]) == inflight["version"]
        ):
            uid = extra.pop()
            ids[uid] = inflight["key"]
            transaction["inserted"][uid] = inflight["key"]
            transaction.pop("inserting", None)
            atomic(self.journal, transaction)
        if any(k not in data or digest(data[k]) != v for k, v in regular.items()):
            raise Problem("普通收藏有变化，请核对后恢复。")
        actual = {}
        for row in raw:
            uid = row["id"]
            if uid in regular:
                continue
            key = ids.get(uid)
            path = self.target(row["data"])
            if not key or path not in acceptable.get(key, ()) or key in actual:
                raise Problem("发现其他窗口新增或更改的收藏，已保留现场。")
            actual[key] = uid
        for key, entry in by_key.items():
            path = Path(new["root"]) / entry["file"]
            uid = actual.get(key)
            if uid and self.target(data[uid]) == norm(str(path)):
                if (
                    undoing
                    and not transaction.get("orderOnly")
                    and key in transaction.get("restoreMarks", {})
                ):
                    original = transaction["restoreMarks"][key]["data"]
                    if original != data[uid]:
                        self.run("update", id=uid, old=data[uid], new=original)
                        data[uid] = original
                elif not undoing and key in transaction.get("repairKeys", []):
                    fresh = self._make(path)
                    self.run("update", id=uid, old=data[uid], new=fresh)
                    data[uid] = fresh
            else:
                saved = (
                    transaction.get("restoreMarks", {}).get(key) if undoing else None
                )
                mark = saved["data"] if saved else self._make(path)
                if uid:
                    self.run("update", id=uid, old=data[uid], new=mark)
                else:
                    transaction["inserting"] = dict(
                        key=key, order=list(order), version=digest(mark)
                    )
                    atomic(self.journal, transaction)
                    uid = self.run(
                        "insert",
                        order=order,
                        index=len(order),
                        data=mark,
                        props=saved["props"] if saved else "",
                    )["id"]
                    if not uid or uid in order:
                        raise Problem("访达返回的分组标识无效。")
                    transaction["inserted"][uid] = key
                    transaction.pop("inserting", None)
                    atomic(self.journal, transaction)
                    # A fresh Finder can insert before its last default favorite.
                    # Only accept displacement of this one newly created item.
                    check = self.run("list")
                    placed = [row["id"] for row in check]
                    if (
                        placed.count(uid) != 1
                        or [k for k in placed if k != uid] != order
                    ):
                        raise Problem("插入标题时其他收藏也发生了变化。")
                    mark = check[placed.index(uid)]["data"]
                    if self.target(mark) != norm(str(path)):
                        raise Problem("新增标题的书签路径有变化。")
                    order = placed
                    actual[key] = uid
                data[uid] = mark
            entry["id"] = uid
        for key, uid in list(actual.items()):
            if key in by_key:
                continue
            self.run("remove", id=uid, old=data[uid], order=order)
            order.remove(uid)
        target = [actual.get(key, key) for key in desired["order"]]
        if len(target) != len(order) or set(order) != set(target):
            raise Problem("分组计划中的收藏数量或位置有变化。")
        if order != target:
            self._reorder(raw, transaction, desired, order, target, data, undoing)
        final = self.run("list")
        if transaction.get("orderOnly") and any(
            r["id"] not in regular and data.get(r["id"]) != r["data"] for r in final
        ):
            raise SnapshotChanged("分隔标题的书签已变化。")
        if [r["id"] for r in final] != target or any(
            (
                digest(r["data"]) != regular[r["id"]]
                if r["id"] in regular
                else self.target(r["data"]) != self.target(data[r["id"]])
            )
            for r in final
        ):
            raise Problem("访达回读与预览有差异，正在恢复。")
        if not undoing:
            self.anchors(new, desired["order"])
        return final

    def _reorder(self, raw, tx, desired, order, target, data, recovering):
        state = tx["old"]
        regular = state["versions"]
        fixed = fixed_rows(raw).intersection(regular)
        if recovering and "moveCandidates" in tx:
            # Reverse only our own moves, including a possibly interrupted last call.
            fixed.update(set(regular).difference(tx["moveCandidates"]))
        if not same_relative_order(order, target, fixed):
            raise Problem("请保持访达系统入口之间的相对顺序。")
        risks = self._risks(raw, regular)
        refused = []
        while order != target:
            # Optimize ordinary rows first. A divider never justifies an extra favorite move.
            stationary = keep_favorites(order, target, regular, fixed, risks)
            keep = stable_subset(order, target, stationary)
            previous = ""
            for uid in target:
                if uid in keep:
                    previous = uid
                    continue
                moved = order.copy()
                moved.remove(uid)
                moved.insert(moved.index(previous) + 1 if previous else 0, uid)
                if uid in regular:
                    # A crash can leave either side of the last move on disk.
                    tx["regularMove"] = [
                        [k for k in seq if k in regular] for seq in (order, moved)
                    ]
                    candidates = tx.setdefault("moveCandidates", [])
                    first_attempt = uid not in candidates
                    if first_attempt:
                        candidates.append(uid)
                    atomic(self.journal, tx)
                try:
                    self.run("move", order=order, id=uid, old=data[uid], after=previous)
                except MoveRefused as exc:
                    # Disown the refused move before a potentially failing read.
                    if uid in regular:
                        if first_attempt:
                            candidates.remove(uid)
                        tx["regularMove"] = tx["regularMove"][:1]
                        atomic(self.journal, tx)
                    # An OSStatus alone says nothing about the actual state of the list.
                    current = self.run("list")
                    if (
                        [r["id"] for r in current] != order
                        or any(r["data"] != data[r["id"]] for r in current)
                        or flags_changed(raw, current)
                    ):
                        tx["externalEdit"] = True
                        atomic(self.journal, tx)
                        raise Problem("移动时收藏发生了变化，请重新核对。") from exc
                    if uid not in regular:
                        raise Problem(
                            f"分隔标题“{Path(self.target(data[uid])).name}”移动失败。{exc}"
                        ) from exc
                    # Each refusal strictly enlarges the fixed set. Never retry that row.
                    fixed.add(uid)
                    refused.append(uid)
                    if not same_relative_order(order, target, fixed):
                        names = self._blocked_labels(state, refused, data)
                        assist = group_drag_plan(state, desired, raw)
                        if (
                            "assisted" in assist
                            and not recovering
                            and tx.get("applying")
                        ):
                            hint = (
                                assist["assisted"]["guide"]
                                + "随后回到预览检查标题位置。"
                            )
                        else:
                            hint = (
                                assist["manual"]
                                or "请在访达侧边栏手动调整收藏，或选择只移动标题。"
                            )
                        raise Problem(
                            f"{exc}受限项为{names}。此次换位需要改变受限收藏或系统入口之间的顺序。{hint}"
                        ) from exc
                    break
                order = moved
                previous = uid
        if refused:
            tx["rerouted"] = len(refused)

    def _blocked_labels(self, state, refused, data):
        groups = {g["key"]: g["name"] for g in state["config"]["groups"]}
        labels = {}
        for key, items in split_order(state["order"]).items():
            for uid in items:
                if uid in refused:
                    leaf = " ".join(Path(self.target(data[uid])).name.split())[:64]
                    labels[uid] = f"“{groups.get(key, UNASSIGNED)} / {leaf or '收藏'}”"
        return "、".join(labels[uid] for uid in refused)

    def _finish(self, tx, state, stack):
        # Journal first; a crash between these two writes can be recovered.
        atomic(self.cfg, state["config"])
        atomic(self.history, stack[-20:])
        self.journal.unlink()

    def _cleanup(self, old, new):
        warnings = []
        now = {norm(str(p)) for p in paths(new).values()}
        retained = [g["identity"] for g in new["groups"]]
        for g in old["groups"]:
            if g["identity"] in retained:
                continue
            p = Path(old["root"]) / g["file"]
            if norm(str(p)) not in now and not harmless_cleanup(p, g["identity"]):
                warnings.append(f"保留了目录“{p.name}”，请检查其中的内容。")
        return warnings

    @staticmethod
    def _relocated(old, new):
        originals = {g["id"]: g["identity"] for g in old["groups"]}
        retained = [g["identity"] for g in new["groups"]]
        return {
            g["id"]
            for g in new["groups"]
            if g["id"] in originals and originals[g["id"]] not in retained
        }

    def _confirm_retirement(self, expected, relocated):
        # Finder may invalidate a recently retargeted item when it observes the
        # old directory disappearing. Only repair that precise, bounded case.
        if self.native:
            time.sleep(0.45)
        current = self.run("list")

        def signature(rows):
            return [(r["id"], r["data"]) for r in rows]

        lost = {r["id"] for r in expected}.difference(r["id"] for r in current)
        if signature(expected) == signature(current):
            return []
        if (
            lost
            and lost <= relocated
            and signature(current)
            == signature([r for r in expected if r["id"] not in lost])
        ):
            cfg = self.load()
            missing = {g["key"] for g in cfg["groups"] if g["id"] in lost}
            if all(
                i["kind"] == "missing" and i["key"] in missing
                for i in self.inspect(current, cfg)
            ) and all(
                folder_identity(Path(cfg["root"]) / g["file"]) == g["identity"]
                for g in cfg["groups"]
            ):
                return self.repair(current, fingerprint(self.capture(current, cfg)))
        return ["清理后访达列表发生变化，请在分组管理中核对。"]

    def commit(self, raw, state, desired, mode):
        if self.journal.exists():
            raise Problem("请先完成上一次恢复。")
        stack = read(self.history, [])
        keys = {g["id"]: g["key"] for g in state["config"]["groups"]}
        marks = {
            keys[r["id"]]: dict(data=r["data"], props=r.get("props", ""))
            for r in raw
            if r["id"] in keys
        }
        tx = dict(
            old=state,
            target=desired,
            created=[],
            inserted={},
            stack=stack,
            restoreMarks=marks,
            applying=mode == "apply",
            repairKeys=[
                i["key"]
                for i in self.inspect(raw, state["config"])
                if i["kind"] == "missing"
            ],
        )
        # A pure reorder never owns a bookmark change. Keep path hashes only
        # for explicit recovery after an external removal and re-add.
        if (
            mode in ("apply", "undo")
            and paths(state["config"]) == paths(desired["config"])
            and logical(dict(state, order=desired["order"])) == logical(desired)
            and not tx["repairKeys"]
        ):
            tx["orderOnly"] = True
            tx["paths"] = self._recovery_paths(raw, state["versions"])
        atomic(self.journal, tx)
        try:
            desired = {**desired, "config": self._prepare(tx, desired, raw)}
            final = self._sync(raw, tx, desired)
            relocated = self._relocated(state["config"], desired["config"])
            if relocated and self.native:
                # Allow the Finder file observers to switch to the new folders.
                time.sleep(0.8)
                final = self.run("list")
            if flags_changed(raw, final):
                raise SnapshotChanged("收藏显示状态或系统入口已变化。")
            if any(
                i["kind"] != "content" for i in self.inspect(final, desired["config"])
            ):
                raise Problem("分隔符复核失败。")
            actual = self.capture(final, desired["config"])
            if logical(desired) != logical(actual):
                raise Problem("分组结果与预览有差异。")
            if mode == "apply":
                stack = stack + [
                    dict(
                        op="groups",
                        id=uuid.uuid4().hex,
                        prior=state,
                        result=actual,
                        titlesOnly=bool(
                            tx.get("orderOnly")
                            and same_relative_order(
                                state["order"], actual["order"], state["versions"]
                            )
                        ),
                    )
                ]
            elif mode == "undo":
                stack = stack[:-1]
                previous = {g["key"]: g["id"] for g in tx["target"]["config"]["groups"]}
                for group in actual["config"]["groups"]:
                    remap_history(stack, previous[group["key"]], group["id"])
            else:
                previous = {g["key"]: g["id"] for g in state["config"]["groups"]}
                for g in actual["config"]["groups"]:
                    remap_history(stack, previous[g["key"]], g["id"])
            self._finish(tx, actual, stack)
        except Exception as exc:
            if isinstance(exc, SnapshotChanged):
                tx["externalEdit"] = True
                atomic(self.journal, tx)
            try:
                self.recover(automatic=True)
            except Exception as failure:
                raise Problem(
                    "自动恢复需要进一步核对，已暂停写入并保留恢复记录。请先查看分组管理。"
                ) from failure
            raise Problem(
                "已恢复原布局。"
                + (
                    str(exc)
                    if isinstance(exc, Problem)
                    else "请检查目录权限和访达响应。"
                )
            ) from exc
        warnings = self._cleanup(state["config"], actual["config"])
        if relocated and not warnings:
            try:
                warnings.extend(self._confirm_retirement(final, relocated))
            except (Problem, OSError):
                warnings.append("分组已提交，请在分组管理中复核标题和目录。")
        if tx.get("rerouted"):
            warnings.append(
                f"已跳过 {tx['rerouted']} 条受限收藏，通过移动其他项完成排序。"
            )
        return warnings

    def _recovery_paths(self, raw, ids):
        fixed = fixed_rows(raw)
        return {
            r["id"]: fingerprint(path)
            for r in raw
            if r["id"] in ids
            and r["id"] not in fixed
            and (path := self.identity(r["data"]))
        }

    def recover(self, *, automatic=False, reviewed=None):
        tx = read(self.journal)
        if not tx:
            raise Problem("当前没有待恢复的分组记录。")
        previous = tx["old"]
        raw = self.run("list")
        if reviewed is not None:
            if self.view(raw)["token"] != reviewed:
                raise Problem("恢复前边栏已变化，请重新核对。")
        if tx.get("metadataOnly"):
            self._finish(tx, previous, tx["stack"])
            return []
        versions = previous["versions"]
        if tx.get("orderOnly"):
            now = self.capture(raw, previous["config"])
            if now["versions"] != versions and reviewed and not automatic:
                # An explicit recovery can retire a pure reorder journal without
                # writing to Finder. Never infer a replacement by name or count.
                missing = versions.keys() - now["versions"].keys()
                added = now["versions"].keys() - versions.keys()
                unchanged = versions.keys() & now["versions"].keys()
                replacements = self._recovery_paths(raw, added)
                if (
                    not missing
                    or len(missing) != len(added)
                    or not missing.issubset(tx["paths"])
                    or added != replacements.keys()
                    or any(versions[k] != now["versions"][k] for k in unchanged)
                    or self.inspect(raw, previous["config"])
                    or now["titleVersions"] != previous["titleVersions"]
                    or sorted(tx["paths"][k] for k in missing)
                    != sorted(replacements.values())
                ):
                    raise Problem("请先找回缺失的原路径并核对收藏，再重新检查恢复。")
                if self.view(self.run("list"))["token"] != reviewed:
                    raise Problem("恢复前边栏已变化，请重新核对。")
                self.anchors(now["config"], now["order"])
                self._finish(tx, now, tx["stack"])
                return ["收藏标识已变化，已保留访达当前排列。请重新预览分组。"]
            if now["titleVersions"] != previous["titleVersions"]:
                tx["externalEdit"] = True
        original = [k for k in previous["order"] if k in versions]
        current = [r["id"] for r in raw if r["id"] in versions]
        if len(current) != len(versions) or len(set(current)) != len(versions):
            raise Problem("普通收藏清单已变化，请核对后恢复。")
        external = tx.get("externalEdit") or (
            current != original and current not in tx.get("regularMove", [])
        )
        if external:
            if automatic:
                raise Problem("普通收藏顺序已在外部更改。")
            # On explicit recovery only, put dividers back in their prior slots
            # around the user's new ordering. Never move an ordinary bookmark.
            sequence = iter(current)
            previous["order"] = [
                next(sequence) if k in versions else k for k in previous["order"]
            ]
            if not tx.get("repairKeys"):
                self.anchors(previous["config"], previous["order"])
        for source, target, token in reversed(tx.get("respell", [])):
            if any(
                norm(p.name) == Path(target).name for p in Path(target).parent.iterdir()
            ):
                respell(Path(target), Path(source), token)
        # Keep the original journal immutable while reconstructing missing IDs.
        old_ids = {g["key"]: g["id"] for g in previous["config"]["groups"]}
        if tx.get("repairKeys"):
            # Missing folders can be recreated by a second explicit repair. A failed
            # repair may have started with an already missing favorite.
            previous = {
                **previous,
                "config": {
                    **previous["config"],
                    "groups": [
                        dict(g)
                        for g in previous["config"]["groups"]
                        if g["key"] in previous["order"]
                    ],
                },
            }
        self._sync(raw, tx, previous, True)
        stack = tx["stack"]
        for group in previous["config"]["groups"]:
            remap_history(stack, old_ids[group["key"]], group["id"])
        self._finish(tx, tx["old"], stack)
        warnings = ["已保留访达中更改后的普通收藏顺序。"] if external else []
        return warnings + [
            f"保留“{Path(path).name}”。"
            for path, identity in reversed(tx["created"])
            if not harmless_cleanup(Path(path), identity)
        ]
