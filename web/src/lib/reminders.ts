import type {
  InternshipOpportunity,
  ListingSource,
  ResumeIdentity,
  StudentProfile,
  TailoredPacket,
  TrackerItem,
} from '../types';

function validIsoDate(value?: string | null): string | null {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value.trim())) return null;
  const parsed = Date.parse(`${value.trim()}T00:00:00Z`);
  if (!Number.isFinite(parsed)) return null;
  const iso = new Date(parsed).toISOString().slice(0, 10);
  return iso === value.trim() ? iso : null;
}

function escapeIcs(text: string): string {
  return text
    .replace(/\\/g, '\\\\')
    .replace(/;/g, '\\;')
    .replace(/,/g, '\\,')
    .replace(/\r?\n/g, '\\n');
}

export interface DeadlineReminderItem {
  id: string;
  company: string;
  role: string;
  deadlineDate?: string | null;
  applyUrl?: string;
}

export function exportDeadlineIcs(
  items: DeadlineReminderItem[],
  leadDays = 3,
): string | null {
  const validItems = items
    .map((item) => ({ item, iso: validIsoDate(item.deadlineDate) }))
    .filter((entry): entry is { item: DeadlineReminderItem; iso: string } => entry.iso !== null);

  if (!validItems.length) return null;

  const dtstamp = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d{3}Z$/, 'Z');
  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//Team HumanBot//InternIQ//EN',
    'CALSCALE:GREGORIAN',
    'METHOD:PUBLISH',
  ];

  for (const { item, iso } of validItems) {
    const startMs = Date.parse(`${iso}T00:00:00Z`);
    const endIso = new Date(startMs + 86_400_000).toISOString().slice(0, 10);
    const dtstart = iso.replace(/-/g, '');
    const dtend = endIso.replace(/-/g, '');
    const uid = `interniq-${item.id || dtstart}@interniq.local`;
    const summary = escapeIcs(`Internship Deadline: ${item.role} (${item.company})`);
    const descParts = [
      `Application deadline for ${item.role} at ${item.company}.`,
      'Manual review and submission required on the official portal.',
      ...(item.applyUrl ? [`Portal URL: ${item.applyUrl}`] : []),
    ];
    lines.push(
      'BEGIN:VEVENT',
      `UID:${uid}`,
      `DTSTAMP:${dtstamp}`,
      `DTSTART;VALUE=DATE:${dtstart}`,
      `DTEND;VALUE=DATE:${dtend}`,
      `SUMMARY:${summary}`,
      `DESCRIPTION:${escapeIcs(descParts.join('\n'))}`,
      ...(item.applyUrl ? [`URL:${item.applyUrl}`] : []),
      'BEGIN:VALARM',
      'ACTION:DISPLAY',
      `DESCRIPTION:${summary}`,
      `TRIGGER:-P${Math.max(1, leadDays)}D`,
      'END:VALARM',
      'END:VEVENT',
    );
  }

  lines.push('END:VCALENDAR');
  return `${lines.join('\r\n')}\r\n`;
}

export function exportPacketMarkdown(
  profile: ResumeIdentity,
  packet: TailoredPacket,
  opportunity: Pick<InternshipOpportunity, 'id' | 'company' | 'role' | 'applyUrl' | 'deadline' | 'deadlineDate'>,
): string {
  const lines = [
    `# Application Packet: ${opportunity.role} at ${opportunity.company}`,
    '',
    `> **Application URL:** ${opportunity.applyUrl || 'Verify directly on official employer portal'}  `,
    `> **Deadline:** ${opportunity.deadlineDate || opportunity.deadline || 'Unspecified'}`,
    '',
    '## Applicant',
    `- **Name:** ${profile.name}`,
    `- **Email:** ${profile.email}`,
    `- **Degree:** ${[profile.degree, profile.branch].filter(Boolean).join(' in ') || 'Unspecified'}`,
    `- **Skills:** ${profile.skills.join(', ')}`,
    '',
    '## Tailored Resume Bullets',
    ...packet.tailoredBullets.map((bullet) => `* ${bullet}`),
    '',
    '## Cover Letter',
    packet.coverLetter,
    '',
    '## Grounding & Control Notice',
    `- **Profile Facts Verified:** ${packet.profileFactsVerified ? 'Yes' : 'No'}`,
    `- **Server Approved:** ${packet.approved ? 'Yes' : 'No'}`,
    '- Automatic application submission is disabled by design. Review and submit manually.',
    '',
  ];
  return lines.join('\n');
}

export function exportPacketJson(
  profile: ResumeIdentity,
  packet: TailoredPacket,
  opportunity: Pick<InternshipOpportunity, 'id' | 'company' | 'role' | 'applyUrl' | 'deadline' | 'deadlineDate'>,
): string {
  return JSON.stringify(
    {
      exportedAt: new Date().toISOString(),
      opportunity,
      applicant: profile,
      packet,
      humanControlNotice: 'Automatic application submission is disabled by design.',
    },
    null,
    2,
  );
}

export function buildWorkspaceExport(snapshot: {
  profile: StudentProfile;
  sources: ListingSource[];
  packets: Record<string, TailoredPacket>;
  trackerItems: TrackerItem[];
  opportunities: InternshipOpportunity[];
  selectedOpportunity: InternshipOpportunity;
}) {
  const deadlineReminders = snapshot.trackerItems
    .map((item) => ({
      opportunityId: item.opportunityId,
      company: item.company,
      role: item.role,
      deadlineDate: validIsoDate(item.deadlineDate),
      status: item.status,
    }))
    .filter((entry) => entry.deadlineDate !== null);

  return {
    exportedAt: new Date().toISOString(),
    workspace: snapshot,
    deadlineReminders,
    exportNotice:
      'Contains your workspace profile, preferences, imported sources, opportunities, packets, tracker records, and deadline reminders. ' +
      'Minimal closure and revocation identifiers remain after deletion to block late writes; they do not contain profile or application content. ' +
      'Copies already downloaded to your device and storage provider backups remain subject to device storage and provider retention policies.',
  };
}
