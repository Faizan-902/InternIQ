# Local browser verification — 3 December 2026

Executed through the browser UI against temporary local Next.js/Python/worker/PostgreSQL services. Synthetic DOCX and CSV were used. The model mode was explicitly deterministic; ATS transport was a test fixture. This is not Gemini, live-source or hosted acceptance. Screenshots were visually reviewed in the tool; no local screenshot files are asserted.

## Executed flow

1. Uploaded a synthetic DOCX; the profile showed rule extraction and unconfirmed evidence. Confirmed the profile explicitly.
2. Imported five CSV listings and started the real durable graph. Five eligible results and the pinned ranking runtime were displayed.
3. Opened the packet editor, inserted an unsupported Nobel Prize claim, saved for re-audit and saw the unsupported-claim warning. Approval did not record the packet and the review dialog remained open.
4. Restored supported draft text, saved and explicitly approved. Tracker showed Packet Approved; it did not claim application submission.
5. Reloaded. The approved record persisted, but the initial UI lacked a View packet button because restored live opportunities were cleared. Fixed TrackerPage to use the persisted packet snapshot for a read-only history viewer.
6. Rebuilt and repeated upload, confirmation, import, graph, explicit approval and reload on a fresh local browser origin. View packet opened Saved application packet with the stored bullets, cover letter and source warning. A DOM check confirmed `savedCoverLetterReadOnly: true` and `approvalControlsInSavedViewer: 0`.

The historical viewer does not establish current eligibility or source availability. Temporary inspection services were stopped after verification; no hosted database or real student record was mutated. Local Docker was used separately for Linux checks.

## Actual Gemini browser follow-up, 3 December 2026

A fresh synthetic browser workspace used actual `gemini-2.5-flash` through Next.js, Python and a separate worker, with disposable PostgreSQL (test Neon transport). DOCX extraction visibly reported `hosted_structured_extraction`, retained quotes and left confirmation to the user. A natural-language Python goal produced actual Gemini plans and three bounded re-plans when the default role preferences conflicted with the five supplied CSV fixtures. Unconfigured Adzuna attempts were visible, not fabricated jobs; restricting planning to configured sources remains an identified correction.

The browser generated a real model packet, added an unsupported Nobel Prize claim, re-audited it and blocked approval. Supported text was restored and explicitly approved. The preparation panel generated three real Gemini questions and assessed a synthetic answer with three verbatim excerpts and an advisory 3/3 evaluated result. That score is a software test observation, not a participant or competency finding. Tracker showed Packet Approved after reload and opened the saved letter read-only.

Visual review found the saved letter textarea was only 217 px inside a 690 px dialog. A dedicated full-width style has been added; the updated build still requires responsive visual rechecking. Also corrected the discovery source label to avoid implying imported URLs have verified live availability and added an editable target-role field to replace default role choices. The latest code must be rebuilt and checked before treating the new UI fixes as verified.

### Updated UI recheck

Repeated the actual Gemini upload→confirmation→Python Intern goal→CSV fixtures→draft→unsupported-edit audit→explicit approval→tracker reload flow on the rebuilt version. The editable target role was reflected in the stored profile and score explanations. The real execution trace selected only `manual_csv`, performed one plan and paused after ten trace events; it made no unconfigured Adzuna attempts. The saved unsupported draft visibly disabled Approve & record until corrected and re-verified. Source wording now states link recorded, with current availability and employer legitimacy requiring confirmation.

The saved letter is read-only and now spans 620 px inside the 690 px desktop dialog (previously 217 px). Checked 320/768/1024/1440 widths: page scroll width equalled viewport width at all four, with textarea widths 236/639/622/620 px respectively. The modal closed with Escape. This initial focus check found the web area focused rather than the opening button. No local browser screenshot file is asserted.

### Final keyboard recheck

On a fresh disposable origin with the rebuilt UI, a sample profile and five synthetic CSV listings produced development-mode deterministic packets. Opening Edit draft focused Close; Escape returned focus to the original Edit draft button. Opening again and clicking Close also returned focus there. Both accessibility state and read-only DOM checks confirmed `BUTTON` / `Edit draft`. This recheck establishes modal keyboard behavior, not a new hosted-model result. The inspection processes were stopped afterward.
