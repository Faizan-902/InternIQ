/** All profile/listing context comes from the cookie owner's saved snapshot. */
import { z } from 'zod';
import { opportunitySchema } from './engine';
import { runSchema, resolveListingFromSnapshot } from './portal';
import { readJson, RequestInputError, sameOrigin } from './records';
import { getPythonBackendUrl, getWorkspaceContext, readBackendJson } from './workflow/client';
import { buildWorkflowPayload } from './workflow/mapping';
import { assessmentSchema, preparationSessionSchema } from '../features/preparation/types';

export async function handlePreparation(request: Request, action: 'create' | 'restore' | 'answer') {
  if (!sameOrigin(request)) throw new RequestInputError('Same-origin request required.', 403);
  const backend = getPythonBackendUrl();
  if (!backend) throw new RequestInputError('The hosted preparation service is not configured.', 503);
  const input = z.object({
    opportunityId: z.string().min(1).max(160), consent: z.boolean().default(false),
    requestKey: z.string().regex(/^[a-zA-Z0-9_-]{8,80}$/).optional(),
    sessionId: z.string().regex(/^prep_[a-f0-9]{32}$/).optional(), questionId: z.string().regex(/^q[1-3]$/).optional(),
    answer: z.string().min(1).max(8000).optional(),
  }).strict().parse(await readJson(request, 40_000));
  const ctx = await getWorkspaceContext();
  const stored = runSchema.parse(ctx.owner.snapshot);
  if (!(stored.profile.profileConfirmed ?? stored.profile.factsConfirmed)) throw new RequestInputError('Confirm your saved profile before preparation.', 409);
  if (action !== 'restore' && !input.consent) throw new RequestInputError('Allow hosted processing before generating questions or assessing an answer.', 422);
  const { opportunities } = z.object({ opportunities: z.array(opportunitySchema).max(134).optional() }).parse(ctx.owner.snapshot);
  const listing = await resolveListingFromSnapshot({ ...stored, opportunities }, input.opportunityId);
  if (!listing) throw new RequestInputError('The selected listing is unavailable in your workspace.', 404);
  const payload = buildWorkflowPayload(stored.profile, [listing], ctx.workspaceId);
  const path = action === 'restore' ? 'restore' : action === 'answer' ? `sessions/${input.sessionId}/answers` : 'sessions';
  if (action === 'create' && !input.requestKey || action === 'answer' && (!input.sessionId || !input.questionId || !input.answer)) throw new RequestInputError('Preparation input is incomplete.', 422);
  const body = action === 'restore' ? { profile: payload.profile, listing_id: input.opportunityId }
    : action === 'answer' ? { profile: payload.profile, question_id: input.questionId, answer: input.answer, consent: input.consent }
      : { profile: payload.profile, listing: payload.listings[0], goal: (stored.profile.naturalLanguageGoal ?? '').slice(0,2000), consent: input.consent, request_key: input.requestKey };
  const response = await fetch(`${backend}/api/preparation/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...ctx.headers }, body: JSON.stringify(body),
    cache: 'no-store', redirect: 'error', signal: AbortSignal.any([request.signal, AbortSignal.timeout(65000)]) });
  const data = await readBackendJson(response);
  if (!response.ok) {
    const detail = z.object({ detail: z.string().max(400) }).safeParse(data);
    throw new RequestInputError(detail.success ? detail.data.detail : 'Preparation could not complete.', [404,409,410,422,429].includes(response.status) ? response.status : 503);
  }
  const result = action === 'answer' ? assessmentSchema.parse(data) : data === null && action === 'restore' ? null : preparationSessionSchema.parse(data);
  if (result && 'listing_id' in result && result.listing_id !== input.opportunityId) throw new RequestInputError('Preparation returned a different role.', 503);
  return Response.json(result, { headers: { 'Cache-Control': 'private, no-store' } });
}
