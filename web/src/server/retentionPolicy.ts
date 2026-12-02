import { timingSafeEqual } from 'node:crypto';

export function validCronAuthorization(header: string | null, secret: string | undefined): boolean {
  if (!secret || secret.length < 32 || secret.length > 256 || !header) return false;
  const expected = Buffer.from(`Bearer ${secret}`);
  const provided = Buffer.from(header);
  return expected.length === provided.length && timingSafeEqual(expected, provided);
}

/** Backend erasure must succeed before removing the frontend retry target. */
export async function cleanExpiredSessions(
  rows: Array<{ id: string; expiry: number }>,
  actions: {
    eraseBackend: (id: string, remainingMs: number) => Promise<boolean>;
    eraseFrontend: (id: string) => Promise<boolean>;
    now?: () => number;
    budgetMs?: number;
  },
) {
  const now = actions.now ?? Date.now;
  const started = now();
  const budget = Math.min(Math.max(actions.budgetMs ?? 20_000, 1), 20_000);
  const counts = { scanned: rows.length, deleted: 0, failed: 0, deferred: 0 };
  for (const row of rows) {
    const remaining = budget - (now() - started);
    if (!/^[a-f0-9]{64}$/.test(row.id) || !Number.isFinite(row.expiry) || row.expiry * 1000 > now()) {
      counts.deferred++;
      continue;
    }
    if (remaining < 1000) { counts.deferred++; continue; }
    try {
      if (!await actions.eraseBackend(row.id, remaining)) { counts.failed++; continue; }
      if (await actions.eraseFrontend(row.id)) counts.deleted++;
      else counts.deferred++;
    } catch { counts.failed++; }
  }
  return counts;
}
