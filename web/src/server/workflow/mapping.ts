import { createHash } from 'node:crypto';
import { isIP } from 'node:net';
import type { InternshipOpportunity, ListingSource, StudentProfile, TailoredPacket } from '../../types';

export function deriveProfileId(profile: StudentProfile, workspaceId: string): string {
  // JSONB storage may reorder keys, including nested extraction/consent metadata.
  // Bind every value and the workspace, without treating key order as a revision.
  const canonical = (value: unknown): unknown => {
    if (Array.isArray(value)) return value.map(canonical);
    if (value && typeof value === 'object') {
      return Object.fromEntries(Object.entries(value).sort(([a], [b]) => a.localeCompare(b))
        .map(([key, entry]) => [key, canonical(entry)]));
    }
    return value;
  };
  const basis = JSON.stringify([workspaceId, canonical(profile)]);
  return `stu_${createHash('sha256').update(basis).digest('hex').slice(0, 16)}`;
}

export function buildWorkflowPayload(
  profile: StudentProfile,
  sources: ListingSource[],
  workspaceId: string,
) {
  const profileId = deriveProfileId(profile, workspaceId);
  const listings = sources;

  const confirmed = profile.profileConfirmed ?? profile.factsConfirmed ?? false;
  const projects = (confirmed ? profile.projects ?? [] : [])
    .filter((text) => text.trim())
    .map((text, idx) => ({
      title: `Resume project ${idx + 1}`,
      description: text.trim(),
      skills_used: [],
    }));

  const hasEducation = Boolean(
    profile.degree || profile.branch || profile.institution || profile.graduationYear || profile.gpa !== undefined,
  );
  const pyProfile = {
    profile_id: profileId,
    confirmed_by_user: confirmed,
    full_name: profile.name || 'Student',
    email: profile.email || '',
    education:
      confirmed && hasEducation
        ? [
            {
              degree: profile.degree,
              branch: profile.branch || undefined,
              institution: profile.institution || '',
              graduation_year: profile.graduationYear ?? null,
              cgpa: profile.gpa,
              max_cgpa: profile.gpaScale ?? null,
              is_verified: true,
            },
          ]
        : [],
    skills: confirmed ? profile.skills : [],
    absent_skills: confirmed ? profile.absentSkills ?? [] : [],
    projects,
    experience: confirmed ? (profile.experience ?? []).map((description) => ({ description, organization: '', role: '' })) : [],
    confirmed_facts: [],
  };

  const mappedWorkModes = (profile.workModesPreference ?? []).map((mode) =>
    mode === 'onsite' ? 'on_site' : mode,
  );

  const pyPreference = {
    profile_id: profileId,
    target_roles: profile.rolesPreference,
    domains: profile.customPreferences ?? [],
    locations: profile.locationsPreference,
    work_modes: mappedWorkModes,
    min_stipend: profile.minStipend ?? undefined,
    goal_summary: profile.naturalLanguageGoal || undefined,
    constraints: {
      flexible_stipend: Boolean(profile.allowUnpaid),
      hard_work_mode: Boolean(profile.hardWorkMode),
      hard_min_stipend: Boolean(profile.hardMinStipend),
      allow_unpaid: Boolean(profile.allowUnpaid),
      use_feedback_weights: Boolean(profile.useFeedbackWeights),
      natural_language_goal: profile.naturalLanguageGoal || undefined,
    },
  };

  const pyListings = listings.map((item) => ({
    listing_id: item.id,
    source_id: item.source === 'catalog' ? 'manual_csv' : item.source,
    source_record_id: item.sourceRecordId || item.id,
    source_target: item.sourceTarget,
    canonical_url: item.canonicalUrl || item.url,
    retrieved_at: item.retrievedAt,
    posting_date: item.postingDate,
    source_evidence: item.sourceEvidence ?? [],
    requirements_review_required: item.requirementsReviewRequired ?? false,
    title: item.role,
    organization: item.company || 'Unverified employer',
    description: item.description,
    locations: item.location ? item.location.split('/').map((part) => part.trim()).filter(Boolean) : [],
    work_mode:
      item.workMode ??
      (/remote/i.test(item.location) ? 'remote' : /hybrid/i.test(item.location) ? 'hybrid' : 'unknown'),
    deadline: item.deadlineDate,
    min_gpa: item.minGpa,
    min_gpa_scale: item.gpaScale ?? null,
    stipend: item.stipend,
    eligible_branches: item.branches,
    eligible_years: item.eligibleYears,
    required_skills: item.requiredSkills,
    required_skill_weights: item.requiredSkillWeights ?? {},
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
  rankedListingIds: string[] = [],
): InternshipOpportunity[] {
  const rankedOrder = new Map(rankedListingIds.map((id, index) => [id, index]));
  return sourceListings
    .map((src) => {
      const elig = eligibilityMap[src.id];
      const verdictRaw = typeof elig?.verdict === 'string' ? elig.verdict.toUpperCase() : 'UNKNOWN';
      const eligible = (['ELIGIBLE', 'INELIGIBLE', 'UNKNOWN'].includes(verdictRaw)
        ? verdictRaw
        : 'UNKNOWN') as InternshipOpportunity['eligible'];
      const eligReasons = Array.isArray(elig?.reasons) ? elig.reasons.map(String) : ['Eligibility checks were not completed within this run’s limits. Run discovery again before preparing an application.'];

      const flags = riskMap[src.id] ?? [];
      const scamSignal = flags.length > 0;
      const scamReason = scamSignal
        ? flags.map((f) => String(f.explanation || f.code || 'Risk signal flagged')).join('; ')
        : undefined;

      const sb = scoresMap[src.id];
      const total = typeof sb?.total_score === 'number' ? sb.total_score : null;
      const factors = (sb?.factor_scores as Record<string, number | null> | undefined) ?? {};
      const explanations = Array.isArray(sb?.explanations) ? sb.explanations.map(String) : [];
      const matchedSkills = Array.isArray(sb?.matched_skills) ? sb.matched_skills.map(String) : [];
      const missingSkills = Array.isArray(sb?.missing_skills) ? sb.missing_skills.map(String) : [];
      const canonical = src.canonicalUrl || src.url;
      let verified = false;
      try {
        const url = new URL(canonical);
        verified = url.protocol === 'https:' && !url.username && !url.password && !scamSignal;
      } catch {
        /* Keep malformed links unavailable. */
      }
      const scoreAvailable = total !== null && Number.isFinite(total) && eligible !== 'INELIGIBLE' && !scamSignal;

      return {
        id: src.id,
        company: src.company || 'Unverified employer',
        role: src.role,
        location: src.location || 'Unspecified',
        matchScore: scoreAvailable ? Math.round(total! * 100) : 0,
        scoreAvailable,
        factorScores: factors,
        weightsUsed: (sb?.weights_used as Record<string, number> | undefined) ?? {},
        weightsVersion: typeof sb?.weights_version === 'string' ? sb.weights_version : undefined,
        semanticBackend: typeof sb?.semantic_backend === 'string' ? sb.semantic_backend : null,
        embeddingRevision: typeof sb?.embedding_revision === 'string' ? sb.embedding_revision : null,
        unknownSkills: Array.isArray(sb?.unknown_skills) ? sb.unknown_skills.map(String) : [],
        evidenceCoverage: typeof sb?.evidence_coverage === 'number' ? sb.evidence_coverage : null,
        riskEvidence: flags.map((f) => ({
          code: String(f.code ?? ''),
          severity: String(f.severity ?? ''),
          explanation: String(f.explanation ?? ''),
          evidence_snippet: String(f.evidence_snippet ?? ''),
        })),
        eligible,
        eligibilityReasons: eligReasons,
        scamSignal,
        scamReason,
        breakdown: {
          technical: factors.skills === null || factors.skills === undefined ? null : Math.round(factors.skills * 100),
          experience:
            factors.semantic_fit === null || factors.semantic_fit === undefined
              ? null
              : Math.round(factors.semantic_fit * 100),
          location:
            factors.preference_fit === null || factors.preference_fit === undefined
              ? null
              : Math.round(factors.preference_fit * 100),
        },
        matchedSkills,
        missingSkills,
        deadline: src.deadlineDate || 'Deadline unverified',
        deadlineDate: src.deadlineDate,
        postingDate: src.postingDate ?? null,
        lastCheckedAt: src.lastCheckedAt,
        workMode: src.workMode,
        stipend: src.stipend,
        stipendCurrency: src.stipendCurrency,
        applyUrl: verified ? canonical : '',
        portalVerified: verified && src.source === 'catalog',
        sourceChecked: verified,
        employerLegitimacyGuaranteed: false,
        description: src.description,
        source: src.source,
        sourceRecordId: src.sourceRecordId || src.id,
        sourceTarget: src.sourceTarget,
        requirementsReviewRequired: src.requirementsReviewRequired,
        canonicalUrl: canonical,
        retrievedAt: src.retrievedAt,
        evidence: [
          ...explanations,
          ...(src.sourceEvidence ?? []),
          ...(verified && src.source !== 'catalog'
            ? ['URL format checked; live availability and employer identity require independent verification.']
            : []),
        ],
      };
    })
    .sort(
      (a, b) =>
        Number(a.scamSignal) - Number(b.scamSignal) ||
        Number(a.eligible !== 'ELIGIBLE') - Number(b.eligible !== 'ELIGIBLE') ||
        Number(a.eligible === 'INELIGIBLE') - Number(b.eligible === 'INELIGIBLE') ||
        (rankedOrder.has(a.id) && rankedOrder.has(b.id)
          ? rankedOrder.get(a.id)! - rankedOrder.get(b.id)!
          : (b.scoreAvailable ? Number(scoresMap[b.id]?.total_score) : -1)
            - (a.scoreAvailable ? Number(scoresMap[a.id]?.total_score) : -1)) ||
        (b.matchedSkills.length - a.matchedSkills.length),
    );
}

export function mergeDiscoveredListings(
  baseListings: ListingSource[],
  rawPythonListings: unknown[],
): ListingSource[] {
  const byId = new Map(baseListings.map((item) => [item.id, item]));
  for (const raw of rawPythonListings) {
    if (!raw || typeof raw !== 'object') continue;
    const item = raw as RawRecord;
    const id = typeof item.listing_id === 'string' ? item.listing_id : '';
    if (!id || byId.has(id)) continue;
    const canonicalUrl = typeof item.canonical_url === 'string' ? item.canonical_url : '';
    const srcRaw = typeof item.source_id === 'string' ? item.source_id : 'url';
    const source: ListingSource['source'] = (['greenhouse', 'lever', 'csv', 'url', 'catalog', 'adzuna', 'remotive', 'himalayas'].includes(srcRaw)
      ? srcRaw
      : 'url') as ListingSource['source'];
    byId.set(id, {
      id,
      company: typeof item.organization === 'string' ? item.organization : 'Unverified employer',
      role: typeof item.title === 'string' ? item.title : 'Internship',
      location: Array.isArray(item.locations) ? item.locations.map(String).join(' / ') || 'Unspecified' : 'Unspecified',
      description: typeof item.description === 'string' ? item.description : '',
      requiredSkills: Array.isArray(item.required_skills) ? item.required_skills.map(String) : [],
      eligibleYears: Array.isArray(item.eligible_years) ? item.eligible_years.map(Number).filter(Number.isFinite) : [],
      branches: Array.isArray(item.eligible_branches) ? item.eligible_branches.map(String) : [],
      deadlineDate: typeof item.deadline === 'string' ? item.deadline : null,
      postingDate: typeof item.posting_date === 'string' ? item.posting_date : null,
      workMode: (typeof item.work_mode === 'string' ? item.work_mode : 'unknown') as ListingSource['workMode'],
      stipend: typeof item.stipend === 'number' ? item.stipend : undefined,
      url: canonicalUrl,
      canonicalUrl,
      source,
      sourceRecordId: typeof item.source_record_id === 'string' ? item.source_record_id : id,
      sourceTarget: typeof item.source_target === 'string' ? item.source_target : undefined,
      retrievedAt: typeof item.retrieved_at === 'string' ? item.retrieved_at : new Date().toISOString(),
      sourceEvidence: Array.isArray(item.source_evidence) ? item.source_evidence.map(String) : [],
      requirementsReviewRequired: item.requirements_review_required === true,
    });
  }
  return Array.from(byId.values());
}

export function mapSourceVerification(value: unknown): TailoredPacket['sourceVerification'] {
  if (!value || typeof value !== 'object') return undefined;
  const item = value as RawRecord;
  if (!['matched', 'changed', 'unknown', 'manual_unverified'].includes(String(item.status)) ||
      typeof item.reason !== 'string' || typeof item.checked_at !== 'string' ||
      !Number.isFinite(Date.parse(item.checked_at)) || typeof item.employer_identity_verified !== 'boolean' ||
      item.status === 'matched' && (typeof item.digest !== 'string' || !/^[a-f0-9]{64}$/.test(item.digest))) return undefined;
  const result: NonNullable<TailoredPacket['sourceVerification']> = {
    status: item.status as NonNullable<TailoredPacket['sourceVerification']>['status'],
    reason: (item.reason + (item.employer_identity_verified ? ' Legacy employer-identity assertion is unverified and was not adopted.' : '')).slice(0, 1000),
    checkedAt: item.checked_at, employerIdentityVerified: false,
  };
  if (typeof item.domain_binding_verified === 'boolean') result.domainBindingVerified = item.domain_binding_verified;
  if (Array.isArray(item.domain_verification_evidence)) result.domainVerificationEvidence = item.domain_verification_evidence
    .filter((value): value is string => typeof value === 'string').slice(0, 10).map(value => value.slice(0, 1000));
  if (typeof item.resolved_canonical_url === 'string' && item.resolved_canonical_url.length <= 4000) {
    try {
      const url = new URL(item.resolved_canonical_url);
      const host = url.hostname.toLowerCase();
      if (url.protocol === 'https:' && !url.username && !url.password && !url.port &&
          !isIP(host.replace(/^\[|\]$/g, '')) && host.includes('.') && !/\.(local|localhost|internal|test|invalid)$/.test(host)) result.resolvedCanonicalUrl = url.toString();
    } catch { /* Invalid source metadata is not promoted to an application link. */ }
  }
  return result;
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
      sourceVerification: mapSourceVerification(pkt.source_verification),
      generationMetadata: (pkt.generation_metadata ?? draft.generation_metadata) as Record<string, unknown> | undefined,
      claims: Array.isArray(auditSummary.audited_claims)
        ? auditSummary.audited_claims.map((raw) => {
            const claim = raw as RawRecord;
            return {
              claim_text: String(claim.claim_text ?? ''),
              status: String(claim.status ?? 'unsupported'),
              supporting_fact_ids: Array.isArray(claim.supporting_facts) ? claim.supporting_facts.map(String) : [],
            };
          })
        : [],
      audit: Array.isArray(auditSummary.audited_claims)
        ? auditSummary.audited_claims
            .filter((raw) => (raw as RawRecord).status !== 'supported')
            .map((raw) => String((raw as RawRecord).claim_text ?? 'Unsupported claim'))
        : [],
    };
  }
  return result;
}
