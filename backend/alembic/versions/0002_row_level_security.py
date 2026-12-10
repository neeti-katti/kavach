"""Row-level security on case data: the database itself hides rows the person asking may not see.

Each transaction says who it acts for (app.db.DB.set_actor sets kavach.role, kavach.user_id, kavach.station_id).
The app's own access checks still run first; these policies are the second wall, so a missed check in one route
cannot leak another station's case.

  survivor    their own complaints (never decoys)
  helper      complaints they filed for someone
  officer     cases assigned to them (never decoys)
  supervisor  cases of their own station (never decoys); the honey account has no station, so it sees nothing
  security    decoy case rows only (for the decoy view), never vault, reveals, calls or copies
  auth        nothing (a request that has not yet found out who is calling)
  system      everything (start-up, seeding, allocation, background jobs)

FORCE applies the policies to the table owner too, so a deployment with a single database role (as Neon gives by
default) is protected the same way. Owner connections in app code also say who they act for (usually "system").

kavach_case_probe tells the app, for a case it may not see, only whether it is a decoy or someone else's case, so the
tripwires (decoy opened, wrong case tried) still fire. It returns no case data.

Revision ID: 0002
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

CASE_TABLES = ["vault_fields", "vault_files", "reveals", "calls", "public_copies"]

UPGRADE = """
CREATE FUNCTION kv_role() RETURNS text LANGUAGE sql STABLE AS
  $$ SELECT coalesce(nullif(current_setting('kavach.role', true), ''), 'auth') $$;
CREATE FUNCTION kv_uid() RETURNS bigint LANGUAGE sql STABLE AS
  $$ SELECT nullif(current_setting('kavach.user_id', true), '')::bigint $$;
CREATE FUNCTION kv_station() RETURNS text LANGUAGE sql STABLE AS
  $$ SELECT nullif(current_setting('kavach.station_id', true), '') $$;

ALTER TABLE cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE cases FORCE ROW LEVEL SECURITY;
CREATE POLICY cases_by_role ON cases
  USING (
    kv_role() = 'system'
    OR (kv_role() = 'survivor'   AND survivor_user_id = kv_uid() AND is_canary = 0)
    OR (kv_role() = 'helper'     AND filed_by_user_id = kv_uid() AND is_canary = 0)
    OR (kv_role() = 'officer'    AND assigned_officer_id = kv_uid() AND is_canary = 0)
    OR (kv_role() = 'supervisor' AND station_id = kv_station() AND is_canary = 0)
    OR (kv_role() = 'security'   AND is_canary = 1)
  )
  WITH CHECK (
    kv_role() = 'system'
    OR (kv_role() = 'survivor'   AND survivor_user_id = kv_uid() AND is_canary = 0)
    OR (kv_role() = 'helper'     AND filed_by_user_id = kv_uid() AND is_canary = 0)
    OR (kv_role() = 'officer'    AND assigned_officer_id = kv_uid() AND is_canary = 0)
    OR (kv_role() = 'supervisor' AND station_id = kv_station() AND is_canary = 0)
  );

-- The policies bind the owner too (FORCE), so the probe acts as "system" for its one query, then restores the
-- caller's role before returning.
CREATE FUNCTION kavach_case_probe(p_case_id text) RETURNS text
  LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  caller text := coalesce(current_setting('kavach.role', true), '');
  answer text;
BEGIN
  PERFORM set_config('kavach.role', 'system', true);
  SELECT CASE WHEN is_canary = 1 THEN 'decoy' ELSE 'other' END INTO answer FROM cases WHERE id = p_case_id;
  PERFORM set_config('kavach.role', caller, true);
  RETURN answer;
END $$;
REVOKE ALL ON FUNCTION kavach_case_probe(text) FROM PUBLIC;
"""

CHILD_POLICY = """
ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {t} FORCE ROW LEVEL SECURITY;
CREATE POLICY {t}_by_case ON {t}
  USING (kv_role() = 'system' OR (kv_role() <> 'security' AND case_id IN (SELECT id FROM cases)))
  WITH CHECK (kv_role() = 'system' OR (kv_role() <> 'security' AND case_id IN (SELECT id FROM cases)));
"""


def upgrade() -> None:
    op.execute(UPGRADE)
    for t in CASE_TABLES:
        op.execute(CHILD_POLICY.format(t=t))


def downgrade() -> None:
    for t in CASE_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {t}_by_case ON {t}; ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY; "
                   f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS cases_by_role ON cases; ALTER TABLE cases NO FORCE ROW LEVEL SECURITY; "
               "ALTER TABLE cases DISABLE ROW LEVEL SECURITY; DROP FUNCTION IF EXISTS kavach_case_probe(text); "
               "DROP FUNCTION IF EXISTS kv_station(); DROP FUNCTION IF EXISTS kv_uid(); DROP FUNCTION IF EXISTS kv_role()")
