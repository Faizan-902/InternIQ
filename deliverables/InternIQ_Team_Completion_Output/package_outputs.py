"""Rebuild text exports, checksums and the source archive after build_documents.py."""
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import pymupdf

ROOT = Path(__file__).resolve().parent
for name, expected_pages in [("InternIQ_Report_Updated.pdf", 5), ("InternIQ_Presentation_Updated.pdf", 8)]:
    with pymupdf.open(ROOT / name) as document:
        assert len(document) == expected_pages
        assert document.get_toc(), "Missing PDF navigation"
        assert all(page.get_text().strip() for page in document)
        if "Report" in name:
            urls = [link.get("uri", "") for page in document for link in page.get_links()]
            assert any("github.com/Faizan-902/InternIQ/actions/runs/" in url for url in urls)
        text = "\n\n".join("\n".join(line.rstrip() for line in page.get_text().splitlines()) for page in document)
        (ROOT / (name + ".txt")).write_text(text + "\n")
files = sorted(p for p in ROOT.iterdir() if p.is_file() and p.suffix in {".pdf", ".html", ".md", ".py", ".json", ".txt"} and p.name != "File_Verification.json")
files += sorted(p for p in (ROOT / "evidence").rglob("*") if p.is_file())
manifest = {str(p.relative_to(ROOT)): {"sha256": sha256(p.read_bytes()).hexdigest(), "bytes": p.stat().st_size} for p in files}
verification = ROOT / "File_Verification.json"
verification.write_text(json.dumps(manifest, indent=2) + "\n")
archive_path = ROOT / "InternIQ_Updated_Documents_and_Sources.zip"
with ZipFile(archive_path, "w", ZIP_DEFLATED) as archive:
    for path in files + [verification] + sorted((ROOT / "assets").rglob("*")):
        if path.is_file():
            archive.write(path, path.relative_to(ROOT))
with ZipFile(archive_path) as archive:
    assert archive.testzip() is None
    for name, item in manifest.items():
        assert sha256(archive.read(name)).hexdigest() == item["sha256"]
print(f"Verified 13 PDF pages, {len(manifest)} files and source archive")
