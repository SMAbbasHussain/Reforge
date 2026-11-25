"""Repository intelligence: snapshots, indexing, analysis and retrieval (docs 8, 9)."""

from reforge_api.intelligence.analysis import analyze_snapshot, latest_analysis
from reforge_api.intelligence.freshness import cache_is_fresh, evict_snapshots, revalidate_snapshot
from reforge_api.intelligence.indexing import (
    SourceFile,
    detect_license,
    enumerate_source_files,
    extract_symbols,
    parse_manifest,
)
from reforge_api.intelligence.retrieval import RetrievalHit, hybrid_search
from reforge_api.intelligence.snapshots import acquire_snapshot, read_snapshot_files

__all__ = [
    "RetrievalHit",
    "SourceFile",
    "acquire_snapshot",
    "analyze_snapshot",
    "cache_is_fresh",
    "detect_license",
    "enumerate_source_files",
    "evict_snapshots",
    "extract_symbols",
    "hybrid_search",
    "latest_analysis",
    "parse_manifest",
    "read_snapshot_files",
    "revalidate_snapshot",
]
