import type { InternshipOpportunity, StudentProfile } from '../types';
import { matchesTargetRole } from './roleMatch';

const ambiguousSkills = new Set(['c', 'r', 'go', 'git', 'github', 'communication', 'teamwork']);

function matchesPreferredLocation(item: InternshipOpportunity, preferences: readonly string[]): boolean {
  const normalize = (value: string) => value.toLowerCase().replace(/\bbangalore\b/g, 'bengaluru').trim();
  const location = normalize(item.location);
  const preferred = preferences.map(normalize).filter(Boolean);
  if (!preferred.length) return true;
  if (preferred.some(place => place !== 'remote' && location.includes(place))) return true;
  if (!preferred.includes('remote')) return false;
  const prefersIndia = preferred.some(place => /\b(?:india|bengaluru)\b/.test(place));
  return /^(?:remote|worldwide|global|anywhere)$/.test(location)
    || (item.workMode === 'remote' && /\b(?:worldwide|anywhere)\b/.test(location))
    || (item.workMode === 'remote' && prefersIndia && /^(?:remote[ ,–-]+)?india(?:[ ,–-]+remote)?$/.test(location));
}

export function matchesResume(item: InternshipOpportunity, profile: StudentProfile): string[] {
  if (item.scamSignal || item.eligible === 'INELIGIBLE' || item.availabilityStatus === 'closed' || item.source === 'catalog') return [];
  if (profile.rolesPreference.length && !matchesTargetRole(item.role, profile.rolesPreference)) return [];
  if (!matchesPreferredLocation(item, profile.locationsPreference)) return [];

  const required = new Set(item.matchedSkills?.map(skill => skill.trim().toLowerCase()));
  const postingText = `${item.role} ${item.description ?? ''}`;
  const matching = new Map<string, string>();
  for (const skill of profile.skills) {
    const term = skill.trim().toLowerCase();
    if (!term) continue;
    const literal = term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const requirementQuotes = (item.evidence ?? []).filter(value => value.startsWith('Requirement quote: '));
    const requirementMention = requirementQuotes.some(quote =>
      new RegExp(`(?<![\\w+#])${literal}(?![\\w+#])`, 'i').test(quote));
    if (requirementMention) required.add(term);
    if (required.has(term) || (term.length >= 3 && !ambiguousSkills.has(term)
      && new RegExp(`(?<![\\w+#])${literal}(?![\\w+#])`, 'i').test(postingText))) {
      matching.set(term, skill.trim());
    }
  }

  const requiredSkill = [...required].some(term => matching.has(term));
  return requiredSkill || matching.size >= 2 ? [...matching.values()] : [];
}
