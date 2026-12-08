export type AgentRole =
  | 'strategist'
  | 'innovator'
  | 'researcher'
  | 'critic'
  | 'judge';

export type SessionStatus =
  | 'READY'
  | 'RUNNING'
  | 'AWAITING_CONFIRMATION'
  | 'SYNTHESIZING'
  | 'COMPLETED'
  | 'ENDED_EARLY'
  | 'FAILED';

export type StepName =
  | 'proposal'
  | 'appeal'
  | 'research'
  | 'critique'
  | 'judge'
  | 'synthesis';

export type ProgressEventType =
  | 'session_snapshot'
  | 'round_started'
  | 'agent_started'
  | 'agent_completed'
  | 'awaiting_confirmation'
  | 'synthesis_started'
  | 'completed'
  | 'ended_early'
  | 'failed';

export interface ProposalOutput {
  title: string;
  summary: string;
  steps: string[];
  assumptions: string[];
  risks: string[];
  claims_to_research: string[];
}

export interface ResearchFinding {
  claim: string;
  source_title: string;
  source_url: string;
  source_excerpt: string;
  relevance: string;
}

export interface ResearchOutput {
  search_status: 'used' | 'partial' | 'unavailable';
  search_status_note: string;
  findings: ResearchFinding[];
  unsupported_claims: string[];
  knowledge_gaps: string[];
}

export interface CritiqueIssue {
  issue_id: string;
  target_proposal: 'strategist' | 'innovator';
  severity: 'blocking' | 'major' | 'minor';
  objection: string;
  basis: string;
  requested_revision: string;
}

export interface CritiqueOutput {
  issues: CritiqueIssue[];
  overall_notes: string;
}

export interface AppealRebuttal {
  target_issue_id: string;
  change_or_evidence: string;
  source_urls: string[];
}

export interface AppealOutput {
  revised_proposal: ProposalOutput;
  rebuttals: AppealRebuttal[];
}

export interface ProposalDecision {
  target_proposal: 'strategist' | 'innovator';
  outcome: 'accept' | 'revise' | 'reject';
  rationale_summary: string;
  accepted_strengths: string[];
  blocking_issue_ids: string[];
  unresolved_concerns: string[];
}

export interface JudgeOutput {
  decisions: ProposalDecision[];
  recommend_appeal: boolean;
  rationale: string;
}

export interface SynthesisContribution {
  recommendation: string;
  rationale: string;
  supporting_points: string[];
  caveats: string[];
  unresolved_disagreements: string[];
}

export interface RoleSynthesisRead {
  agent_role: AgentRole | string;
  contribution: SynthesisContribution;
}

export interface FinalSynthesisRead {
  recommendation: string;
  rationale: string;
  supporting_points: string[];
  caveats: string[];
  unresolved_disagreements: string[];
  role_contributions: RoleSynthesisRead[];
}

export interface TurnRead {
  sequence_number: number;
  round_number: number;
  step_name: StepName | string;
  agent_role: AgentRole | string;
  content: string;
  payload: Record<string, unknown> | null;
  model_id: string | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  cached_tokens: number | null;
  status: 'COMPLETED' | 'FAILED' | string;
  error_code: string | null;
  created_at: string;
}

export interface SessionCreate {
  title: string;
  problem: string;
  active_constraints: string[];
}

export interface SessionRead {
  id: string;
  title: string;
  problem: string;
  active_constraints: string[];
  status: SessionStatus | string;
  current_round: number;
  round_limit: number;
  created_at: string;
  updated_at: string;
  turns: TurnRead[];
  confirmation_question: string | null;
  final_synthesis: FinalSynthesisRead | null;
  error_code: string | null;
  error_message: string | null;
}

export interface WorkflowRunResponse {
  session: SessionRead;
  rounds_completed: number;
  appeal_recommended: boolean;
  judge_rationale: string;
  requires_confirmation: boolean;
  confirmation_question: string;
}

export interface SynthesisConfirmResponse {
  session: SessionRead;
  synthesized: boolean;
  final_synthesis: FinalSynthesisRead | null;
}

export interface WorkflowResumeResponse {
  session: SessionRead;
  resumed_phase: 'debate' | 'synthesis';
  rounds_completed: number;
  requires_confirmation: boolean;
  confirmation_question: string | null;
  final_synthesis: FinalSynthesisRead | null;
}

export interface ProgressEvent {
  type: ProgressEventType;
  session_id: string;
  status: SessionStatus | string;
  round_number: number | null;
  step_name: StepName | string | null;
  agent_role: AgentRole | string | null;
  sequence_number: number | null;
  message: string;
  error_code: string | null;
  confirmation_question: string | null;
  timestamp: string;
}

export interface HealthResponse {
  status: string;
  service: string;
}

export interface AgentProfile {
  role: AgentRole;
  defaultName: string;
  displayName: string;
  title: string;
  stageSummary: string;
  description: string;
  localNotes: string;
  accentHex: string;
  badgeBg: string;
  badgeBorder: string;
  badgeText: string;
}
