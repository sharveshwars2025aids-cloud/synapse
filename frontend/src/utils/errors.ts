export interface FriendlyErrorInfo {
  title: string;
  explanation: string;
  guidance: string;
  resumable: boolean;
  isRateLimitOrBudget: boolean;
}

export class ApiClientError extends Error {
  status: number;
  errorCode: string | null;
  modelId: string | null;

  constructor(
    message: string,
    options: { status: number; errorCode?: string | null; modelId?: string | null }
  ) {
    super(message);
    this.name = 'ApiClientError';
    this.status = options.status;
    this.errorCode = options.errorCode ?? null;
    this.modelId = options.modelId ?? null;
  }
}

export function describeBackendError(
  errorCode: string | null | undefined,
  rawMessage: string | null | undefined,
  status?: number
): FriendlyErrorInfo {
  const code = (errorCode ?? '').toUpperCase();
  const detail = rawMessage?.trim() || 'An unexpected workflow error occurred.';

  if (code === 'MODEL_RATE_LIMIT_OR_QUOTA' || status === 429) {
    if (code === 'DAILY_TOKEN_BUDGET_EXCEEDED') {
      return {
        title: 'Daily Token Budget Exhausted',
        explanation:
          'The backend reached its configured DAILY_TOKEN_BUDGET across turns today.',
        guidance:
          'Completed turns are preserved. Wait until the UTC daily budget resets (or adjust DAILY_TOKEN_BUDGET in backend/.env), then resume from the last completed step.',
        resumable: true,
        isRateLimitOrBudget: true,
      };
    }
    return {
      title: 'Provider Rate Limit or Quota Reached',
      explanation:
        'Groq rejected the request due to rate limiting or token/quota limits.',
      guidance:
        'Wait briefly for the provider rate-limit window to clear, then click Resume to continue without repeating completed turns.',
      resumable: true,
      isRateLimitOrBudget: true,
    };
  }

  if (code === 'DAILY_TOKEN_BUDGET_EXCEEDED') {
    return {
      title: 'Daily Token Budget Exhausted',
      explanation:
        'The backend reached its configured DAILY_TOKEN_BUDGET across turns today.',
      guidance:
        'Completed turns are preserved. Resume once the daily UTC token budget resets or is increased.',
      resumable: true,
      isRateLimitOrBudget: true,
    };
  }

  if (code === 'MODEL_OUTPUT_TRUNCATED') {
    return {
      title: 'Agent Response Truncated at Token Limit',
      explanation:
        'The model hit its completion token cap before finishing a valid structured response (even after the automatic primary-model retry).',
      guidance:
        'All prior turns are safely saved. Click Resume to retry just this step and continue the debate.',
      resumable: true,
      isRateLimitOrBudget: false,
    };
  }

  if (code === 'MODEL_TIMEOUT') {
    return {
      title: 'Model Provider Timed Out',
      explanation:
        'Both primary and eligible fallback model attempts timed out waiting for Groq.',
      guidance:
        'Check network stability and click Resume to pick up from the failed step.',
      resumable: true,
      isRateLimitOrBudget: false,
    };
  }

  if (code === 'MODEL_CONFIGURATION_ERROR') {
    return {
      title: 'Backend Model Configuration Missing',
      explanation: detail,
      guidance:
        'Set GROQ_API_KEY in backend/.env and restart the backend server, then click Resume.',
      resumable: true,
      isRateLimitOrBudget: false,
    };
  }

  if (code === 'MODEL_AUTH_ERROR') {
    return {
      title: 'Provider Authentication Failed',
      explanation:
        'Groq rejected the configured API key or permissions for the selected model.',
      guidance:
        'Verify GROQ_API_KEY and model access in backend/.env, restart the backend, and click Resume.',
      resumable: true,
      isRateLimitOrBudget: false,
    };
  }

  if (code === 'PROVIDER_CONNECTION_ERROR') {
    return {
      title: 'Unable to Reach Model Provider',
      explanation: 'The backend could not establish a connection to Groq.',
      guidance:
        'Check internet/proxy connectivity on the backend host, then click Resume.',
      resumable: true,
      isRateLimitOrBudget: false,
    };
  }

  if (
    code === 'EMPTY_MODEL_RESPONSE' ||
    code === 'INVALID_STRUCTURED_OUTPUT' ||
    code === 'UNGROUNDED_RESEARCH_CITATION' ||
    code === 'UNEXPECTED_RESEARCH_CITATIONS' ||
    code === 'UNGROUNDED_APPEAL_CITATION'
  ) {
    return {
      title: 'Structured Output Validation Failed',
      explanation: detail,
      guidance:
        'This transient output formatting failure is saved as a failed step. Click Resume to re-run only that step.',
      resumable: true,
      isRateLimitOrBudget: false,
    };
  }

  if (code.startsWith('MODEL_API_ERROR_')) {
    return {
      title: `Provider API Error (${code.replace('MODEL_API_ERROR_', 'HTTP ')})`,
      explanation: detail,
      guidance:
        'You can resume from the last completed step once the provider issue clears, or end the session early to keep existing turns.',
      resumable: true,
      isRateLimitOrBudget: false,
    };
  }

  return {
    title: errorCode ? `Workflow Error (${errorCode})` : 'Workflow Error',
    explanation: detail,
    guidance:
      'Completed contributions remain saved. You can try resuming from the last completed step or ending early.',
    resumable: true,
    isRateLimitOrBudget: false,
  };
}
