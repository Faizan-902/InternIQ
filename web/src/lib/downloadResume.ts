import { createResumePdf } from './resumePdf';
import type { StudentProfile, ResumeIdentity, TailoredPacket } from '../types';

export async function downloadResume(profile: ResumeIdentity, packet: TailoredPacket, company: string, role: string) {
  const blob = await createResumePdf(
    profile.name, [profile.email, profile.degree, profile.branch, profile.graduationYear].filter(Boolean).join(' | '),
    `${company} - ${role}`, packet.tailoredBullets, profile.skills,
  );
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = `${company.replace(/[^a-z0-9]+/gi, '-') || 'InternIQ'}-tailored-resume.pdf`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function resumeIdentity(profile: StudentProfile): ResumeIdentity {
  const { name, email, degree, branch, graduationYear, skills } = profile;
  return { name, email, degree, branch, graduationYear, skills: [...skills] };
}

export function triggerTextDownload(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function deadlineLabel(date?: string | null) {
  if (!date) return 'Deadline unverified';
  const today = new Date().toISOString().slice(0, 10);
  const days = Math.round((Date.parse(date) - Date.parse(today)) / 86_400_000);
  if (!Number.isFinite(days)) return 'Deadline unverified';
  return days < 0 ? 'Closed' : days === 0 ? 'Closes today' : `${days} days left`;
}
