# InternIQ frontend — start here

This folder contains the Next.js website and its server API. The Python agent stays in the repository's `agent/`, `tools/` and `backend/` folders. The visual design is unchanged by this reorganization.

## Explain the application in this order

1. **Profile** — upload a résumé, correct extracted education/skills/projects, select preferences and explicitly confirm the facts.
2. **Discover** — send the saved workspace to the server; show eligibility, risk warnings, ranking factors and unknown skill evidence.
3. **Packet editor** — generate or edit a résumé/cover letter. Every edit is verified again; unsupported claims block approval.
4. **Apply** — the student opens the employer's site and submits manually. InternIQ only records an explicit confirmation.
5. **Tracker** — display server-owned Neon records; reload, export, edit notes or delete managed data.

## Code map

```text
web/
├── src/app/                      Next.js URLs, layout and global styles
│   └── api/                      HTTP request boundaries
├── src/components/               Shared navigation, modal and public landing page
├── src/features/
│   ├── profile/                  ProfilePage + ProfileFields + PreferenceFields
│   ├── discovery/                DiscoverPage: listings and score explanations
│   ├── packets/                  PacketEditor: edit, audit, approve and reject
│   ├── applications/             ApplyPage: downloads and manual submission confirmation
│   ├── tracker/                  TrackerPage: persisted application history
│   └── workspace/                StudentWorkspace routing + WorkspaceStorage lifecycle
├── src/lib/api/                  Browser requests grouped by feature
│   ├── http.ts                   Shared JSON/form request and error handling
│   ├── profile.ts                Résumé upload/sample and source import
│   ├── discovery.ts              Discovery stream consumption
│   ├── packets.ts                Packet generation, verification and run decisions
│   └── tracker.ts                Server-owned tracker mutations
├── src/server/                   Server-only schemas, services and database operations
│   └── workflow/
│       ├── client.ts             Secure Python endpoint and owned-workspace headers
│       ├── mapping.ts            Typed portal ↔ Python data conversion (no scoring formula)
│       ├── progress.ts           Executed graph node labels
│       ├── stream.ts             Graph or stateless discovery stream
│       └── review.ts             Owned run edits, fresh approval checks and resume
├── src/lib/reminders.ts          Calendar (.ics) exports selected by the student
├── src/lib/downloadResume.ts     Download helpers for reviewed documents
├── src/store/useAppStore.ts      Zustand working state; not an approval authority
├── src/types/index.ts            Shared frontend contracts
└── tests/                        Adapter unit tests and HTTP integration checks
```

`src/app/api/[...segments]/route.ts` dispatches profile, ingestion, discovery, packet and run endpoints. `api/tracker/record/route.ts` owns confirmed tracker writes; `api/workspace/route.ts` owns session persistence and deletion. Keep business logic in the feature/service modules, rather than adding large blocks to the route dispatcher.

## Request flow

```mermaid
flowchart LR
    A[Feature component] --> B[lib/api]
    B --> C[Next.js API]
    C --> D[Python ranker and verifier]
    C --> E[Optional full LangGraph backend]
    C --> F[(Neon workspace and tracker)]
    D --> C
    E --> C
    C --> B
    B --> G[Zustand working state]
    G --> A
```

The browser can edit working state. It cannot grant itself an approved tracker record. The server loads the current owned workspace, checks eligibility/risk and exact packet text, and only then records explicit confirmation. Server-issued packet attestations preserve verification across workspace saves. Changes to profile facts invalidate confirmation and old packets.

## Two execution modes

| Mode | Configuration | Actual behavior |
|---|---|---|
| Stateless verification | `DATABASE_URL`, `INTERNIQ_ENGINE_URL`, `INTERNIQ_ENGINE_SECRET` | Canonical Python ranking/drafting/claim checks; fixed discovery progress. This is not full LangGraph execution. |
| Full workflow | The above **plus** `INTERNIQ_BACKEND_URL`, `INTERNIQ_BACKEND_API_KEY` | Actual graph stream, bounded re-planning, durable pause/review/resume. The backend needs its own persistent storage. |

Run IDs and actual node events identify the graph mode. A stateless trace is labelled **Discovery trace**. Hosted generation/backend provenance is displayed; no laptop Ollama connection is implied. The server-only Python URL must use HTTPS; loopback HTTP is accepted only during development. Never put credentials in `NEXT_PUBLIC_*` variables.

The graph backend closes a run after a decision. Editing another packet from a closed run uses fresh stateless verification; subsequent tracker writes still require explicit server validation. Python checkpoint decision events and the Neon website tracker serve different storage roles. Failed Neon writes remain retryable; browser-only entries are not substituted for successful persistence.

## Run and verify

Use **Node.js 22.x**. From `web/`:

```bash
npm ci --ignore-scripts
# Configure ignored .env.local from .env.example.
npm run db:migrate
npm run dev
npm run test:unit
npm run typecheck
npm run lint
npm run build
npm audit
```

With the production server running:

```bash
INTERNIQ_TEST_ORIGIN=http://127.0.0.1:5174 npm run test:api
```

The optional graph test skips when `INTERNIQ_BACKEND_URL` is absent. Run it separately with both services configured and a dedicated test database; it must execute, not skip, before claiming graph integration verification. `INTERNIQ_WEB_TEST_BUILD=1` gives a development server a separate `.next-test/` directory so it cannot replace a production `.next/` build.

## What remains outside this frontend change

Production deployment of the optional persistent graph backend, live-feed acceptance evidence, real participant measurements and independently reviewed relevance labels remain separate readiness checks. The merged team changes also provide source hardening, provenance, calendar reminders and data exports; these appear in discovery/tracker feature screens. Earlier benchmark artifacts describe their recorded source versions, not this refactor automatically.

Implementation conventions: [Next.js 15 route handlers](https://nextjs.org/docs/15/app/getting-started/route-handlers-and-middleware), [React effect cleanup](https://react.dev/reference/react/useEffect).
