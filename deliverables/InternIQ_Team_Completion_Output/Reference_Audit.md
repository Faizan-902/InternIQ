# Reference audit — updated short report

Official references support interface/design claims; they do not prove an implementation was executed. Reference numbers refer to the new report appendix. Documents checked on 3 December 2026.

| No. | Primary source | Claims supported | Limits |
|---|---|---|---|
| [1] | [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html) | Employer-board read-only job retrieval and source-provided posting/application URLs | No universal search, employer legitimacy or arbitrary crawling permission |
| [2] | [Lever Postings API](https://github.com/lever/postings-api) | Employer-specific published postings and links | No universal job index or automatic submission authorization |
| [3] | [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) | Checkpoints and durable graph state | Local code/tests establish actual use; documentation is not hosted readiness evidence |
| [4] | [OWASP SSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html) | Public destination validation, allowlists and redirect/network defenses | Guidance does not establish complete security |
| [5] | [Gemini OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai) | Server adapter endpoint and compatible request contract | The official endpoint contract is distinct from the separate actual Gemini acceptance receipts |
| [6] | [Node 22 HTTPS API source](https://raw.githubusercontent.com/nodejs/node/v22.21.1/doc/api/https.md) | HTTPS request options, TLS host verification and custom lookup behavior | Version-specific contract; source tests establish the local transport behavior |

| [7] | [Himalayas API](https://himalayas.app/api) and [terms](https://himalayas.app/terms) | Authorized live keyword search, attribution, original apply links and expiry requirements | Coverage is incomplete; source expiry is not an employer deadline |

The current repository source authorization register and release runbook also reference official Adzuna, Remotive and Docker contracts. Missing credentials/terms review remain explicit. No AICTE API permission or legal compliance certification is asserted.

The current short report does not reproduce the earlier long report's legal reference list. No claim is made that all 18 references of that separate 35-page version were re-audited in this increment. The final 3–5-page course rule and acceptance of a fifth-page verification appendix remain to be confirmed.

CPU packaging and deployment details are supported by the official uv/PyTorch and Vercel sources linked in `../../deployment/README.md`. Source receipts establish scoped Greenhouse/Lever read-only graph execution, not universal search or employer legitimacy.

Fallback model verification: [Google Gemini 3.5 Flash-Lite](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite) documents the model identifier and structured-output capability. A real structured-output call succeeded. Gemini 2.5 Flash-Lite returned access-unavailable and is not configured.

[8] Team HumanBot, [regression check run 47156105711](https://github.com/Faizan-902/InternIQ/actions/runs/47156105711), 3 December 2026. The push-triggered native Linux run passed 576 Python tests, 78 frontend tests, fixture software gates, typecheck, lint, npm audit and the production build. This supports software execution counts, not real participant outcomes or the full-recovery target. The first workflow definition was rejected for an unavailable job-scope context; the corrected run is recorded separately.
