/** A discovery run owns only the packets actually produced within its limit. */
export function reviewingRunForPacket(runId: string | null | undefined, run: unknown, opportunityId: string): string | undefined {
  if (!runId || !run || typeof run !== 'object') return undefined;
  const state = run as { status?: unknown; packets?: unknown };
  if (state.status !== 'awaiting_approval' || !state.packets || typeof state.packets !== 'object') return undefined;
  return Object.hasOwn(state.packets, opportunityId) ? runId : undefined;
}
