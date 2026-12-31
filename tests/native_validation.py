"""Exercise only the native URL and name parsers, compiled with VALIDATE_ONLY."""

import subprocess
from pathlib import Path

validator = Path(__file__).resolve().parents[1] / "build/validate-volume"
cases = [
    (
        [],
        True,
        [
            "smb://storage.invalid/Media",
            "smb://member@storage.invalid/Photo%20Library",
            "https://storage.invalid:8443/dav/",
            "http://storage.invalid/data",
        ],
    ),
    (
        [],
        False,
        [
            "",
            "smb://storage.invalid/",
            "smb://storage.invalid/a/../b",
            "smb://storage.invalid/share?name=test",
            "smb://storage.invalid/a#part",
            "smb://storage.invalid/%00",
            "file:///tmp/folder",
            "smb://storage.invalid:65537/Media",
            "smb://storage.invalid/a\nb",
            "smb://storage.invalid/a//b",
            "https://storage.invalid/a\\b",
        ],
    ),
    (["unmount"], True, ["/Volumes/Media", "/Volumes/公开 资料"]),
    (
        ["unmount"],
        False,
        [
            "/",
            "/Volumes/",
            "/Volumes/../",
            "/Volumes/Media/Folder",
            "/Volumes/.",
            "/Volumes/..",
            "/dev/disk",
            "/Volumes/Media\nX",
        ],
    ),
    (["invalid"], False, ["/Volumes/Media"]),
]
count = 0
for args, ok, examples in cases:
    for value in examples:
        r = subprocess.run(
            [str(validator), *args],
            input=value.encode(),
            capture_output=True,
            timeout=3,
        )
        assert r.returncode == (0 if ok else 2), (value, r.returncode)
        assert not r.stdout and not r.stderr
        count += 1
print(f"Native mount validation passed for {count} cases. No volume operations.")
