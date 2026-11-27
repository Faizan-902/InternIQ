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
