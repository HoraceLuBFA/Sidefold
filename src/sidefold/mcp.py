"""Minimal stdio MCP server for Sidefold. Logs never share the JSON-RPC stream."""

import json
import sys

from . import __version__
from .client import call
from .storage import Problem

PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
TEXT = {"type": "string", "minLength": 1, "maxLength": 4096}
DRAFT = {
    "type": "object",
    "description": "Copy token/root/pattern/items from groups. Preserve existing keys. New keys like @new1. Map each removed nonempty key to a remaining key or @loose in routes.",
    "properties": {
        "token": TEXT,
        "root": TEXT,
        "pattern": TEXT,
        "items": {
            "type": "array",
            "maxItems": 100,
            "items": {
                "type": "object",
                "properties": {"key": TEXT, "name": TEXT},
                "required": ["key", "name"],
                "additionalProperties": False,
            },
        },
        "routes": {"type": "object", "additionalProperties": TEXT},
        "loose": TEXT,
        "combineSources": {
            **TEXT,
            "description": "Only from suggest_groups(combine=true). Reorders ordinary favorites within existing groups. Do not mix with starts, loose or routes.",
        },
        "starts": {
            "type": "object",
            "description": "Keep favorites in Finder order. Map every group key to a favorite ID or @end, in nondecreasing order. Keep existing groups and omit routes and loose.",
            "additionalProperties": TEXT,
        },
    },
    "required": ["token", "root", "pattern", "items"],
    "additionalProperties": False,
}


def catalog(write, volumes):
    tools = []

    def add(name, desc, props=None, required=None, mutating=False):
        schema = {
            "type": "object",
            "properties": props or {},
            "additionalProperties": False,
        }
        if required:
            schema["required"] = required
        tools.append(
            {
                "name": name,
                "description": desc,
                "inputSchema": schema,
                "annotations": {
                    "readOnlyHint": not mutating,
                    "destructiveHint": mutating,
                    "openWorldHint": name == "share_action",
                },
            }
        )

    add(
        "groups",
        "List Finder divider names, ordering, counts, health and a portable group draft.",
    )
    add(
        "favorites",
        "List favorites, paths, status and item IDs, optionally filtered by words.",
        {"query": TEXT},
    )
    add("shares", "List aggregate network volume state. Never initiates a connection.")
    add(
        "suggest_groups",
        "Suggest a draft from adjacent device sources, preserving existing group boundaries. Default keeps all favorite positions. Optional combine=true proposes moving scattered favorites. Review sections and preview before applying.",
        {"combine": {"type": "boolean"}},
    )
    add(
        "preview_groups",
        "Validate a draft and return the file plan and preview token. Review movePlan when present: initial favorite move count, possible restrictions and manual Finder steps. A refused item may require moving other rows to reach the same layout. Optional assisted.draft is only for a fresh title-only preview after Finder drags, once groups.draft.token matches. No mutation.",
        {"draft": DRAFT},
        ["draft"],
    )
    if write:
        add(
            "apply_groups",
            "Apply exactly a reviewed group plan. Require user approval before committing.",
            {"draft": DRAFT, "confirm": TEXT},
            ["draft", "confirm"],
            True,
        )
        add(
            "favorite_change",
            "Apply one explicitly authorized change. Requires a fresh favorites revision. Use a group header UUID or @loose. Removal retains the directory.",
            {
                "action": {
                    "type": "string",
                    "enum": ["add", "save", "move", "remove", "protect"],
                },
                "rev": TEXT,
                "id": TEXT,
                "version": TEXT,
                "path": TEXT,
                "header": TEXT,
                "before": TEXT,
                "enabled": {"type": "boolean"},
            },
            ["action", "rev"],
            True,
        )
        add(
            "undo",
            "Undo the last operation matching the supplied revision and undo object.",
            {"id": TEXT, "rev": TEXT, "version": TEXT},
            ["id", "rev", "version"],
            True,
        )
    if volumes:
        add(
            "share_action",
            "Mount a named existing share or cleanly unmount it with explicit confirmation. Never force eject.",
            {
                "action": {"type": "string", "enum": ["mount", "unmount"]},
                "key": TEXT,
                "stamp": TEXT,
                "confirm": {"type": "boolean"},
            },
            ["action", "key", "stamp"],
            True,
        )
    return tools


def validate(obj, schema):
    if "enum" in schema and obj not in schema["enum"]:
        raise Problem("Unsupported value.")
    if schema["type"] == "object":
        if not isinstance(obj, dict) or not set(schema.get("required", [])).issubset(
            obj
        ):
            raise Problem("Missing tool arguments.")
        for k, v in obj.items():
            field = schema.get("properties", {}).get(
                k, schema.get("additionalProperties")
            )
            if not field:
                raise Problem("Unsupported tool argument.")
            validate(v, field)
    elif schema["type"] == "string":
        if not isinstance(obj, str) or not (
            schema.get("minLength", 0) <= len(obj) <= schema.get("maxLength", 4096)
        ):
            raise Problem("Expected a non-empty string.")
    elif schema["type"] == "boolean":
        if type(obj) is not bool:
            raise Problem("Expected a boolean.")
    elif schema["type"] == "array":
        if not isinstance(obj, list) or len(obj) > schema["maxItems"]:
            raise Problem("Invalid group list.")
        for value in obj:
            validate(value, schema["items"])


