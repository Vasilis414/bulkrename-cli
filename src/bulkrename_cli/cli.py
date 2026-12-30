"""Command-line interface."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from bulkrename_cli import __version__
from bulkrename_cli.engine import (
    Rename,
    RenameError,
    apply_renames,
    execute,
    find_collisions,
    find_files,
    latest_log,
    plan_renames,
    plan_undo,
)
from bulkrename_cli.rules import CASES, Rules


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bulkrename",
        description="Rename many files at once. Shows a preview unless --apply is given.",
        epilog="{n} in --name, --replace, --prefix or --suffix becomes a running number. "
        "Rules change the name without its extension, in this order: "
        "--name, --find/--replace, --case, --prefix/--suffix.",
        allow_abbrev=False,
    )
    parser.add_argument("folder", nargs="?", type=Path, default=Path("."),
                        help="folder with the files (default: current folder)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="really rename (or undo)")
    mode.add_argument("--json", action="store_true", help="print the dry-run plan as JSON")
    parser.add_argument("--undo", action="store_true",
                        help="revert the latest applied run in this folder")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    which = parser.add_argument_group("choosing files")
    which.add_argument("-e", "--ext", action="append", default=[], metavar="EXT",
                       help="only these extensions, e.g. jpg,png (repeatable)")
    which.add_argument("-r", "--recursive", action="store_true", help="include subfolders")
    which.add_argument("--hidden", action="store_true", help="include hidden files and folders")

    rules = parser.add_argument_group("renaming rules")
    rules.add_argument("--name", metavar="TEMPLATE", help="replace the whole name")
    rules.add_argument("-f", "--find", metavar="REGEX",
                       help="text to replace; files that do not match are left alone")
    rules.add_argument("-t", "--replace", default="", metavar="TEXT",
                       help=r"replacement, may use groups such as \1 (default: remove the match)")
    rules.add_argument("--literal", action="store_true", help="treat --find as plain text")
    rules.add_argument("-i", "--ignore-case", action="store_true", help="ignore case in --find")
    rules.add_argument("--case", choices=sorted(CASES), help="change the letter case")
    rules.add_argument("--prefix", default="", metavar="TEXT", help="add text before the name")
    rules.add_argument("--suffix", default="", metavar="TEXT",
                       help="add text between the name and its extension")
    rules.add_argument("--include-ext", action="store_true",
                       help="let --find and --case change the extension too")

    numbers = parser.add_argument_group("numbering")
    numbers.add_argument("--start", type=int, default=1, metavar="N", help="first {n} (default: 1)")
    numbers.add_argument("--step", type=int, default=1, metavar="N", help="increment (default: 1)")
    numbers.add_argument("--pad", type=int, default=1, metavar="WIDTH",
                         help="zero-pad {n} to this width")
    return parser


def _relative(path: Path, root: Path) -> str:
    return str(path.relative_to(root))


def _print_renames(renames: Sequence[Rename], root: Path) -> None:
    for rename in renames:
        print(f"  {_relative(rename.source, root)} -> {_relative(rename.target, root)}")


def _json_plan(renames: Sequence[Rename], root: Path, missing: Sequence[str] = ()) -> int:
    collisions = find_collisions(renames)
    plan = {
        "renames": [
            {
                "old": r.source.relative_to(root).as_posix(),
                "new": r.target.relative_to(root).as_posix(),
            }
            for r in renames
        ],
        "collisions": collisions,
    }
    if missing:
        plan["missing"] = [Path(name).as_posix() for name in missing]
    print(json.dumps(plan))
    return 1 if collisions else 0


def _files(count: int) -> str:
    return f"{count} file{'' if count == 1 else 's'}"


def _refuse_collisions(renames: Sequence[Rename]) -> None:
    problems = find_collisions(renames)
    if problems:
        raise RenameError(
            "nothing was renamed because of name collisions:\n  " + "\n  ".join(problems)
        )


def _rename(root: Path, rules: Rules, args: argparse.Namespace) -> int:
    extensions: List[str] = [ext for group in args.ext for ext in group.split(",") if ext.strip()]
    files = find_files(root, extensions, args.recursive, args.hidden)
    renames = plan_renames(files, rules)
    if args.json:
        return _json_plan(renames, root)
    if not renames:
        print("Nothing to rename.")
        return 0
    _print_renames(renames, root)
    _refuse_collisions(renames)
    if not args.apply:
        print(f"Dry run: {_files(len(renames))} would be renamed. Add --apply to do it.")
        return 0
    log = apply_renames(root, renames)
    print(f"Renamed {_files(len(renames))}. Undo log: {log.name}")
    return 0


def _undo(root: Path, args: argparse.Namespace) -> int:
    log = latest_log(root)
    renames, missing = plan_undo(log)
    if args.json:
        return _json_plan(renames, root, missing)
    _print_renames(renames, root)
    for name in missing:
        print(f"bulkrename: warning: {name} no longer exists, skipped", file=sys.stderr)
    _refuse_collisions(renames)
    if not args.apply:
        print(f"Dry run: {_files(len(renames))} would be restored. Add --apply to do it.")
        return 0
    execute(renames)
    log.unlink()
    print(f"Restored {_files(len(renames))}.")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        # File names may not be printable in the terminal's encoding.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")

    parser = build_parser()
    args = parser.parse_args(argv)
    settings = {
        "name": args.name,
        "find": args.find,
        "replace": args.replace,
        "literal": args.literal,
        "ignore_case": args.ignore_case,
        "case": args.case,
        "prefix": args.prefix,
        "suffix": args.suffix,
        "include_extension": args.include_ext,
        "start": args.start,
        "step": args.step,
        "pad": args.pad,
    }
    rules = None
    if args.undo:
        if args.name is not None or args.find or args.case or args.prefix or args.suffix:
            parser.error("--undo cannot be combined with renaming rules")
    else:
        try:
            rules = Rules(**settings)
        except ValueError as exc:
            parser.error(str(exc))

    root = args.folder
    try:
        if not root.is_dir():
            raise RenameError(f"not a folder: {root}")
        if rules is None:
            return _undo(root, args)
        return _rename(root, rules, args)
    except (RenameError, ValueError, OSError) as exc:
        sys.stdout.flush()
        print(f"bulkrename: error: {exc}", file=sys.stderr)
        return 1
