-- Explicit markers preserve semicolons inside the function body.
-- interniq:statement
CREATE OR REPLACE FUNCTION interniq_keep_session_identity()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.session_hash IS DISTINCT FROM OLD.session_hash
     OR NEW.created_at IS DISTINCT FROM OLD.created_at
     OR NEW.expires_at IS DISTINCT FROM OLD.expires_at THEN
    RAISE EXCEPTION 'workspace_identity_and_expiry_are_immutable';
  END IF;
  RETURN NEW;
END;
$$;
-- interniq:statement
CREATE OR REPLACE TRIGGER interniq_fixed_session_expiry
BEFORE UPDATE ON interniq_workspaces FOR EACH ROW
EXECUTE FUNCTION interniq_keep_session_identity();
