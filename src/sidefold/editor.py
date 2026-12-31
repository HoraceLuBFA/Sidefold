"""Local operations on Finder Favorites. All changes go through the native bridge."""

import base64
import functools
import json
import os
import plistlib
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .groups import LOOSE, UNASSIGNED, Groups, remap_history
from .storage import (
    MoveRefused,
    Problem,
    SnapshotChanged,
    atomic,
    data_path,
    digest,
    fingerprint,
    norm,
    private_dir,
    read,
)
from .suggestions import propose

ROOT = data_path()
HOME = Path.home()
BIN = Path(
    os.environ.get(
        "SIDEFOLD_BIN_DIR",
        Path(sys.executable).parent.parent / "bin"
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parents[2] / "build/native",
    )
)
HISTORY = ROOT / "undo.json"
lock = threading.RLock()
managed = Path(os.environ.get("SIDEFOLD_MANAGED", ROOT / "managed.plist"))
AGENT = os.environ.get("SIDEFOLD_VISIBILITY_AGENT", "")
DEMO = os.environ.get("SIDEFOLD_DEMO") == "1"


def initialize():
    private_dir(ROOT)
    if not managed.exists():
        atomic(managed, plistlib.dumps([]))


def groups():
    return Groups(
        ROOT,
        run,
        target,
        ROOT.parent / "Dividers" if DEMO else None,
        native=not DEMO,
        suggest=suggest_groups,
        identity=recovery_identity,
    )


def run(op, **kw):
    if DEMO:
        from .sandbox import demo

        return demo(ROOT, op, **kw)
    try:
        p = subprocess.run(
            [str(BIN / "bridge")],
            input=json.dumps(dict(op=op, **kw)).encode(),
            capture_output=True,
            timeout=60 if op == "checkAccess" else 10,
        )
    except subprocess.TimeoutExpired:
        raise Problem("系统响应超时，请刷新后检查收藏。")
    if p.returncode:
        error = Problem
        if p.returncode == 3:
            error = SnapshotChanged
        elif op == "move" and p.returncode == 2:
            error = MoveRefused
        raise error(
            p.stderr.decode(errors="replace").strip().split("\n")[-1][:150]
            or "访达暂时不可用，请刷新。"
        )
    result = json.loads(p.stdout)
    if op == "list":
        # Use the same system entry rules as the panel for preview and execution.
        titles = folder_titles()
        for row in result:
            if system_item(row, target(row["data"]), titles):
                row["pinned"] = True
    return result


@functools.lru_cache(maxsize=256)
def bookmark_meta(encoded):
    if DEMO:
        return encoded, ""
    try:
        d = base64.b64decode(encoded)
        h = struct.unpack_from("<I", d, 12)[0]

        def uint(k):
            return struct.unpack_from("<I", d, k + h)[0]

        def data(k):
            return d[h + k + 8 : h + k + 8 + uint(k)]

        t = uint(0)
        if not t or uint(t + 16) > len(d) // 12:
            raise ValueError
        keys = {
            uint(j): uint(j + 4) for j in range(t + 20, t + 20 + uint(t + 16) * 12, 12)
        }
        if 0x1004 not in keys:
            return "", ""
        parts = struct.iter_unpack("<I", data(keys[0x1004]))
        path = "/" + "/".join(data(i).decode("utf8", "replace") for (i,) in parts)
        return norm(path), data(keys[0x2050]).decode(
            "utf8", "replace"
        ) if 0x2050 in keys else ""
    except (ValueError, KeyError, struct.error, UnicodeError):
        return "", ""


def target(bm):
    return bookmark_meta(bm)[0]


def endpoint(url):
    try:
        p = urlsplit(url)
        host = (p.hostname or "").lower().rstrip(".")
        path = norm(unquote(p.path)).rstrip("/")
        if host:
            return (
                p.scheme,
                host,
                p.port or {"smb": 445, "http": 80, "https": 443}.get(p.scheme),
                path,
            )
    except ValueError:
        pass
    return None


def mounted():
    if DEMO:
        return {}
    # Only consult the kernel mount table. Never resolve the bookmark to poll its volume.
    try:
        lines = (
            subprocess.check_output(
                ["/sbin/mount"], timeout=3, stderr=subprocess.DEVNULL
            )
            .decode(errors="replace")
            .splitlines()
        )
    except (OSError, subprocess.SubprocessError):
        return None
    result = {}
    for line in lines:
        found = re.match(r"^(.+?) on /Volumes/(.+) \(([^, )]+)", line)
        if not found:
            continue
        origin, volume, kind = found.groups()
        if kind == "smbfs" and origin.startswith("//"):
            origin = "smb:" + origin
        result[norm(volume)] = (kind, origin)
    return result


