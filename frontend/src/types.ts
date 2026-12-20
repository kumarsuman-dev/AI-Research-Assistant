export type TaskStatus =
  | 'pending'
  | 'running'
  | 'awaiting_approval'
  | 'completed'
  | 'failed'
  | 'rejected';

export interface PlanStep {
  step_id: number;
  title: string;
  description: string;
  recommended_tool: string | null;
  tool_input_hint: string | null;
  status: 'pending' | 'in_progress' | 'completed' | 'failed' | 'skipped';
}

export interface ResearchPlan {
  goal: string;
  complexity: 'simple' | 'moderate' | 'complex';
  requires_human_approval: boolean;
  approval_reason: string | null;
  steps: PlanStep[];
}

export interface ToolCallRecord {
  step_id: number;
  tool_name: string;
  tool_args: Record<string, unknown>;
  success: boolean;
  output: string | null;
  error: string | null;
  used_fallback: boolean;
  duration_ms: number;
  attempt: number;
  timestamp: string;
}

export interface ExecutionTraceEvent {
  node: string;
  status: 'started' | 'completed' | 'failed' | 'routing' | 'paused';
  message: string;
  metadata: Record<string, unknown>;
  timestamp: string;
}

export interface ResultEvaluation {
  is_sufficient: boolean;
  confidence_score: number;
  missing_information: string | null;
  needs_more_research: boolean;
  next_research_focus: string | null;
  verified_facts: string[];
}

export interface ResearchReport {
  title: string;
  executive_summary: string;
  key_findings: string[];
  detailed_analysis: string;
  calculations_or_metrics: string[];
  sources: string[];
  confidence_score: number;
  limitations: string | null;
}

export interface TaskResponse {
  task_id: string;
  conversation_id: string;
  query: string;
  status: TaskStatus;
  plan: ResearchPlan | null;
  tool_calls: ToolCallRecord[];
  execution_trace: ExecutionTraceEvent[];
  evaluation: ResultEvaluation | null;
  report: ResearchReport | null;
  final_markdown: string | null;
  human_approval_required: boolean;
  human_approval_status: 'pending' | 'approved' | 'rejected' | 'not_required';
  error_message: string | null;
  created_at: string;
  updated_at: string;
}
