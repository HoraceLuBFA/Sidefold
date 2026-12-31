"""Offline demo backend. It never resolves a real Finder bookmark."""

import uuid
from pathlib import Path

from .storage import Problem, atomic, read


def demo(root, op, **req):
    path = root / "example.json"
    rows = read(path)

    def make(mark):
        return dict(id=str(uuid.uuid4()), data=mark, props="", hidden=False, special="")

    if rows is None:
        rows = [
            make(s)
            for s in (
                "/Example/Studio",
                "/Example/Inbox",
                "/Example/Briefs",
                "/Volumes/Studio/Design/Archive",
                "/Volumes/Studio/Research",
                "/Volumes/Media/Travel",
                "/Volumes/Media/Photo/Archive",
                "/Volumes/Studio/References",
            )
        ]
        atomic(path, rows)
    if op == "list":
        return rows
    if op == "make":
        if not Path(req["path"]).is_dir():
            raise Problem("请选择演示目录中的文件夹。")
        return {"data": req["path"]}
    ids = [r["id"] for r in rows]
    if req.get("order", ids) != ids:
        raise Problem("演示列表已变化。")
    if op == "insert":
        r = make(req["data"])
        rows.insert(req["index"], r)
    else:
        index = ids.index(req["id"])
        r = rows[index]
        if r["data"] != req["old"]:
            raise Problem("项目已变化。")
        if op == "remove":
            rows.pop(index)
        elif op == "update":
            r["data"] = req["new"]
        elif op == "move":
            rows.pop(index)
            ids.pop(index)
            rows.insert(ids.index(req["after"]) + 1 if req["after"] else 0, r)
        else:
            raise Problem("未知演示操作。")
    atomic(path, rows)
    return dict(ok=True, id=r["id"])
