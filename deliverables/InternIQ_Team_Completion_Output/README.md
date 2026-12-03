# InternIQ report and presentation

Rebuilt on 3 December 2026 from preserved original PDF assets. The current software has 567 Python tests and 70 web unit tests passing. Hosted acceptance passed 17 checks against Vercel, Gemini and Neon on the query-search release. The live actual-resume verification returned 68 postings including public keyword search through Himalayas and six skills-based candidates requiring eligibility review.

The editable source is build_documents.py together with verification.json. The HTML exports contain editable text. Run the builder with PyMuPDF, then render and inspect every page. Original PDF assets remain in assets/.

Current runtime uses Next.js, Python, LangGraph, a durable worker, shared Neon storage and local FAISS caches. Resume uploads use the text parser automatically. Optional model extraction remains a separately consented API capability. Search retrieves live data from configured Greenhouse and Lever boards and the Himalayas public query API. Listings are subject to employer requirements, source expiry, and source availability.

Participant timings, independent labels and team contribution/AI-use confirmation remain pending. Earlier authored-fixture evaluations and hosted receipts are software evidence with the stated scope. Hosting errors and plan quotas require continued observation.
