"""Verify the built image offline as its non-root user, without hosted credentials."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="interniq-engine:local")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    try:
        inspected = subprocess.run(["docker", "image", "inspect", args.image], text=True,
            capture_output=True, timeout=30, check=False)
        if inspected.returncode:
            raise RuntimeError("docker_image_inspection_failed")
        image = json.loads(inspected.stdout)[0]
    except (OSError, ValueError, IndexError, RuntimeError, subprocess.TimeoutExpired):
        receipt = {"observed_at": datetime.now(UTC).isoformat(), "all_passed": False,
            "failure": "docker_image_unavailable", "scope": "Local Docker execution; no hosted acceptance"}
        (args.output_dir / "container-verification.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(json.dumps(receipt, indent=2))
        return 1
    if image["Os"] != "linux" or image["Config"]["User"] in {"", "0", "root"}:
        raise SystemExit("A Linux image with a non-root user is required.")
    name = "interniq-owned-verification-" + uuid4().hex
    common = ["docker", "run", "--rm", "--name", name, "--network", "none", "--no-healthcheck", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "--pids-limit", "256", "--memory", "4g",
        "-e", "ENV=development", "-e", "INTERNIQ_RUNTIME_MODE=development", "-e", "LLM_PROVIDER=deterministic",
        "-e", "INTERNIQ_INLINE_WORKER=1",
        "-e", "SQLITE_DB_PATH=/tmp/interniq-test.db", "--entrypoint", "python"]
    probe = "import json,os,platform,numpy as np; from tools.ranker import _get_embedding_model,EMBEDDING_MODEL_REVISION; m=_get_embedding_model(); assert m is not None; v=m.encode(['Python internship']); assert v.shape==(1,384) and np.isfinite(v).all(); print(json.dumps(dict(uid=os.getuid(),python=platform.python_version(),architecture=platform.machine(),embedding_dimension=384,model_revision=EMBEDDING_MODEL_REVISION,offline=True)))"
    receipt = {"observed_at": datetime.now(UTC).isoformat(), "image_size_bytes": image["Size"], "image_id": image["Id"], "architecture": image["Architecture"], "user": image["Config"]["User"],
        "network": "none", "scope": "Local Docker execution, not hosted deployment or live AI acceptance", "all_passed": False}
    try:
        checked = subprocess.run([*common, args.image, "-c", probe], text=True, capture_output=True, timeout=120, check=False)
        (args.output_dir / "embedding-offline.txt").write_text(checked.stdout + checked.stderr)
        if checked.returncode:
            receipt["failure"] = "offline_embedding_probe_failed"
        else:
            with tempfile.TemporaryDirectory(prefix="interniq-linux-test-") as scratch:
                stage = Path(scratch)
                mounts = []
                for folder in ["tests", "web", "eval", "app", "scripts"]:
                    shutil.copytree(ROOT / folder, stage / folder, ignore=shutil.ignore_patterns(
                        "node_modules", ".next", ".env*", "*.tsbuildinfo", "__pycache__", "results", "reference-assets"))
                    mounts += ["--mount", f"type=bind,source={stage / folder},target=/app/{folder},readonly"]
                for file in ["docker-compose.production.yml", "requirements.txt", "requirements.lock.txt", ".env.example"]:
                    shutil.copyfile(ROOT / file, stage / file)
                    mounts += ["--mount", f"type=bind,source={stage / file},target=/app/{file},readonly"]
                tested = subprocess.run([*common, *mounts, args.image, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                    text=True, capture_output=True, timeout=240, check=False)
                (args.output_dir / "pytest-linux.txt").write_text(tested.stdout + tested.stderr)
                receipt["all_passed"] = tested.returncode == 0
                receipt["pytest_exit_code"] = tested.returncode
    except subprocess.TimeoutExpired as exc:
        captured = b"".join(part.encode() if isinstance(part, str) else (part or b"") for part in [exc.stdout, exc.stderr])
        (args.output_dir / "timeout-output.txt").write_bytes(captured)
        receipt["failure"] = "container_verification_timeout"
    finally:
        # Only this invocation's randomly named container is eligible for cleanup.
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)
        (args.output_dir / "container-verification.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt, indent=2))
    return 0 if receipt["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
