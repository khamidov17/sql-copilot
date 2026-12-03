"""Disk cache (.cache/llm) and committed replay cache (evals/cache/*.jsonl.gz) for LLM calls."""

from __future__ import annotations

import gzip
import hashlib
import json
import threading
from pathlib import Path
from typing import Any

from sql_copilot.config import ROOT

CACHE_DIR = ROOT / ".cache" / "llm"
REPLAY_DIR = ROOT / "evals" / "cache"


class CacheMiss(RuntimeError):
    pass


def make_key(provider: str, model: str, messages: list[tuple[str, str]], schema: dict) -> str:
    blob = json.dumps([provider, model, messages, schema], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()


class LLMCache:
    def __init__(self) -> None:
        self._replay: dict[str, Any] | None = None
        self._lock = threading.Lock()
        self.used: dict[str, Any] = {}  # entries touched in this process (for recording)

    def _load_replay(self) -> dict[str, Any]:
        if self._replay is None:
            data: dict[str, Any] = {}
            for f in sorted(REPLAY_DIR.glob("*.jsonl.gz")):
                with gzip.open(f, "rt", encoding="utf-8") as fh:
                    for line in fh:
                        rec = json.loads(line)
                        data[rec["k"]] = rec["v"]
            self._replay = data
        return self._replay

    def get(self, key: str, replay_only: bool) -> Any | None:
        if replay_only:
            hit = self._load_replay().get(key)
            if hit is None:
                raise CacheMiss(f"replay cache miss for {key[:12]}")
            with self._lock:
                self.used[key] = hit
            return hit
        p = CACHE_DIR / key[:2] / f"{key}.json"
        if p.exists():
            val = json.loads(p.read_text())
        else:
            val = self._load_replay().get(key) if REPLAY_DIR.exists() else None
        if val is not None:
            with self._lock:
                self.used[key] = val
        return val

    def put(self, key: str, value: Any) -> None:
        p = CACHE_DIR / key[:2] / f"{key}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value))
        with self._lock:
            self.used[key] = value

    def dump_used(self, path: Path) -> int:
        """Write every entry used in this process to a compressed jsonl (replay cache)."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8", compresslevel=9) as fh:
            for k in sorted(self.used):
                fh.write(json.dumps({"k": k, "v": self.used[k]}, ensure_ascii=False) + "\n")
        return len(self.used)


cache = LLMCache()
