import React, { useState } from 'react';
import {
  AlertCircle,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Plus,
  ShieldAlert,
} from 'lucide-react';
import { DEFAULT_AGENT_PROFILES } from '../config/agents';
import {
  AgentProfile,
  AgentRole,
  AppealOutput,
  CritiqueOutput,
  JudgeOutput,
  ProposalOutput,
  ResearchOutput,
  SynthesisContribution,
  TurnRead,
} from '../types/synapse';
import { describeBackendError } from '../utils/errors';
import { formatStepLabel, formatTimestamp } from '../utils/format';
import { AgentAvatar } from './AgentAvatar';

interface TurnBubbleProps {
  turn: TurnRead;
  allTurns: TurnRead[];
  profiles: Record<AgentRole, AgentProfile>;
}

function getProfile(
  role: string,
  profiles: Record<AgentRole, AgentProfile>
): AgentProfile {
  if (role in profiles) {
    return profiles[role as AgentRole];
  }
  return DEFAULT_AGENT_PROFILES.strategist;
}

function asProposal(payload: Record<string, unknown> | null): ProposalOutput | null {
  if (!payload || typeof payload.title !== 'string' || typeof payload.summary !== 'string') {
    return null;
  }
  return payload as unknown as ProposalOutput;
}

function asAppeal(payload: Record<string, unknown> | null): AppealOutput | null {
  if (!payload || !payload.revised_proposal || !Array.isArray(payload.rebuttals)) {
    return null;
  }
  return payload as unknown as AppealOutput;
}

function asResearch(payload: Record<string, unknown> | null): ResearchOutput | null {
  if (!payload || typeof payload.search_status !== 'string') {
    return null;
  }
  return payload as unknown as ResearchOutput;
}

function asCritique(payload: Record<string, unknown> | null): CritiqueOutput | null {
  if (!payload || !Array.isArray(payload.issues)) {
    return null;
  }
  return payload as unknown as CritiqueOutput;
}

function asJudge(payload: Record<string, unknown> | null): JudgeOutput | null {
  if (!payload || !Array.isArray(payload.decisions)) {
    return null;
  }
  return payload as unknown as JudgeOutput;
}

function asSynthesis(
  payload: Record<string, unknown> | null
): SynthesisContribution | null {
  if (!payload || typeof payload.recommendation !== 'string') {
    return null;
  }
  return payload as unknown as SynthesisContribution;
}

const SEVERITY_STYLE: Record<string, { color: string; bg: string; border: string }> = {
  blocking: {
    color: '#fda4af',
    bg: 'rgba(244, 63, 94, 0.12)',
    border: 'rgba(251, 113, 133, 0.3)',
  },
  major: {
    color: '#fbbf24',
    bg: 'rgba(245, 158, 11, 0.12)',
    border: 'rgba(251, 191, 36, 0.3)',
  },
  minor: {
    color: '#cbd5e1',
    bg: 'rgba(148, 163, 184, 0.1)',
    border: 'rgba(148, 163, 184, 0.22)',
  },
};

const OUTCOME_STYLE: Record<
  string,
  { color: string; bg: string; border: string; label: string }
> = {
  accept: {
    color: '#6ee7b7',
    bg: 'rgba(16, 185, 129, 0.12)',
    border: 'rgba(52, 211, 153, 0.3)',
    label: 'Accept',
  },
  revise: {
    color: '#fbbf24',
    bg: 'rgba(245, 158, 11, 0.12)',
    border: 'rgba(251, 191, 36, 0.3)',
    label: 'Revise',
  },
  reject: {
    color: '#fda4af',
    bg: 'rgba(244, 63, 94, 0.12)',
    border: 'rgba(251, 113, 133, 0.3)',
    label: 'Reject',
  },
};

