import { z } from 'zod';
import type { InternshipOpportunity, ListingSource, StudentProfile, TailoredPacket } from '../types';

const text = z.string().max(16000);
const words = z.array(text).max(150);
const factor = z.number().min(0).max(1).nullable();
export const opportunitySchema = z.object({
  id: text, company: text, role: text, location: text, matchScore: z.number().min(0).max(100),
  scoreAvailable: z.boolean().optional(), eligible: z.enum(['ELIGIBLE', 'INELIGIBLE', 'UNKNOWN']),
  eligibilityReasons: words, scamSignal: z.boolean(), scamReason: text.optional(),
  riskEvidence: z.array(z.object({ code: text, severity: text, explanation: text, evidence_snippet: text })).max(30).optional(),
  breakdown: z.object({ technical: z.number().nullable(), experience: z.number().nullable(), location: z.number().nullable() }),
  missingSkills: words, matchedSkills: words.optional(), unknownSkills: words.optional(), evidenceCoverage: factor.optional(),
  factorScores: z.record(z.string(), factor).optional(), weightsUsed: z.record(z.string(), z.number()).optional(),
  weightsVersion: text.optional(), semanticBackend: text.nullable().optional(), embeddingRevision: text.nullable().optional(),
  deadline: text, deadlineDate: text.nullable().optional(), applyUrl: text, portalVerified: z.boolean(),
  sourceChecked: z.boolean().optional(), employerLegitimacyGuaranteed: z.boolean().optional(),
  sourceRecordId: z.string().max(160).optional(), canonicalUrl: text.optional(), retrievedAt: z.string().max(160).nullish().transform(value => value ?? undefined),
  description: text.optional(), source: z.enum(['catalog', 'csv', 'url', 'greenhouse', 'lever', 'adzuna', 'remotive']).optional(), evidence: words.optional(),
});
export const tailoredPacketSchema = z.object({
  opportunityId: text, tailoredBullets: z.array(text).max(12), coverLetter: text,
  profileFactsVerified: z.boolean(), approved: z.boolean(), audit: words.optional(),
  version: z.number().int().positive().optional(), runId: text.optional(),
  verificationToken: z.string().max(200).optional(),
  generationMetadata: z.record(z.string(), z.unknown()).optional(),
  sourceVerification: z.object({
    status: z.enum(['matched', 'changed', 'unknown', 'manual_unverified']), reason: z.string().max(1000),
    checkedAt: z.string().datetime({ offset: true }), employerIdentityVerified: z.literal(false),
  }).optional(),
  claims: z.array(z.object({ claim_text: text, status: text, supporting_fact_ids: words }).passthrough()).max(200).optional(),
});

async function call(operation: 'rank' | 'draft', body: unknown) {
  const configured = process.env.INTERNIQ_ENGINE_URL || (process.env.INTERNIQ_BACKEND_URL ? `${process.env.INTERNIQ_BACKEND_URL.replace(/\/+$/, '')}/verification` : undefined);
  const secret = process.env.INTERNIQ_ENGINE_SECRET || process.env.INTERNIQ_BACKEND_API_KEY;
  if (!configured || !secret) throw Error('Python verification is unavailable. Please retry later.');
  const base = new URL(configured);
  const local = process.env.NODE_ENV !== 'production' && ['127.0.0.1', 'localhost'].includes(base.hostname);
  if ((base.protocol !== 'https:' && !local) || base.username || base.password) throw Error('Python verification is not configured securely.');
  const response = await fetch(new URL(operation, base.toString().replace(/\/+$/, '') + '/'), {
    method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${secret}` },
    body: JSON.stringify(body), cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(45000),
  });
  const reader = response.body?.getReader();
  if (!reader) throw Error('Python verification returned no response.');
  let size = 0;
  const chunks: Uint8Array[] = [];
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 2_000_000) throw Error('Python verification response exceeded its limit.');
      chunks.push(value);
    }
  } finally { await reader.cancel().catch(() => {}); }
  const data = JSON.parse(Buffer.concat(chunks).toString('utf8'));
  if (!response.ok) throw Error(response.status === 409 && typeof data.detail === 'string' ? data.detail : 'Python verification could not complete. Please retry.');
  return data;
}

export async function rankAuthoritative(profile: StudentProfile, listings: ListingSource[]): Promise<InternshipOpportunity[]> {
  const response = z.object({ opportunities: z.array(opportunitySchema).max(134), engine: z.literal('ranker_v2') }).parse(await call('rank', { profile, listings }));
  return response.opportunities;
}
export async function draftAuthoritative(profile: StudentProfile, listing: ListingSource, edits?: Pick<TailoredPacket, 'tailoredBullets' | 'coverLetter'>): Promise<TailoredPacket> {
  const packet = tailoredPacketSchema.parse(await call('draft', { profile, listing, ...(edits ? { edits } : {}) }));
  if (packet.opportunityId !== listing.id || packet.approved) throw Error('Invalid Python packet response.');
  return packet;
}
