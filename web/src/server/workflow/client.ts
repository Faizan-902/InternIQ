import { ownedWorkspace, RequestInputError } from '../records';
import { database } from '../workspace';
import { expiryHeader } from '../sessionExpiry';

/** Configuration and credentials stay on the Next.js server. */
export function getPythonBackendUrl(): string | null {
  const configured = process.env.INTERNIQ_BACKEND_URL?.trim();
  if (!configured) return null;
  let url: URL;
  try {
    url = new URL(configured);
  } catch {
    throw new RequestInputError('Workflow service is not configured securely.', 503);
  }
  const local = process.env.NODE_ENV !== 'production' && ['localhost', '127.0.0.1'].includes(url.hostname);
  if ((url.protocol !== 'https:' && !(local && url.protocol === 'http:')) || url.username || url.password || url.search || url.hash) {
    throw new RequestInputError('Workflow service is not configured securely.', 503);
  }
  return url.toString().replace(/\/+$/, '');
}

export async function workspaceServiceHeaders(id: string, options: { allowExpired?: boolean } = {}) {
  const key = process.env.INTERNIQ_BACKEND_API_KEY?.trim();
  if (!key) throw new RequestInputError('Workflow service authentication is unavailable.', 503);
  if (!/^[a-f0-9]{64}$/.test(id)) throw new RequestInputError('Invalid private workspace identity.', 401);
  const result: Record<string, string> = { 'X-InternIQ-Workspace': id.slice(0, 32), 'X-InternIQ-Service-Key': key };
  const rows = await database()`SELECT EXTRACT(EPOCH FROM expires_at)::double precision AS expiry FROM interniq_workspaces WHERE session_hash = ${id}`;
  if (options.allowExpired) {
    if (rows.length && Number.isFinite(Number(rows[0].expiry)) && Number(rows[0].expiry) > 0) result['X-InternIQ-Workspace-Expires-At'] = String(Math.floor(Number(rows[0].expiry)));
    return result;
  }
  try { result['X-InternIQ-Workspace-Expires-At'] = expiryHeader(rows[0]?.expiry); }
  catch { throw new RequestInputError('Workspace expired. Open a new private session.', 401); }
  return result;
}

export async function getWorkspaceContext() {
  const owner = await ownedWorkspace();
  if (!owner?.snapshot) throw new RequestInputError('Open and save your private workspace first.', 401);
  return { owner, workspaceId: owner.id.slice(0, 32), headers: await workspaceServiceHeaders(owner.id) };
}

/** Stream-limit untrusted backend bodies before decoding JSON. */
export async function readBackendJson(response: Response, maxBytes = 256_000): Promise<unknown> {
  const reader = response.body?.getReader();
  if (!reader) throw new RequestInputError('Backend returned no response.', 503);
  const chunks: Uint8Array[] = [];
  let bytes = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > maxBytes) throw new RequestInputError('Backend response exceeded its limit.', 503);
      chunks.push(value);
    }
  } finally { await reader.cancel().catch(() => {}); }
  return JSON.parse(Buffer.concat(chunks).toString('utf8')) as unknown;
}
