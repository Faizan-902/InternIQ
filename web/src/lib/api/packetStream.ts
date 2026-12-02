import type { AgentProgressEvent, TailoredPacket } from '../../types';

/** Consume real durable-worker events without replacing the discovery shortlist. */
export async function readPacketStream(
  response: Response,
  opportunityId: string,
  onEvent: (event: AgentProgressEvent) => void,
): Promise<TailoredPacket> {
  if (!response.body) throw new Error('Packet preparation did not return a stream.');
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = '';
  let packet: TailoredPacket | undefined;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      pending += value;
      if (pending.length > 2_000_000) throw new Error('Packet event exceeded its size limit.');
      const records = pending.split('\n\n');
      pending = records.pop() || '';
      for (const record of records) {
        const line = record.split('\n').find(item => item.startsWith('data: '));
        if (!line) continue;
        const event = JSON.parse(line.slice(6)) as AgentProgressEvent;
        if (event.error) throw new Error(event.error);
        onEvent(event);
        const candidate = event.packets?.[opportunityId];
        if (event.status === 'awaiting_approval' && candidate?.runId && candidate.opportunityId === opportunityId) packet = candidate;
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
  if (!packet) throw new Error('No reviewable packet was produced. Check eligibility, risk warnings and profile evidence.');
  return packet;
}
