import React, { useEffect, useRef } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Flag,
  HelpCircle,
  Loader2,
  Play,
  RotateCw,
  Sparkles,
  StopCircle,
} from 'lucide-react';
import { DEFAULT_AGENT_PROFILES } from '../config/agents';
import { ActionInFlight, WorkingAgentState } from '../hooks/useSynapseSession';
import { AgentProfile, AgentRole, SessionRead, TurnRead } from '../types/synapse';
import { describeBackendError } from '../utils/errors';
import { formatStepLabel, formatTimestamp } from '../utils/format';
import { AgentAvatar } from './AgentAvatar';
import { FinalSynthesisCard } from './FinalSynthesisCard';
import { TurnBubble } from './TurnBubble';

interface ChatTranscriptProps {
  session: SessionRead | null;
  loadingSession: boolean;
  profiles: Record<AgentRole, AgentProfile>;
  workingAgent: WorkingAgentState | null;
  actionInFlight: ActionInFlight;
  actionError: string | null;
  actionErrorCode: string | null;
  onStartDebate: (sessionId: string) => void;
  onResumeSession: (sessionId: string) => void;
  onConfirmSynthesis: (sessionId: string, confirm: boolean) => void;
  onSelectExample: (title: string, problem: string, constraints: string[]) => void;
  onClearError: () => void;
}

const EXAMPLE_CHALLENGES = [
  {
    title: 'A better weekly study rhythm',
    problem: 'Suggest one simple way for a student to plan a weekly study schedule.',
    constraints: [],
  },
  {
    title: 'Campus Zero-Waste Cafeteria',
    problem:
      'Design a practical 1-semester plan to eliminate single-use plastics in a university cafeteria serving 3,000 meals per day.',
    constraints: ['Budget <= $50,000', 'Launch within 12 weeks'],
  },
  {
    title: 'AI Code Review Rollout',
    problem:
      'Introduce an LLM-assisted code review workflow for a 40-engineer fintech team without slowing deployments.',
    constraints: ['Zero external code retention', '< 10 min PR latency'],
  },
];

function getRoundDivider(
  turn: TurnRead,
  prevTurn: TurnRead | null,
  roundLimit: number
): string | null {
  if (turn.step_name === 'synthesis') {
    if (!prevTurn || prevTurn.step_name !== 'synthesis') {
      return 'Final Synthesis';
    }
    return null;
  }
  if (!prevTurn || prevTurn.round_number !== turn.round_number) {
    if (turn.round_number === 1) return null; // First round sits right under GROUP CHAT header
    return `Appeal Round ${turn.round_number} of ${roundLimit}`;
  }
  return null;
}

