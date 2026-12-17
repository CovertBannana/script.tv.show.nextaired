#!/usr/bin/env python3
"""Build an installable Kodi add-on ZIP from the repo root.

The ZIP contains a single top-level folder named after the add-on id,
which is what Kodi's "Install from zip file" expects. Development-only
files (tests, tools, README, VCS data) are excluded.
"""

import os
import re
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXCLUDE_DIRS = {".git", "tests", "tools", "dist", "__pycache__"}
EXCLUDE_FILES = {"README.md", ".gitignore"}


def addon_id_and_version():
    with open(os.path.join(ROOT, "addon.xml"), encoding="utf-8") as fh:
        text = fh.read()
    tag = re.search(r"<addon\s[^>]*>", text).group(0)
    addon_id = re.search(r'id="([^"]+)"', tag).group(1)
    version = re.search(r'version="([^"]+)"', tag).group(1)
    return addon_id, version


def main():
    addon_id, version = addon_id_and_version()
    dist = os.path.join(ROOT, "dist")
    os.makedirs(dist, exist_ok=True)
    out = os.path.join(dist, "%s-%s.zip" % (addon_id, version))
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDE_DIRS)
            for name in sorted(filenames):
                if name in EXCLUDE_FILES or name.endswith((".pyc", ".zip")):
                    continue
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, ROOT)
                zf.write(full, os.path.join(addon_id, rel))
                count += 1
    print("Wrote %s (%d files)" % (out, count))


if __name__ == "__main__":
    main()
