import { createHash, createHmac, timingSafeEqual } from 'node:crypto';
import type { ListingSource, StudentProfile, TailoredPacket } from '../types';
function stable(value: unknown): string {
  if (Array.isArray(value)) return '[' + value.map(stable).join(',') + ']';
  if (value && typeof value === 'object') return '{' + Object.entries(value).filter(([, item]) => item !== undefined).sort(([a], [b]) => a.localeCompare(b)).map(([key, item]) => JSON.stringify(key) + ':' + stable(item)).join(',') + '}';
  return JSON.stringify(value);
}
export const fingerprint = (value: unknown) => createHash('sha256').update(stable(value)).digest('hex');
function signature(owner: string, profile: StudentProfile, listing: ListingSource, packet: TailoredPacket, expires: string) {
  const key = process.env.INTERNIQ_PACKET_SIGNING_SECRET || process.env.INTERNIQ_ENGINE_SECRET || process.env.INTERNIQ_BACKEND_API_KEY;
  if (!key) throw Error('Verification is unavailable.');
  return createHmac('sha256', key).update(stable({ owner, profile, listing, expires,
    opportunityId: packet.opportunityId, tailoredBullets: packet.tailoredBullets, coverLetter: packet.coverLetter,
    verified: packet.profileFactsVerified, audit: packet.audit, claims: packet.claims, generationMetadata: packet.generationMetadata, sourceVerification: packet.sourceVerification,
  })).digest('hex');
}
export function sealPacket(owner: string, profile: StudentProfile, listing: ListingSource, packet: TailoredPacket) {
  const expires = String(Date.now() + 24 * 60 * 60 * 1000);
  return { ...packet, verificationToken: expires + '.' + signature(owner, profile, listing, packet, expires) };
}
export function validPacketSeal(owner: string, profile: StudentProfile, listing: ListingSource, packet: TailoredPacket) {
  const [expires, sig] = (packet.verificationToken || '').split('.');
  if (!expires || !sig || !/^\d+$/.test(expires) || Number(expires) < Date.now() || !/^[a-f0-9]{64}$/.test(sig)) return false;
  return timingSafeEqual(Buffer.from(sig, 'hex'), Buffer.from(signature(owner, profile, listing, packet, expires), 'hex'));
}