export const ChatTranscript: React.FC<ChatTranscriptProps> = ({
  session,
  loadingSession,
  profiles,
  workingAgent,
  actionInFlight,
  actionError,
  actionErrorCode,
  onStartDebate,
  onResumeSession,
  onConfirmSynthesis,
  onSelectExample,
  onClearError,
}) => {
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const turnCount = session?.turns.length ?? 0;
  const status = session?.status ?? '';

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [session?.id, turnCount, status, workingAgent?.role, workingAgent?.stepName]);

  // Empty state: No active session selected
  if (!session) {
    return (
      <div
        style={{
          flex: 1,
          overflowY: 'auto',
          padding: '20px 4px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
        }}
      >
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: 16,
            padding: '12px 0',
          }}
        >
          <div>
            <div
              style={{
                fontSize: 10.5,
                fontWeight: 600,
                letterSpacing: '0.1em',
                textTransform: 'uppercase',
                color: 'var(--text-muted)',
                marginBottom: 8,
              }}
            >
              Debate Room · Ready
            </div>
            <div style={{ fontSize: 13.5, color: '#cbd5e1', lineHeight: 1.55 }}>
              Submit a problem in the composer below to begin a structured debate among
              Strategist, Innovator, Researcher, Critic, and Judge.
            </div>
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
              gap: 10,
            }}
          >
            {EXAMPLE_CHALLENGES.map((ex, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() =>
                  onSelectExample(ex.title, ex.problem, ex.constraints)
                }
                className="glass-panel"
                style={{
                  textAlign: 'left',
                  padding: '11px 13px',
                  borderRadius: 12,
                  cursor: 'pointer',
                  transition: 'border-color 0.15s ease',
                }}
              >
                <div
                  style={{
                    fontSize: 12.5,
                    fontWeight: 600,
                    color: '#e2e8f0',
                    marginBottom: 4,
                  }}
                >
                  {ex.title}
                </div>
                <div
                  style={{
                    fontSize: 11.5,
                    color: 'var(--text-secondary)',
                    lineHeight: 1.45,
                  }}
                >
                  {ex.problem}
                </div>
                {ex.constraints.length > 0 && (
                  <div style={{ marginTop: 7, display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                    {ex.constraints.map((c) => (
                      <span
                        key={c}
                        className="font-mono"
                        style={{
                          fontSize: 9.5,
                          padding: '2px 6px',
                          borderRadius: 999,
                          background: 'rgba(30, 41, 59, 0.7)',
                          color: 'var(--text-secondary)',
                          border: '1px solid var(--border-subtle)',
                        }}
                      >
                        {c}
                      </span>
                    ))}
                  </div>
                )}
              </button>
            ))}
          </div>

          {actionError && (
            <div
              style={{
                padding: '10px 13px',
                borderRadius: 11,
                background: 'rgba(38, 15, 26, 0.78)',
                border: '1px solid rgba(251, 113, 133, 0.3)',
                color: '#fecdd3',
                fontSize: 12,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 10,
              }}
            >
              <span>{actionError}</span>
              <button
                type="button"
                className="btn-ghost"
                onClick={onClearError}
                style={{ padding: '3px 8px', fontSize: 11 }}
              >
                Dismiss
              </button>
            </div>
          )}
        </div>
      </div>
    );
  }

  const orderedTurns = [...session.turns].sort(
    (a, b) => a.sequence_number - b.sequence_number
  );

  const isRunningOrSynthesizing =
    session.status === 'RUNNING' || session.status === 'SYNTHESIZING';
  const busy = actionInFlight !== null;

  const workingProfile =
    workingAgent && workingAgent.role in profiles
      ? profiles[workingAgent.role as AgentRole]
      : DEFAULT_AGENT_PROFILES.strategist;

  const failedInfo =
    session.status === 'FAILED'
      ? describeBackendError(session.error_code, session.error_message)
      : null;

  const httpErrorInfo =
    actionError && session.status !== 'FAILED'
      ? describeBackendError(actionErrorCode, actionError)
      : null;

  return (
    <div
      style={{
        flex: 1,
        overflowY: 'auto',
        padding: '6px 4px 16px',
      }}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 13 }}>
        {loadingSession && orderedTurns.length === 0 && (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              padding: '8px 0',
              color: 'var(--text-muted)',
              fontSize: 12,
            }}
          >
            <Loader2 size={14} className="spin" />
            Syncing transcript...
          </div>
        )}

        {/* Right-aligned User Challenge Message */}
        <div
          className="animate-message-in"
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'flex-end',
            gap: 5,
          }}
        >
          <div
            style={{
              width: '100%',
              maxWidth: 460,
              display: 'flex',
              justifyContent: 'flex-start',
            }}
          >
            <span
              style={{
                fontSize: 10,
                fontWeight: 600,
                letterSpacing: '0.07em',
                color: 'var(--text-muted)',
                textTransform: 'uppercase',
              }}
            >
              YOU · {formatTimestamp(session.created_at) || 'NOW'}
            </span>
          </div>

          <div
            style={{
              width: '100%',
              maxWidth: 460,
              padding: '11px 15px',
              borderRadius: 13,
              background: 'var(--bg-bubble-user)',
              border: '1px solid rgba(99, 132, 224, 0.24)',
              backdropFilter: 'blur(14px)',
            }}
          >
            <div
              style={{
                fontSize: 13,
                color: '#edf2fa',
                lineHeight: 1.5,
                whiteSpace: 'pre-wrap',
              }}
            >
              {session.problem}
            </div>

            {session.active_constraints.length === 0 ? (
              <div
                style={{
                  marginTop: 5,
                  fontSize: 10.5,
                  color: 'var(--text-muted)',
                }}
              >
                No extra constraints
              </div>
            ) : (
              <div
                style={{
                  marginTop: 8,
                  display: 'flex',
                  flexWrap: 'wrap',
                  gap: 5,
                }}
              >
                {session.active_constraints.map((c, idx) => (
                  <span
                    key={idx}
                    className="font-mono"
                    style={{
                      fontSize: 10,
                      padding: '2px 7px',
                      borderRadius: 999,
                      background: 'rgba(9, 15, 29, 0.58)',
                      border: '1px solid rgba(148, 163, 184, 0.22)',
                      color: '#cbd5e1',
                    }}
                  >
                    {c}
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* GROUP CHAT · LIVE MESSAGES label row */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            marginTop: 2,
          }}
        >
          <span
            style={{
              fontSize: 10,
              fontWeight: 600,
              letterSpacing: '0.1em',
              color: 'var(--text-muted)',
              textTransform: 'uppercase',
            }}
          >
            Group Chat
          </span>
          <span
            style={{
              fontSize: 9.5,
              fontWeight: 600,
              letterSpacing: '0.07em',
              padding: '2px 8px',
              borderRadius: 999,
              color: 'var(--text-secondary)',
              background: 'rgba(13, 20, 34, 0.72)',
              border: '1px solid var(--border-subtle)',
              textTransform: 'uppercase',
            }}
          >
            Live Messages
          </span>
        </div>

        {/* Chronological Agent Turns */}
        {orderedTurns.map((turn, idx) => {
          const prevTurn = idx > 0 ? orderedTurns[idx - 1] : null;
          const divider = getRoundDivider(turn, prevTurn, session.round_limit);
          return (
            <React.Fragment key={`${turn.sequence_number}-${turn.status}`}>
              {divider && (
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 10,
                    margin: '4px 0',
                  }}
                >
                  <div
                    style={{
                      flex: 1,
                      height: 1,
                      background: 'var(--border-subtle)',
                    }}
                  />
                  <span
                    style={{
                      fontSize: 10,
                      fontWeight: 600,
                      letterSpacing: '0.08em',
                      textTransform: 'uppercase',
                      color: 'var(--text-muted)',
                    }}
                  >
                    {divider}
                  </span>
                  <div
                    style={{
                      flex: 1,
                      height: 1,
                      background: 'var(--border-subtle)',
                    }}
                  />
                </div>
              )}
              <TurnBubble
                turn={turn}
                allTurns={orderedTurns}
                profiles={profiles}
              />
            </React.Fragment>
          );
        })}

        {/* Live Typing / Working Indicator Bubble */}
        {(workingAgent || isRunningOrSynthesizing) && (
          <div
            className="animate-message-in"
            style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}
          >
            <div style={{ marginTop: 2 }}>
              <AgentAvatar
                role={workingAgent?.role ?? 'strategist'}
                profiles={profiles}
                size={26}
              />
            </div>

            <div
              style={{
                maxWidth: 560,
                width: '100%',
                padding: '10px 14px',
                borderRadius: 13,
                background: 'var(--bg-bubble-agent)',
                border: '1px solid var(--border-subtle)',
                backdropFilter: 'blur(14px)',
              }}
            >
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 10,
                  marginBottom: 6,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                  <span
                    style={{ fontSize: 12.5, fontWeight: 600, color: '#f1f5f9' }}
                  >
                    {workingAgent
                      ? workingProfile.displayName
                      : session.status === 'SYNTHESIZING'
                        ? 'SYNAPSE'
                        : 'Agent'}
                  </span>
                  <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                    is typing...
                  </span>
                </div>

                <span
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 5,
                    fontSize: 9.5,
                    fontWeight: 600,
                    letterSpacing: '0.07em',
                    padding: '2px 8px',
                    borderRadius: 999,
                    color: '#fbbf24',
                    background: 'rgba(245, 158, 11, 0.14)',
                    border: '1px solid rgba(251, 191, 36, 0.28)',
                    textTransform: 'uppercase',
                  }}
                >
                  <span
                    className="live-dot-pulse"
                    style={{
                      width: 5,
                      height: 5,
                      borderRadius: 999,
                      background: '#f59e0b',
                    }}
                  />
                  Working
                </span>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
                  <span
                    className="typing-dot"
                    style={{ background: 'var(--text-secondary)' }}
                  />
                  <span
                    className="typing-dot"
                    style={{ background: 'var(--text-secondary)' }}
                  />
                  <span
                    className="typing-dot"
                    style={{ background: 'var(--text-secondary)' }}
                  />
                </div>
                <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                  {workingAgent
                    ? `Working on ${formatStepLabel(workingAgent.stepName).toLowerCase()} (Round ${workingAgent.roundNumber ?? session.current_round})`
                    : session.status === 'SYNTHESIZING'
                      ? 'Synthesizing final recommendation across all roles'
                      : 'Preparing next agent contribution'}
                </span>
              </div>
            </div>
          </div>
        )}

        {/* READY Action Card */}
        {session.status === 'READY' && (
          <div
            className="glass-panel animate-message-in"
            style={{
              maxWidth: 560,
              padding: '12px 14px',
              borderRadius: 13,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 12,
              flexWrap: 'wrap',
            }}
          >
            <div>
              <div style={{ fontSize: 12.5, fontWeight: 600, color: '#f1f5f9' }}>
                Session ready to convene
              </div>
              <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 2 }}>
                Start the debate rounds across all 5 agents.
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                type="button"
                className="btn-ghost"
                disabled={busy}
                onClick={() => onConfirmSynthesis(session.id, false)}
              >
                <StopCircle size={13} />
                End early
              </button>
              <button
                type="button"
                className="btn-primary"
                disabled={busy}
                onClick={() => onStartDebate(session.id)}
              >
                <Play size={13} />
                Start debate
              </button>
            </div>
          </div>
        )}

        {/* AWAITING_CONFIRMATION Card */}
        {session.status === 'AWAITING_CONFIRMATION' && (
          <div
            className="glass-panel animate-message-in"
            style={{
              maxWidth: 560,
              padding: '13px 15px',
              borderRadius: 13,
              border: '1px solid rgba(251, 191, 36, 0.3)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 12,
              flexWrap: 'wrap',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: 9, flex: 1 }}>
              <HelpCircle
                size={16}
                color="#fbbf24"
                style={{ flexShrink: 0, marginTop: 1 }}
              />
              <div>
                <div style={{ fontSize: 12.5, fontWeight: 600, color: '#fef3c7' }}>
                  {session.confirmation_question || 'Ready for final synthesis?'}
                </div>
                <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', marginTop: 2 }}>
                  Confirm to synthesize the final recommendation, or end early.
                </div>
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                type="button"
                className="btn-ghost"
                disabled={busy}
                onClick={() => onConfirmSynthesis(session.id, false)}
              >
                <StopCircle size={13} />
                End early
              </button>
              <button
                type="button"
                className="btn-primary"
                disabled={busy}
                onClick={() => onConfirmSynthesis(session.id, true)}
              >
                <Sparkles size={13} />
                Confirm synthesis
              </button>
            </div>
          </div>
        )}

        {/* FAILED / Resumable Card */}
        {session.status === 'FAILED' && failedInfo && (
          <div
            className="glass-panel animate-message-in"
            style={{
              maxWidth: 580,
              padding: '13px 15px',
              borderRadius: 13,
              border: failedInfo.isRateLimitOrBudget
                ? '1px solid rgba(251, 191, 36, 0.34)'
                : '1px solid rgba(251, 113, 133, 0.34)',
              background: 'rgba(30, 16, 26, 0.72)',
            }}
          >
            <div
              style={{
                display: 'flex',
                alignItems: 'flex-start',
                justifyContent: 'space-between',
                gap: 12,
                flexWrap: 'wrap',
              }}
            >
              <div style={{ display: 'flex', gap: 9, flex: 1, minWidth: 220 }}>
                <AlertTriangle
                  size={16}
                  color={failedInfo.isRateLimitOrBudget ? '#fbbf24' : '#fda4af'}
                  style={{ flexShrink: 0, marginTop: 2 }}
                />
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
                    <span style={{ fontSize: 12.5, fontWeight: 600, color: '#fff1f2' }}>
                      {failedInfo.title}
                    </span>
                    {session.error_code && (
                      <span
                        className="font-mono"
                        style={{
                          fontSize: 10,
                          padding: '1px 6px',
                          borderRadius: 999,
                          background: 'rgba(9, 13, 27, 0.65)',
                          color: '#fda4af',
                        }}
                      >
                        {session.error_code}
                      </span>
                    )}
                  </div>
                  <div style={{ fontSize: 11.5, color: '#e2e8f0', marginTop: 3 }}>
                    {failedInfo.explanation}
                  </div>
                  <div style={{ fontSize: 11, color: 'var(--text-secondary)', marginTop: 3 }}>
                    {failedInfo.guidance}
                  </div>
                </div>
              </div>

              <div style={{ display: 'flex', gap: 8 }}>
                <button
                  type="button"
                  className="btn-ghost"
                  disabled={busy}
                  onClick={() => onConfirmSynthesis(session.id, false)}
                >
                  <StopCircle size={13} />
                  End early
                </button>
                <button
                  type="button"
                  className="btn-primary"
                  disabled={busy}
                  onClick={() => onResumeSession(session.id)}
                >
                  <RotateCw size={13} />
                  Resume
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Transient HTTP Action Error */}
        {httpErrorInfo && (
          <div
            className="animate-message-in"
            style={{
              maxWidth: 560,
              padding: '10px 13px',
              borderRadius: 11,
              background: 'rgba(38, 15, 26, 0.75)',
              border: '1px solid rgba(251, 113, 133, 0.3)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 10,
              fontSize: 12,
              color: '#fecdd3',
            }}
          >
            <span>
              <strong>{httpErrorInfo.title}:</strong> {httpErrorInfo.explanation}
            </span>
            <button
              type="button"
              className="btn-ghost"
              onClick={onClearError}
              style={{ padding: '3px 8px', fontSize: 11 }}
            >
              Dismiss
            </button>
          </div>
        )}

        {/* ENDED_EARLY Banner */}
        {session.status === 'ENDED_EARLY' && (
          <div
            className="glass-panel animate-message-in"
            style={{
              maxWidth: 560,
              padding: '10px 14px',
              borderRadius: 12,
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              fontSize: 12,
              color: 'var(--text-secondary)',
            }}
          >
            <Flag size={14} color="#64748b" />
            <span>
              Session ended early without synthesis. Completed contributions are preserved.
            </span>
          </div>
        )}

        {/* COMPLETED Final Synthesis */}
        {session.status === 'COMPLETED' && session.final_synthesis && (
          <FinalSynthesisCard
            synthesis={session.final_synthesis}
            profiles={profiles}
          />
        )}

        {session.status === 'COMPLETED' && !session.final_synthesis && (
          <div
            className="glass-panel"
            style={{
              maxWidth: 560,
              padding: '10px 14px',
              borderRadius: 12,
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              color: '#6ee7b7',
              fontSize: 12,
            }}
          >
            <CheckCircle2 size={14} />
            Session completed.
          </div>
        )}

        <div ref={bottomRef} />
      </div>
    </div>
  );
};