def location(x, vol, mounts, aliases):
    if not vol:
        return (
            aliases.get("local")
            or ("My Mac" if DEMO else socket.gethostname().split(".")[0] or "Mac"),
            "本机",
            "本机",
        )
    url = bookmark_meta(x["data"])[1]
    remote = endpoint(url)
    proto = (
        "SMB"
        if url.startswith("smb:")
        else "WebDAV"
        if url.startswith(("https:", "http:"))
        else "网络卷"
        if url
        else "外接卷"
    )
    label = aliases.get(digest(remote[1]), vol) if remote else vol
    state = "待核对" if mounts is None else "离线"
    if url:
        state = identify(url, vol, mounts)
    elif mounts and vol in mounts:
        kind, src = mounts[vol]
        if kind in ("smbfs", "webdav", "nfs", "afpfs"):
            state = "待核对"
        else:
            state = "已挂载"
    return label, proto, state


def agent_loaded():
    if not AGENT:
        return not DEMO and read(ROOT / "settings.json", {}).get("visibility", True)
    label = "gui/" + str(os.getuid()) + "/" + AGENT
    try:
        return (
            subprocess.run(
                ["/bin/launchctl", "print", label],
                timeout=2,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return None


def source_config():
    return read(ROOT / "sources.json", {})


def alias_for(url):
    remote = endpoint(url)
    return digest(remote[1]) if remote else None


def source_labels(raw):
    """A new profile can group multiple shares before any manual alias is set."""
    labels = dict(source_config())
    volumes = {}
    for item in raw:
        path, url = bookmark_meta(item["data"])
        if not path.startswith("/Volumes/"):
            continue
        remote = endpoint(url)
        if not remote:
            continue
        host = remote[1]
        key = digest(host)
        if key in labels:
            continue
        try:
            ip_address(host)
        except ValueError:
            label = host.removesuffix(".local")
            if label and len(label) <= 48 and not any(ord(c) < 32 for c in label):
                labels[key] = label
                continue
        volumes.setdefault(key, set()).add(path.split("/")[2])
    for key, names in volumes.items():
        if len(names) > 1:
            labels[key] = "网络主机 " + key[:6]
    return labels


def label_source(q):
    raw = run("list")
    row = next((r for r in raw if r["id"] == q.get("id")), None)
    if not row or version(row) != q.get("version"):
        raise Problem("请刷新设备来源。")
    host = alias_for(bookmark_meta(row["data"])[1])
    key = host or "local"
    if not host and target(row["data"]).startswith("/Volumes/"):
        raise Problem("请选择本机或网络卷。")
    label = q.get("label")
    if not isinstance(label, str) or len(label) > 48 or any(ord(c) < 32 for c in label):
        raise Problem("请填写简短的设备名称。")
    aliases = source_config()
    if label.strip():
        aliases[key] = norm(label.strip())
    else:
        aliases.pop(key, None)
    atomic(ROOT / "sources.json", aliases)
    return current()


def history():
    return read(HISTORY, [])


def store(stack):
    atomic(HISTORY, stack[-20:])


def version(x):
    return digest(x["data"])


def folder_titles():
    return {
        "/Applications": "应用程序",
        str(HOME): HOME.name,
        **{
            str(HOME / k): v
            for k, v in zip(
                ["Desktop", "Downloads", "Documents", "Pictures", "Movies", "Music"],
                ["桌面", "下载", "文稿", "图片", "影片", "音乐"],
            )
        },
    }


def system_item(row, path, titles):
    return (
        bool(row["special"])
        or not path
        or path.endswith(".cannedSearch")
        or path in titles
    )


def describe(raw):
    ids = set(plistlib.loads(managed.read_bytes())) if managed.is_file() else set()
    result = []
    group = UNASSIGNED
    aliases = source_labels(raw)
    headings = {g["id"]: g for g in groups().load()["groups"]}
    titles = folder_titles()
    mounts = mounted()
    for i, x in enumerate(raw):
        s = target(x["data"])
        leaf = Path(s).name
        heading = x["id"] in headings
        if heading:
            group = headings[x["id"]]["name"]
        special = system_item(x, s, titles)
        name = titles.get(s, leaf or "系统入口")
        if s.endswith("myDocuments.cannedSearch"):
            name = "最近使用"
        if x["special"].endswith("IsMeetingRoom"):
            name = "隔空投送"
        vol = s.split("/")[2] if s.startswith("/Volumes/") else ""
        device, proto, status = location(x, vol, mounts, aliases)
        if special:
            status = "系统"
        if vol and leaf == "Desktop":
            name = "桌面"
        reason = (
            "请通过分组管理编辑标题" if heading else ("访达系统入口" if special else "")
        )
        result.append(
            dict(
                id=x["id"],
                pos=i + 1,
                version=version(x),
                name=name,
                group=group,
                header=heading,
                path=s,
                volume=vol,
                device=device,
                proto=proto,
                status=status,
                protected=x["id"] in ids,
                hidden=x["hidden"],
                reason=reason,
            )
        )
    names = Counter(r["name"].casefold() for r in result if not r["header"])
    for r in result:
        r["duplicate"] = names[r["name"].casefold()] > 1
    return result


def source_identity(row, url):
    """Use bookmark identity rather than an alias, even when a share is offline."""
    if row["volume"]:
        host = alias_for(url)
        if host:
            return ("host", host), row["device"]
        return ("volume", row["volume"]), row["volume"]
    path = Path(row["path"])
    cloud = HOME / "Library/CloudStorage"
    icloud = HOME / "Library/Mobile Documents/com~apple~CloudDocs"
    if cloud in path.parents:
        provider = path.relative_to(cloud).parts[0]
        return ("cloud", provider), provider.split("-")[0] or "云存储"
    if path == icloud or icloud in path.parents:
        return ("cloud", "iCloud Drive"), "iCloud Drive"
    return ("local",), row["device"]


def suggest_groups(raw, combine=False):
    view = groups().view(raw)
    rows = []
    for record, row in zip(raw, describe(raw)):
        if row["header"]:
            continue
        if not row["path"] and not record["special"]:
            source, label = ("unknown", row["id"]), "待核对"
        else:
            source, label = source_identity(row, bookmark_meta(record["data"])[1])
        rows.append(dict(id=row["id"], source=source, label=label))
    return propose(view, rows, combine)


def undo_info(rows, stack, raw):
    if not stack:
        return None
    last = stack[-1]
    op = last.get("op", "save")
    row = next((r for r in rows if r["id"] == last["id"]), None)
    if op == "groups":
        if groups().undoable(raw, last):
            return dict(
                op=op,
                id=last["id"],
                version=fingerprint(last["result"]),
                previous=[g["name"] for g in last["prior"]["config"]["groups"]],
                root=last["prior"]["config"]["root"],
                metadataOnly=last.get("metadataOnly", False),
                titlesOnly=last.get("titlesOnly", False),
            )
        return None
    if op == "remove":
        if row or not target(last["before"]):
            return None
        return dict(
            op=op,
            id=last["id"],
            version=digest(last["before"]),
            name=last["name"],
            group=last["group"],
            path=target(last["before"]),
        )
    if row and not row["reason"] and row["version"] == last["after"]:
        if op in ("move", "protect"):
            if op == "protect" and row["protected"] != last["enabled"]:
                return None
            if op == "move":
                i = row["pos"] - 1
                if (rows[i - 1]["id"] if i else "") != last["placed"]:
                    return None
                if (rows[i + 1]["id"] if i + 1 < len(rows) else "") != last[
                    "placedNext"
                ]:
                    return None
            return dict(
                op=op,
                id=row["id"],
                version=row["version"],
                group=row["group"],
                name=row["name"],
                path=row["path"],
                previous=last.get("previous"),
                originalGroup=last["group"],
            )
        if op not in ("add", "save"):
            return None
        return dict(
            op=op,
            id=row["id"],
            version=row["version"],
            group=row["group"],
            name=row["name"],
            path=row["path"] if op == "add" else target(last["before"]),
        )
    return None


# Only native bookmarks supply connection targets. Client IDs are opaque and
# rechecked against a fresh list before touching a volume.
PREF = ROOT / "mount-prefs.json"
COOLDOWN = 300
JOB_TIMEOUT = 8
volume_lock = threading.Lock()
pending = set()


def preferences():
    try:
        value = json.loads(PREF.read_text())
        if (
            type(value["auto"]) is not bool
            or type(value["skip"]) is not list
            or type(value["tried"]) is not dict
        ):
            raise ValueError
        return value
    except FileNotFoundError:
        return dict(auto=False, skip=[], tried={})
    except (ValueError, TypeError, KeyError, OSError):
        # A damaged settings file must not trigger an automatic connection.
        return dict(auto=False, skip=[], tried={})


def save_prefs(prefs):
    prefs["tried"] = {
        k: v
        for k, v in prefs["tried"].items()
        if type(v) in (int, float) and 0 <= time.time() - v < COOLDOWN
    }
    atomic(PREF, prefs)


def share_url(x, vol):
    if not vol or vol in (".", "..") or "/" in vol or any(ord(c) < 32 for c in vol):
        return ""
    url = bookmark_meta(x["data"])[1]
    try:
        p = urlsplit(url)
        if (
            p.scheme not in ("smb", "https", "http")
            or not endpoint(url)
            or p.password is not None
            or p.query
            or p.fragment
            or len(url.encode()) > 8192
            or any(ord(c) < 32 for c in unquote(url))
            or (p.scheme == "smb" and not p.path.strip("/"))
        ):
            return ""
        return url
    except ValueError:
        return ""


def username(url):
    return norm(unquote(urlsplit(url).username or ""))


def recovery_identity(mark):
    path, url = bookmark_meta(mark)
    if not path.startswith("/Volumes/"):
        return path
    # Identical mount paths may belong to different hosts or accounts.
    if url and endpoint(url):
        return path, endpoint(url), username(url)
    return None


def identify(url, vol, mounts):
    if mounts is None:
        return "待核对"
    remote = endpoint(url)
    if not remote:
        return "待核对"
    exact = []
    for name, (kind, src) in mounts.items():
        if endpoint(src) == remote:
            exact.append(name)
    if not exact:
        return "待核对" if vol in mounts else "离线"
    if exact != [vol]:
        return "待核对"
    kind, src = mounts[vol]
    if kind != ("smbfs" if remote[0] == "smb" else "webdav"):
        return "待核对"
    if username(url) != username(src):
        return "待核对"
    return "已挂载"


def shares(rows, raw, prefs):
    table = {}
    urls = {}
    for row, x in zip(rows, raw):
        vol = row["volume"]
        if row["reason"] or not vol:
            continue
        url = share_url(x, vol)
        if not url:
            continue
        remote = endpoint(url)
        key = digest(json.dumps(remote))
        row["share"] = key
        if key not in table:
            table[key] = dict(
                key=key,
                volume=vol,
                device=row["device"],
                proto=row["proto"],
                status=row["status"],
                auto=key not in prefs["skip"],
                members=[],
            )
            urls[key] = url
        item = table[key]
        if (
            username(url) != username(urls[key])
            or item["volume"] != vol
            or item["status"] != row["status"]
        ):
            item["status"] = "待核对"
        item["members"].append((row["id"], row["version"]))
    counts = Counter(v["volume"] for v in table.values())
    for v in table.values():
        if counts[v["volume"]] > 1 and v["status"] == "离线":
            v["status"] = "待核对"
        v["count"] = len(v["members"])
        v["stamp"] = digest(json.dumps(sorted(v.pop("members"))))
    for row in rows:
        if "share" in row:
            row["status"] = table[row["share"]]["status"]
    return table, urls


def volume_run(url, vol, unmount):
    args = [str(BIN / "VolumeMount")]
    if unmount:
        args.append("unmount")
    payload = "/Volumes/" + vol if unmount else url
    code = 6
    try:
        code = subprocess.run(
            args,
            input=payload.encode("utf-8"),
            timeout=JOB_TIMEOUT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
    except subprocess.TimeoutExpired:
        code = 5
    except OSError:
        raise Problem("挂载助手暂时不可用，请检查安装。")
    goal = "离线" if unmount else "已挂载"
    state = identify(url, vol, mounted())
    if code in (0, 4) and state != goal:
        for _ in range(4):
            time.sleep(0.15)
            state = identify(url, vol, mounted())
            if state == goal:
                break
    if state == goal:
        return dict(outcome="done", message="已卸载" if unmount else "已挂载")
    if state == "待核对":
        return dict(outcome="skipped", message="请在访达核对卷名和来源")
    if unmount:
        return dict(
            outcome="failed", message="卷仍在使用或系统拒绝卸载，请关闭相关文件后重试"
        )
    hint = {
        2: "请核对共享地址",
        3: "需要登录，请在访达中连接一次",
        5: "连接超时或设备离线",
    }.get(code, "连接未完成")
    return dict(outcome="failed", message=hint + "，已跳过", defer=code in (3, 5))


def check_access(q):
    """Opt-in diagnostic for one current, mounted Finder favorite."""
    if DEMO or q.get("confirm") is not True:
        raise Problem("请在正式面板中确认访问检查。")

    def selected():
        with lock:
            doc = current()
            g = doc["groups"]
            if g["pending"] or g["token"] != q.get("token"):
                raise Problem("收藏已变化，请重新检查。")
            row = next((r for r in doc["rows"] if r["id"] == q.get("id")), None)
            if (
                not row
                or row["reason"]
                or row["version"] != q.get("version")
                or not row.get("share")
                or row["share"] != q.get("share")
                or row["status"] != "已挂载"
            ):
                raise Problem("请核对收藏和共享挂载状态。")
            return row["path"]

    if not picker_lock.acquire(False):
        raise Problem("请先完成已打开的访问检查或文件夹选择。")
    try:
        path = selected()
        result = run("checkAccess", path=path)
        if selected() != path or result.get("readable") is not True:
            raise Problem("访问检查期间目标已变化，请刷新。")
        return dict(readable=True)
    finally:
        picker_lock.release()


def volume_action(q):
    if DEMO:
        raise Problem("演示模式仅操作示例收藏。")
    action = q.get("action")
    if action not in ("auto", "mount", "unmount", "global", "allow"):
        raise Problem("请选择挂载操作。")
    with volume_lock:
        prefs = preferences()
        if action in ("global", "allow") and type(q.get("enabled")) is not bool:
            raise Problem("请指定自动挂载设置。")
        if action == "global":
            prefs["auto"] = q["enabled"]
            save_prefs(prefs)
            return dict(outcome="saved")
        with lock:
            raw = run("list")
            rows = describe(raw)
            table, urls = shares(rows, raw, prefs)
        key = q.get("key")
        v = table.get(key) if isinstance(key, str) else None
        if not v or q.get("stamp") != v["stamp"]:
            raise Problem("收藏已变化，请刷新后重新选择共享。")
        url = urls[key]
        vol = v["volume"]
        if action == "allow":
            if q["enabled"]:
                prefs["skip"] = [k for k in prefs["skip"] if k != key]
            elif key not in prefs["skip"]:
                prefs["skip"].append(key)
            save_prefs(prefs)
            return dict(outcome="saved")
        unmount = action == "unmount"
        if unmount and q.get("confirm") is not True:
            raise Problem("请先确认卸载该共享。")
        if v["status"] == "待核对":
            raise Problem("挂载路径或来源有冲突，请在访达中核对。")
        if v["status"] != ("已挂载" if unmount else "离线"):
            return dict(outcome="skipped", message="挂载状态已变化，已跳过")
        host = endpoint(url)[1]
        cooldown_key = "host:" + digest(host)
        if action == "auto":
            last = max(prefs["tried"].get(key, 0), prefs["tried"].get(cooldown_key, 0))
            if not prefs["auto"] or not v["auto"] or 0 <= time.time() - last < COOLDOWN:
                return dict(outcome="skipped", message="已暂停或刚尝试过")
        if host in pending or vol in pending:
            return dict(outcome="skipped", message="同一设备正在操作，请稍后再试")
        if not unmount:
            prefs["tried"][key] = time.time()
            save_prefs(prefs)
        pending.update((host, vol))
    try:
        # Do not hold the editor lock while waiting for an offline NAS.
        if identify(url, vol, mounted()) != v["status"]:
            raise Problem("挂载来源或状态已变化，已跳过。")
        result = volume_run(url, vol, unmount)
        if result.pop("defer", False):
            with volume_lock:
                prefs = preferences()
                prefs["tried"][cooldown_key] = time.time()
                save_prefs(prefs)
        if unmount and result["outcome"] == "done" and q.get("pause") is not False:
            with volume_lock:
                prefs = preferences()
                if key not in prefs["skip"]:
                    prefs["skip"].append(key)
                save_prefs(prefs)
        return result
    finally:
        with volume_lock:
            pending.difference_update((host, vol))


def snapshot(raw):
    rows = describe(raw)
    prefs = preferences()
    table, _ = shares(rows, raw, prefs)
    doc = {
        "groups": groups().view(raw),
        "rows": rows,
        "undo": undo_info(rows, history(), raw),
        "demo": DEMO,
        "legacy": bool(AGENT),
        "volumes": list(table.values()),
        "autoMount": prefs["auto"],
    }
    doc["agent"] = agent_loaded()
    doc["layout"] = digest(
        json.dumps([(x["id"], x["version"], x["protected"]) for x in rows])
    )
    doc["rev"] = digest(json.dumps(doc))
    return doc


def current():
    return snapshot(run("list"))


def protect(key, enable):
    old = managed.read_bytes()
    keys = plistlib.loads(old)
    if (key in keys) == enable:
        return
    if enable:
        keys.append(key)
    else:
        keys.remove(key)
    with tempfile.NamedTemporaryFile(dir=managed.parent, delete=False) as f:
        plistlib.dump(keys, f)
        f.flush()
        os.fsync(f.fileno())
    if managed.read_bytes() != old:
        os.unlink(f.name)
        raise Problem("自动显示名单刚被修改，请核对保护状态。")
    os.replace(f.name, managed)


def group_bounds(rows, group_id):
    if group_id == "":
        start = 0
    else:
        start = next(
            (i + 1 for i, r in enumerate(rows) if r["id"] == group_id and r["header"]),
            None,
        )
        if start is None:
            raise Problem("请选择现有分组。")
    end = next((i for i in range(start, len(rows)) if rows[i]["header"]), len(rows))
    return start, end


def is_divider_path(s):
    cfg = groups().load()
    root = Path(cfg["root"])
    return cfg["ready"] and (Path(s) == root or Path(s).parent == root)


def make_path(q, rows):
    path = checked_path(q.get("path"))
    bm = run("make", path=path)["data"]
    s = target(bm)
    if (
        not s
        or s in folder_titles()
        or s == "/"
        or is_divider_path(s)
        or s.endswith(".cannedSearch")
    ):
        raise Problem("请使用普通文件夹路径，避开系统入口和分隔标题。")
    if any(r["path"] == s for r in rows):
        raise Problem("这个路径已在个人收藏中。")
    return bm


def position(rows, index):
    header = next((r["id"] for r in reversed(rows[:index]) if r["header"]), "")
    start, end = group_bounds(rows, header)
    return dict(
        header=header,
        offset=index - start,
        prev=rows[index - 1]["id"] if index > start else None,
        next=rows[index + 1]["id"] if index + 1 < end else None,
    )


def destination(rows, header, before):
    start, end = group_bounds(rows, header)
    if not before:
        return end
    at = next((k for k in range(start, end) if rows[k]["id"] == before), None)
    if at is None:
        raise Problem("目标位置已变化，请重新选择。")
    return at


def change_setting(q, op, raw, doc, stack, undo):
    rows = doc["rows"]
    key = q.get("id")
    i = next((i for i, r in enumerate(rows) if r["id"] == key), None)
    if i is None or rows[i]["reason"] or rows[i]["version"] != q.get("version"):
        raise Problem("收藏已变化，请重新选择普通收藏。")
    row = rows[i]
    record = dict(id=key, op=op, after=row["version"], group=row["group"])
    if op == "protect":
        enabled = stack[-1]["previous"] if undo else q.get("enabled")
        if type(enabled) is not bool or not (row["volume"] or row["protected"] or undo):
            raise Problem("请指定外部收藏的保护状态。")
        if row["protected"] == enabled:
            raise Problem("保护状态已经改变，请重新核对。")
        record.update(previous=row["protected"], enabled=enabled)
        protect(key, enabled)
        if (key in plistlib.loads(managed.read_bytes())) != enabled:
            raise Problem("保护名单已变化，请刷新核对。")
        if AGENT and enabled and row["hidden"] and doc.get("agent"):
            subprocess.run(
                [
                    "/bin/launchctl",
                    "kickstart",
                    "gui/" + str(os.getuid()) + "/" + AGENT,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        check = run("list")
    elif op == "move":
        rest = rows[:i] + rows[i + 1 :]
        record.update(position(rows, i))
        if undo:
            prev = stack[-1]
            start, end = group_bounds(rest, prev["header"])
            valid = [t["id"] for t in rest[start:end]]
            if prev["next"] in valid:
                idx = start + valid.index(prev["next"])
            elif prev["prev"] in valid:
                idx = start + valid.index(prev["prev"]) + 1
            else:
                idx = min(start + prev["offset"], end)
        else:
            if not q.get("header"):
                raise Problem("请先选择目标分组。")
            idx = destination(
                rest, "" if q["header"] == LOOSE else q["header"], q.get("before")
            )
        if i == idx:
            raise Problem("这条收藏已经在所选位置。")
        order = [r["id"] for r in rows]
        final = [r["id"] for r in rest]
        final.insert(idx, key)
        record.update(
            placed=final[idx - 1] if idx else "",
            placedNext=final[idx + 1] if idx + 1 < len(final) else "",
        )
        try:
            run("move", order=order, id=key, old=raw[i]["data"], after=record["placed"])
        except Problem as exc:
            actual = run("list")
            if actual == raw and not undo:
                raise Problem(
                    f"{exc} 收藏顺序保持原样。若收藏已相邻，可在分组管理中选择“只移动标题”。"
                ) from exc
            if [r["id"] for r in actual] != final:
                raise
        check = run("list")
        if [r["id"] for r in check] != final or check[idx]["data"] != raw[i]["data"]:
            raise Problem("访达返回的位置与预期不同，请刷新核对。")
    else:
        raise Problem("不支持该操作。")
    store(stack[:-1] if undo else stack + [record])
    if op == "move":
        groups().remember_order(check)
    result = snapshot(check)
    result["focus"] = key
    return result


picker_lock = threading.Lock()


def finder_action(q, choose):
    if DEMO:
        raise Problem("演示模式下请填写测试目录。")
    args = [str(BIN / "FolderPicker.app/Contents/MacOS/FolderPicker")]
    if choose:
        args += ["choose"]
    else:
        row = next((r for r in current()["rows"] if r["id"] == q.get("id")), None)
        if (
            not row
            or row["version"] != q.get("version")
            or row["header"]
            or not row["path"]
            or row["path"].endswith(".cannedSearch")
        ):
            raise Problem("请重新选择文件夹。")
        if row["volume"] and row["status"] != "已挂载":
            raise Problem("请先连接并确认目标卷。")
        args += ["reveal", row["path"]]
    if not picker_lock.acquire(False):
        raise Problem("请先完成已打开的文件夹选择。")
    try:
        p = subprocess.run(args, timeout=180 if choose else 12, capture_output=True)
        if p.returncode:
            raise Problem("目标目录暂时不可用，请检查路径和访问权限。")
        return {"path": norm(p.stdout.decode()) if choose else ""}
    except subprocess.TimeoutExpired:
        raise Problem("操作已超时，请重新选择。")
    finally:
        picker_lock.release()


def structural(q, op):
    raw = run("list")
    doc = snapshot(raw)
    rows = doc["rows"]
    stack = history()
    if not q.get("rev") or doc["rev"] != q["rev"]:
        raise Problem("边栏已变化，请关闭对话框并重新选择。")
    undo = op == "undo"
    if undo:
        action = doc["undo"]
        if (
            not action
            or action["id"] != q.get("id")
            or action["version"] != q.get("version")
        ):
            raise Problem("撤销记录已变化，请刷新。")
        last = stack[-1]
        if action["op"] == "groups":
            warnings = groups().undo(raw, action["id"])
            return dict(current(), warnings=warnings)
        if action["op"] == "save":
            return restore_or_edit(q, True)
        if action["op"] in ("move", "protect"):
            return change_setting(q, action["op"], raw, doc, stack, True)
        if action["op"] not in ("add", "remove"):
            raise Problem("撤销记录不兼容。")
        op = "remove" if action["op"] == "add" else "add"
    if op in ("move", "protect"):
        return change_setting(q, op, raw, doc, stack, False)
    order = [r["id"] for r in rows]
    if op == "add":
        header = last["header"] if undo else q.get("header")
        if header == LOOSE:
            header = ""
        start, index = group_bounds(rows, header)
        if undo:
            data = last["before"]
            if any(r["path"] == target(data) for r in rows):
                raise Problem("该路径已重新加入，已保留当前条目。")
            if last["next"] in order[start:index]:
                index = order.index(last["next"])
            elif last["prev"] in order[start:index]:
                index = order.index(last["prev"]) + 1
            else:
                index = min(index, start + last["offset"])
        else:
            data = make_path(q, rows)
        enabled = last["protected"] if undo else target(data).startswith("/Volumes/")
        try:
            result = run(
                "insert",
                order=order,
                index=index,
                data=data,
                props=last["props"] if undo else "",
            )
        except Problem as exc:
            if undo and target(data).startswith("/Volumes/") and "未能添加" in str(exc):
                raise Problem(
                    "请先连接并挂载原磁盘或网络共享，再重试恢复。撤销记录已保留。"
                ) from exc
            raise
        key = result["id"]
        check = run("list")
        hit = next((r for r in check if r["id"] == key), None)
        if not hit or key in order or target(hit["data"]) != target(data):
            raise Problem("访达回读与目标不一致，请刷新检查后再操作。")
        if undo:
            stack.pop()
            remap_history(stack, last["id"], key, version(hit))
            for change in stack:
                if change.get("id") == key and change.get("after") == digest(data):
                    change["after"] = version(hit)
        else:
            stack.append(dict(op="add", id=key, after=version(hit)))
        store(stack)
        protect(key, enabled)
        expected = order[:index] + [key] + order[index:]
        placed = [r["id"] for r in check]
        if (
            placed != expected
            and placed.count(key) == 1
            and [k for k in placed if k != key] == order
        ):
            run(
                "move",
                id=key,
                old=hit["data"],
                order=placed,
                after=order[index - 1] if index else "",
            )
            check = run("list")
        if [r["id"] for r in check] != expected:
            raise Problem("已添加收藏，访达顺序也发生了变化。请刷新核对位置。")
    elif op == "remove":
        key = q.get("id")
        if key not in order:
            raise Problem("收藏已移除，请刷新。")
        index = order.index(key)
        row = rows[index]
        if row["reason"] or row["version"] != q.get("version"):
            raise Problem("仅可移除当前普通收藏，请刷新后重试。")
        if not undo:
            header = next((r["id"] for r in reversed(rows[:index]) if r["header"]), "")
            start, end = group_bounds(rows, header)
            record = dict(
                op="remove",
                id=key,
                name=row["name"],
                group=row["group"],
                header=header,
                before=raw[index]["data"],
                props=raw[index]["props"],
                protected=row["protected"],
                offset=index - start,
                prev=order[index - 1] if index > start else None,
                next=order[index + 1] if index + 1 < end else None,
            )
            store(stack + [record])
        try:
            run("remove", order=order, id=key, old=raw[index]["data"])
        except Problem:
            if any(r["id"] == key for r in run("list")):
                if not undo:
                    store(stack)
                raise
        check = run("list")
        actual = [r["id"] for r in check]
        if key in actual:
            if not undo:
                store(stack)
            raise Problem("访达仍保留该条目，请刷新核对。")
        if undo:
            store(stack[:-1])
        protect(key, False)
        if actual != order[:index] + order[index + 1 :]:
            raise Problem("已移除收藏，其他条目同时发生变化。请刷新核对。")
    else:
        raise Problem("不支持的操作。")
    groups().remember_order(check)
    result = snapshot(check)
    result["focus"] = key if op == "add" else None
    return result


def checked_path(s):
    if not isinstance(s, str) or not s or len(s) > 4096 or any(ord(c) < 32 for c in s):
        raise Problem("请输入完整的文件夹路径。")
    if s.startswith("~/"):
        s = str(HOME) + s[1:]
    if not s.startswith("/") or s.startswith("//"):
        raise Problem(
            "请输入以 / 或 ~/ 开头的路径。网络共享请先挂载，再粘贴 /Volumes/ 下的路径。"
        )
    s = os.path.normpath(s)
    if DEMO and ROOT.parent not in Path(s).resolve().parents:
        raise Problem("请在演示目录中测试。")
    if s.startswith("/Volumes/") and s.split("/")[2] not in os.listdir("/Volumes"):
        raise Problem("目标卷尚未挂载。请先连接磁盘或服务器，原收藏已保留。")
    if s.startswith(("/net/", "/Network/")):
        raise Problem("请先在访达中连接共享，再使用 /Volumes/ 路径。")
    return s


def restore_or_edit(q, undo):
    raw = run("list")
    if not undo and q.get("rev") != snapshot(raw)["rev"]:
        raise Problem("访达已变化，请刷新后重新选择。")
    rec = next((x for x in raw if x["id"] == q.get("id")), None)
    if not rec or q.get("version") != version(rec):
        raise Problem("这条收藏已被移除或修改。请刷新后重新选择。")
    row = next(r for r in describe(raw) if r["id"] == rec["id"])
    stack = history()
    if undo:
        if (
            not stack
            or stack[-1]["id"] != rec["id"]
            or stack[-1]["after"] != version(rec)
        ):
            raise Problem("可撤销的记录已经变化，请刷新。")
        new = stack[-1]["before"]
    else:
        if row["reason"]:
            raise Problem("请选择普通文件夹收藏。")
        path = checked_path(q.get("path"))
        if norm(path) == row["path"]:
            raise Problem("路径没有变化。")
        new = run("make", path=path)["data"]
    newpath = target(new)
    if not newpath or newpath == row["path"]:
        raise Problem("请选择不同的有效文件夹。")
    if not undo and (
        newpath == "/"
        or newpath in folder_titles()
        or is_divider_path(newpath)
        or newpath.endswith(".cannedSearch")
    ):
        raise Problem("该位置属于系统入口或分隔标题，请选择普通文件夹。")
    if any(target(it["data"]) == newpath and it["id"] != row["id"] for it in raw):
        raise Problem("这个路径已经在个人收藏中，已保留原收藏。")
    previous = rec["data"]
    if not undo:
        store(stack + [dict(id=rec["id"], before=previous, after=digest(new))])
    try:
        run("update", id=rec["id"], old=previous, new=new)
    except Problem:
        now = next((i for i in run("list") if i["id"] == rec["id"]), None)
        if now and now["data"] == previous and not undo:
            store(stack)
        if not now or now["data"] != new:
            raise
    actual = run("list")
    hit = next((it for it in actual if it["id"] == rec["id"]), None)
    if not hit or hit["data"] != new:
        if hit and hit["data"] == previous and not undo:
            store(stack)
        raise Problem("访达回读与预期不同，请先刷新确认。")
    if undo:
        store(stack[:-1])
    return current()


def dispatch(path, q):
    if path == "/groups/access":
        return check_access(q)
    if path == "/volume":
        return volume_action(q)
    if path in ("/choose", "/reveal"):
        return finder_action(q, path == "/choose")
    with lock:
        g = groups()
        if path == "/list":
            result = current()
            return {"same": True} if q.get("rev") == result["rev"] else result
        if path == "/groups/recover":
            if q.get("confirm") is not True or not q.get("token"):
                raise Problem("请先确认恢复。")
            return dict_after(g.recover(reviewed=q.get("token")))
        if g.journal.exists():
            raise Problem("请先在分组管理完成恢复。")
        if path == "/groups/discover":
            return g.discover(run("list"), q)[2]
        if path == "/groups/adopt":
            return dict_after(g.adopt(run("list"), q))
        if path == "/groups/suggest":
            combine = q.get("combine", False)
            if type(combine) is not bool:
                raise Problem("请选择是否归并同一来源。")
            return suggest_groups(run("list"), combine)[0]
        if path == "/groups/preview":
            return g.preview(run("list"), q)
        if path == "/groups/apply":
            return dict_after(g.apply(run("list"), q))
        if path == "/groups/repair":
            if q.get("confirm") is not True:
                raise Problem("请先确认修复。")
            return dict_after(g.repair(run("list"), q.get("token")))
        if path == "/alias":
            return label_source(q)
        if path == "/visibility":
            if AGENT or DEMO or type(q.get("enabled")) is not bool:
                raise Problem("请使用现有自动显示服务的控制入口。")
            atomic(ROOT / "settings.json", dict(visibility=q["enabled"]))
            return current()
        if path == "/save":
            return restore_or_edit(q, False)
        if path in ["/add", "/remove", "/undo", "/move", "/protect"]:
            return structural(q, path[1:])
        raise Problem("未知操作。")


def dict_after(warnings):
    return dict(current(), warnings=warnings)
