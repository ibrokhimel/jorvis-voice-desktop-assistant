"""Document tools: read text out of PDF/DOCX/TXT/MD, save Markdown."""

from __future__ import annotations

import asyncio
import re
import subprocess
from datetime import datetime
from pathlib import Path

from . import ToolContext, ToolError, tool
from .files import unique_path

MAX_CHARS = 15000
TEXT_EXT = {".txt", ".md", ".csv", ".json", ".log", ".py", ".html"}


def _read_pdf(p: Path) -> tuple[str, int]:
    from pypdf import PdfReader

    reader = PdfReader(str(p))
    pages = [(page.extract_text() or "") for page in reader.pages]
    return "\n\n".join(pages), len(pages)


def _read_docx(p: Path) -> tuple[str, int]:
    import docx

    d = docx.Document(str(p))
    return "\n".join(par.text for par in d.paragraphs), 0


def extract_text(p: Path) -> tuple[str, int]:
    ext = p.suffix.lower()
    if ext == ".pdf":
        return _read_pdf(p)
    if ext == ".docx":
        return _read_docx(p)
    if ext in TEXT_EXT:
        return p.read_text(encoding="utf-8", errors="replace"), 0
    raise ToolError("unsupported_type", f"I can't read {ext or 'this'} files yet.",
                    "I can read PDF, Word (.docx), text and Markdown files.")


@tool(
    "read_document",
    "Read the text of a document (PDF, DOCX, TXT, MD) so you can summarize or answer questions about it.",
    {"path": {"type": "string", "description": "Document path."}},
    ["path"],
    title=lambda a: f"Read {Path(a.get('path', 'document')).name}",
)
async def read_document(ctx: ToolContext, path: str) -> dict:
    p = ctx.guard.resolve(path)
    if not p.is_file():
        raise ToolError("not_found", f"I couldn't find {ctx.guard.pretty(p)}.")
    await ctx.progress(f"Extracting text from {p.name}")
    try:
        text, pages = await asyncio.to_thread(extract_text, p)
    except ToolError:
        raise
    except Exception as exc:  # corrupted / encrypted files
        raise ToolError("read_failed", f"I couldn't read {p.name}: {exc}") from exc
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise ToolError("no_text", f"{p.name} has no readable text (it may be a scanned image).")
    truncated = len(text) > MAX_CHARS
    return {
        "ok": True,
        "document": ctx.guard.pretty(p),
        "pages": pages or None,
        "characters": len(text),
        "truncated": truncated,
        "text": text[:MAX_CHARS],
    }


def _slug(title: str) -> str:
    s = re.sub(r"[^\w\s-]", "", title).strip()
    return re.sub(r"\s+", " ", s)[:60] or "Jorvis note"


@tool(
    "save_markdown",
    "Save text as a Markdown (.md) document. Never overwrites: if the name is taken, a numbered copy is created.",
    {
        "title": {"type": "string", "description": "Document title (also used for the file name)."},
        "content": {"type": "string", "description": "Markdown body (headings, bullet points, sources)."},
        "folder": {"type": "string", "description": "Where to save. Default 'documents'."},
        "file_name": {"type": "string", "description": "Optional file name; '.md' is added if missing."},
        "open_after": {"type": "boolean", "description": "Open it in Notepad afterwards. Default true."},
    },
    ["title", "content"],
    title=lambda a: f"Save “{a.get('title', 'document')}”",
)
async def save_markdown(ctx: ToolContext, title: str, content: str, folder: str = "documents",
                        file_name: str | None = None, open_after: bool = True) -> dict:
    target_dir = ctx.guard.resolve(folder)
    target_dir.mkdir(parents=True, exist_ok=True)
    name = file_name or _slug(title)
    if not name.lower().endswith(".md"):
        name += ".md"
    wanted = target_dir / name
    path = unique_path(wanted)
    body = content.strip()
    if not body.lstrip().startswith("#"):
        body = f"# {title}\n\n{body}"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    path.write_text(f"{body}\n\n---\n*Created by Jorvis on {stamp}.*\n", encoding="utf-8")
    if open_after:
        subprocess.Popen(["notepad.exe", str(path)])
    return {
        "ok": True,
        "saved": ctx.guard.pretty(path),
        "renamed_to_avoid_overwrite": path != wanted,
    }
