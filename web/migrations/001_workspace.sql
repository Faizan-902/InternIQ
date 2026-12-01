-- Per-browser private workspaces. Credentials are SHA-256 hashes of 256-bit random cookies.
CREATE TABLE IF NOT EXISTS interniq_workspaces (
  session_hash text PRIMARY KEY CHECK (session_hash ~ '^[a-f0-9]{64}$'),
  snapshot jsonb,
  revision integer NOT NULL DEFAULT 0 CHECK (revision >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL DEFAULT now() + interval '30 days',
  CHECK (snapshot IS NULL OR pg_column_size(snapshot) <= 1000000)
);
CREATE INDEX IF NOT EXISTS interniq_workspaces_expiry ON interniq_workspaces (expires_at);

-- Authoritative server-side packet approvals bound to workspace ownership and packet content hash.
CREATE TABLE IF NOT EXISTS interniq_approvals (
  session_hash text NOT NULL REFERENCES interniq_workspaces(session_hash) ON DELETE CASCADE,
  opportunity_id text NOT NULL,
  packet_hash text NOT NULL,
  approved_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (session_hash, opportunity_id)
);

-- Authoritative transactional tracker events enforcing idempotency and confirmation per workspace.
CREATE TABLE IF NOT EXISTS interniq_tracker_events (
  event_id text NOT NULL,
  session_hash text NOT NULL REFERENCES interniq_workspaces(session_hash) ON DELETE CASCADE,
  opportunity_id text NOT NULL,
  status text NOT NULL,
  idempotency_key text NOT NULL,
  confirmed_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (session_hash, idempotency_key)
);
CREATE INDEX IF NOT EXISTS interniq_tracker_events_opp ON interniq_tracker_events (session_hash, opportunity_id);
