"""Prepare blank independent-review records and analyze supplied annotations.

The exported predictions are authored synthetic labels, not human judgements.
Importing a file checks structure and agreement, not reviewer authenticity.
"""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from eval.multi_query import FIXTURE
from eval.reproducibility import file_hash

FIELDS = [
    "dataset_sha256",
    "query_id",
    "listing_id",
    "goal",
    "title",
    "description",
    "reviewer_a",
    "label_a",
    "reviewer_b",
    "label_b",
    "adjudicated_label",
    "adjudication_note",
]


def export_template(destination: Path, fixture=FIXTURE):
    data = json.loads(Path(fixture).read_text())
    digest = file_hash(fixture)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for query in data["queries"]:
            for listing in data["listings"]:
                writer.writerow(
                    {
                        "dataset_sha256": digest,
                        "query_id": query["query_id"],
                        "listing_id": listing["listing_id"],
                        "goal": query["goal"],
                        "title": listing["title"],
                        "description": listing["description"],
                    }
                )


def analyze_review(path: Path, fixture=FIXTURE):
    data = json.loads(Path(fixture).read_text())
    expected = {
        (q["query_id"], l["listing_id"])
        for q in data["queries"]
        for l in data["listings"]
    }
    digest = file_hash(fixture)
    with Path(path).open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    seen = set()
    resolved = []
    pairs = []
    for row in rows:
        key = (row.get("query_id"), row.get("listing_id"))
        if key not in expected or key in seen or row.get("dataset_sha256") != digest:
            raise ValueError(
                "Review rows must uniquely cover the frozen dataset and hash"
            )
        seen.add(key)
        if (
            not row.get("reviewer_a", "").strip()
            or not row.get("reviewer_b", "").strip()
            or row["reviewer_a"].strip() == row["reviewer_b"].strip()
        ):
            raise ValueError("Two distinct reviewer identifiers are required")
        a, b = row.get("label_a"), row.get("label_b")
        if a not in {"0", "1"} or b not in {"0", "1"}:
            raise ValueError("Both reviewers must supply binary relevance labels")
        label = row.get("adjudicated_label", "")
        if a != b and (
            label not in {"0", "1"} or not row.get("adjudication_note", "").strip()
        ):
            raise ValueError(
                "Disagreements require an adjudicated label and explanation"
            )
        if a == b and label not in {"", a}:
            raise ValueError("An agreed label cannot silently be changed")
        pairs.append((a, b))
        resolved.append(
            {
                "query_id": key[0],
                "listing_id": key[1],
                "relevant": int(label or a),
                "reviewer_a": row["reviewer_a"],
                "reviewer_b": row["reviewer_b"],
                "disagreement": a != b,
            }
        )
    if seen != expected:
        raise ValueError("Review must cover every query/listing pair")
    n = len(pairs)
    agreement = sum(a == b for a, b in pairs) / n
    ac = Counter(a for a, b in pairs)
    bc = Counter(b for a, b in pairs)
    chance = sum(ac[c] * bc[c] / n**2 for c in ["0", "1"])
    return {
        "provenance": "supplied_two_reviewer_annotations_not_independently_authenticated",
        "dataset_sha256": digest,
        "review_file_sha256": file_hash(path),
        "pair_count": n,
        "agreement": agreement,
        "cohen_kappa": (agreement - chance) / (1 - chance) if chance < 1 else None,
        "resolved_labels": resolved,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--template", type=Path)
    group.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.template:
        export_template(args.template)
    else:
        if not args.output:
            parser.error("--input requires --output")
        result = analyze_review(args.input)
        with args.output.open("x") as stream:
            json.dump(result, stream, indent=2)
