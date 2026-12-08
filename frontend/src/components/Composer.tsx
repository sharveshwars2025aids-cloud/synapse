import React, { useEffect, useState } from 'react';
import { CornerDownLeft, Loader2, Plus, X } from 'lucide-react';
import { ActionInFlight } from '../hooks/useSynapseSession';
import { SessionCreate, SessionRead } from '../types/synapse';
import { deriveTitleFromProblem } from '../utils/format';

export interface ComposerDraft {
  title: string;
  problem: string;
  constraints: string[];
  mode: 'new' | 'fork';
}

interface ComposerProps {
  activeSession: SessionRead | null;
  draft: ComposerDraft;
  actionInFlight: ActionInFlight;
  onChangeDraft: React.Dispatch<React.SetStateAction<ComposerDraft>>;
  onSubmitSession: (payload: SessionCreate, autoRun: boolean) => Promise<void>;
  onResetToNew: () => void;
}

export const Composer: React.FC<ComposerProps> = ({
  activeSession,
  draft,
  actionInFlight,
  onChangeDraft,
  onSubmitSession,
  onResetToNew,
}) => {
  const [noteInput, setNoteInput] = useState('');
  const [constraintInput, setConstraintInput] = useState('');
  const [showConstraintsBar, setShowConstraintsBar] = useState(false);

  const isViewingExisting = activeSession !== null && draft.mode !== 'fork';
  const busy = actionInFlight !== null;

  useEffect(() => {
    if (draft.constraints.length > 0 || draft.title.trim() || draft.mode === 'fork') {
      setShowConstraintsBar(true);
    }
  }, [draft.constraints.length, draft.title, draft.mode]);

  const addConstraint = () => {
    const clean = constraintInput.trim();
    if (!clean) return;
    if (!draft.constraints.includes(clean)) {
      onChangeDraft((prev) => ({
        ...prev,
        constraints: [...prev.constraints, clean],
      }));
    }
    setConstraintInput('');
  };

  const removeConstraint = (idx: number) => {
    onChangeDraft((prev) => ({
      ...prev,
      constraints: prev.constraints.filter((_, i) => i !== idx),
    }));
  };

  const handleSubmitNewOrFork = async (autoRun: boolean) => {
    const cleanProblem = draft.problem.trim();
    if (!cleanProblem || busy) return;

    const pendingConstraint = constraintInput.trim();
    const finalConstraints =
      pendingConstraint && !draft.constraints.includes(pendingConstraint)
        ? [...draft.constraints, pendingConstraint]
        : draft.constraints;

    const cleanTitle =
      draft.title.trim().slice(0, 200) || deriveTitleFromProblem(cleanProblem);

    setConstraintInput('');
    await onSubmitSession(
      {
        title: cleanTitle,
        problem: cleanProblem,
        active_constraints: finalConstraints,
      },
      autoRun
    );
  };

  // When viewing an existing session, adding a context/constraint note launches a branched session
  // cleanly using POST /api/sessions + POST /run (since backend sessions lock constraints on create).
  const handleBranchNote = async () => {
    if (!activeSession || busy) return;
    const cleanNote = noteInput.trim();
    if (!cleanNote) return;

    const nextConstraints = activeSession.active_constraints.includes(cleanNote)
      ? [...activeSession.active_constraints]
      : [...activeSession.active_constraints, cleanNote];

    setNoteInput('');
    await onSubmitSession(
      {
        title: `${activeSession.title} (Updated)`.slice(0, 200),
        problem: activeSession.problem,
        active_constraints: nextConstraints,
      },
      true
    );
  };

  return (
    <div style={{ paddingTop: 6 }}>
      <div
        className="glass-panel"
        style={{
          borderRadius: 13,
          padding: '10px 13px 9px',
          background: 'rgba(11, 18, 32, 0.84)',
          border: '1px solid var(--border-subtle)',
          display: 'flex',
          flexDirection: 'column',
          gap: 8,
        }}
      >
        {isViewingExisting ? (
          <>
            <textarea
              rows={1}
              placeholder="Add context or a constraint for the agents..."
              value={noteInput}
              onChange={(e) => setNoteInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  void handleBranchNote();
                }
              }}
              disabled={busy}
              style={{
                width: '100%',
                border: 'none',
                background: 'transparent',
                color: 'var(--text-primary)',
                fontFamily: 'var(--font-sans)',
                fontSize: 12.5,
                lineHeight: 1.45,
                resize: 'none',
                outline: 'none',
                minHeight: 24,
              }}
            />

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 10,
                paddingTop: 6,
                borderTop: '1px solid rgba(148, 163, 184, 0.08)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0 }}>
                <button
                  type="button"
                  onClick={onResetToNew}
                  title="Start a brand new challenge"
                  style={{
                    width: 20,
                    height: 20,
                    borderRadius: 999,
                    border: '1px solid var(--border-subtle)',
                    background: 'rgba(30, 41, 59, 0.6)',
                    color: 'var(--text-secondary)',
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    cursor: 'pointer',
                    padding: 0,
                    flexShrink: 0,
                  }}
                >
                  <Plus size={11} />
                </button>
                <span
                  style={{
                    fontSize: 11,
                    color: 'var(--text-muted)',
                    whiteSpace: 'nowrap',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                  }}
                >
                  Adding a note starts a new branched debate with that constraint
                </span>
              </div>

              <button
                type="button"
                className="btn-ghost"
                disabled={busy || !noteInput.trim()}
                onClick={() => void handleBranchNote()}
                style={{
                  padding: '4px 10px',
                  fontSize: 11.5,
                  borderRadius: 8,
                  flexShrink: 0,
                }}
              >
                {busy ? (
                  <Loader2 size={12} className="spin" />
                ) : (
                  <>
                    <span>Add note</span>
                    <CornerDownLeft size={11} style={{ color: 'var(--text-muted)' }} />
                  </>
                )}
              </button>
            </div>
          </>
        ) : (
          <>
            {showConstraintsBar && (
              <div
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 7,
                  paddingBottom: 7,
                  borderBottom: '1px solid rgba(148, 163, 184, 0.08)',
                }}
              >
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'minmax(150px, 1fr) minmax(190px, 1.3fr)',
                    gap: 8,
                  }}
                >
                  <input
                    className="input-glass"
                    placeholder="Title (optional)"
                    maxLength={200}
                    value={draft.title}
                    onChange={(e) =>
                      onChangeDraft((prev) => ({ ...prev, title: e.target.value }))
                    }
                    disabled={busy}
                  />
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      className="input-glass"
                      placeholder="Add constraint & press Enter..."
                      value={constraintInput}
                      onChange={(e) => setConstraintInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.preventDefault();
                          addConstraint();
                        }
                      }}
                      disabled={busy}
                    />
                    <button
                      type="button"
                      className="btn-ghost"
                      onClick={addConstraint}
                      disabled={busy || !constraintInput.trim()}
                      style={{ padding: '0 9px', flexShrink: 0 }}
                    >
                      Add
                    </button>
                  </div>
                </div>

                {draft.constraints.length > 0 && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
                    {draft.constraints.map((c, idx) => (
                      <span
                        key={idx}
                        className="font-mono"
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 5,
                          fontSize: 10,
                          padding: '2px 7px',
                          borderRadius: 999,
                          background: 'rgba(30, 41, 59, 0.72)',
                          border: '1px solid var(--border-subtle)',
                          color: '#cbd5e1',
                        }}
                      >
                        {c}
                        <button
                          type="button"
                          onClick={() => removeConstraint(idx)}
                          aria-label={`Remove ${c}`}
                          style={{
                            background: 'transparent',
                            border: 'none',
                            padding: 0,
                            color: 'var(--text-muted)',
                            cursor: 'pointer',
                            display: 'flex',
                          }}
                        >
                          <X size={10} />
                        </button>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}

            <textarea
              rows={2}
              placeholder="Describe a challenge or problem for the agents to debate..."
              value={draft.problem}
              onChange={(e) =>
                onChangeDraft((prev) => ({ ...prev, problem: e.target.value }))
              }
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                  e.preventDefault();
                  void handleSubmitNewOrFork(true);
                }
              }}
              disabled={busy}
              style={{
                width: '100%',
                border: 'none',
                background: 'transparent',
                color: 'var(--text-primary)',
                fontFamily: 'var(--font-sans)',
                fontSize: 12.5,
                lineHeight: 1.45,
                resize: 'none',
                outline: 'none',
                minHeight: 38,
              }}
            />

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 8,
                paddingTop: 6,
                borderTop: '1px solid rgba(148, 163, 184, 0.08)',
                flexWrap: 'wrap',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                <button
                  type="button"
                  onClick={() => setShowConstraintsBar((v) => !v)}
                  title="Add title or constraints"
                  style={{
                    width: 20,
                    height: 20,
                    borderRadius: 999,
                    border: '1px solid var(--border-subtle)',
                    background: showConstraintsBar
                      ? 'rgba(56, 189, 248, 0.18)'
                      : 'rgba(30, 41, 59, 0.6)',
                    color: showConstraintsBar ? '#7dd3fc' : 'var(--text-secondary)',
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    cursor: 'pointer',
                    padding: 0,
                  }}
                >
                  <Plus size={11} />
                </button>
                <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                  {draft.constraints.length > 0
                    ? `${draft.constraints.length} constraint${draft.constraints.length === 1 ? '' : 's'} attached`
                    : 'Add constraints or press Ctrl+Enter to start'}
                </span>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <button
                  type="button"
                  className="btn-ghost"
                  disabled={busy || !draft.problem.trim()}
                  onClick={() => void handleSubmitNewOrFork(false)}
                  style={{ padding: '4px 9px', fontSize: 11 }}
                >
                  Save draft
                </button>
                <button
                  type="button"
                  className="btn-primary"
                  disabled={busy || !draft.problem.trim()}
                  onClick={() => void handleSubmitNewOrFork(true)}
                  style={{ padding: '4px 11px', fontSize: 11.5 }}
                >
                  {busy ? (
                    <>
                      <Loader2 size={12} className="spin" />
                      {actionInFlight === 'creating' ? 'Creating...' : 'Starting...'}
                    </>
                  ) : (
                    <>
                      <span>Start debate</span>
                      <CornerDownLeft size={11} />
                    </>
                  )}
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
};