def perform(name, args):
    if name in ("favorites", "groups", "shares"):
        d = call("/list")
        if name == "shares":
            return {"shares": d["volumes"], "automatic": d["autoMount"]}
        if name == "groups":
            g = d["groups"]
            draft = {k: g[k] for k in ("token", "root", "pattern")}
            draft["items"] = [dict(key=r["key"], name=r["name"]) for r in g["items"]]
            return {
                "groups": g["items"],
                "draft": draft,
                "unassigned": g["loose"],
                "issues": g["issues"],
                "recoveryPending": g["pending"],
            }
        words = args.get("query", "").casefold().split()
        items = [
            r
            for r in d["rows"]
            if not r["header"]
            and all(
                w
                in " ".join(
                    r[k] for k in ("name", "path", "group", "device", "volume")
                ).casefold()
                for w in words
            )
        ]
        return {"rev": d["rev"], "items": items, "undo": d["undo"]}
    if name == "suggest_groups":
        return call("/groups/suggest", args)
    if name == "preview_groups":
        draft = args["draft"]
        preview = call("/groups/preview", draft)
        if "starts" in draft and preview.get("starts") != draft["starts"]:
            raise Problem("当前服务未确认起始收藏，请更新并重新打开 Sidefold。")
        if (
            "combineSources" in draft
            and preview.get("combineSources") != draft["combineSources"]
        ):
            raise Problem("当前服务未确认来源归并，请更新并重新打开 Sidefold。")
        return preview
    if name == "apply_groups":
        result = call("/groups/apply", dict(args["draft"], confirm=args["confirm"]))
    elif name == "favorite_change":
        body = dict(args)
        action = body.pop("action")
        if action != "add" and not {"id", "version"}.issubset(body):
            raise Problem("Select an item ID and version.")
        if action in ("add", "move") and not body.get("header"):
            raise Problem("Pick a group header or @loose.")
        if action in ("add", "save") and not body.get("path"):
            raise Problem("Missing folder path.")
        if action == "save" and call("/list")["rev"] != body["rev"]:
            raise Problem("Refresh the favorites revision.")
        result = call("/" + action, body)
    elif name == "undo":
        result = call("/undo", args)
    elif name == "share_action":
        return call("/volume", args)
    else:
        raise Problem("Unknown tool.")
    return {
        "applied": True,
        "rev": result["rev"],
        "warnings": result.get("warnings", []),
    }


class Protocol:
    def __init__(self, write=False, volumes=False):
        self.tools = {t["name"]: t for t in catalog(write, volumes)}
        self.initialized = False

    def handle(self, message):
        if (
            not isinstance(message, dict)
            or message.get("jsonrpc") != "2.0"
            or not isinstance(message.get("method"), str)
        ):
            return error(None, -32600, "Invalid request")
        method = message["method"]
        if "id" not in message:
            return None
        rid = message["id"]
        params = message.get("params", {})
        if not isinstance(params, dict):
            return error(rid, -32602, "Invalid params")
        if method == "initialize":
            self.initialized = True
            desired = params.get("protocolVersion")
            value = dict(
                protocolVersion=desired if desired in PROTOCOLS else PROTOCOLS[0],
                serverInfo=dict(name="sidefold", version=__version__),
                capabilities={"tools": {"listChanged": False}},
            )
        elif method == "ping":
            value = {}
        elif not self.initialized:
            return error(rid, -32002, "Initialize first")
        elif method == "tools/list":
            value = {"tools": list(self.tools.values())}
        elif method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or name not in self.tools:
                return error(rid, -32602, "Unknown or disabled tool")
            args = params.get("arguments", {})
            try:
                validate(args, self.tools[name]["inputSchema"])
                output = perform(name, args)
                value = {
                    "content": [
                        {"type": "text", "text": json.dumps(output, ensure_ascii=False)}
                    ],
                    "isError": False,
                }
            except Problem as exc:
                value = {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                }
        else:
            return error(rid, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": rid, "result": value}


def error(rid, number, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": number, "message": message}}


def serve(write=False, volumes=False):
    rpc = Protocol(write, volumes)
    for line in sys.stdin.buffer:
        try:
            if len(line) > 262144:
                raise ValueError
            response = rpc.handle(json.loads(line))
        except (ValueError, UnicodeError, RecursionError):
            response = error(None, -32700, "Parse error")
        except Exception:
            response = error(None, -32603, "Local service error")
        if response is not None:
            print(json.dumps(response), flush=True)
