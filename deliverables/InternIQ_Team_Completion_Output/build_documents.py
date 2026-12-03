"""Editable correction source. Requires PyMuPDF. Original PDF assets stay unchanged."""
import html
import json
import re
from hashlib import sha256
from pathlib import Path

import pymupdf as pdf

ROOT = Path(__file__).resolve().parent
DATA = json.loads((ROOT / "verification.json").read_text())
LOG = []


def replace(page, old, new):
    rects = page.search_for(old)
    if old.isdigit():
        rects = []
        for b in page.get_text("rawdict")["blocks"]:
            for line in b.get("lines", []):
                chars = [c for span in line["spans"] for c in span["chars"]]
                text = "".join(c["c"] for c in chars)
                for match in re.finditer(r"(?<!\d)" + re.escape(old) + r"(?!\d)", text):
                    rect = pdf.Rect(chars[match.start()]["bbox"])
                    for c in chars[match.start()+1:match.end()]: rect |= pdf.Rect(c["bbox"])
                    rects.append(rect)
    if len(rects) > 1 and " " in old:
        rect = pdf.Rect(rects[0])
        for other in rects[1:]: rect |= other
        rects = [rect]
    for rect in rects:
        spans = [s for b in page.get_text("dict", clip=rect + (-1, -1, 1, 1))["blocks"] if "lines" in b for line in b["lines"] for s in line["spans"]]
        size = min([s["size"] for s in spans] or [8])
        font = "hebo" if spans and spans[0]["flags"] & 16 else "helv"
        size = min(size, rect.width / max(pdf.get_text_length(new, fontname=font, fontsize=1), 1))
        page.add_redact_annot(rect, fill=False)
        page.apply_redactions(images=0, graphics=1)
        page.insert_text((rect.x0, rect.y1 - max(1.4, size * 0.23)), new, fontsize=size, fontname=font, color=(0.08, 0.13, 0.23))
        LOG.append({"page": page.number + 1, "old": old, "new": new})


def block(page, rect, text, size=8.2, fontname="helv"):
    rect = pdf.Rect(rect)
    page.add_redact_annot(rect, fill=False)
    page.apply_redactions(images=0, graphics=1)
    page.wrap_contents()
    if fontname != "helv":
        page.insert_font(fontname=fontname, fontbuffer=pdf.Font("helv").buffer)
    spare = page.insert_textbox(rect, text, fontname=fontname, fontsize=size, lineheight=1.2, color=(0.08, 0.13, 0.23))
    if spare < 0:
        raise ValueError(f"Text overflow on page {page.number + 1}: {text[:45]}")
    LOG.append({"page": page.number + 1, "replacement_block": text})


