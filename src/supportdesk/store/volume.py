"""Counts starts in a file on the volume, which proves that data survives a redeploy."""

from __future__ import annotations

from pathlib import Path


def record_start(data_dir: Path) -> int | None:
    """Add one to the start count. None means the folder can't be written."""
    path = data_dir / "starts.txt"
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        count = int(path.read_text()) + 1 if path.exists() else 1
        temp = path.with_suffix(".tmp")
        temp.write_text(str(count))
        temp.replace(path)
    except (OSError, ValueError):
        return None
    return count
