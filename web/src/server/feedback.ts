import { z } from 'zod';
import { readJson, RequestInputError, sameOrigin } from './records';
import { getPythonBackendUrl, getWorkspaceContext, readBackendJson } from './workflow/client';

const id = z.string().min(1).max(160);
const feedback = z.object({
  id: z.string().min(1).max(80), opportunityId: id,
  label: z.enum(['good_match', 'irrelevant', 'poor_match']), reason: z.string().max(500).nullable(),
});
const inputSchema = feedback.omit({ id: true }).extend({ confirmed: z.literal(true) }).strict();

/** Only feedback about an opportunity already saved in this cookie owner's workspace. */
export async function handleRankingFeedback(request: Request) {
  try {
    if (request.method !== 'GET' && !sameOrigin(request)) throw new RequestInputError('Same-origin request required.', 403);
    const input = request.method === 'GET'
      ? { opportunityId: id.parse(new URL(request.url).searchParams.get('opportunityId')) }
      : inputSchema.parse(await readJson(request, 4000));
    const ctx = await getWorkspaceContext();
    const ids = z.object({
      sources: z.array(z.object({ id })).max(134).optional(),
      opportunities: z.array(z.object({ id })).max(134).optional(),
      activeRunId: id.nullable().optional(),
    }).parse(ctx.owner.snapshot);
    if (![...(ids.sources ?? []), ...(ids.opportunities ?? [])].some(item => item.id === input.opportunityId)) {
      throw new RequestInputError('The selected listing is unavailable in your workspace.', 404);
    }
    const backend = getPythonBackendUrl();
    if (!backend) throw new RequestInputError('Feedback storage is unavailable.', 503);
    const runId = ids.activeRunId;
    const path = request.method === 'GET' ? `/api/feedback?opportunity_id=${encodeURIComponent(input.opportunityId)}${runId ? `&run_id=${encodeURIComponent(runId)}` : ''}` : '/api/feedback';
    const response = await fetch(`${backend}${path}`, {
      method: request.method, headers: { 'Content-Type': 'application/json', ...ctx.headers },
      ...(request.method === 'POST' ? { body: JSON.stringify({ ...input, ...(runId ? { runId } : {}) }) } : {}),
      cache: 'no-store', redirect: 'error',
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(15000)]),
    });
    const data = await readBackendJson(response, 8000);
    if (!response.ok) throw new RequestInputError(
      response.status === 429 ? 'Feedback limit reached. Try again later.' : 'Feedback could not be loaded or saved.',
      [404, 410, 429].includes(response.status) ? response.status : 503,
    );
    const validated = feedback.nullable().safeParse(data);
    if (!validated.success || request.method === 'POST' && validated.data === null) {
      throw new RequestInputError('Feedback service returned an invalid response.', 503);
    }
    const result = validated.data;
    if (result && result.opportunityId !== input.opportunityId) throw new RequestInputError('Feedback returned a different role.', 503);
    return Response.json(result, { headers: { 'Cache-Control': 'private, no-store' } });
  } catch (error) {
    return Response.json({ detail: error instanceof RequestInputError ? error.message : 'Feedback could not be loaded or saved.' },
      { status: error instanceof RequestInputError ? error.status : error instanceof z.ZodError ? 422 : 503,
        headers: { 'Cache-Control': 'private, no-store' } });
  }
}
