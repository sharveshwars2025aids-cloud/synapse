export function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(date);
}

export function formatRelativeDate(iso: string | null | undefined): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  const diffMs = Date.now() - date.getTime();
  const diffMin = Math.floor(diffMs / 60000);
  if (diffMin < 1) return 'Just now';
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHours = Math.floor(diffMin / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
  }).format(date);
}

export function formatStepLabel(stepName: string | null | undefined): string {
  switch (stepName) {
    case 'proposal':
      return 'Proposal';
    case 'appeal':
      return 'Appeal & Revision';
    case 'research':
      return 'Research & Verification';
    case 'critique':
      return 'Critique';
    case 'judge':
      return 'Evaluation';
    case 'synthesis':
      return 'Final Synthesis';
    default:
      return stepName ? stepName.replace(/_/g, ' ') : 'Contribution';
  }
}

export function deriveTitleFromProblem(problem: string): string {
  const cleaned = problem.trim().replace(/\s+/g, ' ');
  if (!cleaned) return 'Untitled Challenge';
  const firstSentence = cleaned.split(/[.!?\n]/)[0]?.trim() || cleaned;
  if (firstSentence.length <= 72) return firstSentence;
  return `${firstSentence.slice(0, 69).trimEnd()}...`;
}
