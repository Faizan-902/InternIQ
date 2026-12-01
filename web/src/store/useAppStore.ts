import { create } from 'zustand';
import {
  ActiveView,
  InternshipOpportunity,
  StudentProfile,
  TailoredPacket,
  TrackerItem,
  AgentStep,
  AgentProgressEvent,
  ListingSource
} from '../types';

export const INITIAL_OPPORTUNITIES: InternshipOpportunity[] = [
  {
    id: 'opp-google-sde',
    company: 'Google',
    role: 'SDE Intern',
    location: 'Bengaluru / Remote',
    matchScore: 94,
    eligible: 'ELIGIBLE',
    eligibilityReasons: ['Degree match: B.Tech / BE Computer Science', 'Graduation 2026 matches window', 'Strong Python, Algorithms, Data Structures'],
    scamSignal: false,
    breakdown: { technical: 90, experience: 80, location: 70 },
    missingSkills: ['Distributed Systems', 'gRPC'],
    deadline: '10 DAYS LEFT',
    applyUrl: 'https://careers.google.com/jobs/results/?q=software%20engineer%20intern',
    portalVerified: true,
    description: 'Work on large-scale distributed systems, machine learning infrastructure, and developer tooling alongside Google engineers.'
  },
  {
    id: 'opp-msft-ai',
    company: 'Microsoft',
    role: 'AI Intern',
    location: 'Bengaluru / Hybrid',
    matchScore: 89,
    eligible: 'ELIGIBLE',
    eligibilityReasons: ['AI/ML coursework confirmed', 'PyTorch / Transformers experience', 'Eligible graduation timeline'],
    scamSignal: false,
    breakdown: { technical: 91, experience: 84, location: 78 },
    missingSkills: ['ONNX Runtime', 'Azure ML Studio'],
    deadline: '14 DAYS LEFT',
    applyUrl: 'https://careers.microsoft.com/students/us/en',
    portalVerified: true,
    description: 'Build frontier model adaptations, agentic evaluation harnesses, and multi-modal copilot features.'
  },
  {
    id: 'opp-amazon-fe',
    company: 'Amazon',
    role: 'Frontend Intern',
    location: 'Bengaluru',
    matchScore: 86,
    eligible: 'ELIGIBLE',
    eligibilityReasons: ['Proficient in React, TypeScript, State Management', 'Modern web performance understanding'],
    scamSignal: false,
    breakdown: { technical: 85, experience: 78, location: 90 },
    missingSkills: ['AWS CloudFront', 'GraphQL'],
    deadline: '21 DAYS LEFT',
    applyUrl: 'https://amazon.jobs/en/teams/student-programs',
    portalVerified: true,
    description: 'Architect responsive, accessible, customer-facing web interfaces supporting millions of active shoppers.'
  },
  {
    id: 'opp-scam-portal',
    company: 'Unverified Portal Listing',
    role: 'Remote Data Analyst Intern',
    location: 'Remote',
    matchScore: 42,
    eligible: 'INELIGIBLE',
    eligibilityReasons: ['Flagged during safety audit'],
    scamSignal: true,
    scamReason: 'Charges INR 1,500 "Mandatory Training / Registration Fee", missing verified corporate domain, free email host contact.',
    breakdown: { technical: 40, experience: 30, location: 50 },
    missingSkills: ['SQL', 'Tableau'],
    deadline: 'URGENT · 2 DAYS',
    applyUrl: '#',
    portalVerified: false,
    description: 'Unverified portal asking applicants to submit payments before processing interviews.'
  },
  {
    id: 'opp-flipkart-sde',
    company: 'Flipkart',
    role: 'Software Development Intern',
    location: 'Bengaluru',
    matchScore: 91,
    eligible: 'ELIGIBLE',
    eligibilityReasons: ['Core algorithms & object-oriented design proficiency', 'Graduation criteria satisfied'],
    scamSignal: false,
    breakdown: { technical: 92, experience: 85, location: 88 },
    missingSkills: ['Kafka', 'Redis'],
    deadline: '12 DAYS LEFT',
    applyUrl: 'https://www.flipkartcareers.com/',
    portalVerified: true,
    description: 'Contribute to India’s leading e-commerce checkout, search ranking, and low-latency catalog microservices.'
  }
];

export const INITIAL_PROFILE: StudentProfile = {
  name: '', email: '', degree: '', institution: '', graduationYear: null, skills: [], projects: [],
  rolesPreference: ['SDE Intern', 'AI / ML Intern'], locationsPreference: ['Bengaluru', 'Remote'],
  workModesPreference: ['remote', 'hybrid'], minStipend: null, allowUnpaid: false, maxPackets: 5,
  useFeedbackWeights: false, skillsPreference: ['Python', 'React'], customPreferences: [],
  resumeParsed: false, profileConfirmed: false,
};

