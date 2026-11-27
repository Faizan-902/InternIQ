# Task 5: model-backed, claim-audited drafting

The complete Python/Streamlit graph and the Python draft API now call `generate_configured_application_draft`. `LLM_PROVIDER=deterministic` is the offline default. `LLM_PROVIDER=ollama` selects a real local model; hosted Gemini/OpenAI/Anthropic integrations are not implemented or implied by unused key names.

## Local model contract

The adapter uses only `http://127.0.0.1:11434`, disables environment proxy use and redirects, and verifies the installed model digest before generation. Default model: `qwen2.5-coder:3b`, digest `f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`. Cloud model tags are rejected. The adapter does not pull a model, accept a source-supplied endpoint, execute tools or submit applications.

Official API references:

- https://docs.ollama.com/api/generate
- https://docs.ollama.com/capabilities/structured-outputs

The model generates a complete JSON object with resume bullets and a cover letter. The prompt supplies the target title/required skills, verified candidate assertions and a truthful letter template. Full listing HTML, contact email/phone, credentials and browser sessions are not sent by the adapter. Project descriptions may themselves contain personal information; profile review and local operation remain important.

`grounded-verbatim-drafting-v2` deliberately permits selecting/reordering complete supported assertions, not inventing impact figures or unsupported paraphrases. Output is strictly schema-validated, then independently claim-audited against confirmed facts, structured education/skills and exact project descriptions. A model's confidence never establishes truth.

## Bounds and fallback

At most two model attempts occur per draft, with verification feedback on retry. Requests have configured timeouts and output-token limits; prompt and response bytes are bounded. Unsupported, malformed, unavailable, oversized or incomplete output cannot pass as verified. A repaired or deterministic fallback is labelled in `generation_metadata`, separately from genuine model output. Provider exception bodies and full prompts are not logged.

An exact project description has its own evidence ID, so omitting a project-title prefix does not create a false unsupported claim. New accomplishments, numbers, skills and credentials remain unsupported. Project-title and employer whitespace are canonicalized consistently, so formatting noise does not invalidate supported text.

Model and prompt identity, actual backend, fallback and attempts are retained in packets, SQLite and the API. The approval node remains mandatory: generating a draft cannot create an application event. Unsupported edits, rejection and cancellation remain no-write outcomes.

## Run and verify

```bash
LLM_PROVIDER=ollama .venv/bin/streamlit run app/ui.py
.venv/bin/python -m eval.run_eval --live-model --check
```

Export environment variables explicitly, or use an approved dotenv launcher. The model must already be installed and running locally with the exact configured digest. `eval/results/live_model_results.json` records actual inference through the graph for rejection and approval, including drafts, claim audits and event counts. Mocked transport tests are kept distinct from this live-model evidence. No external applications were submitted.
