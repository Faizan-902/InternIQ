import { api } from './http';
import { flushWorkspace } from '../workspaceSync';
import { preparationSessionSchema, assessmentSchema } from '../../features/preparation/types';

export async function restorePreparation(opportunityId: string) {
  await flushWorkspace();
  const data = await (await api('preparation/restore', { opportunityId })).json();
  return data === null ? null : preparationSessionSchema.parse(data);
}
export async function createPreparation(opportunityId: string, consent: boolean) {
  await flushWorkspace();
  return preparationSessionSchema.parse(await (await api('preparation/create', { opportunityId, consent, requestKey: crypto.randomUUID() })).json());
}
export async function assessPreparation(opportunityId: string, sessionId: string, questionId: string, answer: string, consent: boolean) {
  await flushWorkspace();
  return assessmentSchema.parse(await (await api('preparation/answer', { opportunityId, sessionId, questionId, answer, consent })).json());
}
