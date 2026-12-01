import { createHash, randomBytes } from 'node:crypto';
import { neon } from '@neondatabase/serverless';
import { z } from 'zod';
import { profileSchema, runSchema } from './portal';

const text = z.string().max(4000);
const word = z.string().max(160);
const words = z.array(word).max(100);
const date = z.string().datetime();
const packet = z.object({
  opportunityId: word, tailoredBullets: z.array(text).max(12), coverLetter: text,
  profileFactsVerified: z.boolean(), approved: z.boolean(),
  version: z.number().int().positive().optional(), runId: word.optional(),
  audit: z.array(text).max(100).optional(),
});
const opportunity = z.object({
  id: word, company: word, role: word, location: word, matchScore: z.number().min(0).max(100),
  eligible: z.enum(['ELIGIBLE', 'INELIGIBLE', 'UNKNOWN']), eligibilityReasons: z.array(text).max(100),
  scamSignal: z.boolean(), scamReason: text.optional(),
  breakdown: z.object({ technical: z.number(), experience: z.number(), location: z.number() }),
  missingSkills: words, deadline: word, applyUrl: text, portalVerified: z.boolean(), description: text.optional(),
  source: z.enum(['catalog', 'csv', 'url']).optional(), deadlineDate: word.nullable().optional(),
  matchedSkills: words.optional(), evidence: z.array(text).max(100).optional(),
});
const tracker = z.object({
  id: word, opportunityId: word, company: word, role: word,
  status: z.enum(['Saved', 'Packet Approved', 'Applied', 'Shortlisted', 'Interview', 'Rejected']),
  timestamp: date, deadline: word, notes: z.string().max(1000).optional(), confirmedAt: date.optional(),
  packetSnapshot: packet.optional(),
  resumeProfile: profileSchema.pick({ name: true, email: true, degree: true, branch: true, graduationYear: true, skills: true }).optional(),
  deadlineDate: word.nullable().optional(),
}).refine(value => value.status === 'Saved' || !!value.confirmedAt, { message: 'Confirm tracker changes before saving.' });

// These are student-owned working records, not independent eligibility/research evidence.
export const snapshotSchema = runSchema.extend({
  packets: z.record(z.string().max(160), packet).refine(value => Object.keys(value).length <= 150),
  trackerItems: z.array(tracker).max(150), opportunities: z.array(opportunity).max(150),
  selectedOpportunity: opportunity,
  activeRunId: word.nullable().optional(),
});
export const saveSchema = z.object({ revision: z.number().int().nonnegative(), snapshot: snapshotSchema });
export const COOKIE = 'interniq_workspace';
export const SESSION_SECONDS = 30 * 24 * 60 * 60;
export const sessionToken = () => randomBytes(32).toString('hex');
export const tokenHash = (value: string) => createHash('sha256').update(value).digest('hex');
export const validToken = (value?: string) => !!value && /^[a-f0-9]{64}$/.test(value);
export function database() {
  if (!process.env.DATABASE_URL) throw new Error('Database is not configured');
  return neon(process.env.DATABASE_URL);
}
