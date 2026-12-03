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

export const EMPTY_OPPORTUNITY: InternshipOpportunity = {
  id: '',
  company: '',
  role: '',
  location: '',
  matchScore: 0,
  eligible: 'UNKNOWN',
  eligibilityReasons: [],
  scamSignal: false,
  breakdown: { technical: 0, experience: 0, location: 0 },
  missingSkills: [],
  deadline: '',
  applyUrl: '',
  portalVerified: false,
};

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
  opportunitiesRestored: boolean;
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
  selectedOpportunity: EMPTY_OPPORTUNITY,
  previewOpportunity: null,
  showcaseOpportunity: EMPTY_OPPORTUNITY,
  opportunities: [],
  opportunitiesRestored: false,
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
    packets: {}, opportunities: [], opportunitiesRestored: false, activeRunId: null,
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
    opportunitiesRestored: false,
    selectedOpportunity: opportunities.find((item) => item.id === state.selectedOpportunity.id) ?? opportunities[0] ?? state.selectedOpportunity,
  })),
  setEditorOpen: (editorOpen) => set({ editorOpen }),
}));

export function workspaceSnapshot(state = useAppStore.getState()) {
  const { profile, sources, packets, trackerItems, opportunities, selectedOpportunity, activeRunId } = state;
  return { profile, sources, packets, trackerItems, opportunities, selectedOpportunity, ...(activeRunId ? { activeRunId } : {}) };
}

export function restoreWorkspaceSnapshot(snapshot: ReturnType<typeof workspaceSnapshot>) {
  useAppStore.setState({ ...snapshot, opportunitiesRestored: snapshot.opportunities.length > 0 });
}
