import React from 'react';
import { X } from 'lucide-react';
import { AGENT_ORDER } from '../config/agents';
import { WorkingAgentState } from '../hooks/useSynapseSession';
import { AgentProfile, AgentRole, SessionRead } from '../types/synapse';
import { AgentAvatar } from './AgentAvatar';

interface AgentLineupPanelProps {
  activeSession: SessionRead | null;
  workingAgent: WorkingAgentState | null;
  profiles: Record<AgentRole, AgentProfile>;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  onOpenProfiles: () => void;
}

function getAgentStatusDisplay(
  role: AgentRole,
  activeSession: SessionRead | null,
  workingAgent: WorkingAgentState | null,
  profile: AgentProfile
): { sublabel: string; dotColor: string; pulse: boolean; labelColor: string } {
  if (workingAgent && workingAgent.role === role) {
    const activeText =
      role === 'critic'
        ? 'Reviewing now'
        : role === 'researcher'
          ? 'Verifying now'
          : role === 'judge'
            ? 'Evaluating now'
            : 'Drafting now';
    return {
      sublabel: activeText,
      dotColor: '#f59e0b',
      pulse: true,
      labelColor: '#fbbf24',
    };
  }

  if (!activeSession) {
    return {
      sublabel: profile.title,
      dotColor: '#2dd4bf',
      pulse: false,
      labelColor: 'var(--text-muted)',
    };
  }

  const currentRound = activeSession.current_round;
  const completedInRound = new Set(
    activeSession.turns
      .filter((t) => t.status === 'COMPLETED' && t.round_number === currentRound)
      .map((t) => t.agent_role)
  );
  const failedInRound = activeSession.turns.some(
    (t) => t.status === 'FAILED' && t.agent_role === role
  );

  if (activeSession.status === 'FAILED' && failedInRound) {
    return {
      sublabel: 'Paused on error',
      dotColor: '#fb7185',
      pulse: false,
      labelColor: '#fda4af',
    };
  }

  if (activeSession.status === 'COMPLETED') {
    return {
      sublabel: 'Synthesized',
      dotColor: '#34d399',
      pulse: false,
      labelColor: '#6ee7b7',
    };
  }

  if (activeSession.status === 'AWAITING_CONFIRMATION') {
    return {
      sublabel: role === 'judge' ? 'Awaiting confirm' : profile.title,
      dotColor: role === 'judge' ? '#f59e0b' : '#2dd4bf',
      pulse: role === 'judge',
      labelColor: role === 'judge' ? '#fbbf24' : 'var(--text-muted)',
    };
  }

  if (
    activeSession.status === 'RUNNING' ||
    activeSession.status === 'SYNTHESIZING'
  ) {
    if (completedInRound.has(role)) {
      return {
        sublabel: profile.title,
        dotColor: '#2dd4bf',
        pulse: false,
        labelColor: 'var(--text-muted)',
      };
    }
    return {
      sublabel: 'Up next',
      dotColor: 'rgba(148, 163, 184, 0.4)',
      pulse: false,
      labelColor: 'var(--text-muted)',
    };
  }

  return {
    sublabel: profile.title,
    dotColor: '#2dd4bf',
    pulse: false,
    labelColor: 'var(--text-muted)',
  };
}

export const AgentLineupPanel: React.FC<AgentLineupPanelProps> = ({
  activeSession,
  workingAgent,
  profiles,
  mobileOpen,
  onCloseMobile,
  onOpenProfiles,
}) => {
  return (
    <aside className={`right-lineup-column ${mobileOpen ? 'open' : ''}`}>
      <div
        className="glass-panel"
        style={{
          borderRadius: 14,
          padding: '14px 14px 13px',
          display: 'flex',
          flexDirection: 'column',
          gap: 12,
        }}
      >
        {/* Header */}
        <div
          style={{
            display: 'flex',
            alignItems: 'flex-start',
            justifyContent: 'space-between',
            gap: 8,
          }}
        >
          <div>
            <div
              style={{
                fontSize: 10.5,
                fontWeight: 600,
                letterSpacing: '0.09em',
                textTransform: 'uppercase',
                color: '#cbd5e1',
              }}
            >
              Agent Lineup
            </div>
            <div
              style={{
                fontSize: 10.5,
                color: 'var(--text-muted)',
                marginTop: 2,
              }}
            >
              Default profiles · customize anytime
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <button
              type="button"
              onClick={onOpenProfiles}
              style={{
                padding: '3px 9px',
                borderRadius: 7,
                border: '1px solid var(--border-subtle)',
                background: 'rgba(15, 23, 42, 0.72)',
                color: '#cbd5e1',
                fontSize: 10,
                fontWeight: 600,
                letterSpacing: '0.06em',
                cursor: 'pointer',
              }}
            >
              EDIT
            </button>
            {mobileOpen && (
              <button
                type="button"
                className="btn-ghost"
                onClick={onCloseMobile}
                aria-label="Close agent lineup"
                style={{ padding: 4 }}
              >
                <X size={14} />
              </button>
            )}
          </div>
        </div>

        {/* 5 Agents */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {AGENT_ORDER.map((role) => {
            const p = profiles[role];
            const st = getAgentStatusDisplay(
              role,
              activeSession,
              workingAgent,
              p
            );
            return (
              <div
                key={role}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 10,
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 9,
                    minWidth: 0,
                  }}
                >
                  <AgentAvatar role={role} profiles={profiles} size={26} />
                  <div style={{ minWidth: 0 }}>
                    <div
                      style={{
                        fontSize: 12.5,
                        fontWeight: 600,
                        color: '#e2e8f0',
                        whiteSpace: 'nowrap',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                      }}
                    >
                      {p.displayName}
                    </div>
                    <div
                      style={{
                        fontSize: 10.5,
                        color: st.labelColor,
                        whiteSpace: 'nowrap',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                      }}
                    >
                      {st.sublabel}
                    </div>
                  </div>
                </div>

                <span
                  className={st.pulse ? 'live-dot-pulse' : ''}
                  style={{
                    width: 6,
                    height: 6,
                    borderRadius: 999,
                    background: st.dotColor,
                    flexShrink: 0,
                  }}
                />
              </div>
            );
          })}
        </div>

        {/* Divider */}
        <div
          style={{
            height: 1,
            background: 'var(--border-subtle)',
            margin: '2px 0',
          }}
        />

        {/* Compact Legend: HOW THE FLOW WORKS */}
        <div>
          <div
            style={{
              fontSize: 10,
              fontWeight: 600,
              letterSpacing: '0.09em',
              textTransform: 'uppercase',
              color: 'var(--text-muted)',
              marginBottom: 8,
            }}
          >
            How the flow works
          </div>
          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              gap: 6,
              fontSize: 11,
              color: 'var(--text-secondary)',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
              <span
                style={{
                  width: 5,
                  height: 5,
                  borderRadius: 999,
                  background: '#2dd4bf',
                  flexShrink: 0,
                }}
              />
              <span>Proposals → research → critique</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
              <span
                style={{
                  width: 5,
                  height: 5,
                  borderRadius: 999,
                  background: '#f59e0b',
                  flexShrink: 0,
                }}
              />
              <span>Judge decides whether to appeal</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
              <span
                style={{
                  width: 5,
                  height: 5,
                  borderRadius: 999,
                  background: '#818cf8',
                  flexShrink: 0,
                }}
              />
              <span>Synthesis waits for your confirmation</span>
            </div>
          </div>
        </div>
      </div>
    </aside>
  );
};
