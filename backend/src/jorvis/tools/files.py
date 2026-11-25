"""File-system tools: find, open, create, move, rename, organize, delete."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from send2trash import send2trash

from . import ToolContext, ToolError, tool

CATEGORIES: dict[str, set[str]] = {
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".odt"},
    "Spreadsheets": {".xls", ".xlsx", ".csv", ".ods"},
    "Presentations": {".ppt", ".pptx", ".odp"},
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".heic"},
    "Audio": {".mp3", ".wav", ".flac", ".m4a", ".ogg"},
    "Video": {".mp4", ".mov", ".mkv", ".avi", ".webm"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Code": {".py", ".js", ".ts", ".json", ".html", ".css", ".ps1", ".sh"},
    "CAD": {".fcstd", ".step", ".stp", ".stl", ".iges", ".dxf"},
}


def category_of(path: Path) -> str:
    ext = path.suffix.lower()
    for name, exts in CATEGORIES.items():
        if ext in exts:
            return name
    return "Other"


def unique_path(path: Path) -> Path:
    """'report.md' -> 'report (2).md' if taken. Jorvis never silently overwrites."""
    if not path.exists():
        return path
    n = 2
    while True:
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def _info(ctx: ToolContext, p: Path) -> dict:
    st = p.stat()
    return {
        "path": ctx.guard.pretty(p),
        "name": p.name,
        "type": "folder" if p.is_dir() else p.suffix.lower().lstrip(".") or "file",
        "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
        "size_kb": round(st.st_size / 1024, 1) if p.is_file() else None,
    }


def _require_exists(ctx: ToolContext, p: Path) -> None:
    if not p.exists():
        raise ToolError("not_found", f"I couldn't find {ctx.guard.pretty(p)}.",
                        "Ask me to list the folder to see what's there.")


@tool(
    "open_folder",
    "Open a folder in Windows File Explorer. Optionally highlight one file inside it.",
    {
        "path": {"type": "string", "description": "Folder, e.g. 'Downloads', 'samples/Sorted' or an absolute path."},
        "select_file": {"type": "string", "description": "Optional file path to highlight in Explorer."},
    },
    ["path"],
    title=lambda a: f"Open {a.get('path', 'folder')}",
)
async def open_folder(ctx: ToolContext, path: str, select_file: str | None = None) -> dict:
    folder = ctx.guard.resolve(path)
    _require_exists(ctx, folder)
    if folder.is_file():
        select_file, folder = str(folder), folder.parent
    if select_file:
        target = ctx.guard.resolve(select_file)
        _require_exists(ctx, target)
        subprocess.Popen(["explorer", f"/select,{target}"])
    else:
        os.startfile(folder)  # noqa: S606 - opening a user folder is the point
    return {"ok": True, "opened": ctx.guard.pretty(folder)}


@tool(
    "find_files",
    "List or search files in a folder. Use sort_by='modified' to find the most recent file.",
    {
        "path": {"type": "string", "description": "Folder to search, e.g. 'Downloads'."},
        "pattern": {"type": "string", "description": "Glob on the file name, e.g. '*.pdf' or '*report*'. Default '*'."},
        "sort_by": {"type": "string", "enum": ["modified", "name", "size"], "description": "Default 'modified' (newest first)."},
        "recursive": {"type": "boolean", "description": "Search subfolders too. Default false."},
        "limit": {"type": "integer", "description": "Max results. Default 10."},
    },
    ["path"],
    title=lambda a: f"Search {a.get('path', '')} for {a.get('pattern') or 'files'}",
)
async def find_files(ctx: ToolContext, path: str, pattern: str = "*", sort_by: str = "modified",
                     recursive: bool = False, limit: int = 10) -> dict:
    folder = ctx.guard.resolve(path)
    _require_exists(ctx, folder)
    if not folder.is_dir():
        raise ToolError("not_a_folder", f"{ctx.guard.pretty(folder)} is a file, not a folder.")

    def scan() -> list[Path]:
        it = folder.rglob(pattern or "*") if recursive else folder.glob(pattern or "*")
        return [p for p in it if not p.name.startswith(("~$", "."))]

    items = await asyncio.to_thread(scan)
    key = {"modified": lambda p: -p.stat().st_mtime, "name": lambda p: p.name.lower(),
           "size": lambda p: -(p.stat().st_size if p.is_file() else 0)}.get(sort_by, lambda p: -p.stat().st_mtime)
    items.sort(key=key)
    total = len(items)
    shown = [_info(ctx, p) for p in items[: max(1, min(limit or 10, 50))]]
    await ctx.progress(f"Found {total} item{'s' if total != 1 else ''}")
    return {"ok": True, "folder": ctx.guard.pretty(folder), "total": total, "items": shown}


@tool(
    "open_file",
    "Open a file with its default application (e.g. PDF viewer, Notepad for .md/.txt).",
    {"path": {"type": "string", "description": "File to open."}},
    ["path"],
    title=lambda a: f"Open {Path(a.get('path', 'file')).name}",
)
async def open_file(ctx: ToolContext, path: str) -> dict:
    p = ctx.guard.resolve(path)
    _require_exists(ctx, p)
    if p.suffix.lower() in {".md", ".txt", ".log", ".csv", ".json"}:
        subprocess.Popen(["notepad.exe", str(p)])
    else:
        os.startfile(p)  # noqa: S606
    return {"ok": True, "opened": ctx.guard.pretty(p)}


@tool(
    "create_folder",
    "Create a new folder (parents are created as needed).",
    {"path": {"type": "string", "description": "New folder, e.g. 'samples/Sorted'."}},
    ["path"],
    title=lambda a: f"Create folder {Path(a.get('path', '')).name}",
)
async def create_folder(ctx: ToolContext, path: str) -> dict:
    p = ctx.guard.resolve(path)
    existed = p.exists()
    if existed and not p.is_dir():
        raise ToolError("exists_as_file", f"{ctx.guard.pretty(p)} already exists as a file.")
    p.mkdir(parents=True, exist_ok=True)
    return {"ok": True, "folder": ctx.guard.pretty(p), "already_existed": existed}


@tool(
    "rename_file",
    "Rename one file or folder (stays in the same folder).",
    {"path": {"type": "string"}, "new_name": {"type": "string", "description": "New name including extension."}},
    ["path", "new_name"],
    title=lambda a: f"Rename to {a.get('new_name', '')}",
)
async def rename_file(ctx: ToolContext, path: str, new_name: str) -> dict:
    p = ctx.guard.resolve(path)
    _require_exists(ctx, p)
    if any(c in new_name for c in '\\/:*?"<>|'):
        raise ToolError("bad_name", f"'{new_name}' isn't a valid Windows file name.")
    target = p.with_name(new_name)
    if target.exists():
        raise ToolError("name_taken", f"{target.name} already exists there.", "Pick a different name.")
    p.rename(target)
    return {"ok": True, "renamed_to": ctx.guard.pretty(target)}


async def _do_moves(ctx: ToolContext, moves: list[tuple[Path, Path]]) -> dict:
    done: list[str] = []
    for i, (src, dst) in enumerate(moves, 1):
        await ctx.pace()  # cancellation point: Stop halts between files
        dst.parent.mkdir(parents=True, exist_ok=True)
        final = unique_path(dst)
        await asyncio.to_thread(shutil.move, str(src), str(final))
        done.append(f"{src.name} -> {ctx.guard.pretty(final.parent)}")
        await ctx.progress(f"Moved {i}/{len(moves)}: {src.name}")
    return {"ok": True, "moved": len(done), "details": done}


@tool(
    "move_files",
    "Move one or more files into a destination folder. Moving more than one file requires user confirmation.",
    {
        "files": {"type": "array", "items": {"type": "string"}, "description": "Files to move."},
        "destination": {"type": "string", "description": "Destination folder (created if missing)."},
    },
    ["files", "destination"],
    title=lambda a: f"Move {len(a.get('files') or [])} file(s)",
)
async def move_files(ctx: ToolContext, files: list[str], destination: str) -> dict:
    dest = ctx.guard.resolve(destination)
    if dest.exists() and not dest.is_dir():
        raise ToolError("not_a_folder", f"{ctx.guard.pretty(dest)} is a file, not a folder.")
    sources = [ctx.guard.resolve(f) for f in files]
    for s in sources:
        _require_exists(ctx, s)
    moves = [(s, dest / s.name) for s in sources]
    if len(moves) <= 1:
        return await _do_moves(ctx, moves)
    return await ctx.ask_confirmation(
        f"Move {len(moves)} files to {ctx.guard.pretty(dest)}?",
        [s.name for s in sources],
        lambda: _do_moves(ctx, moves),
    )


@tool(
    "organize_folder",
    "Sort the files in a folder into subfolders by type (Documents, Images, ...) or by month. Requires user confirmation.",
    {
        "path": {"type": "string", "description": "Folder whose files should be organized."},
        "by": {"type": "string", "enum": ["type", "month"], "description": "Default 'type'."},
        "into": {"type": "string", "description": "Optional folder name to put the groups in, e.g. 'Sorted'. Default: inside the same folder."},
    },
    ["path"],
    title=lambda a: f"Organize {a.get('path', '')} by {a.get('by', 'type')}",
)
async def organize_folder(ctx: ToolContext, path: str, by: str = "type", into: str | None = None) -> dict:
    folder = ctx.guard.resolve(path)
    _require_exists(ctx, folder)
    base = ctx.guard.resolve(str(folder / into)) if into else folder
    files = sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith(("~$", ".")))
    if not files:
        raise ToolError("nothing_to_do", f"There are no loose files in {ctx.guard.pretty(folder)} to organize.")

    def group(p: Path) -> str:
        if by == "month":
            return datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m")
        return category_of(p)

    moves = [(p, base / group(p) / p.name) for p in files]
    summary: dict[str, int] = {}
    for _, dst in moves:
        summary[dst.parent.name] = summary.get(dst.parent.name, 0) + 1
    details = [f"{name}: {count} file{'s' if count != 1 else ''}" for name, count in sorted(summary.items())]
    return await ctx.ask_confirmation(
        f"Organize {len(files)} files in {ctx.guard.pretty(folder)} into {len(summary)} folders?",
        details,
        lambda: _do_moves(ctx, moves),
    )


@tool(
    "delete_files",
    "Move files to the Recycle Bin. ALWAYS requires user confirmation.",
    {"files": {"type": "array", "items": {"type": "string"}}},
    ["files"],
    title=lambda a: f"Delete {len(a.get('files') or [])} file(s)",
)
async def delete_files(ctx: ToolContext, files: list[str]) -> dict:
    targets = [ctx.guard.resolve(f) for f in files]
    for t in targets:
        _require_exists(ctx, t)
        if t in ctx.guard.roots.values():
            raise ToolError("protected", f"I won't delete the whole {ctx.guard.pretty(t)} folder.")

    async def run() -> dict:
        for i, t in enumerate(targets, 1):
            await ctx.pace()
            await asyncio.to_thread(send2trash, str(t))
            await ctx.progress(f"Recycled {i}/{len(targets)}: {t.name}")
        return {"ok": True, "recycled": [t.name for t in targets], "note": "Files are in the Recycle Bin."}

    return await ctx.ask_confirmation(
        f"Move {len(targets)} item{'s' if len(targets) != 1 else ''} to the Recycle Bin?",
        [t.name for t in targets],
        run,
    )
