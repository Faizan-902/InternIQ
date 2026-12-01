import { cookies } from 'next/headers';
import { COOKIE, database, tokenHash, validToken } from './workspace';
import type { TrackerItem } from '../types';

export function sameOrigin(request: Request) {
  try {
    const origin = new URL(request.headers.get('origin') || '');
    return origin.host === request.headers.get('host') &&
      origin.protocol === (process.env.VERCEL ? 'https:' : new URL(request.url).protocol) &&
      request.headers.get('sec-fetch-site') !== 'cross-site';
  } catch { return false; }
}
export async function workspaceIdentity() {
  const token = (await cookies()).get(COOKIE)?.value;
  return validToken(token) ? tokenHash(token!) : null;
}
export async function ownedWorkspace() {
  const id = await workspaceIdentity();
  if (!id) return null;
  const rows = await database()`SELECT snapshot, revision, legacy_tracker_items FROM interniq_workspaces WHERE session_hash = ${id} AND expires_at > now()`;
  return rows.length ? { id, ...rows[0] } as { id: string; snapshot: unknown; revision: number; legacy_tracker_items: unknown[] } : null;
}
export async function trackerRecords(id: string): Promise<TrackerItem[]> {
  const rows = await database()`SELECT record FROM interniq_tracker_records WHERE session_hash = ${id} ORDER BY updated_at DESC`;
  return rows.map(row => row.record as TrackerItem);
}
export class RequestInputError extends Error {
  constructor(message: string, public status: number) { super(message); }
}
export async function readJson(request: Request, maxBytes = 100_000) {
  if (!request.headers.get('content-type')?.startsWith('application/json')) throw new RequestInputError('JSON input required.', 422);
  const reader = request.body?.getReader();
  if (!reader) throw new RequestInputError('Request body required.', 422);
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > maxBytes) throw new RequestInputError('Request too large.', 413);
      chunks.push(value);
    }
    try { return JSON.parse(Buffer.concat(chunks).toString('utf8')); }
    catch { throw new RequestInputError('Invalid JSON input.', 422); }
  } finally { await reader.cancel().catch(() => {}); }
}
