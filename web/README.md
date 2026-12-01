# InternIQ Frontend (`web/`)

Next.js 15 + React 19 student portal and server-side API layer for InternIQ.

## Directory Layout by Responsibility

```text
web/
├── migrations/                  # Neon Postgres schema migrations
├── scripts/                     # Database migration runner
├── src/
│   ├── app/                     # Next.js App Router entrypoints & HTTP API routes
│   │   ├── page.tsx             # Public landing page
│   │   ├── app/[[...portal]]/   # Student portal route (/app/profile, /discover, /apply, /tracker)
│   │   └── api/
│   │       ├── workspace/       # Private session & snapshot persistence (POST/GET/PUT/DELETE)
│   │       ├── tracker/record/  # Server-authoritative idempotent tracker writes
│   │       └── [...segments]/   # Thin dispatcher for profile, sources, discovery, drafts & runs
│   ├── components/              # Shared shell & UI primitives
│   │   ├── Site.tsx             # Top navigation bar & public/workspace layout switch
│   │   ├── Landing.tsx          # Public project overview & interactive match demo
│   │   ├── Modal.tsx            # Accessible modal/drawer primitive
│   │   └── Passage.tsx          # Hero canvas animation
│   ├── features/                # Portal screens grouped by student workflow stage
│   │   ├── workspace/           # StudentWorkspace router & WorkspaceStorage sync/export/delete
│   │   ├── profile/             # ProfilePage, ProfileFields (education/skills) & PreferenceFields
│   │   ├── discovery/           # DiscoverPage (filters, factor scores, provenance, agent trace)
│   │   ├── packets/             # PacketEditor (bullet/letter editing & claim re-verification)
│   │   ├── applications/        # ApplyPage (legitimacy checks, PDF/MD/JSON/ICS exports, confirm/reject)
│   │   └── tracker/             # TrackerPage (status filter, notes, .ics export, delete)
│   ├── lib/                     # Browser utilities & typed domain API clients
│   │   ├── api/                 # http, profile, discovery, packets, tracker
│   │   ├── downloadResume.ts    # Client download triggers & deadline labels
│   │   ├── reminders.ts         # .ics calendar, packet (.md/.json) & workspace export builders
│   │   ├── resumePdf.ts         # PDF résumé generator (pdf-lib)
│   │   └── workspaceSync.ts     # Flush coordinator before API mutations
│   ├── server/                  # Server-only modules (never imported by client components)
│   │   ├── catalog.ts           # Practice internship catalog
│   │   ├── engine.ts            # Authenticated Python verification engine client
│   │   ├── jobBoards.ts         # Public Greenhouse & Lever metadata reader
│   │   ├── packetSeal.ts        # Server HMAC-like packet verification seal
│   │   ├── portal.ts            # Zod schemas, CSV/URL import & listing risk heuristics
│   │   ├── records.ts           # Workspace ownership, same-origin checks & tracker queries
│   │   ├── resume.ts            # PDF/DOCX résumé text extraction
│   │   ├── workspace.ts         # Neon Postgres client & session cookie helpers
│   │   └── workflow/            # Python LangGraph backend adapters
│   │       ├── client.ts        # Backend URL & service-auth headers
│   │       ├── mapping.ts       # Portal <-> LangGraph state & provenance mapping
│   │       ├── progress.ts      # Graph node -> portal SSE progress formatting
│   │       ├── review.ts        # Edit/resume approval gate checks
│   │       └── stream.ts        # SSE stream adapters (Python graph & fallback verification)
│   ├── store/useAppStore.ts     # Zustand store for active workspace state
│   └── types/index.ts           # Shared TypeScript interfaces
└── tests/
    ├── unit/                    # Pure unit tests (`npm run test:unit`)
    ├── authoritative-tracker.test.mjs
    ├── portal-api.test.mjs
    ├── python-langgraph-e2e.test.mjs
    └── workspace-api.test.mjs
```

## Verification Commands

```bash
cd web
npm run typecheck
npm run lint
npm run test:unit
node --test tests/authoritative-tracker.test.mjs
npm run build
```