export const TurnBubble: React.FC<TurnBubbleProps> = ({
  turn,
  allTurns,
  profiles,
}) => {
  const [expanded, setExpanded] = useState(false);
  const profile = getProfile(turn.agent_role, profiles);

  const proposal = turn.step_name === 'proposal' ? asProposal(turn.payload) : null;
  const appeal = turn.step_name === 'appeal' ? asAppeal(turn.payload) : null;
  const research = turn.step_name === 'research' ? asResearch(turn.payload) : null;
  const critique = turn.step_name === 'critique' ? asCritique(turn.payload) : null;
  const judge = turn.step_name === 'judge' ? asJudge(turn.payload) : null;
  const synthesis =
    turn.step_name === 'synthesis' ? asSynthesis(turn.payload) : null;

  const isPracticalPlan =
    turn.agent_role === 'strategist' && turn.step_name === 'proposal';
  const isAlternativeIdea =
    turn.agent_role === 'innovator' &&
    (turn.step_name === 'proposal' || turn.step_name === 'appeal');
  const hasEvidenceAttached = Boolean(
    (research && research.findings.length > 0) ||
      (appeal && appeal.rebuttals.some((r) => r.source_urls.length > 0))
  );

  // Subtle step descriptor in header line ("9:42 · practical plan")
  const getStepSubtitle = (): string => {
    const strat = profiles.strategist.displayName;
    if (turn.step_name === 'proposal' && turn.agent_role === 'strategist') {
      return 'practical plan';
    }
    if (turn.step_name === 'proposal' && turn.agent_role === 'innovator') {
      return `replying to ${strat}`;
    }
    if (turn.step_name === 'research') {
      return 'evidence check';
    }
    if (turn.step_name === 'critique') {
      return 'critical review';
    }
    if (turn.step_name === 'appeal') {
      return 'appeal revision';
    }
    if (turn.step_name === 'judge') {
      return 'round decision';
    }
    if (turn.step_name === 'synthesis') {
      return 'final synthesis';
    }
    return formatStepLabel(turn.step_name).toLowerCase();
  };

  // Optional compact quoted reference from earlier turn when backend context links them
  const getReferenceQuote = (): string | null => {
    if (turn.status === 'FAILED') return null;

    if (turn.step_name === 'proposal' && turn.agent_role === 'innovator') {
      const stratTurn = allTurns.find(
        (t) =>
          t.round_number === turn.round_number &&
          t.step_name === 'proposal' &&
          t.agent_role === 'strategist' &&
          t.status === 'COMPLETED'
      );
      const stratProp = stratTurn ? asProposal(stratTurn.payload) : null;
      if (stratProp) {
        return `"${stratProp.title}" — ${profiles.strategist.displayName}`;
      }
      return `Contrasting ${profiles.strategist.displayName}'s proposal`;
    }

    if (turn.step_name === 'appeal' && appeal && appeal.rebuttals.length > 0) {
      const ids = appeal.rebuttals
        .map((r) => r.target_issue_id)
        .filter(Boolean)
        .slice(0, 4);
      if (ids.length > 0) {
        return `Addressing ${profiles.critic.displayName} (${ids.join(', ')})`;
      }
    }

    if (turn.step_name === 'judge' && judge) {
      const blocking = judge.decisions.flatMap((d) => d.blocking_issue_ids);
      if (blocking.length > 0) {
        return `Evaluating proposals · blocking issues: ${blocking.join(', ')}`;
      }
    }

    return null;
  };

  const referenceQuote = getReferenceQuote();
  const timeText = formatTimestamp(turn.created_at);

  if (turn.status === 'FAILED') {
    const info = describeBackendError(turn.error_code, turn.content);
    return (
      <div
        className="animate-message-in"
        style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}
      >
        <AgentAvatar role={turn.agent_role} profiles={profiles} size={26} />
        <div
          style={{
            maxWidth: 560,
            width: '100%',
            padding: '10px 14px',
            borderRadius: 13,
            background: 'rgba(38, 15, 26, 0.72)',
            border: '1px solid rgba(251, 113, 133, 0.3)',
            backdropFilter: 'blur(12px)',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 8,
              marginBottom: 4,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <AlertCircle size={13} color="#fda4af" />
              <span style={{ fontSize: 12, fontWeight: 600, color: '#fecdd3' }}>
                {profile.displayName} · {info.title}
              </span>
            </div>
            {timeText && (
              <span className="font-mono" style={{ fontSize: 10, color: '#fda4af99' }}>
                {timeText}
              </span>
            )}
          </div>
          <div style={{ fontSize: 12, color: '#fecdd3', lineHeight: 1.45 }}>
            {info.explanation}
          </div>
        </div>
      </div>
    );
  }

  const hasExpandableDetails = Boolean(
    (proposal &&
      (proposal.steps.length > 0 ||
        proposal.assumptions.length > 0 ||
        proposal.risks.length > 0 ||
        proposal.claims_to_research.length > 0)) ||
      (appeal &&
        (appeal.rebuttals.length > 0 || appeal.revised_proposal.steps.length > 0)) ||
      (research &&
        (research.findings.length > 0 ||
          research.unsupported_claims.length > 0 ||
          research.knowledge_gaps.length > 0)) ||
      (critique && critique.issues.length > 0) ||
      (judge && judge.decisions.length > 0) ||
      (synthesis &&
        (synthesis.supporting_points.length > 0 ||
          synthesis.caveats.length > 0 ||
          synthesis.unresolved_disagreements.length > 0))
  );

  // Primary concise conversational message
  const getPrimaryText = (): string => {
    if (proposal) return proposal.summary;
    if (appeal) return appeal.revised_proposal.summary;
    if (research) {
      const fCount = research.findings.length;
      const uCount = research.unsupported_claims.length;
      if (fCount > 0) {
        return `Verified ${fCount} finding${fCount === 1 ? '' : 's'} with attached sources${uCount > 0 ? ` and flagged ${uCount} unverified claim${uCount === 1 ? '' : 's'}` : ''}. ${research.search_status_note}`;
      }
      return `${research.search_status_note}${uCount > 0 ? ` Flagged ${uCount} claim${uCount === 1 ? '' : 's'} requiring external verification.` : ''}`;
    }
    if (critique) {
      return (
        critique.overall_notes ||
        `Raised ${critique.issues.length} issue${critique.issues.length === 1 ? '' : 's'} across the proposals.`
      );
    }
    if (judge) return judge.rationale;
    if (synthesis) return `${synthesis.recommendation} — ${synthesis.rationale}`;
    return turn.content;
  };

  return (
    <div
      className="animate-message-in"
      style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}
    >
      <div style={{ marginTop: 2 }}>
        <AgentAvatar role={turn.agent_role} profiles={profiles} size={26} />
      </div>

      {/* Compact left-aligned translucent bubble */}
      <div
        style={{
          maxWidth: 560,
          width: 'fit-content',
          minWidth: 260,
          padding: '10px 14px',
          borderRadius: 13,
          background: 'var(--bg-bubble-agent)',
          backdropFilter: 'blur(14px)',
          WebkitBackdropFilter: 'blur(14px)',
          border: '1px solid var(--border-subtle)',
        }}
      >
        {/* Header Row */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 12,
            marginBottom: 6,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
            <span
              style={{
                fontSize: 12.5,
                fontWeight: 600,
                color: '#f1f5f9',
              }}
            >
              {profile.displayName}
            </span>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
              {timeText ? `${timeText} · ` : ''}
              {getStepSubtitle()}
            </span>
          </div>

          {isAlternativeIdea && (
            <span
              style={{
                fontSize: 9.5,
                fontWeight: 600,
                letterSpacing: '0.07em',
                padding: '2px 8px',
                borderRadius: 999,
                color: '#c4b5fd',
                background: 'rgba(139, 92, 246, 0.16)',
                border: '1px solid rgba(167, 139, 250, 0.28)',
                textTransform: 'uppercase',
                whiteSpace: 'nowrap',
              }}
            >
              Alternative idea
            </span>
          )}
        </div>

        {/* Optional subtle reference quote strip */}
        {referenceQuote && (
          <div
            style={{
              borderLeft: '2px solid rgba(148, 163, 184, 0.35)',
              paddingLeft: 8,
              marginBottom: 7,
              fontSize: 11.5,
              color: 'var(--text-muted)',
              lineHeight: 1.35,
            }}
          >
            {referenceQuote}
          </div>
        )}

        {/* Proposal / Appeal Title if helpful */}
        {(proposal || appeal) && (
          <div
            style={{
              fontSize: 12.5,
              fontWeight: 600,
              color: '#e2e8f0',
              marginBottom: 4,
            }}
          >
            {proposal ? proposal.title : `Revised: ${appeal?.revised_proposal.title}`}
          </div>
        )}

        {/* Main conversational text */}
        <div
          style={{
            fontSize: 12.5,
            color: '#cbd5e1',
            lineHeight: 1.52,
          }}
        >
          {getPrimaryText()}
        </div>

        {/* Compact inline Critique / Judge summary badges (subtle, scannable) */}
        {critique && critique.issues.length > 0 && !expanded && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, marginTop: 7 }}>
            {critique.issues.map((issue) => {
              const sev = SEVERITY_STYLE[issue.severity] ?? SEVERITY_STYLE.minor;
              const target = getProfile(issue.target_proposal, profiles).displayName;
              return (
                <span
                  key={issue.issue_id}
                  className="font-mono"
                  style={{
                    fontSize: 10,
                    padding: '2px 7px',
                    borderRadius: 999,
                    color: sev.color,
                    background: sev.bg,
                    border: `1px solid ${sev.border}`,
                  }}
                >
                  {issue.issue_id} · {issue.severity} @{target}
                </span>
              );
            })}
          </div>
        )}

        {judge && judge.decisions.length > 0 && !expanded && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, marginTop: 7 }}>
            {judge.decisions.map((d) => {
              const out = OUTCOME_STYLE[d.outcome] ?? OUTCOME_STYLE.revise;
              const target = getProfile(d.target_proposal, profiles).displayName;
              return (
                <span
                  key={d.target_proposal}
                  style={{
                    fontSize: 10.5,
                    fontWeight: 500,
                    padding: '2px 8px',
                    borderRadius: 999,
                    color: out.color,
                    background: out.bg,
                    border: `1px solid ${out.border}`,
                  }}
                >
                  {target}: {out.label}
                </span>
              );
            })}
            <span
              style={{
                fontSize: 10.5,
                padding: '2px 8px',
                borderRadius: 999,
                color: judge.recommend_appeal ? '#fbbf24' : '#6ee7b7',
                background: 'rgba(15, 23, 42, 0.55)',
                border: '1px solid var(--border-subtle)',
              }}
            >
              {judge.recommend_appeal ? 'Appeal recommended' : 'Debate concluded'}
            </span>
          </div>
        )}

        {/* Bottom indicator pills & Details toggle */}
        {(isPracticalPlan || hasEvidenceAttached || hasExpandableDetails) && (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 10,
              marginTop: 8,
              flexWrap: 'wrap',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
              {isPracticalPlan && (
                <span
                  style={{
                    fontSize: 9.5,
                    fontWeight: 600,
                    letterSpacing: '0.07em',
                    padding: '2px 8px',
                    borderRadius: 999,
                    color: '#5eead4',
                    background: 'rgba(20, 184, 166, 0.14)',
                    border: '1px solid rgba(45, 212, 191, 0.28)',
                    textTransform: 'uppercase',
                  }}
                >
                  Practical plan
                </span>
              )}

              {hasEvidenceAttached && (
                <span
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 4,
                    fontSize: 9.5,
                    fontWeight: 600,
                    letterSpacing: '0.07em',
                    padding: '2px 8px',
                    borderRadius: 999,
                    color: '#6ee7b7',
                    background: 'rgba(16, 185, 129, 0.14)',
                    border: '1px solid rgba(52, 211, 153, 0.28)',
                    textTransform: 'uppercase',
                  }}
                >
                  <Plus size={10} />
                  Evidence attached
                </span>
              )}
            </div>

            {hasExpandableDetails && (
              <button
                type="button"
                onClick={() => setExpanded((v) => !v)}
                style={{
                  background: 'transparent',
                  border: 'none',
                  padding: 0,
                  color: 'var(--text-muted)',
                  fontSize: 11,
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 3,
                  cursor: 'pointer',
                  marginLeft: 'auto',
                }}
              >
                {expanded ? 'Hide details' : 'Details'}
                {expanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
              </button>
            )}
          </div>
        )}

        {/* Expandable structured details */}
        {expanded && (
          <div
            style={{
              marginTop: 9,
              paddingTop: 9,
              borderTop: '1px solid var(--border-subtle)',
              display: 'flex',
              flexDirection: 'column',
              gap: 8,
              fontSize: 11.5,
              color: 'var(--text-secondary)',
            }}
          >
            {proposal && (
              <>
                {proposal.steps.length > 0 && (
                  <div>
                    <div style={{ color: '#e2e8f0', fontWeight: 600, marginBottom: 3 }}>
                      Steps
                    </div>
                    <ol style={{ margin: 0, paddingLeft: 16, lineHeight: 1.45 }}>
                      {proposal.steps.map((s, i) => (
                        <li key={i}>{s}</li>
                      ))}
                    </ol>
                  </div>
                )}
                {proposal.assumptions.length > 0 && (
                  <div>
                    <div style={{ color: '#e2e8f0', fontWeight: 600, marginBottom: 3 }}>
                      Assumptions
                    </div>
                    <ul style={{ margin: 0, paddingLeft: 16, lineHeight: 1.45 }}>
                      {proposal.assumptions.map((a, i) => (
                        <li key={i}>{a}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {proposal.risks.length > 0 && (
                  <div>
                    <div style={{ color: '#e2e8f0', fontWeight: 600, marginBottom: 3 }}>
                      Risks
                    </div>
                    <ul style={{ margin: 0, paddingLeft: 16, lineHeight: 1.45 }}>
                      {proposal.risks.map((r, i) => (
                        <li key={i}>{r}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}

            {appeal && (
              <>
                {appeal.rebuttals.length > 0 && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                    <div style={{ color: '#e2e8f0', fontWeight: 600 }}>Rebuttals</div>
                    {appeal.rebuttals.map((r, i) => (
                      <div
                        key={i}
                        style={{
                          padding: '6px 8px',
                          borderRadius: 7,
                          background: 'rgba(7, 12, 23, 0.6)',
                          border: '1px solid var(--border-subtle)',
                        }}
                      >
                        <span
                          className="font-mono"
                          style={{ color: profile.accentHex, marginRight: 6 }}
                        >
                          [{r.target_issue_id}]
                        </span>
                        {r.change_or_evidence}
                        {r.source_urls.length > 0 && (
                          <div style={{ marginTop: 4, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                            {r.source_urls.map((u, ui) => (
                              <a
                                key={ui}
                                href={u}
                                target="_blank"
                                rel="noreferrer"
                                style={{
                                  color: '#5eead4',
                                  display: 'inline-flex',
                                  alignItems: 'center',
                                  gap: 3,
                                  textDecoration: 'none',
                                }}
                              >
                                <ExternalLink size={10} />
                                Source {ui + 1}
                              </a>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
                {appeal.revised_proposal.steps.length > 0 && (
                  <div>
                    <div style={{ color: '#e2e8f0', fontWeight: 600, marginBottom: 3 }}>
                      Revised Steps
                    </div>
                    <ol style={{ margin: 0, paddingLeft: 16, lineHeight: 1.45 }}>
                      {appeal.revised_proposal.steps.map((s, i) => (
                        <li key={i}>{s}</li>
                      ))}
                    </ol>
                  </div>
                )}
              </>
            )}

            {research && (
              <>
                {research.findings.length > 0 && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                    <div style={{ color: '#6ee7b7', fontWeight: 600 }}>
                      Verified Findings
                    </div>
                    {research.findings.map((f, i) => (
                      <div
                        key={i}
                        style={{
                          padding: '6px 8px',
                          borderRadius: 7,
                          background: 'rgba(7, 12, 23, 0.6)',
                          border: '1px solid rgba(52, 211, 153, 0.2)',
                        }}
                      >
                        <div style={{ color: '#e2e8f0', fontWeight: 500 }}>{f.claim}</div>
                        <div style={{ marginTop: 2 }}>"{f.source_excerpt}"</div>
                        <a
                          href={f.source_url}
                          target="_blank"
                          rel="noreferrer"
                          style={{
                            marginTop: 3,
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: 4,
                            color: '#5eead4',
                            textDecoration: 'none',
                          }}
                        >
                          <ExternalLink size={10} />
                          {f.source_title || f.source_url}
                        </a>
                      </div>
                    ))}
                  </div>
                )}
                {research.unsupported_claims.length > 0 && (
                  <div>
                    <div style={{ color: '#fbbf24', fontWeight: 600, marginBottom: 3 }}>
                      Unverified Claims
                    </div>
                    <ul style={{ margin: 0, paddingLeft: 16, lineHeight: 1.45 }}>
                      {research.unsupported_claims.map((c, i) => (
                        <li key={i}>{c}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {research.knowledge_gaps.length > 0 && (
                  <div>
                    <div style={{ color: '#e2e8f0', fontWeight: 600, marginBottom: 3 }}>
                      Knowledge Gaps
                    </div>
                    <ul style={{ margin: 0, paddingLeft: 16, lineHeight: 1.45 }}>
                      {research.knowledge_gaps.map((g, i) => (
                        <li key={i}>{g}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}

            {critique && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {critique.issues.map((issue) => {
                  const sev = SEVERITY_STYLE[issue.severity] ?? SEVERITY_STYLE.minor;
                  const target = getProfile(issue.target_proposal, profiles).displayName;
                  return (
                    <div
                      key={issue.issue_id}
                      style={{
                        padding: '6px 8px',
                        borderRadius: 7,
                        background: 'rgba(7, 12, 23, 0.6)',
                        border: '1px solid var(--border-subtle)',
                      }}
                    >
                      <div style={{ display: 'flex', gap: 6, alignItems: 'center', marginBottom: 3 }}>
                        <span className="font-mono" style={{ color: sev.color, fontWeight: 600 }}>
                          {issue.issue_id} ({issue.severity})
                        </span>
                        <span style={{ color: '#e2e8f0' }}>@{target}</span>
                      </div>
                      <div style={{ color: '#e2e8f0' }}>{issue.objection}</div>
                      <div style={{ marginTop: 2 }}>
                        <strong>Requested:</strong> {issue.requested_revision}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {judge && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {judge.decisions.map((d) => {
                  const target = getProfile(d.target_proposal, profiles);
                  const out = OUTCOME_STYLE[d.outcome] ?? OUTCOME_STYLE.revise;
                  return (
                    <div
                      key={d.target_proposal}
                      style={{
                        padding: '6px 8px',
                        borderRadius: 7,
                        background: 'rgba(7, 12, 23, 0.6)',
                        border: '1px solid var(--border-subtle)',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 2 }}>
                        <strong style={{ color: target.accentHex }}>{target.displayName}</strong>
                        <span style={{ color: out.color, fontWeight: 600 }}>{out.label}</span>
                      </div>
                      <div>{d.rationale_summary}</div>
                      {d.blocking_issue_ids.length > 0 && (
                        <div
                          className="font-mono"
                          style={{
                            marginTop: 3,
                            color: '#fda4af',
                            display: 'flex',
                            alignItems: 'center',
                            gap: 4,
                          }}
                        >
                          <ShieldAlert size={11} />
                          Blocking: {d.blocking_issue_ids.join(', ')}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}

            {synthesis && (
              <>
                {synthesis.supporting_points.length > 0 && (
                  <div>
                    <div style={{ color: '#e2e8f0', fontWeight: 600, marginBottom: 2 }}>
                      Supporting Points
                    </div>
                    <ul style={{ margin: 0, paddingLeft: 16 }}>
                      {synthesis.supporting_points.map((pt, i) => (
                        <li key={i}>{pt}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {synthesis.caveats.length > 0 && (
                  <div>
                    <div style={{ color: '#e2e8f0', fontWeight: 600, marginBottom: 2 }}>
                      Caveats
                    </div>
                    <ul style={{ margin: 0, paddingLeft: 16 }}>
                      {synthesis.caveats.map((c, i) => (
                        <li key={i}>{c}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
