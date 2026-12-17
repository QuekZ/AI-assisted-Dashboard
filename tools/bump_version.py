"""
Erhöht die Versionsnummer in der Datei VERSION.

    python tools/bump_version.py          # 1.0 -> 1.1  (Standard, auch per Git-Hook bei jedem Commit)
    python tools/bump_version.py major    # 1.4 -> 2.0
    python tools/bump_version.py set 1.5  # Version direkt setzen
"""
import re
import sys
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "VERSION"


def main(args):
    quiet = "--quiet" in args
    args = [a for a in args if a != "--quiet"]
    current = FILE.read_text(encoding="utf-8").strip() if FILE.exists() else "1.0"
    m = re.fullmatch(r"(\d+)\.(\d+)", current)
    if not m:
        sys.exit(f"Ungültige Version in VERSION: {current!r} (erwartet z. B. 1.0)")
    major, minor = int(m.group(1)), int(m.group(2))
    cmd = args[0] if args else "minor"
    if cmd == "major":
        new = f"{major + 1}.0"
    elif cmd == "set" and len(args) > 1 and re.fullmatch(r"\d+\.\d+", args[1]):
        new = args[1]
    elif cmd == "minor":
        new = f"{major}.{minor + 1}"
    else:
        sys.exit(__doc__)
    FILE.write_text(new + "\n", encoding="utf-8")
    if not quiet:
        print(f"Version: {current} -> {new}")


if __name__ == "__main__":
    main(sys.argv[1:])
