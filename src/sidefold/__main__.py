"""Command-line entry point. No third-party runtime packages."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__
from .storage import Problem, data_path, private_dir, read


def doctor():
    from . import editor

    checks = {"version": __version__, "native": {}}
    for name in ("bridge", "VolumeMount", "FinderFavorites", "FolderPicker.app"):
        file = editor.BIN / name
        status = (
            file.exists()
            and subprocess.run(
                ["/usr/bin/codesign", "--verify", "--strict", str(file)],
                capture_output=True,
            ).returncode
            == 0
        )
        checks["native"][name] = bool(status)
    try:
        if read(data_path() / "compat.json"):
            from .client import call

            doc = call("/list")
            rows, view = doc["rows"], doc["groups"]
        else:
            rows = editor.run("list")
            view = editor.groups().view(rows)
        checks.update(
            readable=True,
            favorites=len(rows) - len(view["items"]),
            groups=len(view["items"]),
            issues=len(view["issues"]),
            pending=view["pending"],
        )
    except (OSError, Problem):
        checks["readable"] = False
    print(json.dumps(checks, indent=2))
    return (
        0
        if all(checks["native"].values())
        and checks["readable"]
        and not checks["pending"]
        else 1
    )


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(
        prog="sidefold", description="Organize Finder Favorites locally."
    )
    parser.add_argument("--version", action="version", version=__version__)
    actions = parser.add_subparsers(dest="cmd", required=True)
    for name in ("doctor", "open", "list", "desktop", "serve", "demo"):
        sub = actions.add_parser(name)
        if name in ("serve", "demo"):
            sub.add_argument("--open", action="store_true")
        if name == "serve":
            sub.add_argument(
                "--launchd-port",
                type=int,
                metavar="PORT",
                help="Use a preconfigured launchd Web socket and an existing private access key",
            )
    mcp = actions.add_parser("mcp", help="Start a read-only stdio MCP server")
    mcp.add_argument(
        "--write",
        action="store_true",
        help="Also allow changes to Favorites and groups",
    )
    mcp.add_argument(
        "--volumes", action="store_true", help="Also allow network volume actions"
    )
    args = parser.parse_args(argv)
    if args.cmd == "mcp":
        from .mcp import serve

        serve(args.write, args.volumes)
        return 0
    if args.cmd == "doctor":
        return doctor()
    if args.cmd == "demo":
        # An example is never allowed to read or mutate the real Favorites list.
        os.environ["SIDEFOLD_DEMO"] = "1"
        for key in ("SIDEFOLD_MANAGED", "SIDEFOLD_VISIBILITY_AGENT"):
            os.environ.pop(key, None)
        tmp = tempfile.TemporaryDirectory(prefix="sidefold-demo-")
        os.environ["SIDEFOLD_HOME"] = str(Path(tmp.name).resolve() / "State")
    from .client import call, open_panel
    from .server import serve

    if args.cmd == "serve" and args.launchd_port is not None:
        if (
            sys.platform != "darwin"
            or not 1024 <= args.launchd_port <= 65535
            or args.open
        ):
            parser.error(
                "Socket activation requires macOS, a valid port and no --open flag."
            )
        serve(activated_port=args.launchd_port)
        return 0
    if args.cmd == "list":
        doc = call("/list")
        print(
            json.dumps(
                {"groups": doc["groups"]["items"], "rows": doc["rows"]},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.cmd == "open":
        call("/list")
        open_panel()
        return 0
    launch = args.cmd == "desktop" or getattr(args, "open", False)
    root = private_dir(data_path())
    if read(root / "compat.json"):
        if launch:
            open_panel(root)
        else:
            print("An existing Sidefold service is registered.", file=sys.stderr)
        return 0
    if (root / "service.json").is_file():
        try:
            call("/list")
        except Problem:
            pass
        else:
            if launch:
                open_panel(root)
            return 0

    def ready():
        print(
            "Sidefold is ready. Open the panel with 'sidefold open'.",
            file=sys.stderr,
            flush=True,
        )

    serve(
        launch=launch,
        announce=ready,
        parent=os.getppid() if args.cmd == "desktop" else None,
    )
    return 0


def entry():
    try:
        return main()
    except (Problem, OSError, subprocess.CalledProcessError) as exc:
        print("Sidefold:", str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(entry())
