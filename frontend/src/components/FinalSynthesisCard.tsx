import React, { useState } from 'react';
import { CheckCircle2, ChevronDown, ChevronUp } from 'lucide-react';
import { DEFAULT_AGENT_PROFILES } from '../config/agents';
import { AgentProfile, AgentRole, FinalSynthesisRead } from '../types/synapse';

interface FinalSynthesisCardProps {
  synthesis: FinalSynthesisRead;
  profiles: Record<AgentRole, AgentProfile>;
}

export const FinalSynthesisCard: React.FC<FinalSynthesisCardProps> = ({
  synthesis,
  profiles,
}) => {
  const [showPeerDetails, setShowPeerDetails] = useState(false);

  return (
    <div
      className="animate-message-in glass-panel"
      style={{
        maxWidth: 600,
        padding: '13px 15px',
        borderRadius: 13,
        border: '1px solid rgba(52, 211, 153, 0.28)',
        background: 'rgba(13, 25, 38, 0.78)',
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
          marginBottom: 8,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
          <CheckCircle2 size={14} color="#34d399" />
          <span style={{ fontSize: 12.5, fontWeight: 600, color: '#ecfdf5' }}>
            Final Synthesis · {profiles.judge.displayName}
          </span>
        </div>
        <span
          style={{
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
          Completed
        </span>
      </div>

      <div
        style={{
          fontSize: 13,
          fontWeight: 600,
          color: '#f1f5f9',
          lineHeight: 1.45,
          marginBottom: 5,
        }}
      >
        {synthesis.recommendation}
      </div>

      <div
        style={{
          fontSize: 12,
          color: '#cbd5e1',
          lineHeight: 1.5,
          marginBottom: 10,
        }}
      >
        {synthesis.rationale}
      </div>

      {(synthesis.supporting_points.length > 0 ||
        synthesis.caveats.length > 0 ||
        synthesis.unresolved_disagreements.length > 0) && (
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: 6,
            paddingTop: 8,
            borderTop: '1px solid var(--border-subtle)',
            fontSize: 11.5,
            color: 'var(--text-secondary)',
          }}
        >
          {synthesis.supporting_points.length > 0 && (
            <div>
              <strong style={{ color: '#6ee7b7' }}>Supporting points:</strong>
              <ul style={{ margin: '2px 0 0', paddingLeft: 16 }}>
                {synthesis.supporting_points.map((pt, i) => (
                  <li key={i}>{pt}</li>
                ))}
              </ul>
            </div>
          )}
          {synthesis.caveats.length > 0 && (
            <div>
              <strong style={{ color: '#fbbf24' }}>Caveats:</strong>
              <ul style={{ margin: '2px 0 0', paddingLeft: 16 }}>
                {synthesis.caveats.map((c, i) => (
                  <li key={i}>{c}</li>
                ))}
              </ul>
            </div>
          )}
          {synthesis.unresolved_disagreements.length > 0 && (
            <div>
              <strong style={{ color: '#a5b4fc' }}>Unresolved disagreements:</strong>
              <ul style={{ margin: '2px 0 0', paddingLeft: 16 }}>
                {synthesis.unresolved_disagreements.map((d, i) => (
                  <li key={i}>{d}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {synthesis.role_contributions.length > 0 && (
        <div style={{ marginTop: 9 }}>
          <button
            type="button"
            onClick={() => setShowPeerDetails((v) => !v)}
            style={{
              background: 'transparent',
              border: 'none',
              padding: 0,
              color: 'var(--text-muted)',
              fontSize: 11,
              display: 'inline-flex',
              alignItems: 'center',
              gap: 4,
              cursor: 'pointer',
            }}
          >
            {showPeerDetails ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
            {showPeerDetails
              ? 'Hide peer summaries'
              : `Inspect ${synthesis.role_contributions.length} role contributions`}
          </button>

          {showPeerDetails && (
            <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
              {synthesis.role_contributions.map((rc) => {
                const prof =
                  rc.agent_role in profiles
                    ? profiles[rc.agent_role as AgentRole]
                    : DEFAULT_AGENT_PROFILES.strategist;
                return (
                  <div
                    key={rc.agent_role}
                    style={{
                      padding: '7px 9px',
                      borderRadius: 8,
                      background: 'rgba(7, 12, 23, 0.6)',
                      border: '1px solid var(--border-subtle)',
                      fontSize: 11.5,
                    }}
                  >
                    <div style={{ fontWeight: 600, color: prof.accentHex }}>
                      {prof.displayName}
                    </div>
                    <div style={{ color: '#e2e8f0', marginTop: 2 }}>
                      {rc.contribution.recommendation}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
