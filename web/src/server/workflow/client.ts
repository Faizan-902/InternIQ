import { cookies } from 'next/headers';
import { COOKIE, tokenHash, validToken } from '../workspace';

export function getPythonBackendUrl(): string | null {
  const url = (process.env.INTERNIQ_BACKEND_URL || process.env.NEXT_PUBLIC_API_URL || '').trim();
  return url ? url.replace(/\/+$/, '') : null;
}

export async function getWorkspaceContext() {
  const token = (await cookies()).get(COOKIE)?.value;
  const workspaceId = validToken(token) ? tokenHash(token!).slice(0, 32) : 'anonymous';
  const serviceKey = (process.env.INTERNIQ_BACKEND_API_KEY || '').trim();
  const headers: Record<string, string> = {
    'X-InternIQ-Workspace': workspaceId,
  };
  if (serviceKey) {
    headers['X-InternIQ-Service-Key'] = serviceKey;
  }
  return { workspaceId, headers };
}
