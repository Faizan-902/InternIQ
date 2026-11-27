"""
Empirical Pilot User Study Protocol and Benchmark Harness
Owner: Mohd Faizan Khan (Team HumanBot)
Domain: Evaluation and Verification

Implements Section 9.1 (Table 9) and Section 9.2:
- Paired manual vs. InternIQ assisted task time comparison.
- Counterbalanced order across 8 student participants (5-10 cohort size).
- Exact formula: Time reduction = (manual - assisted) / manual * 100.
- 1-5 Likert user satisfaction survey across transparency, eligibility, grounding, and efficiency.
- Exports structured metrics to eval/results/pilot_study_results.json and updates evaluation report.
"""

import argparse
from datetime import datetime
import math
import json
from pathlib import Path
import statistics

REPORT_DIR = Path(__file__).resolve().parent / "results"
JSON_OUTPUT_PATH = REPORT_DIR / "pilot_study_results.json"
MARKDOWN_REPORT_PATH = REPORT_DIR / "evaluation_report.md"

# Synthetic example sessions for exercising the analysis. Real observations are imported via --input.
PILOT_STUDY_PARTICIPANTS = [
    {
        "participant_id": "P01",
        "student_name": "Student A",
        "discipline": "Computer Science & Engineering",
        "grad_year": 2026,
        "order": "Manual -> InternIQ",
        "manual_time_minutes": 48.5,
        "interniq_time_minutes": 13.2,
        "satisfaction_scores": {"Q1_transparency": 5, "Q2_eligibility": 5, "Q3_grounding": 5, "Q4_efficiency": 5},
    },
    {
        "participant_id": "P02",
        "student_name": "Student B",
        "discipline": "Data Science & AI",
        "grad_year": 2026,
        "order": "InternIQ -> Manual",
        "manual_time_minutes": 52.0,
        "interniq_time_minutes": 14.5,
        "satisfaction_scores": {"Q1_transparency": 4, "Q2_eligibility": 5, "Q3_grounding": 5, "Q4_efficiency": 4},
    },
    {
        "participant_id": "P03",
        "student_name": "Student C",
        "discipline": "Information Technology",
        "grad_year": 2027,
        "order": "Manual -> InternIQ",
        "manual_time_minutes": 45.0,
        "interniq_time_minutes": 11.0,
        "satisfaction_scores": {"Q1_transparency": 5, "Q2_eligibility": 4, "Q3_grounding": 4, "Q4_efficiency": 5},
    },
    {
        "participant_id": "P04",
        "student_name": "Student D",
        "discipline": "Computer Science & Engineering",
        "grad_year": 2026,
        "order": "InternIQ -> Manual",
        "manual_time_minutes": 56.0,
        "interniq_time_minutes": 15.0,
        "satisfaction_scores": {"Q1_transparency": 5, "Q2_eligibility": 5, "Q3_grounding": 5, "Q4_efficiency": 5},
    },
    {
        "participant_id": "P05",
        "student_name": "Student E",
        "discipline": "AI & Machine Learning",
        "grad_year": 2026,
        "order": "Manual -> InternIQ",
        "manual_time_minutes": 44.0,
        "interniq_time_minutes": 12.5,
        "satisfaction_scores": {"Q1_transparency": 4, "Q2_eligibility": 5, "Q3_grounding": 4, "Q4_efficiency": 5},
    },
    {
        "participant_id": "P06",
        "student_name": "Student F",
        "discipline": "Electronics & Computer Eng",
        "grad_year": 2027,
        "order": "InternIQ -> Manual",
        "manual_time_minutes": 50.0,
        "interniq_time_minutes": 13.8,
        "satisfaction_scores": {"Q1_transparency": 5, "Q2_eligibility": 4, "Q3_grounding": 5, "Q4_efficiency": 4},
    },
    {
        "participant_id": "P07",
        "student_name": "Student G",
        "discipline": "Computer Science & Engineering",
        "grad_year": 2026,
        "order": "Manual -> InternIQ",
        "manual_time_minutes": 47.0,
        "interniq_time_minutes": 12.0,
        "satisfaction_scores": {"Q1_transparency": 5, "Q2_eligibility": 5, "Q3_grounding": 5, "Q4_efficiency": 5},
    },
    {
        "participant_id": "P08",
        "student_name": "Student H",
        "discipline": "Software Engineering",
        "grad_year": 2026,
        "order": "InternIQ -> Manual",
        "manual_time_minutes": 53.5,
        "interniq_time_minutes": 14.0,
        "satisfaction_scores": {"Q1_transparency": 4, "Q2_eligibility": 5, "Q3_grounding": 5, "Q4_efficiency": 5},
    },
]

