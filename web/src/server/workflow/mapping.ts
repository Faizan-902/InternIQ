import { createHash } from 'node:crypto';
import type { InternshipOpportunity, ListingSource, StudentProfile, TailoredPacket } from '../../types';

export function deriveProfileId(profile: StudentProfile, workspaceId: string): string {
  const basis = `${workspaceId}:${profile.email || profile.name || 'student'}`;
  return `stu_${createHash('sha256').update(basis).digest('hex').slice(0, 16)}`;
}

export function buildWorkflowPayload(
  profile: StudentProfile,
  sources: ListingSource[],
  workspaceId: string,
) {
  const profileId = deriveProfileId(profile, workspaceId);
  const listings = sources;

  const projects = (profile.projects ?? []).map((text, idx) => {
    const colon = text.indexOf(':');
    if (colon > 0 && colon < 80) {
      return {
        title: text.slice(0, colon).trim(),
        description: text.slice(colon + 1).trim() || text.trim(),
        skills_used: profile.skills,
      };
    }
    return {
      title: `Project ${idx + 1}`,
      description: text.trim(),
      skills_used: profile.skills,
    };
  });

  const confirmedFacts = [
    ...profile.skills.map((skill, idx) => ({
      fact_id: `skill_${idx}`,
      fact_type: 'skill',
      text: skill,
      source_doc: 'user_profile',
      confirmed_by_user: Boolean(profile.profileConfirmed),
    })),
    ...projects.map((proj, idx) => ({
      fact_id: `proj_${idx}`,
      fact_type: 'project_achievement',
      text: `${proj.title}: ${proj.description}`,
      source_doc: 'user_profile',
      confirmed_by_user: Boolean(profile.profileConfirmed),
    })),
  ];

  const pyProfile = {
    profile_id: profileId,
    full_name: profile.name || 'Student',
    email: profile.email || '',
    education: profile.graduationYear
      ? [
          {
            degree: profile.degree || 'B.Tech',
            branch: profile.branch || undefined,
            institution: profile.institution || 'University',
            graduation_year: profile.graduationYear,
            cgpa: profile.gpa,
            max_cgpa: profile.gpaScale ?? 10.0,
            is_verified: true,
          },
        ]
      : [],
    skills: profile.skills,
    projects,
    confirmed_facts: confirmedFacts,
  };

  const mappedWorkModes = (profile.workModesPreference ?? ['remote', 'hybrid']).map((mode) =>
    mode === 'onsite' ? 'on_site' : mode,
  );

  const pyPreference = {
    profile_id: profileId,
    target_roles: profile.rolesPreference,
    domains: profile.branch ? [profile.branch] : [],
    locations: profile.locationsPreference,
    work_modes: mappedWorkModes,
    min_stipend: profile.minStipend ?? undefined,
    constraints: {
      flexible_stipend: Boolean(profile.allowUnpaid),
      allow_unpaid: Boolean(profile.allowUnpaid),
      use_feedback_weights: Boolean(profile.useFeedbackWeights),
    },
  };

  const pyListings = listings.map((item) => ({
    listing_id: item.id,
    source_id: item.source === 'catalog' ? 'manual_csv' : item.source,
    source_record_id: item.id,
    canonical_url: item.url || `https://example.com/opportunities/${encodeURIComponent(item.id)}`,
    title: item.role,
    organization: item.company || 'Unverified employer',
    description: item.description,
    locations: item.location ? item.location.split('/').map((part) => part.trim()).filter(Boolean) : [],
    work_mode: /remote/i.test(item.location) ? 'remote' : /hybrid/i.test(item.location) ? 'hybrid' : 'on_site',
    deadline: item.deadlineDate,
    min_gpa: item.minGpa,
    eligible_branches: item.branches,
    eligible_years: item.eligibleYears,
    required_skills: item.requiredSkills,
  }));

  return {
    profile: pyProfile,
    preference: pyPreference,
    listings: pyListings,
    max_packets: profile.maxPackets ?? 5,
    use_feedback_weights: Boolean(profile.useFeedbackWeights),
    sourceListings: listings,
  };
}

type RawRecord = Record<string, unknown>;

