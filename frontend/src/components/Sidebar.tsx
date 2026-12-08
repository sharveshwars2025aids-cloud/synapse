import React, { useState } from 'react';
import { Pencil, Plus, X } from 'lucide-react';
import { AGENT_ORDER } from '../config/agents';
import { AgentProfile, AgentRole, SessionRead } from '../types/synapse';
import { formatRelativeDate } from '../utils/format';
import { AgentAvatar } from './AgentAvatar';

interface SidebarProps {
  sessions: SessionRead[];
  activeSessionId: string | null;
  loadingSessions: boolean;
  profiles: Record<AgentRole, AgentProfile>;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  onSelectSession: (sessionId: string | null) => void;
  onOpenProfiles: () => void;
}

export function getStatusMeta(status: string): {
  label: string;
  dotColor: string;
  color: string;
  bg: string;
  border: string;
} {
  switch (status) {
    case 'RUNNING':
      return {
        label: 'LIVE DEBATE',
        dotColor: '#2dd4bf',
        color: '#5eead4',
        bg: 'rgba(20, 184, 166, 0.12)',
        border: 'rgba(45, 212, 191, 0.3)',
      };
    case 'SYNTHESIZING':
      return {
        label: 'SYNTHESIZING',
        dotColor: '#818cf8',
        color: '#a5b4fc',
        bg: 'rgba(99, 102, 241, 0.14)',
        border: 'rgba(129, 140, 248, 0.32)',
      };
    case 'AWAITING_CONFIRMATION':
      return {
        label: 'NEEDS CONFIRM',
        dotColor: '#f59e0b',
        color: '#fbbf24',
        bg: 'rgba(245, 158, 11, 0.12)',
        border: 'rgba(251, 191, 36, 0.3)',
      };
    case 'COMPLETED':
      return {
        label: 'COMPLETED',
        dotColor: '#34d399',
        color: '#6ee7b7',
        bg: 'rgba(16, 185, 129, 0.12)',
        border: 'rgba(52, 211, 153, 0.28)',
      };
    case 'ENDED_EARLY':
      return {
        label: 'ENDED EARLY',
        dotColor: '#64748b',
        color: '#94a3b8',
        bg: 'rgba(148, 163, 184, 0.1)',
        border: 'rgba(148, 163, 184, 0.22)',
      };
    case 'FAILED':
      return {
        label: 'FAILED · RESUMABLE',
        dotColor: '#fb7185',
        color: '#fda4af',
        bg: 'rgba(244, 63, 94, 0.12)',
        border: 'rgba(251, 113, 133, 0.3)',
      };
    case 'READY':
    default:
      return {
        label: 'READY',
        dotColor: '#60a5fa',
        color: '#93c5fd',
        bg: 'rgba(59, 130, 246, 0.12)',
        border: 'rgba(96, 165, 250, 0.28)',
      };
  }
}

