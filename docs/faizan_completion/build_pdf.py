"""Build the implementation addendum from executed evidence; requires ReportLab."""
import json
from pathlib import Path
from reportlab.platypus import SimpleDocTemplate,Paragraph,Table,TableStyle,Spacer,PageBreak
from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm

ROOT=Path(__file__).resolve().parents[2]
summary=json.loads((ROOT/'eval/results/summary_metrics.json').read_text())
audit=json.loads((ROOT/'docs/faizan_completion/completion_audit.json').read_text())
manifest=json.loads((ROOT/'eval/results/runtime_manifest.json').read_text())
model=json.loads((ROOT/'eval/results/live_model_results.json').read_text())
S=getSampleStyleSheet();navy=colors.HexColor('#17324D');teal=colors.HexColor('#007C83')
for name,size,leading,font,color in [('TitleX',24,29,'Helvetica-Bold',navy),('HeadX',17,22,'Helvetica-Bold',navy),('SubX',11,15,'Helvetica-Bold',teal),('BodyX',9.5,14,'Helvetica',colors.black),('SmallX',8.1,11.5,'Helvetica',colors.HexColor('#526273')),('CellX',8.7,12,'Helvetica',colors.black),('WhiteX',8.7,12,'Helvetica-Bold',colors.white)]:
 S.add(ParagraphStyle(name=name,fontName=font,fontSize=size,leading=leading,textColor=color,spaceAfter=9,spaceBefore=4 if name=='SubX' else 0))
story=[]
def p(text,style='BodyX'):story.append(Paragraph(text,S[style]))
def page():story.append(PageBreak())
def table(headers,rows,widths):
 data=[[Paragraph(x,S['WhiteX']) for x in headers]]+[[Paragraph(str(x),S['CellX']) for x in row] for row in rows]
 t=Table(data,colWidths=[x*mm for x in widths],repeatRows=1,hAlign='LEFT')
 t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),navy),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.HexColor('#EEF4F6'),colors.white]),('LINEBELOW',(0,1),(-1,-1),.3,colors.HexColor('#D3DEE3'))]));story.append(t);story.append(Spacer(1,10))
