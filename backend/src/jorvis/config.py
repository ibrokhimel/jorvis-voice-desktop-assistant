"""Runtime configuration, loaded from the task-level .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# backend/src/jorvis/config.py -> task root is three levels up from this package.
TASK_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(TASK_ROOT / ".env")


def _known_folder(name: str, fallback: str) -> Path:
    """Resolve a Windows known folder (handles OneDrive redirection)."""
    try:
        from win32com.shell import shell, shellcon  # type: ignore[import-not-found]

        return Path(shell.SHGetKnownFolderPath(getattr(shellcon, name)))
    except Exception:
        return Path.home() / fallback


@dataclass
class Settings:
    api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    model: str = field(default_factory=lambda: os.getenv("JORVIS_MODEL", "gemini-3.8-live"))
    voice: str = field(default_factory=lambda: os.getenv("JORVIS_VOICE", "Aoede"))
    host: str = "127.0.0.1"
    port: int = field(default_factory=lambda: int(os.getenv("JORVIS_PORT", "8765")))
    # "auto": NON_BLOCKING tool calls (Jorvis keeps talking while tools run).
    # "blocking": classic request/response tool calls, for models without async tools.
    tool_mode: str = field(default_factory=lambda: os.getenv("JORVIS_TOOL_MODE", "non_blocking"))
    # Pause between steps of bulk file operations, so progress is visible and Stop can land mid-task.
    step_delay: float = field(default_factory=lambda: int(os.getenv("JORVIS_STEP_DELAY_MS", "350")) / 1000)
    log_dir: Path = TASK_ROOT / "logs"

    # Folders Jorvis may touch (decision D15). Aliases let the model say "Downloads".
    roots: dict[str, Path] = field(
        default_factory=lambda: {
            "samples": TASK_ROOT / "demo" / "sample-files",
            "downloads": _known_folder("FOLDERID_Downloads", "Downloads"),
            "documents": _known_folder("FOLDERID_Documents", "Documents"),
            "desktop": _known_folder("FOLDERID_Desktop", "Desktop"),
        }
    )


settings = Settings()
