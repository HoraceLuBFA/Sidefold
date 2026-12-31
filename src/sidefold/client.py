"""Authenticated same-user client for the application menu and stdio MCP."""

import http.client
import json
import re
import subprocess

from .server import connection
from .storage import Problem, atomic, data_path


def call(path, body=None, root=None):
    port, key = connection(root or data_path())
    host = f"127.0.0.1:{port}"
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    try:
        client.request(
            "POST",
            path,
            json.dumps(body or {}),
            {
                "Origin": "http://" + host,
                "Content-Type": "application/json",
                "X-Finder-Key": key,
            },
        )
        response = client.getresponse()
        result = json.loads(response.read())
        if response.status != 200:
            raise Problem(result.get("error", "请打开 Sidefold 并刷新。"))
        return result
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise Problem("请先在这台 Mac 上打开 Sidefold。") from exc
    finally:
        client.close()


def open_panel(root=None):
    root = root or data_path()
    port, key = connection(root)
    if not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", key):
        raise Problem("启动凭证无效。")
    # Pass only a file name to open(1), never a secret in argv.
    launch_file = root / "Open Sidefold.html"
    atomic(
        launch_file,
        (
            '<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            '<title>Sidefold</title><script>location.replace("http://127.0.0.1:'
            + str(port)
            + "/#"
            + key
            + '")</script>'
        ).encode("utf-8"),
    )
    subprocess.run(["/usr/bin/open", str(launch_file)], check=True)
