import { useCallback, useEffect, useRef, useState } from 'react';
import { getWsUrl, synapseApi } from '../services/api';
import {
  ProgressEvent,
  SessionCreate,
  SessionRead,
} from '../types/synapse';
import { ApiClientError } from '../utils/errors';

export type WsConnectionState =
  | 'idle'
  | 'connecting'
  | 'connected'
  | 'reconnecting'
  | 'disconnected';

export interface WorkingAgentState {
  role: string;
  stepName: string | null;
  roundNumber: number | null;
  message: string;
  startedAt: string;
}

export type ActionInFlight =
  | 'creating'
  | 'running'
  | 'resuming'
  | 'confirming'
  | 'ending'
  | null;

export function useSynapseSession() {
  const [sessions, setSessions] = useState<SessionRead[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [activeSession, setActiveSession] = useState<SessionRead | null>(null);

  const [loadingSessions, setLoadingSessions] = useState(true);
  const [loadingActiveSession, setLoadingActiveSession] = useState(false);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);

  const [wsState, setWsState] = useState<WsConnectionState>('idle');
  const [workingAgent, setWorkingAgent] = useState<WorkingAgentState | null>(null);
  const [lastProgressEvent, setLastProgressEvent] =
    useState<ProgressEvent | null>(null);

  const [actionInFlight, setActionInFlight] = useState<ActionInFlight>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionErrorCode, setActionErrorCode] = useState<string | null>(null);

  const activeSessionIdRef = useRef<string | null>(null);
  activeSessionIdRef.current = activeSessionId;

  const refreshLockRef = useRef<Promise<void> | null>(null);

  const upsertSessionInList = useCallback((updated: SessionRead) => {
    setSessions((prev) => {
      const idx = prev.findIndex((s) => s.id === updated.id);
      if (idx === -1) return [updated, ...prev];
      const next = [...prev];
      next[idx] = updated;
      return next;
    });
  }, []);

  const refreshSessionsList = useCallback(async () => {
    try {
      const list = await synapseApi.listSessions();
      setSessions(list);
      setBackendOnline(true);
      return list;
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 0) {
        setBackendOnline(false);
      }
      throw err;
    }
  }, []);

  const refreshActiveSession = useCallback(
    async (sessionId: string) => {
      if (refreshLockRef.current) {
        await refreshLockRef.current;
      }
      const p = (async () => {
        try {
          const data = await synapseApi.getSession(sessionId);
          setBackendOnline(true);
          if (activeSessionIdRef.current === sessionId) {
            setActiveSession(data);
          }
          upsertSessionInList(data);
        } catch (err) {
          if (err instanceof ApiClientError && err.status === 0) {
            setBackendOnline(false);
          }
        }
      })();
      refreshLockRef.current = p;
      try {
        await p;
      } finally {
        if (refreshLockRef.current === p) {
          refreshLockRef.current = null;
        }
      }
    },
    [upsertSessionInList]
  );

  // Initial load: check health & load sessions
  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoadingSessions(true);
      try {
        await synapseApi.health();
        if (!cancelled) setBackendOnline(true);
        const list = await synapseApi.listSessions();
        if (!cancelled) {
          setSessions(list);
          setActionError(null);
          setActionErrorCode(null);
        }
      } catch (err) {
        if (!cancelled) {
          if (err instanceof ApiClientError && err.status === 0) {
            setBackendOnline(false);
            setActionError(err.message);
            setActionErrorCode(err.errorCode);
          } else {
            setActionError(
              err instanceof Error ? err.message : 'Failed to load sessions.'
            );
          }
        }
      } finally {
        if (!cancelled) setLoadingSessions(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Load selected session detail
  const selectSession = useCallback(
    async (sessionId: string | null) => {
      setActiveSessionId(sessionId);
      setWorkingAgent(null);
      setLastProgressEvent(null);
      setActionError(null);
      setActionErrorCode(null);

      if (!sessionId) {
        setActiveSession(null);
        return;
      }

      const cached = sessions.find((s) => s.id === sessionId) ?? null;
      if (cached) {
        setActiveSession(cached);
      }

      setLoadingActiveSession(true);
      try {
        const fresh = await synapseApi.getSession(sessionId);
        if (activeSessionIdRef.current === sessionId) {
          setActiveSession(fresh);
        }
        upsertSessionInList(fresh);
        setBackendOnline(true);
      } catch (err) {
        if (err instanceof ApiClientError) {
          if (err.status === 0) setBackendOnline(false);
          setActionError(err.message);
          setActionErrorCode(err.errorCode);
        }
      } finally {
        if (activeSessionIdRef.current === sessionId) {
          setLoadingActiveSession(false);
        }
      }
    },
    [sessions, upsertSessionInList]
  );

  // WebSocket subscription with exponential backoff reconnect for active session
  useEffect(() => {
    if (!activeSessionId) {
      setWsState('idle');
      return;
    }

    let disposed = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let attempt = 0;

    const connect = () => {
      if (disposed) return;
      setWsState(attempt === 0 ? 'connecting' : 'reconnecting');

      try {
        ws = new WebSocket(getWsUrl(activeSessionId));
      } catch {
        setWsState('disconnected');
        return;
      }

      ws.onopen = () => {
        if (disposed) {
          ws?.close();
          return;
        }
        const wasReconnect = attempt > 0;
        attempt = 0;
        setWsState('connected');
        if (wasReconnect) {
          void refreshActiveSession(activeSessionId);
        }
      };

      ws.onmessage = (msg) => {
        if (disposed) return;
        let event: ProgressEvent;
        try {
          event = JSON.parse(String(msg.data)) as ProgressEvent;
        } catch {
          return;
        }
        if (event.session_id !== activeSessionId) return;

        setLastProgressEvent(event);

        setActiveSession((prev) => {
          if (!prev || prev.id !== activeSessionId) return prev;
          return {
            ...prev,
            status: event.status || prev.status,
            current_round: event.round_number ?? prev.current_round,
            confirmation_question:
              event.confirmation_question !== undefined
                ? event.confirmation_question
                : prev.confirmation_question,
            error_code:
              event.type === 'failed'
                ? event.error_code
                : event.type === 'round_started' ||
                    event.type === 'synthesis_started'
                  ? null
                  : prev.error_code,
          };
        });

        switch (event.type) {
          case 'session_snapshot': {
            if (
              event.status === 'RUNNING' ||
              event.status === 'SYNTHESIZING'
            ) {
              void refreshActiveSession(activeSessionId);
            }
            break;
          }
          case 'round_started': {
            setActionError(null);
            setActionErrorCode(null);
            break;
          }
          case 'agent_started': {
            if (event.agent_role) {
              setWorkingAgent({
                role: event.agent_role,
                stepName: event.step_name,
                roundNumber: event.round_number,
                message: event.message,
                startedAt: event.timestamp,
              });
            }
            break;
          }
          case 'agent_completed': {
            setWorkingAgent(null);
            void refreshActiveSession(activeSessionId);
            break;
          }
          case 'synthesis_started': {
            setActionError(null);
            setActionErrorCode(null);
            break;
          }
          case 'awaiting_confirmation':
          case 'completed':
          case 'ended_early':
          case 'failed': {
            setWorkingAgent(null);
            void refreshActiveSession(activeSessionId);
            void refreshSessionsList().catch(() => undefined);
            break;
          }
        }
      };

      ws.onclose = (closeEvent) => {
        if (disposed) return;
        // 1008 = Origin disallowed, 4404 = Session not found
        if (closeEvent.code === 1008 || closeEvent.code === 4404) {
          setWsState('disconnected');
          return;
        }
        setWsState('reconnecting');
        const delay = Math.min(800 * Math.pow(1.6, attempt), 6000);
        attempt += 1;
        reconnectTimer = window.setTimeout(connect, delay);
      };

      ws.onerror = () => {
        // onclose handles reconnect
      };
    };

    connect();

    return () => {
      disposed = true;
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
      }
      if (ws) {
        ws.onopen = null;
        ws.onmessage = null;
        ws.onclose = null;
        ws.onerror = null;
        if (
          ws.readyState === WebSocket.OPEN ||
          ws.readyState === WebSocket.CONNECTING
        ) {
          ws.close();
        }
      }
    };
  }, [activeSessionId, refreshActiveSession, refreshSessionsList]);

  // Safety-net polling when a session is RUNNING/SYNTHESIZING and WS is not connected
  const activeStatus = activeSession?.status;
  useEffect(() => {
    if (
      !activeSessionId ||
      (activeStatus !== 'RUNNING' && activeStatus !== 'SYNTHESIZING') ||
      wsState === 'connected'
    ) {
      return;
    }
    const timer = window.setInterval(() => {
      void refreshActiveSession(activeSessionId);
    }, 2500);
    return () => window.clearInterval(timer);
  }, [activeSessionId, activeStatus, wsState, refreshActiveSession]);

  // Auto-detect when the backend comes online after an offline state
  useEffect(() => {
    if (backendOnline !== false) return;
    const timer = window.setInterval(async () => {
      try {
        await synapseApi.health();
        setBackendOnline(true);
        setActionError(null);
        setActionErrorCode(null);
        await refreshSessionsList();
      } catch {
        // Still offline; retry on next tick
      }
    }, 5000);
    return () => window.clearInterval(timer);
  }, [backendOnline, refreshSessionsList]);

  const createAndOptionallyRun = useCallback(
    async (payload: SessionCreate, autoRun = true): Promise<SessionRead | null> => {
      setActionError(null);
      setActionErrorCode(null);
      setActionInFlight('creating');
      let created: SessionRead;
      try {
        created = await synapseApi.createSession(payload);
        setBackendOnline(true);
        upsertSessionInList(created);
        setActiveSessionId(created.id);
        setActiveSession(created);
      } catch (err) {
        if (err instanceof ApiClientError) {
          if (err.status === 0) setBackendOnline(false);
          setActionError(err.message);
          setActionErrorCode(err.errorCode);
        } else {
          setActionError('Failed to create session.');
        }
        setActionInFlight(null);
        return null;
      }

      if (!autoRun) {
        setActionInFlight(null);
        return created;
      }

      // Let WebSocket effect attach to the new session before starting the debate run
      setActionInFlight('running');
      setActiveSession((prev) =>
        prev && prev.id === created.id ? { ...prev, status: 'RUNNING' } : prev
      );
      await new Promise((resolve) => window.setTimeout(resolve, 80));
      try {
        const res = await synapseApi.runSession(created.id);
        if (activeSessionIdRef.current === created.id) {
          setActiveSession(res.session);
        }
        upsertSessionInList(res.session);
        setWorkingAgent(null);
        return res.session;
      } catch (err) {
        if (err instanceof ApiClientError) {
          if (err.status === 0) setBackendOnline(false);
          setActionError(err.message);
          setActionErrorCode(err.errorCode);
        } else {
          setActionError('Debate run failed.');
        }
        await refreshActiveSession(created.id);
        return null;
      } finally {
        setWorkingAgent(null);
        setActionInFlight(null);
      }
    },
    [refreshActiveSession, upsertSessionInList]
  );

  const runExistingSession = useCallback(
    async (sessionId: string) => {
      setActionError(null);
      setActionErrorCode(null);
      setActionInFlight('running');
      setActiveSession((prev) =>
        prev && prev.id === sessionId ? { ...prev, status: 'RUNNING' } : prev
      );
      try {
        const res = await synapseApi.runSession(sessionId);
        if (activeSessionIdRef.current === sessionId) {
          setActiveSession(res.session);
        }
        upsertSessionInList(res.session);
      } catch (err) {
        if (err instanceof ApiClientError) {
          if (err.status === 0) setBackendOnline(false);
          setActionError(err.message);
          setActionErrorCode(err.errorCode);
        } else {
          setActionError('Failed to run debate.');
        }
        await refreshActiveSession(sessionId);
      } finally {
        setWorkingAgent(null);
        setActionInFlight(null);
      }
    },
    [refreshActiveSession, upsertSessionInList]
  );

  const resumeFailedSession = useCallback(
    async (sessionId: string) => {
      setActionError(null);
      setActionErrorCode(null);
      setActionInFlight('resuming');
      try {
        const res = await synapseApi.resumeSession(sessionId);
        if (activeSessionIdRef.current === sessionId) {
          setActiveSession(res.session);
        }
        upsertSessionInList(res.session);
      } catch (err) {
        if (err instanceof ApiClientError) {
          if (err.status === 0) setBackendOnline(false);
          setActionError(err.message);
          setActionErrorCode(err.errorCode);
        } else {
          setActionError('Failed to resume session.');
        }
        await refreshActiveSession(sessionId);
      } finally {
        setWorkingAgent(null);
        setActionInFlight(null);
      }
    },
    [refreshActiveSession, upsertSessionInList]
  );

  const confirmSynthesis = useCallback(
    async (sessionId: string, confirm: boolean) => {
      setActionError(null);
      setActionErrorCode(null);
      setActionInFlight(confirm ? 'confirming' : 'ending');
      if (confirm) {
        setActiveSession((prev) =>
          prev && prev.id === sessionId
            ? { ...prev, status: 'SYNTHESIZING' }
            : prev
        );
      }
      try {
        const res = await synapseApi.confirmSession(sessionId, confirm);
        if (activeSessionIdRef.current === sessionId) {
          setActiveSession(res.session);
        }
        upsertSessionInList(res.session);
      } catch (err) {
        if (err instanceof ApiClientError) {
          if (err.status === 0) setBackendOnline(false);
          setActionError(err.message);
          setActionErrorCode(err.errorCode);
        } else {
          setActionError(
            confirm
              ? 'Failed to run final synthesis.'
              : 'Failed to end session early.'
          );
        }
        await refreshActiveSession(sessionId);
      } finally {
        setWorkingAgent(null);
        setActionInFlight(null);
      }
    },
    [refreshActiveSession, upsertSessionInList]
  );

  const retryConnection = useCallback(async () => {
    setActionError(null);
    setActionErrorCode(null);
    setLoadingSessions(true);
    try {
      await synapseApi.health();
      setBackendOnline(true);
      await refreshSessionsList();
      if (activeSessionIdRef.current) {
        await refreshActiveSession(activeSessionIdRef.current);
      }
    } catch (err) {
      setBackendOnline(false);
      if (err instanceof ApiClientError) {
        setActionError(err.message);
        setActionErrorCode(err.errorCode);
      }
    } finally {
      setLoadingSessions(false);
    }
  }, [refreshActiveSession, refreshSessionsList]);

  return {
    sessions,
    activeSession,
    activeSessionId,
    loadingSessions,
    loadingActiveSession,
    backendOnline,
    wsState,
    workingAgent,
    lastProgressEvent,
    actionInFlight,
    actionError,
    actionErrorCode,
    selectSession,
    createAndOptionallyRun,
    runExistingSession,
    resumeFailedSession,
    confirmSynthesis,
    retryConnection,
    clearError: () => {
      setActionError(null);
      setActionErrorCode(null);
    },
  };
}
