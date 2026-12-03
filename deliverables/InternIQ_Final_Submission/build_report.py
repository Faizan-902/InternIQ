"""Editable report source: run with Python 3.11; print the HTML to A4 PDF."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SVG = '''<svg xmlns="http://www.w3.org/2000/svg" width="660" height="238" viewBox="0 0 660 238">
<defs><marker id="a" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0 0L7 3.5L0 7" fill="#354b65"/></marker></defs>
<g font-family="Times New Roman,serif" font-size="13" fill="#142739" text-anchor="middle">
<g fill="#f3f6fa" stroke="#6e8298"><rect x="10" y="10" width="135" height="58" rx="5"/><rect x="175" y="10" width="155" height="58" rx="5"/><rect x="360" y="10" width="280" height="58" rx="5"/></g>
<text x="77" y="27" font-weight="bold">Student</text><text x="77" y="44" font-size="12">Review profile</text><text x="77" y="59" font-size="12">Approve packet</text>
<text x="252" y="31" font-weight="bold">Next.js 15 portal</text><text x="252" y="50">Private browser workspace</text>
<text x="500" y="29" font-weight="bold">Private FastAPI service and durable worker</text><text x="500" y="47">Python LangGraph agent; independent claim audit</text><text x="500" y="61" font-size="11">MiniLM / FAISS scoped cache; bounded execution</text>
<g fill="#fafafa" stroke="#8a959f"><rect x="10" y="125" width="195" height="56" rx="5"/><rect x="225" y="125" width="160" height="56" rx="5"/><rect x="405" y="125" width="235" height="56" rx="5"/></g>
<text x="107" y="145" font-weight="bold">Authorized read-only sources</text><text x="107" y="162" font-size="12">Greenhouse, Lever, Himalayas</text>
<text x="305" y="145" font-weight="bold">Server-side Gemini</text><text x="305" y="162" font-size="12">Planning, drafts, preparation</text>
<text x="522" y="145" font-weight="bold">Shared Neon PostgreSQL</text><text x="522" y="162" font-size="12">Profiles, queue, checkpoints and tracker</text>
<rect x="10" y="199" width="630" height="32" rx="4" fill="#f3f6fa" stroke="#6e8298"/>
<text x="325" y="219" font-size="12">Perceive → Plan → Act → Observe → Vet → Rank → Generate → Approve → Record</text>
</g><g fill="none" stroke="#354b65" stroke-width="1.4" marker-end="url(#a)"><path d="M145 39H173"/><path d="M330 39H358"/><path d="M107 125V94H408V70"/><path d="M305 125V109H490V70"/><path d="M550 70V123"/><path d="M252 68V79H652V153H642" stroke-dasharray="4 3"/></g></svg>'''
(ROOT / "Architecture.svg").write_text(SVG)

HTML = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><title>InternIQ — Project Report</title>
<style>
@page{size:A4;margin:17mm 18mm 18mm}*{box-sizing:border-box}body{margin:0;color:#161616;font-family:"Times New Roman",Times,serif;font-size:12pt;line-height:1.13}h1{font-size:18pt;line-height:1.1;margin:0 0 7pt}h2{font-size:13pt;margin:12pt 0 5pt;break-after:avoid}p{margin:0 0 7pt}.meta{font-size:10.5pt;line-height:1.2;margin-bottom:12pt}.page{break-after:page}.page:last-child{break-after:auto}figure{margin:7pt 0}figure svg{display:block;width:100%;height:auto}figcaption{font-size:10pt;line-height:1.15;margin:4pt 0 7pt}table{border-collapse:collapse;width:100%;margin:6pt 0 9pt;table-layout:fixed;font-size:10.5pt;line-height:1.13}th,td{border:0.6pt solid #c6cbd1;padding:5pt 6pt;vertical-align:top}th{background:#edf0f3;text-align:left;font-weight:bold}tr{break-inside:avoid}a{color:#173e69;text-decoration:none}.small{font-size:10.5pt}.refs{font-size:9.5pt;line-height:1.15}.refs p{margin:0 0 3pt}.tight{margin-bottom:4pt}.note{font-size:10.5pt;line-height:1.16}.metric th:nth-child(1){width:32%}.metric th:nth-child(2){width:27%}.metric th:nth-child(3){width:41%}strong{font-weight:bold}
</style></head><body>
<section class="page">
<h1>InternIQ: Agentic AI Internship Discovery<br>and Application-Preparation Assistant</h1>
<div class="meta"><strong>S-VYASA University × Newton School of Technology</strong><br>Department of Computer Science &amp; Engineering<br><strong>Course:</strong> Agentic AI (AI-IA), academic year 2026<br><strong>Team HumanBot:</strong> Samriddhi Raj, Sadiqua Parween, Mohd Faizan Khan<br><strong>Instructors:</strong> Venkata Gopal E and Mahfooz Ali<br>3 December 2026</div>
<h2>1. Problem Statement</h2>
<p>Students must reconcile fragmented internship listings, incomplete eligibility rules and application requirements. Simple keyword matching can mistake missing résumé evidence for a missing skill, while unchecked generated applications may introduce unsupported achievements. InternIQ combines live opportunity discovery, conservative eligibility checks, explainable ranking and evidence-grounded preparation. The expected reduction in student effort remains a hypothesis until measured with real participants.</p>
<h2>2. Architecture and Workflow</h2>
<p>The deployed Next.js portal connects to an authenticated Python FastAPI service and durable worker. LangGraph coordinates the workflow [1]; shared Neon storage preserves jobs, checkpoints and application records. Figure 1 shows the deployed design.</p>
<figure>__SVG__<figcaption><strong>Figure 1.</strong> Deployed architecture and nine-stage agent workflow. Solid arrows indicate service/data dependencies; the dashed arrow shows portal access to shared storage. Applications are submitted manually.</figcaption></figure>
<p>The agent plans source queries, retrieves authorized postings, observes failures and can re-plan within its budget. Eligibility has three states: eligible, ineligible and unknown. Clean unknown cases can receive relevance scores but require review; only eligible, risk-cleared opportunities enter packet generation. Edited drafts are independently audited against confirmed profile evidence before human approval and an idempotent tracker write.</p>
<p class="small"><strong>Implementation:</strong> Python 3.11, LangGraph, Pydantic, Gemini, SQLite for local use, Neon PostgreSQL online, pinned MiniLM embeddings, FAISS and Next.js 15. Streamlit remains the reference interface. Ranking uses proposed weights of 0.35 skills, 0.35 semantic fit, 0.20 preferences and 0.10 deadline urgency, renormalized over available factors. Unknown evidence is distinct from explicit absence. Sources are configured Greenhouse/Lever boards and Himalayas search; no LinkedIn, Glassdoor or AICTE collection is enabled.</p>
</section>
<section class="page">
<h2>3. Guardrails, Exceptions and Failure Handling</h2>
<table><thead><tr><th style="width:27%">Control</th><th>Implemented behavior and boundary</th></tr></thead><tbody>
<tr><td>Source and URL safety</td><td>Read-only authorized endpoints; HTTPS allowlists, DNS/IP validation, pinned connections, redirect revalidation, timeouts and response-size bounds defend against server-side request forgery. No CAPTCHA bypass or unauthorized scraping.</td></tr>
<tr><td>Eligibility and risk</td><td>Expired/ineligible opportunities are excluded from the eligible application path. Missing dates, GPA scales or requirements remain unknown. A foreign-currency stipend cannot be compared with an INR hard minimum. Scam signals trigger warnings; they do not certify legitimacy.</td></tr>
<tr><td>Grounding and approval</td><td>Résumé values require supporting text; column headings are rejected as institutions. Untrusted page/document instructions are treated as data. Unsupported edited claims block approval. Fresh eligibility checks, expiry and ownership checks protect approval; replay cannot create duplicate tracker records.</td></tr>
<tr><td>Bounded execution</td><td>At most three re-plans, 15 tool calls and 50,000 tokens; hosted active execution is bounded at 90 seconds. Model calls have bounded retry/fallback. Empty sources, exhausted budgets and expired approval produce explicit no-write stops rather than invented jobs or silent success.</td></tr>
<tr><td>Privacy and deletion</td><td>Private workspace isolation and 30-day content retention; original résumé files are not retained. Content/checkpoint erasure is distinct from eventual per-instance cache cleanup. Minimal closure/revocation identifiers remain to reject late writes; downloaded copies and provider backups have external deletion limits.</td></tr>
</tbody></table>
<h2>4. Test Set Coverage and Evaluation Protocol</h2>
<table><thead><tr><th style="width:30%">Set or suite</th><th>Composition and scenarios</th></tr></thead><tbody>
<tr><td>Regression suites</td><td>578 Python tests and 78 frontend tests: parsing, evidence semantics, tools, ranking, workflow state, privacy, UI/server contracts and failures [2].</td></tr>
<tr><td>Eligibility and ranking</td><td>42 authored eligibility cases: 24 eligible, 16 ineligible and two unknown. A separate 48-listing, four-query challenge covers ML, backend, frontend and data science, including hard negatives [3].</td></tr>
<tr><td>Claims and workflow</td><td>100 final assertions across ten drafts; two unsupported positive controls. Twenty scripted end-to-end tasks and ten injected faults cover malformed output, provider/source failure, prompt injection, budget exhaustion, rejection, expiry and replay [3].</td></tr>
<tr><td>Hosted acceptance</td><td>22 actual Vercel/Gemini/Neon checks using synthetic applicants and supplied test opportunities: normal text parsing, AI generation, editing, approval, isolation, preparation, retention and deletion [4].</td></tr>
</tbody></table>
<p class="note">Labels were authored for software fixtures, not independently reviewed student judgments. Ranking is compared with keyword/rules and embedding-only baselines. P@10 uses ten results as its denominator; shorter lists require a separately reported P@k. Raw counts and eligibility classes are retained. Reference-date fixtures are distinct from live source freshness; these samples do not establish population-level accuracy or student time savings.</p>
<p class="note"><strong>Evaluation scope and remaining work.</strong> InternIQ implements a bounded, human-approved workflow with live retrieval and claim-audited preparation. Real pilot timings, independent labels and privacy review remain pending. Optional hosted extraction has both failures and a successful component check; sustained availability is unproven. Proposed targets remain: ≥60% time reduction, P@10 ≥0.70, eligibility ≥90%, zero unsupported claims, task completion ≥85% and full recovery ≥90%.</p>
</section>
<section class="page">
<h2>5. Evaluation Results and Metrics</h2>
<p class="small">Executed software evidence is shown below [2]–[4]. All student-benefit and generalization targets remain proposed.</p>
<table class="metric"><thead><tr><th>Metric</th><th>Measured result</th><th>Interpretation</th></tr></thead><tbody>
<tr><td>Regression and build</td><td>578/578 Python;<br>78/78 frontend</td><td>Native Linux CI also passed typecheck, lint, production build and npm audit.</td></tr>
<tr><td>Eligibility accuracy</td><td>42/42 (100%)</td><td>Confusion-matrix diagonal: 24 eligible, 16 ineligible, two unknown; all off-diagonal counts zero.</td></tr>
<tr><td>False-eligible outcomes</td><td>0/24 predicted eligible;<br>0/16 actual ineligible</td><td>False-eligible share and false-positive rate, respectively. Unknown-to-eligible errors: 0/2.</td></tr>
<tr><td>Four-query macro P@10</td><td>Hybrid 1.00;<br>keywords 1.00;<br>embeddings 0.95</td><td>Authored challenge labels; improvement over keywords is not established.</td></tr>
<tr><td>Final unsupported claims</td><td>0/100 assertions</td><td>Ten drafts audited; 2/2 deliberately unsupported controls rejected.</td></tr>
<tr><td>Task completion</td><td>20/20 (100%)</td><td>Scripted synthetic tasks; not participant completion measurements.</td></tr>
<tr><td>Full failure recovery</td><td>7/10 (70%);<br>3/10 safe escalations</td><td>Recovery alone misses the proposed 90% target. All ten faults were handled safely under the protocol.</td></tr>
<tr><td>Hosted workflow</td><td>22/22 checks</td><td>Actual Gemini generation; both test workspaces deleted via HTTP 200 in 1.158s and 0.859s.</td></tr>
</tbody></table>
<h2>6. Team Contributions and Responsibilities</h2>
<table><thead><tr><th style="width:27%">Member</th><th>Repository-recorded contribution and responsibility [5]</th></tr></thead><tbody>
<tr><td>Samriddhi Raj</td><td>Agent/workflow and portal integration; multi-host query cache, readiness/telemetry, distinct-goal planning and application-lifecycle verification.</td></tr>
<tr><td>Sadiqua Parween</td><td>Data, parsing and privacy; experience extraction/layout checks, source-access documentation, retention scheduling and Neon expiry/cascade verification.</td></tr>
<tr><td>Mohd Faizan Khan</td><td>Eligibility/ranking, verification and evaluation; conservative evidence rules, feedback integration, failure analysis, deletion batching and final hosted verification.</td></tr>
</tbody></table>
<p class="note">Attribution follows Git authorship and recorded responsibilities, not an independent authorship audit. OpenAI Codex assisted integration, testing and report preparation; members must confirm their full AI-use statements.</p>

<div class="refs"><strong>References and verification records</strong>
<p>[1] LangChain, <a href="https://docs.langchain.com/oss/python/langgraph/overview">LangGraph overview</a>. [2] HumanBot, <a href="https://github.com/Faizan-902/InternIQ/actions/runs/47160409025">executed Linux CI, 3 Dec. 2026</a>.</p>
<p>[3] HumanBot, <a href="https://github.com/Faizan-902/InternIQ/tree/e86a4d1/eval/results/batched_erasure_2026_12_03">authored-fixture evaluation and raw counts</a>. [4] HumanBot, <a href="https://github.com/Faizan-902/InternIQ/blob/e86a4d1/docs/production-agent/evidence/production-acceptance-batched-erasure-text-workflow.json">hosted acceptance receipt</a>.</p>
<p>[5] HumanBot, <a href="https://github.com/Faizan-902/InternIQ/commits/main/">repository contribution history</a>; representative commits: 41d5a23, eeb983b, aa26b5b, 6b7f5e1, a01415b, 07824db and 2dbd562.</p></div>
</section></body></html>'''.replace('__SVG__', SVG)
(ROOT / "InternIQ_Project_Report_3_Pages.html").write_text(HTML)
print("Built editable report and vector architecture asset")
