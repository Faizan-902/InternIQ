import { database } from './workspace';
import { cleanExpiredSessions } from './retentionPolicy';
import { getPythonBackendUrl, workspaceServiceHeaders } from './workflow/client';

export async function purgeExpiredSessions() {
  const backend = getPythonBackendUrl();
  if (!backend) throw new Error('Backend cleanup is not configured');
  const rows = await database()`SELECT session_hash, EXTRACT(EPOCH FROM expires_at)::double precision AS expiry
    FROM interniq_workspaces WHERE expires_at<=now() ORDER BY expires_at LIMIT 21`;
  const counts = await cleanExpiredSessions(rows.slice(0, 20).map(row => ({ id: String(row.session_hash), expiry: Number(row.expiry) })), {
    async eraseBackend(id, remainingMs) {
      const response = await fetch(`${backend}/api/workspaces/${encodeURIComponent(id.slice(0, 32))}`, {
        method: 'DELETE', headers: await workspaceServiceHeaders(id, { allowExpired: true }),
        cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(Math.min(8000, remainingMs)),
      });
      await response.body?.cancel();
      return response.ok;
    },
    async eraseFrontend(id) {
      const deleted = await database()`DELETE FROM interniq_workspaces
        WHERE session_hash=${id} AND expires_at<=now() RETURNING session_hash`;
      return deleted.length === 1;
    },
  });
  return { ...counts, hasMore: rows.length > 20 };
}
