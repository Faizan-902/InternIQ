/** HTTP success alone does not prove backend readiness. */
export function backendReadiness(httpOk: boolean, value: unknown): boolean {
  if (!httpOk || !value || typeof value !== 'object') return false;
  const body = value as Record<string, unknown>;
  return body.ready === true && body.status === 'healthy';
}
