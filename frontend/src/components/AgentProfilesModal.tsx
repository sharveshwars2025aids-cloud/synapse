import React, { useState } from 'react';
import { Info, RotateCcw, Save, X } from 'lucide-react';
import {
  AGENT_ORDER,
  DEFAULT_AGENT_PROFILES,
  resetAgentProfiles,
  saveAgentProfiles,
} from '../config/agents';
import { AgentProfile, AgentRole } from '../types/synapse';
import { AgentAvatar } from './AgentAvatar';

interface AgentProfilesModalProps {
  open: boolean;
  profiles: Record<AgentRole, AgentProfile>;
  onChangeProfiles: (next: Record<AgentRole, AgentProfile>) => void;
  onClose: () => void;
}

const ACCENT_PRESETS = [
  '#2dd4bf',
  '#a78bfa',
  '#34d399',
  '#f59e0b',
  '#818cf8',
  '#60a5fa',
  '#fb7185',
];

export const AgentProfilesModal: React.FC<AgentProfilesModalProps> = ({
  open,
  profiles,
  onChangeProfiles,
  onClose,
}) => {
  const [draft, setDraft] = useState<Record<AgentRole, AgentProfile>>(profiles);

  React.useEffect(() => {
    if (open) setDraft(profiles);
  }, [open, profiles]);

  if (!open) return null;

  const updateField = (
    role: AgentRole,
    patch: Partial<Pick<AgentProfile, 'displayName' | 'localNotes' | 'accentHex'>>
  ) => {
    setDraft((prev) => ({
      ...prev,
      [role]: { ...prev[role], ...patch },
    }));
  };

  const handleSave = () => {
    const cleaned = { ...draft };
    for (const role of AGENT_ORDER) {
      if (!cleaned[role].displayName.trim()) {
        cleaned[role].displayName = DEFAULT_AGENT_PROFILES[role].defaultName;
      }
    }
    saveAgentProfiles(cleaned);
    onChangeProfiles(cleaned);
    onClose();
  };

  const handleReset = () => {
    const defaults = resetAgentProfiles();
    setDraft(defaults);
    onChangeProfiles(defaults);
  };

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 60,
        background: 'rgba(4, 7, 15, 0.78)',
        backdropFilter: 'blur(8px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 16,
      }}
      onClick={onClose}
    >
      <div
        className="glass-panel-strong"
        style={{
          width: '100%',
          maxWidth: 680,
          maxHeight: '86vh',
          borderRadius: 14,
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
          boxShadow: '0 24px 80px rgba(0, 0, 0, 0.68)',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          style={{
            padding: '14px 18px',
            borderBottom: '1px solid var(--border-subtle)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div>
            <h2
              className="font-display"
              style={{ margin: 0, fontSize: 15.5, fontWeight: 600 }}
            >
              Agent Profiles & Local Preferences
            </h2>
            <p
              style={{
                margin: '2px 0 0',
                fontSize: 11.5,
                color: 'var(--text-secondary)',
              }}
            >
              Customize local display names, role colors, and personal notes.
            </p>
          </div>
          <button
            type="button"
            className="btn-ghost"
            onClick={onClose}
            aria-label="Close modal"
            style={{ padding: 5 }}
          >
            <X size={15} />
          </button>
        </div>

        <div
          style={{
            margin: '12px 18px 0',
            padding: '9px 11px',
            borderRadius: 9,
            background: 'rgba(20, 184, 166, 0.08)',
            border: '1px solid rgba(45, 212, 191, 0.22)',
            display: 'flex',
            alignItems: 'flex-start',
            gap: 8,
            fontSize: 11.5,
            color: '#99f6e4',
            lineHeight: 1.45,
          }}
        >
          <Info size={14} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            The backend runs a fixed 5-role pipeline (
            <code className="font-mono">strategist</code>,{' '}
            <code className="font-mono">innovator</code>,{' '}
            <code className="font-mono">researcher</code>,{' '}
            <code className="font-mono">critic</code>,{' '}
            <code className="font-mono">judge</code>) without server-side profile
            endpoints. Edits here are saved locally in <code className="font-mono">localStorage</code>.
          </div>
        </div>

        <div
          style={{
            padding: '12px 18px',
            overflowY: 'auto',
            display: 'flex',
            flexDirection: 'column',
            gap: 10,
          }}
        >
          {AGENT_ORDER.map((role) => {
            const p = draft[role];
            return (
              <div
                key={role}
                style={{
                  padding: 12,
                  borderRadius: 11,
                  background: 'rgba(9, 14, 28, 0.72)',
                  border: '1px solid var(--border-subtle)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 9,
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 10,
                    flexWrap: 'wrap',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
                    <AgentAvatar role={role} profiles={draft} size={26} />
                    <div>
                      <div style={{ fontSize: 13, fontWeight: 600 }}>
                        {p.displayName}{' '}
                        <span
                          className="font-mono"
                          style={{ fontSize: 10.5, color: 'var(--text-muted)' }}
                        >
                          ({p.role})
                        </span>
                      </div>
                      <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                        {p.title}
                      </div>
                    </div>
                  </div>
                  <span
                    className="font-mono"
                    style={{
                      fontSize: 10,
                      padding: '2px 7px',
                      borderRadius: 999,
                      background: 'rgba(15, 23, 42, 0.7)',
                      color: 'var(--text-secondary)',
                      border: '1px solid var(--border-subtle)',
                    }}
                  >
                    {p.stageSummary}
                  </span>
                </div>

                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'minmax(150px, 1fr) minmax(180px, 1.8fr)',
                    gap: 9,
                  }}
                >
                  <div>
                    <label
                      style={{
                        display: 'block',
                        fontSize: 10.5,
                        color: 'var(--text-muted)',
                        marginBottom: 3,
                      }}
                    >
                      Display Name
                    </label>
                    <input
                      className="input-glass"
                      value={p.displayName}
                      maxLength={32}
                      onChange={(e) =>
                        updateField(role, { displayName: e.target.value })
                      }
                    />
                  </div>
                  <div>
                    <label
                      style={{
                        display: 'block',
                        fontSize: 10.5,
                        color: 'var(--text-muted)',
                        marginBottom: 3,
                      }}
                    >
                      Local Note (optional)
                    </label>
                    <input
                      className="input-glass"
                      placeholder="Optional UI reminder..."
                      value={p.localNotes}
                      maxLength={240}
                      onChange={(e) =>
                        updateField(role, { localNotes: e.target.value })
                      }
                    />
                  </div>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                  <span style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                    Color:
                  </span>
                  {ACCENT_PRESETS.map((hex) => (
                    <button
                      key={hex}
                      type="button"
                      onClick={() => updateField(role, { accentHex: hex })}
                      aria-label={`Select color ${hex}`}
                      style={{
                        width: 15,
                        height: 15,
                        borderRadius: 999,
                        background: hex,
                        border:
                          p.accentHex.toLowerCase() === hex.toLowerCase()
                            ? '2px solid #ffffff'
                            : '1px solid rgba(255,255,255,0.2)',
                        cursor: 'pointer',
                        padding: 0,
                      }}
                    />
                  ))}
                </div>
              </div>
            );
          })}
        </div>

        <div
          style={{
            padding: '11px 18px',
            borderTop: '1px solid var(--border-subtle)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <button type="button" className="btn-ghost" onClick={handleReset}>
            <RotateCcw size={13} />
            Reset Defaults
          </button>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="btn-ghost" onClick={onClose}>
              Cancel
            </button>
            <button type="button" className="btn-primary" onClick={handleSave}>
              <Save size={13} />
              Save Local Profiles
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
