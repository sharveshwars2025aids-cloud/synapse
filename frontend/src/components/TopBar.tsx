import React from 'react';
import { Menu, Users, WifiOff } from 'lucide-react';
import { WsConnectionState, WorkingAgentState } from '../hooks/useSynapseSession';
import { SessionRead } from '../types/synapse';
import { getStatusMeta } from './Sidebar';

interface TopBarProps {
  activeSession: SessionRead | null;
  backendOnline: boolean | null;
  wsState: WsConnectionState;
  workingAgent: WorkingAgentState | null;
  onOpenMobileSidebar: () => void;
  onOpenMobileLineup: () => void;
  onRetryConnection: () => void;
}

function computeProgressPercent(session: SessionRead | null): number {
  if (!session) return 0;
  if (session.status === 'COMPLETED') return 100;
  const completedTurns = session.turns.filter((t) => t.status === 'COMPLETED').length;
  if (session.status === 'AWAITING_CONFIRMATION') return 82;
  if (session.status === 'SYNTHESIZING') {
    const synTurns = session.turns.filter(
      (t) => t.step_name === 'synthesis' && t.status === 'COMPLETED'
    ).length;
    return Math.min(98, 82 + Math.round((synTurns / 5) * 16));
  }
  const roundFraction =
    session.round_limit > 0
      ? Math.min(1, (session.current_round - 1) / session.round_limit)
      : 0;
  const stepFraction = Math.min(0.8, completedTurns * 0.08 + roundFraction * 0.35);
  return Math.max(session.status === 'RUNNING' ? 14 : 0, Math.round(stepFraction * 100));
}

export const TopBar: React.FC<TopBarProps> = ({
  activeSession,
  backendOnline,
  wsState,
  workingAgent,
  onOpenMobileSidebar,
  onOpenMobileLineup,
  onRetryConnection,
}) => {
  const statusMeta = activeSession
    ? getStatusMeta(activeSession.status)
    : getStatusMeta('READY');

  const progressPct = computeProgressPercent(activeSession);

  return (
    <header
      style={{
        padding: '14px 24px 12px',
        display: 'flex',
        flexDirection: 'column',
        gap: 10,
      }}
      className="topbar-wrap"
    >
      {/* Breadcrumb & Status Pills Row */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 12,
          flexWrap: 'wrap',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
          <button
            type="button"
            className="btn-ghost mobile-only-btn"
            onClick={onOpenMobileSidebar}
            aria-label="Open workspace sidebar"
            style={{ padding: 5 }}
          >
            <Menu size={15} />
          </button>

          <div
            style={{
              fontSize: 11.5,
              color: 'var(--text-muted)',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
            }}
          >
            <span>Workspace</span>
            <span style={{ margin: '0 6px' }}>/</span>
            <span style={{ color: '#cbd5e1', fontWeight: 500 }}>
              {activeSession ? activeSession.title : 'Debate room'}
            </span>
          </div>
        </div>

        {/* Right status pills */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          {backendOnline === false && (
            <button
              type="button"
              className="btn-danger-soft"
              onClick={onRetryConnection}
              style={{ padding: '4px 10px', fontSize: 11 }}
            >
              <WifiOff size={12} />
              Backend offline · Retry
            </button>
          )}

          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '4px 11px',
              borderRadius: 999,
              fontSize: 10.5,
              fontWeight: 600,
              letterSpacing: '0.07em',
              color: statusMeta.color,
              background: statusMeta.bg,
              border: `1px solid ${statusMeta.border}`,
            }}
          >
            <span
              className={
                activeSession?.status === 'RUNNING' ||
                activeSession?.status === 'SYNTHESIZING'
                  ? 'live-dot-pulse'
                  : ''
              }
              style={{
                width: 6,
                height: 6,
                borderRadius: 999,
                background: statusMeta.dotColor,
              }}
            />
            {activeSession ? statusMeta.label : 'READY TO DEBATE'}
          </div>

          <div
            className="font-mono"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '4px 11px',
              borderRadius: 999,
              fontSize: 10.5,
              fontWeight: 500,
              color: '#cbd5e1',
              background: 'rgba(13, 20, 34, 0.78)',
              border: '1px solid var(--border-subtle)',
            }}
          >
            <span>ROUND {activeSession ? activeSession.current_round : 1}</span>
            <span style={{ color: 'var(--text-muted)' }}>
              of {activeSession ? activeSession.round_limit : 3}
            </span>
          </div>

          <button
            type="button"
            className="btn-ghost lineup-toggle-btn"
            onClick={onOpenMobileLineup}
            style={{ padding: '4px 9px', fontSize: 11 }}
          >
            <Users size={12} />
            Lineup
          </button>
        </div>
      </div>

      {/* Session Title + Round Progress Bar Row */}
      <div
        style={{
          display: 'flex',
          alignItems: 'flex-end',
          justifyContent: 'space-between',
          gap: 20,
          flexWrap: 'wrap',
        }}
      >
        <div style={{ minWidth: 0, flex: 1 }}>
          <h1
            className="font-display"
            style={{
              margin: 0,
              fontSize: 22,
              fontWeight: 600,
              letterSpacing: '-0.015em',
              color: '#f1f5f9',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
            }}
          >
            {activeSession ? activeSession.title : 'Start a multi-agent debate'}
          </h1>
          <div
            style={{
              marginTop: 3,
              fontSize: 12,
              color: 'var(--text-muted)',
              display: 'flex',
              alignItems: 'center',
              gap: 8,
            }}
          >
            <span>Five perspectives, one evolving conversation.</span>
            {activeSession && wsState === 'reconnecting' && (
              <span style={{ color: '#fbbf24' }}>· Reconnecting stream...</span>
            )}
          </div>
        </div>

        {/* Round Progress pill aligned with right-side Lineup width */}
        <div
          className="glass-panel round-progress-pill"
          style={{
            width: 268,
            padding: '9px 12px',
            borderRadius: 11,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 10,
            flexShrink: 0,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
            <span
              className={workingAgent ? 'live-dot-pulse' : ''}
              style={{
                width: 6,
                height: 6,
                borderRadius: 999,
                background:
                  activeSession?.status === 'FAILED'
                    ? '#fb7185'
                    : activeSession?.status === 'COMPLETED'
                      ? '#34d399'
                      : '#60a5fa',
              }}
            />
            <span style={{ fontSize: 11.5, color: '#cbd5e1', fontWeight: 500 }}>
              Round progress
            </span>
          </div>

          <div
            style={{
              flex: 1,
              maxWidth: 96,
              height: 4,
              borderRadius: 999,
              background: 'rgba(148, 163, 184, 0.16)',
              overflow: 'hidden',
            }}
          >
            <div
              style={{
                width: `${progressPct}%`,
                height: '100%',
                borderRadius: 999,
                background:
                  activeSession?.status === 'FAILED'
                    ? '#fb7185'
                    : activeSession?.status === 'COMPLETED'
                      ? '#34d399'
                      : 'linear-gradient(90deg, #38bdf8, #6366f1)',
                transition: 'width 0.35s ease',
              }}
            />
          </div>
        </div>
      </div>

      <style>{`
        @media (min-width: 901px) {
          .mobile-only-btn {
            display: none !important;
          }
        }
        @media (min-width: 1121px) {
          .lineup-toggle-btn {
            display: none !important;
          }
        }
        @media (max-width: 1120px) {
          .topbar-wrap {
            padding: 12px 16px 10px !important;
          }
          .round-progress-pill {
            width: auto !important;
            min-width: 210px;
          }
        }
      `}</style>
    </header>
  );
};
