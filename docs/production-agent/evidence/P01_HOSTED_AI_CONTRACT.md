# P01 — Hosted AI Provider Integration & Blocker Status

## Implemented Provider Support
- Retained strict HTTPS + host-allowlisted `HostedModel` (`tools/hosted_llm.py`) with strict Pydantic JSON Schema (`response_format`), forced `search_opportunities` tool calling (`HostedPlannerModel`), `HostedDraftModel`, `extract_profile_ai` (`tools/resume_intelligence.py`), and `prepare_questions_ai` (`tools/preparation.py`).
- Added first-class OpenAI-compatible presets in `HostedModel.from_env()` and `tools/llm.py` (`HOSTED_PROVIDERS`):
  - `vercel` (`ai-gateway.vercel.sh`, `AI_GATEWAY_API_KEY` / `VERCEL_OIDC_TOKEN`)
  - `gemini` (`generativelanguage.googleapis.com/v1beta/openai`, `GEMINI_API_KEY` / `GOOGLE_API_KEY`)
  - `groq` (`api.groq.com/openai/v1`, `GROQ_API_KEY`)
  - `openrouter` (`openrouter.ai/api/v1`, `OPENROUTER_API_KEY`)
  - `openai` (`api.openai.com/v1`, `OPENAI_API_KEY`)
  - `openai_compatible` (explicit HTTPS `LLM_BASE_URL` + `LLM_ALLOWED_HOSTS`)
- Added secret-free `hosted_provider_status()` diagnostics and aligned `backend/main.py` resume upload routing with `HOSTED_PROVIDERS`.

## Actual External Blocker
- As recorded in [`hosted-provider-blocker.json`](hosted-provider-blocker.json), Vercel AI Gateway returned HTTP `403` (`customer_verification_required`) on the connected Vercel team.
- No live hosted provider API key (`AI_GATEWAY_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`) is configured in the local environment, so live remote completions were **not** executed and remain pending operator credentials / billing verification.

## Software Verification
- `.venv/bin/pytest tests/unit/test_hosted_llm.py tests/unit/test_resume_intelligence.py tests/unit/test_preparation.py tests/unit/test_local_llm.py -q`
