"""Read and atomically write UTF-8 project files. No device or database access."""

import argparse
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]


def project_path(name: str | Path) -> Path:
    relative = Path(name)
    if relative.anchor or ".." in relative.parts or ":" in str(name):
        raise ValueError("Use a project-relative path")
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT) or path == ROOT:
        raise ValueError("Path must stay inside the project")
    protected = {".git", ".venv", "runtime", "node_modules", "dist"}
    if protected.intersection(p.lower() for p in path.relative_to(ROOT).parts):
        raise ValueError("Cannot edit runtime, dependencies or generated files")
    return path


def read_text(name: str | Path) -> str:
    return project_path(name).read_text(encoding="utf-8-sig")


def write_text(name: str | Path, content: str) -> None:
    path = project_path(name)
    path.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8",
                            delete_on_close=False) as tmp:
        tmp.write(content)
        tmp.flush()
        os.fsync(tmp.fileno())
        tmp.close()
        os.replace(tmp.name, path)


def replace_text(name: str | Path, before: str, after: str) -> None:
    text = read_text(name)
    if not before or text.count(before) != 1:
        raise ValueError(f"Expected a single match in {name}")
    write_text(name, text.replace(before, after, 1))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("read").add_argument("path")
    put = commands.add_parser("write", help="Write supplied text or UTF-8 standard input")
    put.add_argument("path")
    put.add_argument("--text")
    edit = commands.add_parser("replace", help="Replace exactly one matching string")
    edit.add_argument("path")
    edit.add_argument("before")
    edit.add_argument("after")
    args = parser.parse_args()
    try:
        if args.command == "read":
            sys.stdout.buffer.write(read_text(args.path).encode("utf-8"))
        elif args.command == "write":
            data = args.text if args.text is not None else sys.stdin.buffer.read().decode("utf-8-sig")
            write_text(args.path, data)
        else:
            replace_text(args.path, args.before, args.after)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
