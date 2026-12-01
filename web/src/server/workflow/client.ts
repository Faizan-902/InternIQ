import { ownedWorkspace, RequestInputError } from '../records';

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

export function workspaceServiceHeaders(id: string) {
  const key = process.env.INTERNIQ_BACKEND_API_KEY?.trim();
  if (!key) throw new RequestInputError('Workflow service authentication is unavailable.', 503);
  return { 'X-InternIQ-Workspace': id.slice(0, 32), 'X-InternIQ-Service-Key': key };
}

export async function getWorkspaceContext() {
  const owner = await ownedWorkspace();
  if (!owner?.snapshot) throw new RequestInputError('Open and save your private workspace first.', 401);
  return { owner, workspaceId: owner.id.slice(0, 32), headers: workspaceServiceHeaders(owner.id) };
}
