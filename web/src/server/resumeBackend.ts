/** Owned server-to-server extraction; no model credentials or raw file is stored in the browser workspace. */
import { z } from 'zod';
import type { StudentProfile } from '../types';
import { profileSchema } from './portal';
import { ownedWorkspace, RequestInputError } from './records';
import { readBackendJson, workspaceServiceHeaders } from './workflow/client';

const extractionSchema = z.object({
  name: z.string().max(160), email: z.string().max(160), degree: z.string().max(160),
  institution: z.string().max(160), branch: z.string().max(160),
  graduationYear: z.number().int().nullable(), gpa: z.number().nullable(), gpaScale: z.number().nullable(),
  skills: z.array(z.string().max(160)).max(80), projects: z.array(z.string().max(4000)).max(10),
  experience: z.array(z.string().max(4000)).max(15),
  extractionMetadata: z.object({ backend: z.string(), provider: z.string().optional(), actual_model: z.string().optional() }).passthrough(),
  extractionWarnings: z.array(z.string().max(1000)).max(6),
  fieldEvidence: z.record(z.string(), z.object({ snippet: z.string().max(2000), confidence: z.enum(['high', 'medium', 'low']) })),
});

export async function extractResumeBackend(file: File, consent: boolean, backendUrl: string, signal?: AbortSignal): Promise<StudentProfile> {
  if (!/\.(pdf|docx)$/i.test(file.name) || !file.size || file.size > 5 * 1024 * 1024) {
    throw new RequestInputError('Choose a PDF or DOCX résumé up to 5 MB.', 422);
  }
  const owner = await ownedWorkspace();
  if (!owner) throw new RequestInputError('Open your private workspace before uploading a résumé.', 401);
  const body = new FormData();
  body.set('file', file);
  body.set('hosted_processing_consent', String(consent));
  const headers = await workspaceServiceHeaders(owner.id);
  const requestSignal = signal ? AbortSignal.any([signal, AbortSignal.timeout(65000)]) : AbortSignal.timeout(65000);
  let response: Response | undefined;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      response = await fetch(`${backendUrl}/api/profile/upload`, {
        method: 'POST', headers, body, cache: 'no-store', redirect: 'error',
        signal: AbortSignal.any([requestSignal, AbortSignal.timeout(consent ? 60000 : 30000)]),
      });
      if (consent || ![502, 503, 504].includes(response.status) || attempt === 1) break;
      await response.body?.cancel().catch(() => {});
    } catch {
      if (consent || attempt === 1 || requestSignal.aborted) {
        throw new RequestInputError('Résumé processing is temporarily unavailable. Please try again.', 503);
      }
    }
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
  if (!response) throw new RequestInputError('Résumé processing is temporarily unavailable. Please try again.', 503);
  if (!response.ok) {
    if (response.status === 410) throw new RequestInputError('Workspace expired. Open a new private session.', 410);
    if (response.status === 422 && !consent) throw new RequestInputError('Upload a readable, text-based PDF or DOCX résumé.', 422);
    const failure = z.object({ error_code: z.string().max(80) }).safeParse(await readBackendJson(response, 8000));
    const messages: Record<string, string> = {
      model_transport_or_schema_failure: 'The AI response could not be read or validated. Please retry or enter your profile fields manually.',
      model_refused_or_incomplete: 'The AI response was incomplete. Please retry or enter your profile fields manually.',
      resume_numeric_evidence_invalid: 'An academic number could not be verified. Please enter your education fields manually.',
      resume_academic_evidence_invalid: 'Academic fields need manual review. Please enter your education fields manually.',
      model_rate_limited: 'The AI provider is rate limited. Please retry shortly. No profile was saved.',
      model_provider_unavailable: 'The AI provider is temporarily unavailable. Please retry. No profile was saved.',
      resume_evidence_mismatch: 'The extracted fields did not match the document evidence. Retry or enter confirmed profile fields manually. No profile was saved.',
      resume_text_unavailable_ocr_required: 'The document has no readable text. Upload a text-based PDF or DOCX.',
    };
    if (failure.success && messages[failure.data.error_code]) throw new RequestInputError(messages[failure.data.error_code], 503);
    throw new RequestInputError('Résumé extraction could not complete. Please try again.', response.status === 422 ? 422 : 503);
  }
  const reader = response.body?.getReader();
  if (!reader) throw new RequestInputError('Résumé extraction returned no response.', 503);
  const chunks: Uint8Array[] = [];
  let bytes = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > 256_000) throw new RequestInputError('Résumé extraction response exceeded its limit.', 503);
      chunks.push(value);
    }
  } finally { await reader.cancel().catch(() => {}); }
  const text = Buffer.concat(chunks).toString('utf8');
  const parsed = extractionSchema.parse(JSON.parse(text));
  return profileSchema.parse({
    ...parsed, gpa: parsed.gpa ?? undefined, gpaScale: parsed.gpaScale ?? undefined,
    rolesPreference: [], locationsPreference: [], workModesPreference: [],
    resumeParsed: true, profileConfirmed: false, factsConfirmed: false, rawFilename: file.name,
  });
}
