"""Real, bounded hosted-model acceptance using synthetic data only.

Never mocks the provider or substitutes deterministic results. Does not connect to
the hosted application database. This is component acceptance, not browser proof.
Use --env-file for an untracked operator configuration. No secret is printed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.docgen import generate_application_draft_llm
from tools.fetchers.job_search import QueryCache, SearchQuery, search_opportunities
from tools.hosted_llm import HostedDraftModel, HostedModel, hosted_provider_status
from tools.llm import ModelFailure, PlanOutput
from tools.persistence import SQLiteBackend
from tools.preparation import assess_answer, generate_preparation
from tools.resume_intelligence import extract_profile_ai
from tools.schemas import Education, Listing, Profile


class BoundedTransport(httpx.BaseTransport):
    def __init__(self):
        self.actual_requests = 0
        self.transport = httpx.HTTPTransport()

    def handle_request(self, request):
        if self.actual_requests >= 14:
            raise ModelFailure("hosted_acceptance_request_limit")
        self.actual_requests += 1
        return self.transport.handle_request(request)

    def close(self):
        self.transport.close()


def run(*, include_live_search=False):
    receipt = {"observed_at": datetime.now(UTC).isoformat(), "data": "synthetic_only",
        "scope": "Actual hosted component calls; not full website/worker or participant acceptance",
        "status": "blocked", "checks": [], "live_search": [], "actual_model_requests": 0}
    os.environ["INTERNIQ_RUNTIME_MODE"] = "production"
    status = hosted_provider_status()
    receipt["configuration"] = status
    if status["mode"] != "hosted" or not status["ready"]:
        receipt["reason"] = status.get("reason") or "hosted_provider_not_configured"
        return receipt
    transport = BoundedTransport()
    stage = "planning"
    try:
        with httpx.Client(transport=transport, trust_env=False) as client, tempfile.TemporaryDirectory(prefix="interniq-hosted-") as scratch:
            adapter = HostedModel.from_env(client=client)
            draft_model = HostedDraftModel.from_env(client=client)
            queries = []
            for goal in ["Machine learning PyTorch internship in India", "Frontend React TypeScript internship in India"]:
                plan = adapter.complete(PlanOutput,
                    "Call search_opportunities for the supplied synthetic goal. Use only job_search as target_sources. Return specific internship search queries and no personal information.",
                    json.dumps({"goal": goal}), tool_name="search_opportunities")
                if set(plan.target_sources) != {"job_search"}:
                    raise ModelFailure("invalid_hosted_acceptance_sources")
                queries.append(plan.queries[0])
            if queries[0].casefold() == queries[1].casefold():
                raise ModelFailure("hosted_goals_did_not_change_queries")
            receipt["checks"].append("distinct_goals_produce_distinct_real_function_calls")
            receipt["queries"] = queries
            if include_live_search:
                stage = "live_search"
                cache = QueryCache(backend=SQLiteBackend(str(Path(scratch) / "public-cache.db")))
                try:
                    for query in queries:
                        result = search_opportunities(SearchQuery(query=query, provider=os.getenv("JOB_SEARCH_PROVIDER", "adzuna"), limit=5), cache=cache)
                        receipt["live_search"].append({"status": result.status, "count": len(result.listings),
                            "query": query, "reason": result.reason, "provider": result.provider})
                finally:
                    cache.close()
            stage = "resume_extraction"
            extracted = extract_profile_ai(
                b"Synthetic Learner\nfixture@example.invalid\nB.Tech Computer Science\nFixture University\nGraduation: 2027\nCGPA: 8.2/10\nSkills: Python, SQL\n",
                "synthetic.txt", "synthetic-hosted-fixture", consent_to_hosted_processing=True, model=adapter)
            if extracted.profile.confirmed_by_user or not {"Python", "SQL"}.issubset(extracted.profile.skills):
                raise ModelFailure("hosted_extraction_acceptance_failed")
            receipt["checks"].append("actual_quoted_resume_extraction_remains_unconfirmed")
            profile = Profile(profile_id="synthetic-hosted-fixture", full_name="Synthetic Learner", email="fixture@example.invalid",
                skills=["Python", "SQL"], education=[Education(degree="B.Tech Computer Science", institution="Fixture University",
                    graduation_year=2027, cgpa=8.2, max_cgpa=10)])
            listing = Listing(listing_id="synthetic-role", source_id="csv", source_record_id="synthetic-role",
                canonical_url="https://example.com/synthetic-fixture", title="Python Intern", organization="Synthetic Employer",
                description="Synthetic engineering fixture, not a live vacancy. Build Python and SQL tools.", required_skills=["Python", "SQL"], deadline="2030-12-31")
            stage = "grounded_drafting"
            draft = generate_application_draft_llm(listing, profile, draft_model, max_regeneration_attempts=2)
            if not draft.is_fully_grounded or draft.generation_metadata.get("fallback") or draft.generation_metadata.get("backend") != "model":
                raise ModelFailure("hosted_grounded_drafting_acceptance_failed")
            receipt["claim_audit"] = {"claims": len(draft.claims), "unsupported": draft.unsupported_claim_count}
            receipt["checks"].append("actual_hosted_draft_passes_independent_claim_audit_without_fallback")
            stage = "preparation"
            plan = generate_preparation(profile, listing, consent=True, model=adapter)
            assessment = assess_answer(plan.questions[0], "I would validate inputs, write unit tests and use bounded retries for transient failures.", consent=True, model=adapter)
            receipt["checks"].append("actual_preparation_questions_and_excerpt_checked_assessment")
            receipt["assessment"] = {"criteria": len(assessment.judgments)}
            receipt["provider_metadata"] = [adapter.metadata, draft_model.metadata]
            receipt["status"] = "passed" if not include_live_search or all(r["status"] in {"ok", "empty"} for r in receipt["live_search"]) else "partial_search_blocked"
    except (RuntimeError, ValueError, TypeError, OSError, httpx.HTTPError) as exc:
        code = str(exc) if isinstance(exc, ModelFailure) else "hosted_acceptance_failed"
        receipt.update(status="failed", stage=stage, reason=code if re.fullmatch(r"[a-z0-9_]{1,120}", code) else "hosted_acceptance_failed")
    finally:
        receipt["actual_model_requests"] = transport.actual_requests
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--include-live-search", action="store_true")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.env_file:
        load_dotenv(args.env_file, override=False)
    result = run(include_live_search=args.include_live_search)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "hosted-acceptance.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"status": result["status"], "checks": len(result["checks"]), "actual_model_requests": result["actual_model_requests"], "reason": result.get("reason")}, indent=2))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
