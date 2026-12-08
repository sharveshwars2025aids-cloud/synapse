import { useState } from 'react';
import { AgentLineupPanel } from './components/AgentLineupPanel';
import { AgentProfilesModal } from './components/AgentProfilesModal';
import { ChatTranscript } from './components/ChatTranscript';
import { Composer, ComposerDraft } from './components/Composer';
import { Sidebar } from './components/Sidebar';
import { TopBar } from './components/TopBar';
import { loadAgentProfiles } from './config/agents';
import { useSynapseSession } from './hooks/useSynapseSession';
import { AgentProfile, AgentRole, SessionCreate } from './types/synapse';

const EMPTY_DRAFT: ComposerDraft = {
  title: '',
  problem: '',
  constraints: [],
  mode: 'new',
};

export function App() {
  const {
    sessions,
    activeSession,
    activeSessionId,
    loadingSessions,
    loadingActiveSession,
    backendOnline,
    wsState,
    workingAgent,
    actionInFlight,
    actionError,
    actionErrorCode,
    selectSession,
    createAndOptionallyRun,
    runExistingSession,
    resumeFailedSession,
    confirmSynthesis,
    retryConnection,
    clearError,
  } = useSynapseSession();

  const [profiles, setProfiles] = useState<Record<AgentRole, AgentProfile>>(() =>
    loadAgentProfiles()
  );
  const [profilesOpen, setProfilesOpen] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [mobileLineupOpen, setMobileLineupOpen] = useState(false);
  const [draft, setDraft] = useState<ComposerDraft>(EMPTY_DRAFT);

  const handleSelectSession = (sessionId: string | null) => {
    setDraft(EMPTY_DRAFT);
    void selectSession(sessionId);
  };

  const handleSubmitSession = async (
    payload: SessionCreate,
    autoRun: boolean
  ) => {
    setDraft(EMPTY_DRAFT);
    await createAndOptionallyRun(payload, autoRun);
  };

  return (
    <div className="synapse-shell">
      {(mobileSidebarOpen || mobileLineupOpen) && (
        <div
          onClick={() => {
            setMobileSidebarOpen(false);
            setMobileLineupOpen(false);
          }}
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(2, 6, 23, 0.65)',
            zIndex: 30,
          }}
        />
      )}

      <Sidebar
        sessions={sessions}
        activeSessionId={activeSessionId}
        loadingSessions={loadingSessions}
        profiles={profiles}
        mobileOpen={mobileSidebarOpen}
        onCloseMobile={() => setMobileSidebarOpen(false)}
        onSelectSession={handleSelectSession}
        onOpenProfiles={() => setProfilesOpen(true)}
      />

      <main className="main-stage">
        <TopBar
          activeSession={activeSession}
          backendOnline={backendOnline}
          wsState={wsState}
          workingAgent={workingAgent}
          onOpenMobileSidebar={() => setMobileSidebarOpen(true)}
          onOpenMobileLineup={() => setMobileLineupOpen(true)}
          onRetryConnection={() => void retryConnection()}
        />

        <div className="workspace-body">
          <div className="center-column">
            <div className="center-inner">
              <ChatTranscript
                session={activeSession}
                loadingSession={loadingActiveSession}
                profiles={profiles}
                workingAgent={workingAgent}
                actionInFlight={actionInFlight}
                actionError={actionError}
                actionErrorCode={actionErrorCode}
                onStartDebate={(id) => void runExistingSession(id)}
                onResumeSession={(id) => void resumeFailedSession(id)}
                onConfirmSynthesis={(id, confirm) =>
                  void confirmSynthesis(id, confirm)
                }
                onSelectExample={(title, problem, constraints) =>
                  setDraft({ title, problem, constraints, mode: 'new' })
                }
                onClearError={clearError}
              />

              <Composer
                activeSession={activeSession}
                draft={draft}
                actionInFlight={actionInFlight}
                onChangeDraft={setDraft}
                onSubmitSession={handleSubmitSession}
                onResetToNew={() => handleSelectSession(null)}
              />
            </div>
          </div>

          <AgentLineupPanel
            activeSession={activeSession}
            workingAgent={workingAgent}
            profiles={profiles}
            mobileOpen={mobileLineupOpen}
            onCloseMobile={() => setMobileLineupOpen(false)}
            onOpenProfiles={() => {
              setMobileLineupOpen(false);
              setProfilesOpen(true);
            }}
          />
        </div>
      </main>

      <AgentProfilesModal
        open={profilesOpen}
        profiles={profiles}
        onChangeProfiles={setProfiles}
        onClose={() => setProfilesOpen(false)}
      />
    </div>
  );
}

export default App;
