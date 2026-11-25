"""PathGuard: every file path the model gives us is resolved and checked against allowed roots."""

from __future__ import annotations

from pathlib import Path

from .errors import ToolError


class PathGuard:
    def __init__(self, roots: dict[str, Path]):
        self.roots = {alias: root.resolve() for alias, root in roots.items()}

    def describe(self) -> str:
        return ", ".join(f"{alias} = {root}" for alias, root in self.roots.items())

    def resolve(self, raw: str) -> Path:
        """Turn 'Downloads/report.pdf', 'samples', or an absolute path into a checked Path."""
        if not raw or not raw.strip():
            raise ToolError("bad_path", "No path was given.")
        text = raw.strip().strip('"').replace("\\", "/")

        head, _, rest = text.partition("/")
        alias = head.lower().rstrip(":")
        alias = {"sample-files": "samples", "sample files": "samples", "download": "downloads",
                 "document": "documents", "my documents": "documents"}.get(alias, alias)

        if alias in self.roots:
            candidate = self.roots[alias] / rest if rest else self.roots[alias]
        else:
            candidate = Path(text)
            if not candidate.is_absolute():
                # Relative paths are taken relative to the sample folder (the demo sandbox).
                candidate = self.roots["samples"] / candidate

        resolved = candidate.resolve()
        if not self.is_allowed(resolved):
            raise ToolError(
                "outside_allowed_folders",
                f"I'm not allowed to touch {resolved}. I can only work in: "
                + ", ".join(a.capitalize() for a in self.roots),
            )
        return resolved

    def is_allowed(self, path: Path) -> bool:
        path = path.resolve()
        return any(path == root or path.is_relative_to(root) for root in self.roots.values())

    def pretty(self, path: Path) -> str:
        """Short, speakable form: 'Downloads/report.pdf'."""
        path = path.resolve()
        best: tuple[int, str] | None = None
        for alias, root in self.roots.items():
            if path == root or path.is_relative_to(root):
                depth = len(root.parts)
                if best is None or depth > best[0]:
                    rel = path.relative_to(root).as_posix()
                    label = "Sample files" if alias == "samples" else alias.capitalize()
                    best = (depth, label if rel == "." else f"{label}/{rel}")
        return best[1] if best else str(path)