def correct(asset, output, deck=False):
    doc = pdf.open(ROOT / "assets" / asset)
    for page in doc:
        replace(page, "30s Active Timeout", "90s Hosted Timeout")
        replace(page, "30s Active Execution Timeout", "90s Hosted Execution Timeout")
        replace(page, "30s exec", "90s hosted")
        replace(page, "15 calls / 30s", "15 calls / 90s")
        replace(page, "30s active execution timeout", "90s hosted execution timeout")
        replace(page, "dual SQLite WAL + Neon PostgreSQL persistence", "shared Neon storage and checkpoints; local SQLite")
        replace(page, "HybridSqliteCheckpointer", "Local/Neon checkpoint adapters")
        replace(page, "Provisioning valid ADZUNA_APP_ID / ADZUNA_APP_KEY ; collecting", "Himalayas query search enabled; collecting")
        replace(page, "SQLite WAL Checkpoints + FAISS IndexFlatIP", "Shared Neon Checkpoints + FAISS IndexFlatIP")
        # Whole-number test counts, never arbitrary character substitution.
        for old, new in [("490", str(DATA["python_passed"])), ("54", str(DATA["web_passed"])),
            ("Dec 2", "Dec 3"), ("2026-12-02", "2026-12-03"), ("34 modules", "current modules"), ("4-Page Course Report", "5-Page Updated Report"), ("4-page course report", "course report and references"), ("docs/InternIQ_3Page_Report.pdf", "InternIQ_Report_Updated.pdf"), ("agent/eligibility.py", "tools/eligibility.py"), ("agent/ranker.py", "tools/ranker.py"),
            ("employer_identity_verified=True", "domain_binding_verified=True"),
            ("LLM + Det. Fallback", "Hosted LLM"),
            ("Deterministic Fallback on Missing Key/Error", "Hosted AI required in production"),
            ("Deterministic Fallback on Missing Key / Billing Block", "Production requires successful hosted inference"),
            ("multi-agent", "agent"), ("AICTE banned", "AICTE excluded"), ("AICTE prohibited", "AICTE excluded"),
            ("Zero-Hallucination Claim", "Factual Claim"), ("zero-hallucination gate", "factual claim audit gate")]:
            replace(page, old, new)
    if not deck:
        block(doc[0], (45, 625, 583, 667), "Figure 1. Deployed workflow. Relevance scores cover eligible and review-needed roles; only eligible, risk-cleared roles enter generation. Review scores do not authorize a packet or application.", 8.2, fontname="HBReview")
        block(doc[0], (34.5, 84, 577, 121), "A bounded, human-in-the-loop agent workflow retrieves opportunities from authorized sources, checks eligibility and risk, ranks evidence of fit, and generates claim-audited application packets. Applications remain manual student actions.", 9.1)
        block(doc[0], (42, 127, 577, 149), "Team HumanBot: Samriddhi Raj, Sadiqua Parween, Mohd Faizan Khan | Instructors: Venkata Gopal E, Mahfooz Ali | 3 December 2026", 7.5)
        block(doc[0], (34.5, 178.3, 563, 213),
            "Design hypothesis: students may spend substantial time finding internships and checking eligibility across fragmented sources. The team has not yet validated the prevalence or size of this problem through student research. InternIQ addresses the following engineering risks:", 8.4)
        block(doc[3], (44.7, 344.8, 575, 426),
            f"Runtime AI roles: Actual Gemini checks cover consented resume extraction, configured-source planning, independently audited drafting and preparation. Production blocks silent deterministic fallback. Explicit development mode retains rules and test adapters.\n\nCurrent verification: {DATA['python_passed']} Python tests and {DATA['web_passed']} frontend tests pass. Current backend acceptance passed 22 hosted checks with synthetic workspaces, including feedback persistence, isolation, export and deletion. Earlier provider failures remain recorded. Participant outcomes remain unmeasured.", 8.3)
        block(doc[3], (44.7, 429.5, 575, 464),
            "AI-use disclosure: This revision uses OpenAI Codex for code review, implementation, tests and editorial correction. Repository artifacts support software claims. Individual contributions and each member's full AI-use disclosure require team confirmation.", 8.2)
        # Remove orphan bullet markers beside the replaced disclosure paragraphs.
        doc[3].add_redact_annot(pdf.Rect(30, 344.8, 44.6, 464), fill=False)
        doc[3].apply_redactions(images=0, graphics=1)
        replace(doc[3], "Team Contributions & Responsibilities (Reconciled)", "Team Responsibilities and Verification Ownership")
        replace(doc[3], "injected fault recoveries,", "fault responses,")
        replace(doc[2], "hosted API key unprovisioned", "Gemini verified separately")
        replace(doc[2], "Verified on DB", "Earlier receipt")
        replace(doc[2], "Verified against configured Neon DB;", "Earlier Neon receipt only;")
        replace(doc[1], "Verified Live:", "Earlier receipt:")
        replace(doc[1], "Verified Ready (100% deterministic fallback baseline)", "Local fixture coverage only")
        replace(doc[1], "before deterministic fallback", "before blocking unsafe output")
        block(doc[1], (34.5, 66, 577, 90), "Local tests exercise fail-closed URL checks, evidence states, bounded retries and approval isolation. These controls reduce risk; they do not establish complete security or hosted readiness.", 8.0)
        block(doc[1], (51, 172, 298, 242), "Posting corroboration: Exact matching ATS links in actual HTML attributes can corroborate a custom URL. Bare IDs do not suffice. domain_binding_verified is separate from employer identity, which remains unverified.", 8.2)
        block(doc[2], (211, 476, 400, 499), "7/10 recovered; 3/10 safely escalated. Recovery alone: 70%, target not met.", 8.1)
        block(doc[2], (43, 589, 577, 625), "Evidence boundary: Earlier hosted acceptance passed 17 checks using synthetic applicants and manual test opportunities. This verifies the integration, not real student benefit. Earlier Ollama receipts remain historical.", 8.2)
        block(doc[3], (310, 590, 576, 625), "Runtime secrets are configured. Manual retention and persistent maintenance passed; automatic daily scheduler events remain unobserved. Monitor Vercel quotas and transient provider failures.", 8.0)
        page = doc.new_page(width=595.28, height=841.89)
        linux = html.escape(DATA["linux_status"])
        content = f"""<h1>Verification record and references</h1>
        <p><b>InternIQ, Team HumanBot</b><br>Samriddhi Raj, Sadiqua Parween, Mohd Faizan Khan<br>
        S-VYASA University x Newton School of Technology<br>Computer Science &amp; Engineering<br>
        Agentic AI (AI-IA), academic year 2026<br>Instructors: Venkata Gopal E and Mahfooz Ali</p>
        <h2>Scope of this revision, 3 December 2026</h2>
        <p>Runtime revision <b>{html.escape(DATA.get("runtime_revision", "unknown"))}</b> (review-score, currency-safety and erasure revision) is deployed on Vercel production. Documentation and evidence are updated separately. The originals remain unchanged.
        {DATA['python_passed']} Python tests and {DATA['web_passed']} frontend tests passed.
        TypeScript and ESLint passed. Vercel builds the deployed frontend and Python service. Earlier dependency audits are historical evidence.</p>
        <p><b>Linux verification:</b> {linux} CI evidence: [8].</p>
        <h2>Evidence and boundaries</h2>
        <p>Review-score hosted acceptance passed 22 checks with synthetic applicants and opportunities: actual Gemini generation, private feedback, claim edits, approval, exactly-once records, isolation, interview preparation, retention and deletion. The configured Gemini 3.5 Flash-Lite alternate was observed in serving metadata after a transient provider response. Earlier local 27/28-check receipts remain historical. The actual-resume browser check preserved nine skill matches after reload, restored feedback and passed mobile layout; its workspace was deleted. The final currency revision also passed 22 functional checks; one HTTP cleanup failed and its exact synthetic workspace was erased through scoped recovery. That receipt retains failed_cleanup. Erasure now batches scoped deletes; one local-to-Neon timing pair reduced SQL requests from 32 to six (6.763s to 0.976s). This is not a hosted latency guarantee. The normal document-text website workflow then passed 22 hosted checks with actual Gemini generation and HTTP 200 cleanup of both workspaces (1.158s, 0.859s). Separate startup and hosted-extraction failures remain recorded. Daily scheduler events remain unobserved.</p>
        <p>Two real goal-specific Gemini search graphs used configured Greenhouse and Lever feeds, including one bounded re-plan. A later actual-resume run retrieved 73 postings across ten employer boards and Himalayas search, and displayed nine skills-based candidates with eligibility reasons. The parser extracted graduation year 2029 from the education table. No live eligible-packet success, universal search coverage or employer legitimacy is claimed. Adzuna is disabled. Himalayas adds public keyword search with country, timezone, internship, quota and expiry controls. Apply URLs are preserved and Himalayas is visibly attributed.</p>
        <p>Source checks distinguish ATS availability, matching application URLs and public posting backlinks. Backlinks do not establish employer legitimacy or domain ownership.
        HTTPS transport validates every DNS answer, pins connections and revalidates redirects within time and size bounds. Private feedback supports opt-in, uncalibrated weight adjustment. Human approval remains mandatory. Shared SQL blocks closed-workspace access; separate-host vector erasure uses bounded periodic sweeps.</p>
        <h2>Evaluation and proposed targets</h2>
        <p>The refreshed authored-fixture evaluation records 42/42 eligibility cases, 0/100 unsupported claims, 20/20 scripted tasks and 7 recoveries plus 3 safe escalations across 10 failures.
        Four-query macro P@10 is 1.00 for hybrid, 1.00 for keyword rules and 0.95 for embeddings alone.
        These small synthetic samples cannot establish generalization or real student benefit.</p>
        <p>Proposed empirical targets remain: at least 60% less shortlist preparation time, P@10 at least 0.70, eligibility accuracy at least 90%, zero unsupported claims,
        task completion at least 85% and failure recovery at least 90%. Participant timings and independent labels remain uncollected.</p>
        <p>Source contracts and transport: [1], [2], [4], [6], [7]. Durable workflow: [3]. Gemini adapter contract: [5].</p>
        <h2>References</h2>
        <p>[1] Greenhouse, <a href="https://docs.greenhouse.io/job-board.html">Job Board API</a>.<br>
        [2] Lever, <a href="https://github.com/lever/postings-api">Postings API documentation</a>.<br>
        [3] LangChain, <a href="https://docs.langchain.com/oss/python/langgraph/persistence">LangGraph persistence</a>.<br>
        [4] OWASP, <a href="https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html">SSRF Prevention Cheat Sheet</a>.<br>
        [5] Google, <a href="https://ai.google.dev/gemini-api/docs/openai">Gemini OpenAI compatibility</a>.<br>
        [6] Node.js, <a href="https://raw.githubusercontent.com/nodejs/node/v22.21.1/doc/api/https.md">Node 22 HTTPS request options</a>.<br>
        [7] Himalayas, <a href="https://himalayas.app/api">Remote Jobs API</a> and <a href="https://himalayas.app/terms">API terms</a>.<br>[8] Team HumanBot, <a href="https://github.com/Faizan-902/InternIQ/actions/runs/47157871040">InternIQ regression checks, GitHub Actions run 47157871040</a>, Dec. 3, 2026.<br>All accessed 3 December 2026. Technical checks do not constitute legal certification.</p>"""
        spare, scale = page.insert_htmlbox(pdf.Rect(44, 35, 552, 795), content, css="body{font-family:Arial,sans-serif;font-size:9pt;line-height:1.2;color:#15243a}h1{font-size:19pt;color:#12326b}h2{font-size:10.5pt;margin:10pt 0 4pt}p{margin:0 0 7pt}a{color:#174fa3}", scale_low=1)
        if spare < 0 or scale != 1:
            raise ValueError("Verification appendix overflow")
        doc.set_toc([[1, title, i + 1] for i, title in enumerate(["Problem and architecture", "Security and sources", "Testing and evaluation", "Responsibilities and AI use", "Verification record and references"])])
        # Preserve page artwork and font sizes while reserving a footer rail on A4.
        normalized = pdf.open()
        for index, original in enumerate(doc):
            target = normalized.new_page(width=595.28, height=841.89)
            height = original.rect.height * min(595.28 / original.rect.width, 1)
            target.show_pdf_page(pdf.Rect(0, 0, 595.28, height), doc, index)
            for link in original.get_links():
                if link.get("uri"):
                    normalized_rect = pdf.Rect(link["from"])
                    factor = min(595.28 / original.rect.width, 1)
                    normalized_rect *= factor
                    target.insert_link({"kind": pdf.LINK_URI, "from": normalized_rect, "uri": link["uri"]})
        normalized.set_toc(doc.get_toc())
        doc = normalized
        block(doc[1], (367, 537, 559, 577), "Live agent: 73 postings from ten boards and keyword search; nine skill candidates with eligibility review.", 7.7, fontname="HBOverlay")
        for i, page in enumerate(doc):
            page.wrap_contents()
            page.insert_font(fontname="HBFooter", fontbuffer=pdf.Font("helv").buffer)
            page.insert_text((44, 820), f"InternIQ / Team HumanBot / 3 December 2026                                      {i+1} / {len(doc)}", fontname="HBFooter", fontsize=7.5, color=(0.3, 0.35, 0.4))
    else:
        replace(doc[1], "Design Guarantees Enforced", "Implemented Safety Controls")
        replace(doc[1], "Why Traditional Internship Search Fails Students", "Internship Search Problems to Validate")
        block(doc[1], (43, 198.3, 910, 214), "The design addresses fragmented sources, uncertain eligibility and unsupported application claims. Student research remains pending.", 10)
        replace(doc[2], "Slide architecture matches deployed codebase (`web/` + `backend/` + `agent/` + `tools/`)", "Vercel frontend, private Python API, durable worker and Neon are deployed")
        replace(doc[5], "Verified across commit history on `Faizan-902/InternIQ` (`main` @ `1a1933f`)", "Assigned responsibilities; individual contributions await team confirmation")
        block(doc[6], (69, 235, 460, 274.3), "Runtime AI: Gemini plans searches, drafts and preparation. Resume uploads automatically use the document parser. Students review extracted fields before confirmation.", 9.4)
        block(doc[6], (69, 279.2, 460, 319.2), "Hosted Gemini: Earlier acceptance passed 17 Vercel/Neon checks with synthetic applicants. Current release uses automatic document parsing and adds public Himalayas query search.", 9.4)
        block(doc[6], (69, 323.4, 460, 364), "Development assistance: Codex supported implementation, tests and documentation. Repository evidence records executed checks. Team members must confirm their contributions and full AI-use disclosures.", 9.4)
        block(doc[6], (512.7, 279.2, 899, 319.2), "Deployed: Private API, Singapore worker and shared Neon storage. Himalayas enables keyword search. Hosting quotas and transient errors remain operational limits. Real participant research is pending.", 9.4)
        block(doc[0], (43, 260, 917, 294), "A bounded, human-in-the-loop agent workflow combines authorized discovery, deterministic eligibility, transparent ranking and claim-audited drafts. The website requires explicit review; application submission remains a manual student action.", 10.5)
        replace(doc[4], "20 / 20 tasks; 10 / 10 faults (7 rec, 3 esc)", "20/20 tasks; recovery 7/10; safe escalation 3/10")
        replace(doc[4], "Live Read-Only ATS Probe:", "Earlier Read-Only ATS Probe:")
        replace(doc[4], "Live Neon Privacy", "Earlier Neon")
        block(doc[2], (55.5, 422, 313, 461), "Authorized redirects yield candidate URLs. Exact ATS links can corroborate a posting; employer identity remains unverified.", 9.4)
        block(doc[7], (132, 307, 366, 338), f"{DATA['python_passed']} Python + {DATA['web_passed']} frontend tests pass. Runtime is deployed on Vercel.", 10)
        block(doc[7], (621, 307, 853, 338), "22 hosted checks pass. Applications stay manual. Participant research remains pending.", 10)
        replace(doc[5], "5. RECONCILED TEAM CONTRIBUTIONS", "5. TEAM RESPONSIBILITIES")
        replace(doc[4], "Zero-Hallucination", "Claim Grounding")
        replace(doc[2], "domain verification", "posting corroboration")
        replace(doc[3], "Every claim maps directly to executed tests or explicit written scope cuts", "Local and hosted checks cover implemented contracts; participant evidence remains pending")
        doc.set_toc([[1, title, i + 1] for i, title in enumerate(["InternIQ", "Research hypothesis", "Architecture", "Scope", "Evaluation", "Team responsibilities", "AI use and remaining acceptance", "Summary"])])
    # Remove only now-empty small inline-code backgrounds left by source redaction.
    for page in doc:
        words = [pdf.Rect(w[:4]) for w in page.get_text("words")]
        empty = []
        for drawing in page.get_drawings():
            rect, fill = drawing["rect"], drawing.get("fill")
            if fill and 1 < rect.height < 14 and 3 < rect.width < 250 and all(.88 < c < 1 for c in fill):
                if not any(rect.intersects(word) for word in words): empty.append(rect + (-.1, -.1, .1, .1))
        for rect in empty: page.add_redact_annot(rect, fill=False)
        if empty: page.apply_redactions(images=0, graphics=1)
    if not deck:
        refs = {"Job Board API": "https://docs.greenhouse.io/job-board.html", "Postings API documentation": "https://github.com/lever/postings-api", "LangGraph persistence": "https://docs.langchain.com/oss/python/langgraph/persistence", "SSRF Prevention Cheat Sheet": "https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html", "Gemini OpenAI compatibility": "https://ai.google.dev/gemini-api/docs/openai", "Node 22 HTTPS request options": "https://raw.githubusercontent.com/nodejs/node/v22.21.1/doc/api/https.md"}
        refs.update({"Remote Jobs API": "https://himalayas.app/api", "API terms": "https://himalayas.app/terms", "InternIQ regression checks, GitHub Actions run 47157871040": "https://github.com/Faizan-902/InternIQ/actions/runs/47157871040"})
        for label, url in refs.items():
            for rect in doc[-1].search_for(label): doc[-1].insert_link({"kind": pdf.LINK_URI, "from": rect, "uri": url})
    doc.save(ROOT / output, garbage=4, deflate=True)
    (ROOT / output.replace('.pdf', '.html')).write_text('<!doctype html><meta charset="utf-8"><title>Editable InternIQ text</title><style>body{font:16px Arial;max-width:900px;margin:40px auto}section{page-break-after:always;white-space:pre-wrap;line-height:1.5}</style>'+''.join('<section>'+html.escape('\n'.join(line.rstrip() for line in p.get_text().splitlines()))+'</section>' for p in doc))
    return {"file": output, "pages": len(doc), "sha256": sha256((ROOT / output).read_bytes()).hexdigest()}


outputs = [correct("Report_Original.pdf", "InternIQ_Report_Updated.pdf"), correct("Presentation_Original.pdf", "InternIQ_Presentation_Updated.pdf", True)]
(ROOT / "Document_Corrections.json").write_text(json.dumps({"outputs": outputs, "edits": LOG}, indent=2) + "\n")
print(json.dumps(outputs, indent=2))