export const Sidebar: React.FC<SidebarProps> = ({
  sessions,
  activeSessionId,
  loadingSessions,
  profiles,
  mobileOpen,
  onCloseMobile,
  onSelectSession,
  onOpenProfiles,
}) => {
  const [showAllSessions, setShowAllSessions] = useState(false);

  const visibleSessions = showAllSessions ? sessions : sessions.slice(0, 4);

  return (
    <aside className={`sidebar-rail ${mobileOpen ? 'open' : ''}`}>
      {/* Brand identity */}
      <div
        style={{
          padding: '16px 16px 14px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
          <svg
            width="26"
            height="26"
            viewBox="0 0 28 28"
            fill="none"
            aria-hidden="true"
          >
            <polygon
              points="14,2 25,8.5 25,19.5 14,26 3,19.5 3,8.5"
              stroke="rgba(56, 189, 248, 0.55)"
              strokeWidth="1.4"
              fill="rgba(20, 184, 166, 0.08)"
            />
            <circle cx="14" cy="9" r="2" fill="#2dd4bf" />
            <circle cx="9.5" cy="17.5" r="1.8" fill="#60a5fa" />
            <circle cx="18.5" cy="17.5" r="1.8" fill="#a78bfa" />
            <line
              x1="14"
              y1="9"
              x2="9.5"
              y2="17.5"
              stroke="rgba(148,163,184,0.45)"
              strokeWidth="1"
            />
            <line
              x1="14"
              y1="9"
              x2="18.5"
              y2="17.5"
              stroke="rgba(148,163,184,0.45)"
              strokeWidth="1"
            />
            <line
              x1="9.5"
              y1="17.5"
              x2="18.5"
              y2="17.5"
              stroke="rgba(148,163,184,0.45)"
              strokeWidth="1"
            />
          </svg>
          <div>
            <div
              className="font-display"
              style={{
                fontSize: 13.5,
                fontWeight: 700,
                letterSpacing: '0.14em',
                color: '#f1f5f9',
                lineHeight: 1.1,
              }}
            >
              SYNAPSE
            </div>
            <div
              style={{
                fontSize: 8.5,
                letterSpacing: '0.14em',
                color: 'var(--text-muted)',
                marginTop: 2,
              }}
            >
              MULTI-AGENT ARENA
            </div>
          </div>
        </div>

        {mobileOpen && (
          <button
            type="button"
            className="btn-ghost"
            onClick={onCloseMobile}
            aria-label="Close sidebar"
            style={{ padding: 5 }}
          >
            <X size={14} />
          </button>
        )}
      </div>

      {/* Scrollable Middle */}
      <div
        style={{
          flex: 1,
          overflowY: 'auto',
          padding: '4px 12px 12px',
          display: 'flex',
          flexDirection: 'column',
          gap: 18,
        }}
      >
        {/* WORKSPACE */}
        <div>
          <div
            style={{
              fontSize: 9.5,
              fontWeight: 600,
              letterSpacing: '0.11em',
              textTransform: 'uppercase',
              color: 'var(--text-muted)',
              padding: '0 6px 7px',
            }}
          >
            Workspace
          </div>
          <button
            type="button"
            onClick={() => {
              onSelectSession(null);
              onCloseMobile();
            }}
            style={{
              width: '100%',
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              padding: '8px 10px',
              borderRadius: 9,
              border:
                activeSessionId === null
                  ? '1px solid rgba(56, 189, 248, 0.28)'
                  : '1px solid rgba(148, 163, 184, 0.1)',
              background:
                activeSessionId === null
                  ? 'rgba(30, 58, 95, 0.42)'
                  : 'rgba(15, 23, 42, 0.48)',
              color: '#e2e8f0',
              fontSize: 12,
              fontWeight: 500,
              cursor: 'pointer',
              textAlign: 'left',
            }}
          >
            <span
              style={{
                width: 16,
                height: 16,
                borderRadius: 999,
                background: 'rgba(56, 189, 248, 0.16)',
                color: '#7dd3fc',
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                flexShrink: 0,
              }}
            >
              <Plus size={11} />
            </span>
            Debate room
          </button>
        </div>

        {/* YOUR SESSIONS */}
        <div>
          <div
            style={{
              fontSize: 9.5,
              fontWeight: 600,
              letterSpacing: '0.11em',
              textTransform: 'uppercase',
              color: 'var(--text-muted)',
              padding: '0 6px 7px',
            }}
          >
            Your sessions
          </div>

          {loadingSessions ? (
            <div style={{ padding: '6px', fontSize: 11, color: 'var(--text-muted)' }}>
              Loading sessions...
            </div>
          ) : sessions.length === 0 ? (
            <div
              style={{
                padding: '6px 8px',
                fontSize: 11,
                color: 'var(--text-muted)',
                lineHeight: 1.45,
              }}
            >
              No past debates yet.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              {visibleSessions.map((session) => {
                const isActive = session.id === activeSessionId;
                const meta = getStatusMeta(session.status);
                const statusWord =
                  session.status === 'COMPLETED'
                    ? 'completed'
                    : session.status === 'FAILED'
                      ? 'failed'
                      : session.status === 'ENDED_EARLY'
                        ? 'ended'
                        : `${session.current_round} round${session.current_round === 1 ? '' : 's'}`;
                return (
                  <button
                    key={session.id}
                    type="button"
                    onClick={() => {
                      onSelectSession(session.id);
                      onCloseMobile();
                    }}
                    style={{
                      width: '100%',
                      textAlign: 'left',
                      padding: '7px 8px',
                      borderRadius: 8,
                      border: isActive
                        ? '1px solid rgba(56, 189, 248, 0.24)'
                        : '1px solid transparent',
                      background: isActive
                        ? 'rgba(24, 38, 65, 0.55)'
                        : 'transparent',
                      cursor: 'pointer',
                      display: 'flex',
                      alignItems: 'flex-start',
                      gap: 8,
                    }}
                  >
                    <span
                      style={{
                        width: 6,
                        height: 6,
                        borderRadius: 999,
                        marginTop: 5,
                        background: isActive ? meta.dotColor : 'rgba(148,163,184,0.35)',
                        flexShrink: 0,
                      }}
                    />
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div
                        style={{
                          fontSize: 12,
                          fontWeight: isActive ? 600 : 500,
                          color: isActive ? '#f1f5f9' : '#cbd5e1',
                          whiteSpace: 'nowrap',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                        }}
                      >
                        {session.title}
                      </div>
                      <div
                        style={{
                          fontSize: 10.5,
                          color: 'var(--text-muted)',
                          marginTop: 1,
                        }}
                      >
                        {formatRelativeDate(session.updated_at || session.created_at)} ·{' '}
                        {statusWord}
                      </div>
                    </div>
                  </button>
                );
              })}

              {sessions.length > 4 && (
                <button
                  type="button"
                  onClick={() => setShowAllSessions((v) => !v)}
                  style={{
                    marginTop: 4,
                    width: '100%',
                    padding: '6px 10px',
                    borderRadius: 8,
                    border: '1px solid var(--border-subtle)',
                    background: 'rgba(15, 23, 42, 0.45)',
                    color: 'var(--text-secondary)',
                    fontSize: 11,
                    display: 'flex',
                    alignItems: 'center',
                    gap: 6,
                    cursor: 'pointer',
                  }}
                >
                  <Plus size={12} />
                  {showAllSessions
                    ? 'Show recent only'
                    : `View all sessions (${sessions.length})`}
                </button>
              )}
            </div>
          )}
        </div>

        {/* AGENT PROFILES */}
        <div>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              padding: '0 6px 2px',
            }}
          >
            <span
              style={{
                fontSize: 9.5,
                fontWeight: 600,
                letterSpacing: '0.11em',
                textTransform: 'uppercase',
                color: 'var(--text-muted)',
              }}
            >
              Agent profiles
            </span>
            <button
              type="button"
              onClick={onOpenProfiles}
              title="Edit agent display profiles"
              style={{
                background: 'transparent',
                border: 'none',
                color: 'var(--text-muted)',
                cursor: 'pointer',
                padding: 2,
                display: 'flex',
              }}
            >
              <Pencil size={11} />
            </button>
          </div>
          <div
            style={{
              fontSize: 10.5,
              color: 'var(--text-muted)',
              padding: '0 6px 9px',
            }}
          >
            Default names · Edit anytime
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 9, padding: '0 4px' }}>
            {AGENT_ORDER.map((role) => {
              const p = profiles[role];
              return (
                <button
                  key={role}
                  type="button"
                  onClick={onOpenProfiles}
                  style={{
                    background: 'transparent',
                    border: 'none',
                    padding: '2px 2px',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 9,
                    cursor: 'pointer',
                    textAlign: 'left',
                  }}
                >
                  <AgentAvatar role={role} profiles={profiles} size={22} />
                  <div style={{ minWidth: 0 }}>
                    <div
                      style={{
                        fontSize: 12,
                        fontWeight: 600,
                        color: '#e2e8f0',
                        lineHeight: 1.2,
                      }}
                    >
                      {p.displayName}
                    </div>
                    <div
                      style={{
                        fontSize: 10.5,
                        color: 'var(--text-muted)',
                        whiteSpace: 'nowrap',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                      }}
                    >
                      {p.title}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Bottom Workspace / User Footer */}
      <div
        style={{
          padding: '10px 12px',
          borderTop: '1px solid var(--border-subtle)',
        }}
      >
        <button
          type="button"
          onClick={onOpenProfiles}
          style={{
            width: '100%',
            padding: '7px 8px',
            borderRadius: 9,
            border: '1px solid transparent',
            background: 'transparent',
            display: 'flex',
            alignItems: 'center',
            gap: 9,
            cursor: 'pointer',
            textAlign: 'left',
          }}
        >
          <div
            style={{
              width: 24,
              height: 24,
              borderRadius: 999,
              background: 'rgba(30, 41, 59, 0.9)',
              border: '1px solid var(--border-subtle)',
              color: '#cbd5e1',
              fontSize: 11,
              fontWeight: 600,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
            }}
          >
            S
          </div>
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: 11.5, fontWeight: 600, color: '#cbd5e1' }}>
              Local workspace
            </div>
            <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>
              Settings & preferences
            </div>
          </div>
        </button>
      </div>
    </aside>
  );
};
