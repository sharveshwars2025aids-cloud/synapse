import { AgentProfile, AgentRole } from '../types/synapse';

export const DEFAULT_AGENT_PROFILES: Record<AgentRole, AgentProfile> = {
  strategist: {
    role: 'strategist',
    defaultName: 'Strategist',
    displayName: 'Strategist',
    title: 'Practical planner',
    stageSummary: 'Proposal · Appeal · Synthesis',
    description:
      'Creates practical, execution-ready plans with concrete steps, explicit assumptions, and operational risks.',
    localNotes: '',
    accentHex: '#2dd4bf',
    badgeBg: 'rgba(45, 212, 191, 0.12)',
    badgeBorder: 'rgba(45, 212, 191, 0.28)',
    badgeText: '#5eead4',
  },
  innovator: {
    role: 'innovator',
    defaultName: 'Innovator',
    displayName: 'Innovator',
    title: 'Fresh perspectives',
    stageSummary: 'Alternative · Appeal · Synthesis',
    description:
      'Proposes a genuinely different, high-leverage alternative architecture that challenges conventional approaches.',
    localNotes: '',
    accentHex: '#a78bfa',
    badgeBg: 'rgba(167, 139, 250, 0.12)',
    badgeBorder: 'rgba(167, 139, 250, 0.28)',
    badgeText: '#c4b5fd',
  },
  researcher: {
    role: 'researcher',
    defaultName: 'Researcher',
    displayName: 'Researcher',
    title: 'Evidence finder',
    stageSummary: 'Research · Synthesis',
    description:
      'Audits factual claims across proposals, runs Tavily web search when enabled, and flags [UNVERIFIED] gaps.',
    localNotes: '',
    accentHex: '#34d399',
    badgeBg: 'rgba(52, 211, 153, 0.12)',
    badgeBorder: 'rgba(52, 211, 153, 0.28)',
    badgeText: '#6ee7b7',
  },
  critic: {
    role: 'critic',
    defaultName: 'Critic',
    displayName: 'Critic',
    title: 'Stress-tests proposals',
    stageSummary: 'Critique · Synthesis',
    description:
      'Identifies blocking, major, and minor weaknesses, constraint violations, and unchecked assumptions.',
    localNotes: '',
    accentHex: '#f59e0b',
    badgeBg: 'rgba(245, 158, 11, 0.12)',
    badgeBorder: 'rgba(245, 158, 11, 0.28)',
    badgeText: '#fbbf24',
  },
  judge: {
    role: 'judge',
    defaultName: 'Judge',
    displayName: 'Judge',
    title: 'Weighs the arguments',
    stageSummary: 'Decision · Final Synthesis',
    description:
      'Evaluates proposals against evidence and critique, decides whether to grant an appeal round, and leads synthesis.',
    localNotes: '',
    accentHex: '#818cf8',
    badgeBg: 'rgba(129, 140, 248, 0.12)',
    badgeBorder: 'rgba(129, 140, 248, 0.28)',
    badgeText: '#a5b4fc',
  },
};

export const AGENT_ORDER: AgentRole[] = [
  'strategist',
  'innovator',
  'researcher',
  'critic',
  'judge',
];

const STORAGE_KEY = 'synapse.ui.agentProfiles.v1';

export type EditableAgentOverrides = Partial<
  Record<AgentRole, { displayName?: string; localNotes?: string; accentHex?: string }>
>;

export function loadAgentProfiles(): Record<AgentRole, AgentProfile> {
  const base: Record<AgentRole, AgentProfile> = {
    strategist: { ...DEFAULT_AGENT_PROFILES.strategist },
    innovator: { ...DEFAULT_AGENT_PROFILES.innovator },
    researcher: { ...DEFAULT_AGENT_PROFILES.researcher },
    critic: { ...DEFAULT_AGENT_PROFILES.critic },
    judge: { ...DEFAULT_AGENT_PROFILES.judge },
  };
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return base;
    const parsed = JSON.parse(raw) as EditableAgentOverrides;
    for (const role of AGENT_ORDER) {
      const override = parsed?.[role];
      if (!override) continue;
      if (typeof override.displayName === 'string' && override.displayName.trim()) {
        base[role].displayName = override.displayName.trim().slice(0, 32);
      }
      if (typeof override.localNotes === 'string') {
        base[role].localNotes = override.localNotes.slice(0, 240);
      }
      if (
        typeof override.accentHex === 'string' &&
        /^#[0-9a-fA-F]{6}$/.test(override.accentHex)
      ) {
        base[role].accentHex = override.accentHex;
      }
    }
  } catch {
    // Ignore corrupt localStorage entries and return defaults.
  }
  return base;
}

export function saveAgentProfiles(profiles: Record<AgentRole, AgentProfile>): void {
  const overrides: EditableAgentOverrides = {};
  for (const role of AGENT_ORDER) {
    const current = profiles[role];
    const def = DEFAULT_AGENT_PROFILES[role];
    if (
      current.displayName !== def.defaultName ||
      current.localNotes !== def.localNotes ||
      current.accentHex !== def.accentHex
    ) {
      overrides[role] = {
        displayName: current.displayName,
        localNotes: current.localNotes,
        accentHex: current.accentHex,
      };
    }
  }
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(overrides));
  } catch {
    // Ignore storage quota errors.
  }
}

export function resetAgentProfiles(): Record<AgentRole, AgentProfile> {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Ignore
  }
  return loadAgentProfiles();
}
