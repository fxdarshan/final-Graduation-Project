"""Loads the embedding model. Phase 2 joins this with BoloSIP's full embedder in `ported`."""

from __future__ import annotations

from pathlib import Path
from typing import Any

MODEL = "nomic-ai/nomic-embed-text-v1.5"
DIMENSIONS = 768


def load(cache_dir: Path, *, allow_download: bool = False) -> Any | None:
    """Return a working model, or None if it isn't cached. Only the image build downloads."""
    from fastembed import TextEmbedding

    try:
        model = TextEmbedding(MODEL, cache_dir=str(cache_dir), local_files_only=not allow_download)
        vector = next(iter(model.embed(["search_query: What are DP charges?"])))
    except Exception:  # not cached, offline or a broken download
        return None
    return model if len(vector) == DIMENSIONS else None
