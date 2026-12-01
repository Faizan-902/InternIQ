import { createHash, randomBytes } from 'node:crypto';
import { neon } from '@neondatabase/serverless';
import { z } from 'zod';
import { profileSchema, runSchema } from './portal';
import { opportunitySchema, tailoredPacketSchema } from './engine';

const word = z.string().max(160);
const date = z.string().datetime();
const packet = tailoredPacketSchema;
const opportunity = opportunitySchema;
const tracker = z.object({
  id: word, opportunityId: word, company: word, role: word,
  status: z.enum(['Saved', 'Preparing', 'Packet Approved', 'Applied', 'Shortlisted', 'Interview', 'Offer', 'Rejected', 'Withdrawn']),
  timestamp: date, deadline: word, notes: z.string().max(1000).optional(), confirmedAt: date.optional(),
  packetSnapshot: packet.optional(),
  appliedConfirmedAt: date.optional(),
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
