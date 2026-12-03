"""Version and hash manifests for auditable local evaluation runs."""

import os
import platform
import subprocess
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, distributions, version
from pathlib import Path

from tools.llm import PROMPT_VERSION
from tools.ranker import (
    DEFAULT_WEIGHTS,
    EMBEDDING_MODEL_NAME,
    EMBEDDING_MODEL_REVISION,
    PREPROCESSING_VERSION,
    RANKER_VERSION,
    SEMANTIC_NORMALIZATION,
    semantic_backend,
)

ROOT = Path(__file__).resolve().parents[1]


def file_hash(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def runtime_manifest():
    source = {}
    for directory in [
        "agent",
        "tools",
        "eval",
        "tests",
        "backend",
        "app",
        "web/src",
        "web/tests",
        "web/migrations",
        "web/scripts",
        "scripts",
        "deployment",
    ]:
        for path in sorted((ROOT / directory).rglob("*")):
            if (
                path.is_file()
                and path.suffix
                in {".py", ".csv", ".json", ".ts", ".tsx", ".mjs", ".css", ".sql"}
                and not any(part.endswith("results") for part in path.parts)
                and "__pycache__" not in path.parts
            ):
                source[str(path.relative_to(ROOT))] = file_hash(path)
    for name in [
        "pyproject.toml",
        "requirements.txt",
        "requirements.lock.txt",
        "requirements.linux-arm64.lock.txt",
        "requirements.linux-amd64.lock.txt",
        "requirements.linux-arm64.in",
        "requirements.linux-amd64.in",
        "backend/Dockerfile",
        ".dockerignore",
        "docker-compose.production.yml",
        "web/package.json",
        "web/package-lock.json",
        "web/next.config.mjs",
        "web/vercel.json",
        "config.example.env",
        ".env.example",
    ]:
        if (ROOT / name).exists():
            source[name] = file_hash(ROOT / name)
    try:
        git_head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=ROOT, text=True
            ).strip()
        )
    except (OSError, subprocess.CalledProcessError):
        git_head = None
        dirty = None
    packages = {}
    for name in [
        "pydantic",
        "httpx",
        "numpy",
        "scikit-learn",
        "sentence-transformers",
        "transformers",
        "torch",
        "langgraph",
        "faiss-cpu",
        "langgraph-checkpoint-sqlite",
        "pytest",
    ]:
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "thread_environment": {
            key: os.environ.get(key)
            for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "TOKENIZERS_PARALLELISM")
        },
        "git_head": git_head,
        "working_tree_dirty": dirty,
        "source_sha256": source,
        "source_fingerprint": sha256(str(sorted(source.items())).encode()).hexdigest(),
        "packages": packages,
        "ranker_version": RANKER_VERSION,
        "default_weights": DEFAULT_WEIGHTS,
        "embedding_model": EMBEDDING_MODEL_NAME,
        "embedding_revision": EMBEDDING_MODEL_REVISION,
        "actual_semantic_backend": semantic_backend(),
        "preprocessing_version": PREPROCESSING_VERSION,
        "normalization": SEMANTIC_NORMALIZATION,
        "skill_policy": "weighted present / weighted known; unknown excluded; assessed-weight coverage shown",
        "generation_prompt_version": PROMPT_VERSION,
        "default_generation_backend": "deterministic",
        "seed": 7,
        "device": "cpu",
        "model_download_policy": "local cache only; no remote code",
    }


def write_environment_lock(destination=ROOT / "requirements.lock.txt"):
    entries = sorted(
        {
            f"{d.metadata['Name']}=={d.version}"
            for d in distributions()
            if d.metadata.get("Name") and d.metadata["Name"].lower() != "interniq"
        },
        key=str.casefold,
    )
    Path(destination).write_text(
        "# Frozen verified environment; Python "
        + platform.python_version()
        + " / "
        + platform.system()
        + " "
        + platform.machine()
        + ".\n# Use this lock on a matching platform; model weights are pinned separately.\n"
        + "\n".join(entries)
        + "\n"
    )
