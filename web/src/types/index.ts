export type ShowcaseView = 'hero' | 'workflow' | 'discover' | 'studio' | 'team';
export type PortalView = 'app-profile' | 'app-discover' | 'app-studio' | 'app-apply' | 'app-tracker';
export type ActiveView = ShowcaseView | PortalView;

export type EligibilityStatus = 'ELIGIBLE' | 'INELIGIBLE' | 'UNKNOWN';

export interface ScoreBreakdown {
  technical: number | null;
  experience: number | null;
  location: number | null;
}

export interface SourceHealth {
  source: 'greenhouse' | 'lever' | 'url' | 'csv';
  target: string;
  status: 'ok' | 'empty' | 'error' | 'rate_limited';
  count: number;
  retrievedAt: string;
  cached?: boolean;
  error?: string;
}

export interface InternshipOpportunity {
  id: string;
  company: string;
  role: string;
  location: string;
  matchScore: number;
  scoreAvailable?: boolean;
  factorScores?: Record<string, number | null>;
  weightsUsed?: Record<string, number>;
  weightsVersion?: string;
  semanticBackend?: string | null;
  embeddingRevision?: string | null;
  unknownSkills?: string[];
  evidenceCoverage?: number | null;
  eligible: EligibilityStatus;
  eligibilityReasons: string[];
  scamSignal: boolean;
  scamReason?: string;
  riskEvidence?: { code: string; severity: string; explanation: string; evidence_snippet: string }[];
  breakdown: ScoreBreakdown;
  missingSkills: string[];
  deadline: string;
  applyUrl: string;
  portalVerified: boolean;
  sourceChecked?: boolean;
  employerLegitimacyGuaranteed?: boolean;
  description?: string;
  source?: ListingSource['source'];
  sourceRecordId?: string;
  canonicalUrl?: string;
  retrievedAt?: string;
  postingDate?: string | null;
  lastCheckedAt?: string;
  availabilityStatus?: 'active' | 'closed' | 'unknown';
  workMode?: ListingSource['workMode'];
  stipend?: number;
  stipendCurrency?: string;
  deadlineDate?: string | null;
  matchedSkills?: string[];
  evidence?: string[];
}

export interface FieldEvidence {
  snippet: string;
  confidence: 'high' | 'medium' | 'low';
}

export interface StudentProfile {
  name: string;
  email: string;
  degree: string;
  institution?: string;
  naturalLanguageGoal?: string;
  factsConfirmed?: boolean;
  absentSkills?: string[];
  currentYear?: number | null;
  graduationYear: number | null;
  skills: string[];
  rolesPreference: string[];
  locationsPreference: string[];
  workModesPreference?: ('remote' | 'hybrid' | 'onsite')[];
  minStipend?: number | null;
  allowUnpaid?: boolean;
  hardWorkMode?: boolean;
  hardMinStipend?: boolean;
  maxPackets?: number;
  useFeedbackWeights?: boolean;
  resumeParsed: boolean;
  profileConfirmed?: boolean;
  rawFilename?: string;
  branch?: string;
  projects?: string[];
  experience?: string[];
  certifications?: string[];
  achievements?: string[];
  customPreferences?: string[];
  skillsPreference?: string[];
  gpa?: number;
  gpaScale?: number;
  fieldEvidence?: Record<string, FieldEvidence>;
}

export interface TailoredPacket {
  opportunityId: string;
  tailoredBullets: string[];
  coverLetter: string;
  profileFactsVerified: boolean;
  approved: boolean;
  version?: number;
  runId?: string;
  audit?: string[];
  verificationToken?: string;
  generationMetadata?: Record<string, unknown>;
  claims?: { claim_text: string; status: string; supporting_fact_ids: string[] }[];
}

export type ResumeIdentity = Pick<StudentProfile, 'name' | 'email' | 'degree' | 'branch' | 'graduationYear' | 'skills'>;

export type ApplicationStatus =
  | 'Saved'
  | 'Preparing'
  | 'Packet Approved'
  | 'Applied'
  | 'Shortlisted'
  | 'Interview'
  | 'Offer'
  | 'Rejected'
  | 'Withdrawn';

export interface TrackerItem {
  id: string;
  opportunityId: string;
  company: string;
  role: string;
  status: ApplicationStatus;
  timestamp: string;
  deadline: string;
  notes?: string;
  confirmedAt?: string;
  appliedConfirmedAt?: string;
  packetSnapshot?: TailoredPacket;
  resumeProfile?: ResumeIdentity;
  deadlineDate?: string | null;
}

export type AgentStep =
  | '01 PERCEIVE'
  | '02 PLAN'
  | '03 ACT'
  | '04 OBSERVE'
  | '05 VET'
  | '06 RANK'
  | '07 GENERATE'
  | '08 APPROVE'
  | '09 RECORD';

export interface AgentProgressEvent {
  step: AgentStep;
  agent: string;
  message: string;
  timestamp: string;
  node?: string;
  runId?: string;
  iteration?: number;
  status?: string;
  opportunities?: InternshipOpportunity[];
  packets?: Record<string, TailoredPacket>;
  weightsVersion?: string;
  fallbackReason?: string | null;
  sourceHealth?: SourceHealth[];
  toolName?: string;
  queries?: string[];
  retrievedCount?: number;
  duplicateCount?: number;
  replanReason?: string;
  durationMs?: number;
  degradedMode?: boolean;
  error?: string;
}

export interface ListingSource {
  id: string;
  company: string;
  role: string;
  location: string;
  description: string;
  requiredSkills: string[];
  stipend?: number;
  stipendCurrency?: string;
  workMode?: 'remote' | 'hybrid' | 'on_site' | 'unknown';
  requiredSkillWeights?: Record<string, number>;
  eligibleYears: number[];
  branches: string[];
  deadlineDate: string | null;
  postingDate?: string | null;
  lastCheckedAt?: string;
  minGpa?: number;
  gpaScale?: number;
  url: string;
  source: 'catalog' | 'csv' | 'url' | 'greenhouse' | 'lever';
  sourceRecordId?: string;
  canonicalUrl?: string;
  retrievedAt?: string;
  sourceEvidence?: string[];
}
