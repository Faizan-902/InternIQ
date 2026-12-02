import { api } from './http';
import { flushWorkspace } from '../workspaceSync';
import { INITIAL_PROFILE, useAppStore } from '../../store/useAppStore';
import type { AgentProgressEvent } from '../../types';

export async function runDiscovery(preview = false, reconnectRunId?: string) {
  const {
    profile,
    sources,
    setAgentRunning,
    setActiveAgentStep,
    setActiveRunId,
    addAgentLog,
    setOpportunities,
    selectOpportunity,
    updatePacket,
  } = useAppStore.getState();
  if (!preview) await flushWorkspace();
  setAgentRunning(true);
  if (!preview && !reconnectRunId) setActiveRunId(null);

  try {
    const response = reconnectRunId ? await api(`agent/runs/${encodeURIComponent(reconnectRunId)}/events`) : await api(
      'agent/run',
      preview ? { profile: INITIAL_PROFILE, sources: [], preview: true } : { profile, sources },
    );
    if (!response.body) throw new Error('Discovery did not return a stream.');
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let pending = '';
    let completed = false;
    try {
      while (true) {
        const item = await reader.read();
        if (item.done) break;
        pending += item.value;
        const records = pending.split('\n\n');
        pending = records.pop() || '';
        for (const record of records) {
          if (!record.startsWith('data: ')) continue;
          const event = JSON.parse(record.slice(6)) as AgentProgressEvent;
          if (!preview && event.runId) setActiveRunId(event.runId);
          if (event.error) throw new Error(event.error);
          setActiveAgentStep(event.step);
          if (!event.eventId || !useAppStore.getState().agentLog.some(previous => previous.runId === event.runId && previous.eventId === event.eventId)) addAgentLog(event);
          if (!preview && event.packets) {
            for (const pkt of Object.values(event.packets)) {
              updatePacket(pkt);
            }
          }
          if (event.opportunities) {
            if (!preview) {
              setOpportunities(event.opportunities);
              if (event.opportunities[0]) selectOpportunity(event.opportunities[0]);
            }
            completed = true;
          }
        }
      }
    } finally {
      await reader.cancel().catch(() => {});
    }
    if (!completed) throw new Error('Discovery ended before results were ready.');
  } finally {
    setAgentRunning(false);
  }
}
