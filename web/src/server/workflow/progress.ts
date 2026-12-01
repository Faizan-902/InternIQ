import type { AgentProgressEvent, AgentStep } from '../../types';

export function mapNodeToPortalStep(node: string): [AgentStep, string] {
  switch (node) {
    case 'perceive':
      return ['01 PERCEIVE', 'Planner'];
    case 'plan':
      return ['02 PLAN', 'Planner'];
    case 'act':
      return ['03 ACT', 'Fetcher'];
    case 'observe':
      return ['04 OBSERVE', 'Analyzer'];
    case 'vet':
      return ['05 VET', 'Verification'];
    case 'rank':
      return ['06 RANK', 'Ranking'];
    case 'generate':
      return ['07 GENERATE', 'Document'];
    case 'approve':
    case 'approval_required':
      return ['08 APPROVE', 'Human approval'];
    case 'record':
    default:
      return ['09 RECORD', 'Tracker'];
  }
}

type RawRecord = Record<string, unknown>;

export function formatNodeMessage(node: string, payload: RawRecord): string {
  if (node === 'plan') {
    const plan = (payload.current_plan as RawRecord | undefined) ?? {};
    const attempt = typeof payload.iteration === 'number' ? payload.iteration : 1;
    const pType = plan.planner_type === 'llm' ? 'LLM planner' : 'deterministic planner';
    return attempt > 1
      ? `Re-plan Attempt #${attempt} (${pType}): broadened queries.`
      : `Initial plan (${pType}) targeting ${(Array.isArray(plan.target_sources) ? plan.target_sources : []).join(', ') || 'sources'}.`;
  }
  if (node === 'act') {
    const count = Array.isArray(payload.listings) ? payload.listings.length : 0;
    return `Fetched and deduplicated ${count} listings across configured sources.`;
  }
  if (node === 'observe') {
    const ev = (payload.evaluation as RawRecord | undefined) ?? {};
    const diagnosis = typeof ev.diagnosis === 'string' ? ev.diagnosis : 'Evaluated observations.';
    return ev.recommend_replan ? `${diagnosis} Triggering re-planning.` : diagnosis;
  }
  if (node === 'vet') {
    const eMap = (payload.eligibility_map as Record<string, unknown> | undefined) ?? {};
    const rMap = (payload.risk_map as Record<string, unknown[]> | undefined) ?? {};
    const flagged = Object.values(rMap).filter((f) => Array.isArray(f) && f.length > 0).length;
    return `Checked eligibility for ${Object.keys(eMap).length} listings; flagged ${flagged} risk signals.`;
  }
  if (node === 'rank') {
    const ids = Array.isArray(payload.ranked_listing_ids) ? payload.ranked_listing_ids.length : 0;
    const ver = typeof payload.ranking_weights_version === 'string' ? payload.ranking_weights_version : 'v1.0-default';
    return `Ranked ${ids} eligible safe listings (weights ${ver}).`;
  }
  if (node === 'generate') {
    const pkts = (payload.packets as Record<string, unknown> | undefined) ?? {};
    return `Generated and verified ${Object.keys(pkts).length} grounded application packet(s).`;
  }
  if (node === 'approval_required') {
    return 'Paused at human approval gate. Review, edit, reject, or approve a packet.';
  }
  if (node === 'record') {
    return 'Student decision recorded in persistent tracker.';
  }
  return `Executed graph node: ${node}.`;
}

export function createPortalProgressEvent(
  node: string,
  payload: RawRecord,
  extras?: Partial<AgentProgressEvent>,
): AgentProgressEvent {
  const [step, agent] = mapNodeToPortalStep(node);
  return {
    step,
    agent,
    message: formatNodeMessage(node, payload),
    timestamp: new Date().toISOString(),
    node,
    runId: typeof payload.runId === 'string' ? payload.runId : undefined,
    iteration: typeof payload.iteration === 'number' ? payload.iteration : undefined,
    status: typeof payload.completion_status === 'string' ? payload.completion_status : undefined,
    weightsVersion: typeof payload.ranking_weights_version === 'string' ? payload.ranking_weights_version : undefined,
    ...extras,
  };
}
