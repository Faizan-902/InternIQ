-- Preserve legacy browser-written records for inspection. They are not approval evidence.
ALTER TABLE interniq_workspaces ADD COLUMN IF NOT EXISTS legacy_tracker_items jsonb NOT NULL DEFAULT '[]'::jsonb;
UPDATE interniq_workspaces SET legacy_tracker_items = COALESCE(snapshot->'trackerItems', '[]'::jsonb)
WHERE legacy_tracker_items = '[]'::jsonb AND snapshot->'trackerItems' IS NOT NULL;
CREATE TABLE IF NOT EXISTS interniq_tracker_records (
  session_hash text NOT NULL REFERENCES interniq_workspaces(session_hash) ON DELETE CASCADE,
  opportunity_id text NOT NULL,
  record jsonb NOT NULL,
  operation_key text NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(session_hash, opportunity_id)
);
CREATE TABLE IF NOT EXISTS interniq_tracker_operations (
  session_hash text NOT NULL REFERENCES interniq_workspaces(session_hash) ON DELETE CASCADE,
  operation_key text NOT NULL,
  request_hash text NOT NULL,
  response jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(session_hash, operation_key)
);