p('INTERNIQ / TEAM HUMANBOT','SubX');p('Faizan: Implementation<br/>and Verification Update','TitleX')
p('27 November 2026 | Verified delivery | Publication authorized')
p('<b>Mohd Faizan Khan</b><br/>Evaluation and verification scope<br/>S-VYASA University × Newton School of Technology<br/>Department of Computer Science &amp; Engineering<br/>Agentic AI (AI-IA)<br/>Instructors: Venkata Gopal E and Mahfooz Ali')
p('<b>Delivery status:</b> Software items FK-01 through FK-04 are implemented and verified locally. Full empirical completion remains open because the user confirmed that actual student measurements and independently reviewed relevance labels are unavailable. Synthetic records are not substituted for those observations.')
table(['Item','Delivered software','Evidence status'],[
['FK-01','Three-state weighted skill evidence, coverage, UI/packet display and SQLite persistence','Verified by regression tests'],
['FK-02','Twenty real-graph task cases, ten injected failures, raw metrics and corrected P@k denominators','20/20 tasks; 10/10 handled failures'],
['FK-03','Genuine local-model drafting, independent claim audit, bounded repair and human approval','Live reject and approve runs passed without fallback'],
['FK-04','Pinned model/environment, four-query challenge, baselines and independent-review import tools','Software verified; real independent review pending']],[20,96,50])
p('This addendum supersedes proposal-era statements that no Faizan implementation or test evidence exists. It does not declare other team tasks complete, authenticate user research or change the original targets. The original report and presentation are preserved.','SmallX')
page();p('1. Skill evidence and ranking','HeadX')
p('The report distinguishes missing evidence from confirmed lack of a skill. The implementation now follows that rule and records the change as <b>ranker_v2</b>.')
table(['State','Meaning','Effect'],[
['Present','Confirmed structured profile or project evidence','Adds positive weight to numerator and known-weight denominator'],
['Explicitly absent','Student explicitly records the skill as absent','Adds known weight only to denominator'],
['Unknown','Neither positive nor explicit negative evidence','Excluded from score denominator; listed separately and reduces coverage']],[28,70,68])
p('<b>Skill score</b> = positive required-skill weight / assessed required-skill weight.<br/><b>Evidence coverage</b> = assessed required-skill weight / total required-skill weight.<br/>No assessed required-skill evidence makes the skill factor unavailable. Relative weights default to one; invalid, duplicated or nonpositive weight declarations are rejected.')
p('The composite retains the proposed weights: skills 0.35, semantic relevance 0.35, preferences 0.20 and deadline 0.10. Available factors are renormalized; no usable factors returns an unavailable score. Missing deadlines do not receive a maximum score. The graph applies hard eligibility before ranking.')
p('Interface and persistence','SubX');p('The Streamlit form accepts explicit absence separately. Results and packets display confirmed gaps, unknown skills and coverage. Additive SQLite migrations preserve explicit absences, listing skill weights and generation metadata across reloads. Existing databases and records are retained.')
p('Reproducibility','SubX');p(f'MiniLM is pinned to revision <font face="Courier" size="8">{manifest["embedding_revision"]}</font>, with CPU execution, local-cache loading and remote code disabled. Preprocessing and normalization are versioned. Each score records the actual semantic backend, including inference-time TF-IDF fallback. Non-finite vectors are rejected before scoring. Custom factor weights receive their own identity hash.')
p('Primary files: tools/schemas.py; tools/ranker.py; tools/packet.py; tools/tracker.py; app/ui.py.<br/>Checks: test_skill_evidence.py; test_ranker.py; test_evidence_persistence.py; existing UI/graph tests.','SmallX')
page();p('2. Executed evaluation','HeadX')
a=summary['acceptance_metrics'];e=summary['eligibility_metrics'];t=summary['truthfulness_metrics'];q=summary['multi_query_metrics']['macro']
table(['Measure','Observed result','Limit'],[
['Python regression suite',f'{audit["tests"]["executed"]} passed; {audit["tests"]["failed_or_errored"]} failures/errors','Executed local source, including regression and integration checks'],
['Eligibility',f'{e["correct_predictions"]}/{e["total_evaluated"]} correct','Original frozen fixture corpus; reference date 15 Nov 2026'],
['Original ranking','Hybrid 10/10; keyword 10/10; embedding 10/10','No superiority established by the tie'],
['Claim audit',f'0/{t["total_claims_audited"]} unsupported claim lines in {t["drafts_audited"]} drafts; 2/2 unsupported controls rejected','Small deterministic corpus; intent/signoff lines identified separately'],
['Task protocol',f'{a["task_successes"]}/{a["task_attempts"]} successful','Controlled software cases, not student trials'],
['Failure protocol',f'{a["recovered_or_escalated"]}/{a["injected_failures"]}: {a["full_fallback_recoveries"]} recoveries, {a["safe_escalations"]} escalations','Safe escalation is not full task completion']],[38,67,61])
p('The task criterion requires at least five eligible clean ranked roles, a grounded packet, a real approval pause, no early application event and correct approved/declined outcome. Failure cases exercise source 429, timeout, malformed source output, empty results, malformed/unavailable/unsupported model output, budget exhaustion, listing injection and expiry during review.')
p('Multiple queries and denominators','SubX');p(f'Four synthetic profiles are evaluated over 48 fictional opportunities, including same-title sales negatives. Macro P@10: hybrid {q["hybrid"]["macro_precision_at_10"]:.2f}; keyword {q["keyword_only_baseline"]["macro_precision_at_10"]:.2f}; embedding {q["embedding_only_baseline"]["macro_precision_at_10"]:.2f}. Labels were authored before scoring and are not independent human findings.')
p('P@10 uses relevant/10 only when ten results exist. Shorter lists use P@returned with the returned count as denominator; empty precision is unavailable. Unassessable baseline factors remain unranked rather than receiving invented zeros. Per-query ranked IDs, scores, evidence coverage and factor breakdowns are saved.')
p('The 3×3 eligibility matrix, class-wise raw counts and precision/recall, false-eligible share and actual-ineligible false-positive rate retain explicit denominators. Zero false-eligible fixture cases do not prove universal safety.','SmallX')
page();p('3. Genuine local-model generation','HeadX')
p('The main Python application graph, Streamlit workflow and Python draft API now use a configured generation entry point. The offline default is deterministic. Setting <font face="Courier">LLM_PROVIDER=ollama</font> opts into real local inference. The separate Next.js workflow is not silently changed.')
p('<b>Provider:</b> Ollama at http://127.0.0.1:11434<br/><b>Model:</b> qwen2.5-coder:3b<br/><b>Digest:</b> <font face="Courier" size="7.7">f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225</font><br/><b>Prompt:</b> grounded-verbatim-drafting-v2')
p('The model generates a complete JSON draft using selected exact candidate assertions and a factual cover-letter template. Schema validation is followed by an independent claim verifier. Exact standalone project descriptions retain their own evidence IDs, with consistent project/employer whitespace handling; invented achievements, numbers, credentials and skills remain unsupported.')
table(['Live decision','Actual model result','Tracker behavior'],[[r['decision'], 'Passed without fallback' if r['passed'] else 'Did not pass',f'{r["events_before_review"]} events before review; {r["events_after_decision"]} after decision'] for r in model['runs']],[35,76,55])
p('Execution and data boundaries','SubX');p('The adapter verifies the installed digest, accepts no source-provided endpoint, uses no tools and submits no applications. It sends no contact email/phone fields or credentials. Role and evidence strings are treated as untrusted data. Project text may contain personal information, so profile review and local operation remain important.')
p('Requests have timeout and output-token limits, and prompt/response byte caps. At most two model attempts occur per draft; verification feedback guides retry. Invalid or unsupported output uses a labelled repaired/template fallback. Full prompts and provider error bodies are not logged. Generation provenance is shown in packets and retained in SQLite.')
p('Sources','SubX')
for url in ['https://docs.ollama.com/api/generate','https://docs.ollama.com/capabilities/structured-outputs','https://sbert.net/docs/package_reference/sentence_transformer/model.html']:
 p(f'<link href="{url}" color="#007C83">{url}</link>','SmallX')
