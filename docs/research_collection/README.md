# Real observations still required

The code and executed software fixtures are separate from participant evidence. On 27 November 2026 the user confirmed that no real pilot measurements or independently reviewed relevance labels were available. The blank files in this directory are collection templates, not observations or completed work.

## Paired student sessions

Use `pilot_sessions_blank.json` for eight consenting students (the proposal permits five to ten). Use anonymous IDs, the same task and frozen opportunity snapshot, and alternate manual-first/assisted-first order. Record both actual elapsed times, including corrections. Leave an incomplete observation missing; do not estimate it. Obtain informed consent and follow the institution's applicable process before collection. Keep names, resumes and contact details out of the exported measurements.

Record the task instructions, listing snapshot version, reference date, device/environment, start/stop convention, interruptions and exclusions in a private session log. The proposed task is a shortlist of five eligible suitable internships and one reviewable packet. Do not submit applications during the session. Collect the four declarative survey items defined in `eval/pilot_study.py` using integer scores from one to five.

After actual collection, analyze a separate copy of the completed records:

```bash
.venv/bin/python eval/pilot_study.py --input /path/to/completed-pilot.json --output-dir /tmp/interniq-measured-pilot
```

The supplied-measurement label reflects input provenance, not independent authentication of collection. Keep the collection records and consent evidence for review. Small samples do not establish population-level performance.

## Independent relevance annotation

`relevance_review_blank.csv` contains all 192 pairs from four queries and 48 explicitly fictional opportunities. Two distinct reviewers should independently judge whether each listing satisfies the stated goal and responsibilities. The authored synthetic labels are deliberately omitted from the worksheet. Use `0` for not relevant and `1` for relevant. Preserve the frozen dataset hash, query ID and listing ID. Record both review identifiers and labels; explain and adjudicate disagreements. Use anonymous reviewer IDs.

```bash
.venv/bin/python -m eval.review_labels --input /path/to/completed-review.csv --output /tmp/review-analysis.json
```

The validator requires complete pair coverage, matching hash, distinct reviewer identifiers and resolved disagreements. Agreement and Cohen's kappa are computed from the two supplied labels. Importing labels cannot authenticate reviewer independence.

## Combined evaluation when evidence exists

```bash
.venv/bin/python -m eval.run_eval --live-model \
  --pilot-data /path/to/completed-pilot.json \
  --review-labels /path/to/completed-review.csv \
  --require-human-study --output-dir /tmp/interniq-complete-evidence
```

The human-evidence gate fails when observations or reviewed labels are absent, synthetic, incomplete or below the stated targets. A missed target is a result to report honestly, not a reason to alter observations. The gate does not imply ethical or legal certification.

## Original research promises

The proposal separately planned two to three exploratory interviews and a survey of fifteen to twenty students. These remain unverified. Record actual recruitment and responses before treating the market problem as validated; a passing software benchmark does not validate user demand.
