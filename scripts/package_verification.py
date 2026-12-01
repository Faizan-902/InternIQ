"""Create a minimal, reproducible Vercel bundle from canonical source modules."""

import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".verification-deploy"
FILES = [
    "backend/portal_engine.py",
    "tools/schemas.py",
    "tools/ranker.py",
    "tools/eligibility.py",
    "tools/scam_check.py",
    "tools/docgen.py",
    "tools/llm.py",
    "agent/verifier.py",
]
OUT.mkdir(exist_ok=True)
manifest = {}
for name in FILES:
    target = OUT / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / name, target)
    manifest[name] = hashlib.sha256(target.read_bytes()).hexdigest()
(OUT / "app.py").write_text("from backend.portal_engine import app\n")
(OUT / "requirements.txt").write_text(
    "fastapi==0.165.0\npydantic==2.14.3\nhttpx==0.28.1\nnumpy==2.4.6\nscikit-learn==1.9.1\n"
)
(OUT / ".python-version").write_text("3.12\n")
(OUT / "vercel.json").write_text(
    json.dumps(
        {
            "framework": "fastapi",
            "regions": ["sin1"],
            "functions": {"app.py": {"maxDuration": 60}},
        },
        indent=2,
    )
)
(OUT / "source_manifest.json").write_text(json.dumps(manifest, indent=2))
print("Verification bundle prepared; canonical source hashes recorded.")