interface AppState {
  activeView: ActiveView;
  selectedOpportunity: InternshipOpportunity;
  previewOpportunity: InternshipOpportunity | null;
  showcaseOpportunity: InternshipOpportunity;
  opportunities: InternshipOpportunity[];
  profile: StudentProfile;
  sources: ListingSource[];
  packets: Record<string, TailoredPacket>;
  trackerItems: TrackerItem[];
  agentRunning: boolean;
  profileParsing: boolean;
  activeAgentStep: AgentStep;
  activeRunId: string | null;
  agentLog: AgentProgressEvent[];
  editorOpen: boolean;
  setView: (view: ActiveView) => void;
  setActiveView: (view: ActiveView) => void;
  selectOpportunity: (opp: InternshipOpportunity) => void;
  setPreviewOpportunity: (opp: InternshipOpportunity | null) => void;
  setShowcaseOpportunity: (opp: InternshipOpportunity) => void;
  updateProfile: (updates: Partial<StudentProfile>) => void;
  confirmProfile: () => void;
  setSources: (sources: ListingSource[]) => void;
  updatePacket: (packet: TailoredPacket) => void;
  addTrackerItem: (item: TrackerItem) => void;
  updateTrackerItem: (id: string, updates: Partial<TrackerItem>) => void;
  removeTrackerItem: (id: string) => void;
  setAgentRunning: (running: boolean) => void;
  setProfileParsing: (parsing: boolean) => void;
  setActiveAgentStep: (step: AgentStep) => void;
  setActiveRunId: (runId: string | null) => void;
  addAgentLog: (event: AgentProgressEvent) => void;
  setOpportunities: (opps: InternshipOpportunity[]) => void;
  setEditorOpen: (open: boolean) => void;
}

export const useAppStore = create<AppState>()((set, get) => ({
  activeView: 'hero',
  selectedOpportunity: INITIAL_OPPORTUNITIES[0],
  previewOpportunity: null,
  showcaseOpportunity: INITIAL_OPPORTUNITIES[0],
  opportunities: [],
  profile: INITIAL_PROFILE,
  sources: [],
  packets: {},
  trackerItems: [],
  agentRunning: false,
  profileParsing: false,
  activeAgentStep: '02 PLAN',
  activeRunId: null,
  agentLog: [],
  editorOpen: false,

  setView(view) {
    const { selectedOpportunity } = get();
    const id = encodeURIComponent(selectedOpportunity.id);
    const path = view === 'app-apply' || view === 'app-studio'
      ? `/app/${view.slice(4)}/${id}` : view.startsWith('app-') ? `/app/${view.slice(4)}` : '/';
    if (window.location.pathname !== path) window.history.pushState(null, '', path);
    window.scrollTo({ top: 0, behavior: 'instant' });
    set({ activeView: view, previewOpportunity: null });
  },
  setActiveView: (activeView) => set({ activeView }),
  selectOpportunity: (selectedOpportunity) => set({ selectedOpportunity }),
  setPreviewOpportunity: (previewOpportunity) => set({ previewOpportunity }),
  setShowcaseOpportunity: (showcaseOpportunity) => set({ showcaseOpportunity }),
  updateProfile: (updates) => set((state) => ({
    profile: {
      ...state.profile,
      ...updates,
      profileConfirmed: updates.profileConfirmed === true,
      factsConfirmed: updates.profileConfirmed === true,
    },
    packets: {}, opportunities: [], activeRunId: null,
  })),
  confirmProfile: () => set((state) => ({
    profile: { ...state.profile, profileConfirmed: true, factsConfirmed: true },
  })),
  setSources: (sources) => set({ sources }),
  updatePacket: (packet) => set((state) => ({ packets: { ...state.packets, [packet.opportunityId]: packet } })),
  addTrackerItem: (item) => set((state) => ({
    trackerItems: [item, ...state.trackerItems.filter((known) => known.opportunityId !== item.opportunityId)],
  })),
  updateTrackerItem: (id, updates) => set((state) => ({
    trackerItems: state.trackerItems.map((item) => item.id === id ? { ...item, ...updates } : item),
  })),
  removeTrackerItem: (id) => set((state) => ({ trackerItems: state.trackerItems.filter((item) => item.id !== id) })),
  setAgentRunning: (agentRunning) => set((state) => ({ agentRunning, agentLog: agentRunning ? [] : state.agentLog })),
  setProfileParsing: (profileParsing) => set({ profileParsing }),
  setActiveAgentStep: (activeAgentStep) => set({ activeAgentStep }),
  setActiveRunId: (activeRunId) => set({ activeRunId }),
  addAgentLog: (event) => set((state) => ({ agentLog: [...state.agentLog, event].slice(-40) })),
  setOpportunities: (opportunities) => set((state) => ({
    opportunities,
    selectedOpportunity: opportunities.find((item) => item.id === state.selectedOpportunity.id) ?? opportunities[0] ?? state.selectedOpportunity,
  })),
  setEditorOpen: (editorOpen) => set({ editorOpen }),
}));

export function workspaceSnapshot(state = useAppStore.getState()) {
  const { profile, sources, packets, trackerItems, opportunities, selectedOpportunity, activeRunId } = state;
  return { profile, sources, packets, trackerItems, opportunities, selectedOpportunity, ...(activeRunId ? { activeRunId } : {}) };
}
