import { createHash } from 'node:crypto';
import { fingerprint } from './packetSeal';
import { resolveListingFromSnapshot, runSchema } from './portal';
import { RequestInputError, trackerRecords } from './records';
import { getPythonBackendUrl, workspaceServiceHeaders } from './workflow/client';
import { database } from './workspace';
import type {
  ApplicationStatus,
  ListingSource,
  StudentProfile,
  TailoredPacket,
  TrackerItem,
} from '../types';

export function deterministicOperationKey(seed: string): string {
  const hex = createHash('sha256').update(seed).digest('hex');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-4${hex.slice(13, 16)}-8${hex.slice(17, 20)}-${hex.slice(20, 32)}`;
}

export function normalizeIsoTimestamp(value?: string): string {
  if (!value || !value.trim()) return new Date().toISOString();
  const trimmed = value.trim();
  const hasZone = /(Z|[+-]\d{2}:\d{2})$/i.test(trimmed);
  const parsed = Date.parse(hasZone ? trimmed : `${trimmed}Z`);
  return Number.isFinite(parsed) ? new Date(parsed).toISOString() : new Date().toISOString();
}

export function buildTrackerRecord(params: {
  listing: Pick<ListingSource, 'id' | 'company' | 'role' | 'deadlineDate'>;
  profile: StudentProfile;
  status: ApplicationStatus;
  timestamp?: string;
  packet?: TailoredPacket;
  notes?: string;
  current?: TrackerItem;
}): TrackerItem {
  const timestamp = normalizeIsoTimestamp(params.timestamp);
  const isApplied = params.status === 'Applied';
  return {
    id: params.listing.id,
    opportunityId: params.listing.id,
    company: params.listing.company,
    role: params.listing.role,
    status: params.status,
    timestamp,
    confirmedAt: timestamp,
    deadline: params.listing.deadlineDate || 'Unverified',
    deadlineDate: params.listing.deadlineDate ?? null,
    notes: params.notes ?? params.current?.notes,
    packetSnapshot: params.packet ?? params.current?.packetSnapshot,
    appliedConfirmedAt: isApplied
      ? params.current?.appliedConfirmedAt || timestamp
      : params.current?.appliedConfirmedAt,
    resumeProfile: {
      name: params.profile.name,
      email: params.profile.email,
      degree: params.profile.degree,
      branch: params.profile.branch,
      graduationYear: params.profile.graduationYear,
      skills: params.profile.skills,
    },
  };
}

export async function persistTrackerRecordToNeon(params: {
  sessionHash: string;
  revision: number;
  operationKey: string;
  requestHash: string;
  record: TrackerItem;
}): Promise<{ status: 'ok' | 'replay'; record: TrackerItem } | { status: 'deleted' | 'conflict' }> {
  const sql = database();
  const repeated = await sql`
    SELECT response, request_hash
    FROM interniq_tracker_operations
    WHERE session_hash = ${params.sessionHash} AND operation_key = ${params.operationKey}
  `;
  if (repeated.length) {
    const resp = repeated[0].response as Record<string, unknown>;
    if (resp?.deleted) return { status: 'deleted' };
    if (repeated[0].request_hash === params.requestHash) {
      return { status: 'replay', record: resp as unknown as TrackerItem };
    }
    return { status: 'conflict' };
  }

  const rows = await sql`WITH owner AS (
      SELECT session_hash FROM interniq_workspaces
      WHERE session_hash = ${params.sessionHash} AND revision = ${params.revision} AND expires_at > now() FOR UPDATE
    ), claimed AS (
      INSERT INTO interniq_tracker_operations(session_hash, operation_key, request_hash, response)
      SELECT session_hash, ${params.operationKey}, ${params.requestHash}, ${JSON.stringify(params.record)}::jsonb FROM owner
      ON CONFLICT(session_hash, operation_key) DO NOTHING RETURNING response
    ), written AS (
      INSERT INTO interniq_tracker_records(session_hash, opportunity_id, record, operation_key)
      SELECT ${params.sessionHash}, ${params.record.opportunityId}, response, ${params.operationKey} FROM claimed
      ON CONFLICT(session_hash, opportunity_id) DO UPDATE SET record = EXCLUDED.record, operation_key = EXCLUDED.operation_key, updated_at = now()
      RETURNING record
    ) SELECT record FROM written`;

  if (rows.length) {
    return { status: 'ok', record: rows[0].record as TrackerItem };
  }

  const existing = await sql`
    SELECT response, request_hash
    FROM interniq_tracker_operations
    WHERE session_hash = ${params.sessionHash} AND operation_key = ${params.operationKey}
  `;
  if (existing.length && existing[0].request_hash === params.requestHash) {
    return { status: 'replay', record: existing[0].response as TrackerItem };
  }
  return { status: 'conflict' };
}

export async function forwardTrackerRecordToPython(params: {
  sessionHash: string;
  opportunityId: string;
  company: string;
  role: string;
  status: ApplicationStatus;
  operationKey: string;
  notes?: string;
}): Promise<void> {
  const pythonUrl = getPythonBackendUrl();
  if (!pythonUrl) return;
  const pythonStatus = params.status === 'Packet Approved' ? 'Saved' : params.status;
  const res = await fetch(`${pythonUrl}/api/tracker/events`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...await workspaceServiceHeaders(params.sessionHash) },
    body: JSON.stringify({
      opportunityId: params.opportunityId,
      company: params.company,
      role: params.role,
      status: pythonStatus,
      confirmed: true,
      idempotencyKey: params.operationKey,
      ...(params.notes ? { notes: params.notes } : {}),
    }),
    cache: 'no-store',
    redirect: 'error',
    signal: AbortSignal.timeout(6_000),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new RequestInputError(
      typeof err?.detail === 'string' ? err.detail : 'Python tracker synchronization failed.',
      res.status >= 400 && res.status < 500 ? res.status : 503,
    );
  }
}

const PYTHON_STATUS_MAP: Record<string, ApplicationStatus> = {
  applied: 'Applied',
  shortlisted: 'Shortlisted',
  interview: 'Interview',
  rejected: 'Rejected',
  saved: 'Saved',
};

const STATUS_STAGE: Record<ApplicationStatus, number> = {
  Saved: 0,
  Preparing: 0,
  'Packet Approved': 1,
  Applied: 2,
  Shortlisted: 3,
  Interview: 3,
  Offer: 4,
  Rejected: 3,
  Withdrawn: 5,
};

/** Reconciles Python-recorded workspace tracker events into Neon on workspace reload. */
export async function syncPythonTrackerRecords(
  sessionHash: string,
  revision: number,
  rawSnapshot: unknown,
): Promise<void> {
  const pythonUrl = getPythonBackendUrl();
  if (!pythonUrl || !rawSnapshot) return;

  let events: Array<{
    id?: string;
    opportunityId?: string;
    company?: string;
    role?: string;
    status?: string;
    timestamp?: string;
    notes?: string | null;
  }>;
  try {
    const res = await fetch(`${pythonUrl}/api/tracker/events`, {
      headers: await workspaceServiceHeaders(sessionHash),
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(4_000),
    });
    if (!res.ok) return;
    const parsed = await res.json();
    if (!Array.isArray(parsed)) return;
    events = parsed;
  } catch {
    return;
  }
  if (!events.length) return;

  const parsedSnapshot = runSchema.safeParse(rawSnapshot);
  if (!parsedSnapshot.success) return;

  const { profile } = parsedSnapshot.data;
  const snapshotCtx = rawSnapshot as { sources?: typeof parsedSnapshot.data.sources; opportunities?: Parameters<typeof resolveListingFromSnapshot>[0]['opportunities'] };
  const packetMap = ((rawSnapshot as Record<string, unknown>).packets ?? {}) as Record<string, TailoredPacket>;
  const existing = await trackerRecords(sessionHash);
  const existingByOpp = new Map(existing.map((item) => [item.opportunityId, item]));
  const deletedRows = await database()`
    SELECT response->>'opportunityId' AS opportunity_id
    FROM interniq_tracker_operations
    WHERE session_hash = ${sessionHash} AND (response->>'deleted') = 'true'
  `;
  const deletedIds = new Set(deletedRows.map((row) => row.opportunity_id).filter(Boolean));

  const seenOppIds = new Set<string>();

  for (const ev of events) {
    const oppId = typeof ev.opportunityId === 'string' ? ev.opportunityId : '';
    if (!oppId || deletedIds.has(oppId) || seenOppIds.has(oppId)) continue;
    seenOppIds.add(oppId);

    const mappedStatus = PYTHON_STATUS_MAP[String(ev.status || '').toLowerCase()] ?? 'Saved';
    const current = existingByOpp.get(oppId);
    const pkt = packetMap[oppId];
    const effectiveStatus: ApplicationStatus =
      mappedStatus === 'Saved' && pkt?.approved ? 'Packet Approved' : mappedStatus;

    const normalizedTs = normalizeIsoTimestamp(typeof ev.timestamp === 'string' ? ev.timestamp : undefined);
    const eventMs = Date.parse(normalizedTs);
    const currentMs = Date.parse(current?.confirmedAt || current?.timestamp || '') || 0;
    const isNewerSameStage =
      Boolean(current) &&
      STATUS_STAGE[effectiveStatus] === STATUS_STAGE[current!.status] &&
      eventMs > currentMs;

    // Never downgrade an already recorded Applied/Shortlisted/Interview/Rejected item via older history.
    const needsSync =
      !current ||
      (current.status !== effectiveStatus &&
        (STATUS_STAGE[effectiveStatus] > STATUS_STAGE[current.status] || isNewerSameStage));
    if (!needsSync) continue;

    const listing = (await resolveListingFromSnapshot(snapshotCtx, oppId)) ?? {
      id: oppId,
      company: String(ev.company || 'Employer'),
      role: String(ev.role || 'Internship'),
      deadlineDate: null,
    };
    const record = buildTrackerRecord({
      listing,
      profile,
      status: effectiveStatus,
      timestamp: normalizedTs,
      packet: pkt?.approved ? pkt : current?.packetSnapshot,
      notes: typeof ev.notes === 'string' ? ev.notes : current?.notes,
      current,
    });
    const opKey = deterministicOperationKey(`python-sync:${sessionHash}:${ev.id || oppId}:${effectiveStatus}`);
    const reqHash = fingerprint({ opportunityId: oppId, status: effectiveStatus, eventId: ev.id || oppId });
    await persistTrackerRecordToNeon({
      sessionHash,
      revision,
      operationKey: opKey,
      requestHash: reqHash,
      record,
    });
    existingByOpp.set(oppId, record);
  }
}
