# Source verification completion contract

Trust boundaries: student URLs, ATS JSON, redirect headers, DNS answers, HTML and
checkpointed evidence are untrusted. Assets: private networks, credentials, student
profiles, approval state and truthful source explanations. Work is additive to the
existing architecture and does not authorize scraping, automatic applications or deployment.

1. Website HTML probes validate every DNS answer, reject special-use IPv4/IPv6,
   pin the selected address in the HTTPS lookup callback, preserve TLS hostname
   verification, revalidate redirects, send no credentials/cookies, and share one
   wall-clock deadline and byte budget. Restrict content type and header size.
2. Aggregator resolution runs in the normal Python path, within registered source
   permission and existing public-HTTPS pinned transport. A redirect destination is
   a resolved candidate URL, not proof of an original employer. Match a supported
   ATS record before describing posting provenance as verified.
3. Custom Greenhouse URLs match the exact source-returned application URL. Optional
   page corroboration requires an exact Greenhouse host and a link/embed for the
   same board and posting. Bare gh_jid text, lookalike hosts and unrelated redirects
   do not count. This is domain_binding_verified; employer_identity_verified stays
   false because no independent employer identity authority is integrated.
4. Carry bounded domain evidence and resolved canonical URL through Python output,
   TypeScript mapping, signed packets, edited packets and tracker records. Old
   positive employer flags are not promoted to a verified identity.
5. Acceptance includes malicious DNS answers, rebinding pinning, redirect rejection,
   byte/time bounds, default-runtime aggregation, false backlink positives, source
   changes at approval, evidence preservation and complete managed-store deletion.

Primary contracts: Node 22 HTTPS request options and DNS lookup;
https://raw.githubusercontent.com/nodejs/node/v22.21.1/doc/api/https.md ;
https://raw.githubusercontent.com/nodejs/node/v22.21.1/doc/api/net.md ;
https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html .
