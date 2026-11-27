"""Per-query ranking metrics on an explicitly synthetic challenge corpus."""

import json
from datetime import date
from pathlib import Path

from eval.reproducibility import file_hash
from eval.run_eval import evaluate_ranking_and_baselines
from tools.schemas import Listing, Preference, Profile

FIXTURE = Path(__file__).parent / "fixtures" / "ranking_queries.json"


def evaluate_queries(path=FIXTURE, *, review_labels=None):
    data = json.loads(Path(path).read_text())
    listings = [Listing.model_validate(item) for item in data["listings"]]
    review = None
    if review_labels is not None:
        from eval.review_labels import analyze_review

        review = analyze_review(review_labels, path)
    results = []
    for query in data["queries"]:
        relevant = (
            set(query["relevant_listing_ids"])
            if review is None
            else {
                row["listing_id"]
                for row in review["resolved_labels"]
                if row["query_id"] == query["query_id"] and row["relevant"] == 1
            }
        )
        items = [
            (listing, {"ground_truth_relevance": int(listing.listing_id in relevant)})
            for listing in listings
        ]
        metrics = evaluate_ranking_and_baselines(
            items,
            Profile.model_validate(query["profile"]),
            Preference.model_validate(query["preference"]),
            date.fromisoformat(data["reference_date"]),
        )
        results.append(
            dict(
                query_id=query["query_id"],
                goal=query["goal"],
                label_rationale=query["label_rationale"],
                relevant_ids=sorted(relevant),
                **metrics,
            )
        )
    macro = {}
    for method in ["hybrid", "keyword_only_baseline", "embedding_only_baseline"]:
        full = [
            q[method]["precision_at_10"]
            for q in results
            if q[method]["precision_at_10"] is not None
        ]
        macro[method] = {
            "macro_precision_at_10": sum(full) / len(full) if full else None,
            "queries_with_ten_results": len(full),
            "total_queries": len(results),
        }
    return {
        "dataset_version": data["dataset_version"],
        "dataset_sha256": file_hash(path),
        "provenance": data["provenance"],
        "independent_human_review": data["independent_human_review"]
        if review is None
        else "supplied_not_authenticated",
        "review_metadata": {
            key: value for key, value in review.items() if key != "resolved_labels"
        }
        if review is not None
        else None,
        "label_method": data["label_method"],
        "limitations": data["limitations"],
        "listing_count": len(listings),
        "query_count": len(results),
        "queries": results,
        "macro": macro,
    }