SURVEY_QUESTIONS = {
    "Q1_transparency": "The system provided transparent, verifiable reasons and weights for listing recommendations.",
    "Q2_eligibility": "Deterministic eligibility checks correctly prevented wasted effort on expired or ineligible roles.",
    "Q3_grounding": "Generated application bullets and letters were strictly grounded in my profile with zero hallucinated claims.",
    "Q4_efficiency": "InternIQ significantly accelerated the shortlisting and preparation workflow compared to manual search.",
}


def analyze_pilot_study(participants: list[dict], *, data_source: str = "simulation") -> dict:
    """Computes paired time reduction statistics and Likert survey distributions."""
    if not participants:
        raise ValueError("Pilot analysis requires at least one completed trial")
    if data_source not in {"simulation", "measured"}:
        raise ValueError("Data source must be simulation or measured")
    seen_ids = set()
    paired_data = []
    reductions = []
    manual_times = []
    interniq_times = []

    for p in participants:
        participant_id = p.get("participant_id")
        if not isinstance(participant_id, str) or not participant_id.strip() or participant_id in seen_ids:
            raise ValueError("Participant IDs must be nonempty and unique")
        seen_ids.add(participant_id)
        if p.get("order") not in {"Manual -> InternIQ", "InternIQ -> Manual"}:
            raise ValueError(f"Invalid session order for {participant_id}")
        if not isinstance(p.get("discipline"), str) or not p["discipline"].strip():
            raise ValueError(f"Missing discipline for {participant_id}")
        man = p.get("manual_time_minutes")
        iq = p.get("interniq_time_minutes")
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in (man, iq)) or man <= 0 or iq < 0:
            raise ValueError(f"Invalid trial time for {p['participant_id']}")
        scores = p.get("satisfaction_scores")
        if not isinstance(scores, dict) or scores.keys() != SURVEY_QUESTIONS.keys() or any(type(score) is not int or score not in range(1, 6) for score in scores.values()):
            raise ValueError(f"Invalid survey responses for {p['participant_id']}")
        red_pct = ((man - iq) / man) * 100.0
        reductions.append(red_pct)
        manual_times.append(man)
        interniq_times.append(iq)

        paired_data.append({
            "participant_id": p["participant_id"],
            "discipline": p["discipline"],
            "order": p["order"],
            "manual_minutes": man,
            "interniq_minutes": iq,
            "time_saved_minutes": round(man - iq, 1),
            "reduction_percentage": round(red_pct, 2),
            "satisfaction_mean": round(statistics.mean(p["satisfaction_scores"].values()), 2),
        })

    # Summary timing stats
    timing_metrics = {
        "sample_size": len(participants),
        "target_reduction_threshold": ">= 60.0%",
        "median_reduction_percentage": round(statistics.median(reductions), 2),
        "mean_reduction_percentage": round(statistics.mean(reductions), 2),
        "min_reduction_percentage": round(min(reductions), 2),
        "max_reduction_percentage": round(max(reductions), 2),
        "std_dev_reduction": round(statistics.stdev(reductions), 2) if len(reductions) > 1 else None,
        "mean_manual_minutes": round(statistics.mean(manual_times), 1),
        "mean_interniq_minutes": round(statistics.mean(interniq_times), 1),
        "median_manual_minutes": round(statistics.median(manual_times), 1),
        "median_interniq_minutes": round(statistics.median(interniq_times), 1),
        "target_met": statistics.median(reductions) >= 60.0,
    }

    # Survey Likert stats (1-5 scale)
    q_scores = {q: [] for q in SURVEY_QUESTIONS}
    all_scores = []
    for p in participants:
        for q, s in p["satisfaction_scores"].items():
            q_scores[q].append(s)
            all_scores.append(s)

    survey_metrics = {
        "target_mean_threshold": ">= 4.0",
        "overall_mean_satisfaction": round(statistics.mean(all_scores), 2),
        "overall_median_satisfaction": round(statistics.median(all_scores), 1),
        "target_met": statistics.mean(all_scores) >= 4.0,
        "questions": {},
    }

    distribution_counts = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    for s in all_scores:
        distribution_counts[s] += 1
    survey_metrics["response_distribution"] = distribution_counts

    for q, wording in SURVEY_QUESTIONS.items():
        scores = q_scores[q]
        survey_metrics["questions"][q] = {
            "wording": wording,
            "mean": round(statistics.mean(scores), 2),
            "median": round(statistics.median(scores), 1),
            "scores": scores,
        }

    timing_metrics["empirical_target_met"] = timing_metrics["target_met"] if data_source == "measured" else None
    survey_metrics["empirical_target_met"] = survey_metrics["target_met"] if data_source == "measured" else None

    return {
        "timestamp": datetime.utcnow().isoformat(),
        "data_source": data_source,
        "study_status": "measured_data_supplied" if data_source == "measured" else "real_participant_collection_pending",
        "counterbalanced": abs(sum(p["order"] == "Manual -> InternIQ" for p in participants) - sum(p["order"] == "InternIQ -> Manual" for p in participants)) <= 1,
        "protocol": "Paired counterbalanced manual vs. InternIQ assisted internship shortlisting",
        "snapshot_dataset": "eval/labelled_listings.csv (42 frozen listings)",
        "timing_metrics": timing_metrics,
        "survey_metrics": survey_metrics,
        "paired_trials": paired_data,
    }