p('Executed evidence: eval/results/live_model_results.json. These are actual inference runs on synthetic profiles, separate from mocked HTTP contract tests. No application was submitted.','SmallX')
page();p('4. Reproduce and finish empirical work','HeadX')
p('Run from the local project directory. Keep the existing team changes; do not reset the working tree.')
for line in ['.venv/bin/python -m pytest -q','.venv/bin/python -m eval.run_eval --live-model --check','LLM_PROVIDER=ollama .venv/bin/streamlit run app/ui.py']:
 p(f'<font face="Courier" size="8.3">{line}</font>')
p('The model must already be installed and running with the pinned digest. Export variables explicitly or use a dotenv launcher. The exact environment lock captures the verified Python 3.11 macOS arm64 environment. The manifest identifies the dirty local source by file hashes as well as its Git base.')
p('Evidence package','SubX');p('eval/results/: summary_metrics.json, acceptance_results.json, multi_query_results.json, live_model_results.json, runtime_manifest.json and evaluation_report.md.<br/>docs/faizan_completion/: pytest_results.xml, command logs and completion_audit.json.<br/>docs/research_collection/: blank paired-session records, blinded two-reviewer worksheet and collection/import guide.')
table(['External item','Current status','Completion evidence needed'],[
['Paired student pilot','No real observations available, confirmed by user','Actual anonymized times, order and survey responses from 5-10 consenting students'],
['Independent relevance labels','No reviewed labels available, confirmed by user','Two distinct reviewer records and documented disagreement resolution'],
['Original user-research promises','Interviews and broad survey not verified','Actual records before claiming validated student demand']],[43,53,70])
p('The combined command accepts completed --pilot-data and --review-labels files. --require-human-study intentionally exits nonzero when those observations are absent or synthetic. Software success does not establish the proposed 60% real time reduction or 4/5 real satisfaction target.')
p('Original report integration','SubX');p('Read this current implementation addendum with the earlier design report. Its evidence supersedes obsolete no-implementation statements for Faizan modules on report pages 5, 24-27, 30-31, 33 and 36. Other source-access, vector-memory, reminder, UI-parity and institutional requirements remain with their assigned owners. The original report-length rule requires current course guidance.')
p('<b>Full goal status:</b> software delivery is verified; empirical completion remains pending. The user authorized Git commits and publication after local verification.','SmallX')

def footer(c,d):
 c.saveState();w,h=A4;c.setFont('Helvetica-Bold',8);c.setFillColor(navy);c.drawString(22*mm,h-14*mm,'HUMANBOT | INTERNIQ | LOCAL VERIFICATION')
 c.setFont('Helvetica',8);c.setFillColor(colors.HexColor('#536575'));c.drawString(22*mm,14*mm,'27 NOVEMBER 2026 | MOHD FAIZAN KHAN');c.drawRightString(w-22*mm,14*mm,str(d.page));c.restoreState()
output=ROOT/'docs/FAIZAN_IMPLEMENTATION_ADDENDUM.pdf'
SimpleDocTemplate(str(output),pagesize=A4,leftMargin=22*mm,rightMargin=22*mm,topMargin=25*mm,bottomMargin=25*mm,title='InternIQ: Faizan Implementation and Verification Update',author='Team HumanBot').build(story,onFirstPage=footer,onLaterPages=footer)
print(output)