export function buildOpportunitiesFromState(
  sourceListings: ListingSource[],
  eligibilityMap: Record<string, RawRecord>,
  riskMap: Record<string, RawRecord[]>,
  scoresMap: Record<string, RawRecord>,
): InternshipOpportunity[] {
  const sourceById = new Map(sourceListings.map((s) => [s.id, s]));
  return sourceListings.map((src) => {
    const elig = eligibilityMap[src.id];
    const verdictRaw = typeof elig?.verdict === 'string' ? elig.verdict.toUpperCase() : 'UNKNOWN';
    const eligible = (['ELIGIBLE', 'INELIGIBLE', 'UNKNOWN'].includes(verdictRaw)
      ? verdictRaw
      : 'UNKNOWN') as InternshipOpportunity['eligible'];
    const eligReasons = Array.isArray(elig?.reasons)
      ? elig.reasons.map(String)
      : [];

    const flags = riskMap[src.id] ?? [];
    const scamSignal = flags.length > 0;
    const scamReason = scamSignal
      ? flags.map((f) => String(f.message || f.code || 'Risk signal flagged')).join('; ')
      : undefined;

    const sb = scoresMap[src.id];
    const total = typeof sb?.total_score === 'number' ? sb.total_score : null;
    const factors = (sb?.factor_scores as Record<string, number | null> | undefined) ?? {};
    const explanations = Array.isArray(sb?.explanations) ? sb.explanations.map(String) : [];
    const matchedSkills = Array.isArray(sb?.matched_skills) ? sb.matched_skills.map(String) : [];
    const missingSkills = Array.isArray(sb?.missing_skills) ? sb.missing_skills.map(String) : [];
    const known = sourceById.get(src.id);
    const verified = src.source === 'catalog' && !scamSignal && Boolean(src.url);

    return {
      id: src.id,
      company: src.company || 'Unverified employer',
      role: src.role,
      location: src.location || 'Unspecified',
      matchScore: total !== null ? Math.round(total * 100) : 0,
      eligible,
      eligibilityReasons: eligReasons,
      scamSignal,
      scamReason,
      breakdown: {
        technical: Math.round(((factors.skills ?? 0) as number) * 100),
        experience: Math.round(((factors.semantic_fit ?? 0) as number) * 100),
        location: Math.round(((factors.preference_fit ?? 0) as number) * 100),
      },
      matchedSkills,
      missingSkills,
      deadline: known?.deadlineDate ? known.deadlineDate : 'Deadline unverified',
      deadlineDate: src.deadlineDate,
      applyUrl: verified ? src.url : '',
      portalVerified: verified,
      description: src.description,
      source: src.source,
      evidence: explanations,
    };
  }).sort((a, b) => Number(a.scamSignal) - Number(b.scamSignal) || Number(a.eligible !== 'ELIGIBLE') - Number(b.eligible !== 'ELIGIBLE') || b.matchScore - a.matchScore);
}

export function buildPacketsMap(
  rawPackets: Record<string, RawRecord>,
  runId: string,
  rawDrafts?: Record<string, RawRecord>,
): Record<string, TailoredPacket> {
  const result: Record<string, TailoredPacket> = {};
  for (const [oppId, pkt] of Object.entries(rawPackets || {})) {
    const draft = rawDrafts?.[oppId] ?? (pkt.draft as RawRecord | undefined) ?? {};
    const auditSummary = (pkt.claims_audit_summary as RawRecord | undefined) ?? {};
    const rawBullets = pkt.tailored_resume_bullets ?? draft.tailored_resume_bullets;
    const rawLetter = pkt.cover_letter ?? draft.cover_letter;
    result[oppId] = {
      opportunityId: oppId,
      tailoredBullets: Array.isArray(rawBullets) ? rawBullets.map(String) : [],
      coverLetter: typeof rawLetter === 'string' ? rawLetter : '',
      profileFactsVerified: Boolean(auditSummary.is_fully_grounded ?? draft.is_fully_grounded),
      approved: Boolean(draft.approved_at),
      version: typeof draft.version === 'number' ? draft.version : 1,
      runId,
    };
  }
  return result;
}