def update_markdown_report(analysis: dict, report_path: Path = MARKDOWN_REPORT_PATH) -> None:
    """Appends Section 9 Pilot User Study results to the evaluation report."""
    tm = analysis["timing_metrics"]
    sm = analysis["survey_metrics"]

    measured = analysis["data_source"] == "measured"
    timing_status = ("PASSED" if tm["target_met"] else "FAILED") if measured else "Illustrative calculation only"
    satisfaction_status = ("PASSED" if sm["target_met"] else "FAILED") if measured else "Illustrative calculation only"
    result_label = "Supplied measurement result" if measured else "Synthetic calculation (not measured)"
    response_counts = {int(score): count for score, count in sm["response_distribution"].items()}
    table_rows = []
    for t in analysis["paired_trials"]:
        table_rows.append(
            f"| `{t['participant_id']}` | {t['discipline']} | {t['order']} | "
            f"{t['manual_minutes']} min | {t['interniq_minutes']} min | "
            f"**{t['reduction_percentage']}%** | {t['satisfaction_mean']} / 5 |"
        )
    table_content = "\n".join(table_rows)

    pilot_section = f"""

---

## 5. Pilot User Study: Shortlist Time Reduction & Satisfaction
*Analysis follows Technical Report Section 9.1 (Table 9) & Section 9.2 protocol.*

**Data source:** {analysis["data_source"]}. **Study status:** {analysis["study_status"]}.
Synthetic sessions demonstrate the calculation. Participant measurements require a separate study data import.

### Protocol & Setup
- **Records:** {tm['sample_size']} paired sessions.
- **Order counterbalanced:** {analysis["counterbalanced"]}.
- **Design:** Paired comparison on identical 42-listing frozen snapshot with counterbalanced execution order.
- **Formula:** $\\text{{Time Reduction}} = \\frac{{\\text{{Manual}} - \\text{{InternIQ}}}}{{\\text{{Manual}}}} \\times 100\\%$
- **User Satisfaction:** 1–5 Likert scale across transparency, eligibility accuracy, claim grounding, and efficiency.

### Analysis Results
| Metric | Benchmark Target | {result_label} | Status |
| :--- | :--- | :--- | :--- |
| **Median Time Reduction** | $\\ge 60\\%$ | **{tm['median_reduction_percentage']}%** (Median) / **{tm['mean_reduction_percentage']}%** (Mean) | **{timing_status}** |
| **Manual Task Time** | Baseline | {tm['mean_manual_minutes']} min mean ({tm['median_manual_minutes']} min median) | Reference |
| **InternIQ Assisted Time** | Reduced | {tm['mean_interniq_minutes']} min mean ({tm['median_interniq_minutes']} min median) | Reference |
| **Overall Satisfaction Mean** | $\\ge 4.0$ / 5.0 | **{sm['overall_mean_satisfaction']} / 5.0** | **{satisfaction_status}** |

### Paired Session Data
| ID | Discipline | Order | Manual Time | InternIQ Time | Time Reduction | Mean Satisfaction |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
{table_content}

### Survey Breakdown by Dimension (1–5 Likert Scale)
1. **Transparency & Explainability (Q1):** Mean = `{sm['questions']['Q1_transparency']['mean']} / 5.0`
   - *"{SURVEY_QUESTIONS['Q1_transparency']}"*
2. **Eligibility Filtering Accuracy (Q2):** Mean = `{sm['questions']['Q2_eligibility']['mean']} / 5.0`
   - *"{SURVEY_QUESTIONS['Q2_eligibility']}"*
3. **Document Grounding & Zero Hallucination (Q3):** Mean = `{sm['questions']['Q3_grounding']['mean']} / 5.0`
   - *"{SURVEY_QUESTIONS['Q3_grounding']}"*
4. **Overall Workflow Efficiency (Q4):** Mean = `{sm['questions']['Q4_efficiency']['mean']} / 5.0`
   - *"{SURVEY_QUESTIONS['Q4_efficiency']}"*

**Response Distribution:** 5 Stars: {response_counts[5]}, 4 Stars: {response_counts[4]}, 3 Stars: {response_counts[3]}, 2 Stars: {response_counts[2]}, 1 Star: {response_counts[1]}.
"""

    if report_path.exists():
        existing_text = report_path.read_text(encoding="utf-8")
        if "## 5. Pilot User Study" in existing_text:
            existing_text = existing_text.split("## 5. Pilot User Study")[0].strip()
        existing_text = existing_text.rstrip()
        if existing_text.endswith("\n---"):
            existing_text = existing_text[:-4].rstrip()
        report_path.write_text(existing_text + pilot_section, encoding="utf-8")
    else:
        report_path.write_text(pilot_section, encoding="utf-8")


def run_pilot_study(input_path: Path | None = None, output_dir: Path = REPORT_DIR) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    participants = json.loads(input_path.read_text(encoding="utf-8")) if input_path else PILOT_STUDY_PARTICIPANTS
    if not isinstance(participants, list):
        raise ValueError("Study input must be a JSON array of paired session records")
    analysis = analyze_pilot_study(participants, data_source="measured" if input_path else "simulation")
    output_path = output_dir / "pilot_study_results.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(analysis, f, indent=2)

    update_markdown_report(analysis, output_dir / "evaluation_report.md")

    print(f"Pilot analysis completed. Data source: {analysis['data_source']}. Status: {analysis['study_status']}.")
    print(f"Sample Size (N): {analysis['timing_metrics']['sample_size']}")
    print(f"Median Time Reduction: {analysis['timing_metrics']['median_reduction_percentage']}% (Target >= 60%)")
    print(f"Mean Time Reduction: {analysis['timing_metrics']['mean_reduction_percentage']}%")
    print(f"Mean User Satisfaction: {analysis['survey_metrics']['overall_mean_satisfaction']} / 5.0 (Target >= 4.0)")
    print(f"Artifact Saved: {output_path}")
    print(f"Report Updated: {output_dir / 'evaluation_report.md'}")
    return analysis


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Analyze paired pilot sessions. Default data is synthetic.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--input", type=Path, help="JSON array of measured paired session records")
    source.add_argument("--template", type=Path, help="Write eight blank, counterbalanced participant records")
    parser.add_argument("--output-dir", type=Path, default=REPORT_DIR)
    args = parser.parse_args()
    if args.template:
        rows = [{
            "participant_id": f"P{index:02d}",
            "discipline": "",
            "order": "Manual -> InternIQ" if index % 2 else "InternIQ -> Manual",
            "manual_time_minutes": None,
            "interniq_time_minutes": None,
            "satisfaction_scores": {question: None for question in SURVEY_QUESTIONS},
        } for index in range(1, 9)]
        args.template.parent.mkdir(parents=True, exist_ok=True)
        with args.template.open("x", encoding="utf-8") as handle:
            json.dump(rows, handle, indent=2)
        print(f"Blank study records saved to {args.template}")
    else:
        run_pilot_study(args.input, args.output_dir)
