// Mirrors the FastAPI `ChatResponse` (api/schemas.py). Kept intentionally permissive
// (optional fields) because the agent returns different shapes per outcome.

export interface Citation {
  title?: string | null;
  filename?: string | null;
  section?: string | null;
  source_url?: string | null;
  last_updated?: string | null;
  score?: number | null;
}

export interface RetrievalChunk {
  text: string;
  score: number;
  title?: string | null;
  filename?: string | null;
  section?: string | null;
  source_url?: string | null;
}

export interface RetrievalView {
  chunks: RetrievalChunk[];
  top_score: number;
  mean_score: number;
  n_chunks: number;
  latency_ms: number;
}

export interface ConfidenceView {
  stage?: string;
  score: number;
  should_answer: boolean;
  reason?: string;
  llm_self_score?: number;
  components?: { retrieval: number; coverage: number; llm: number };
}

export interface ToolResultView {
  tool: string;
  ok: boolean;
  data?: Record<string, unknown>;
  error?: string | null;
  latency_ms?: number;
  attempts?: number;
}

export interface ProposedAction {
  name: string;
  input: Record<string, unknown>;
}

export interface Usage {
  input_tokens?: number;
  output_tokens?: number;
  cost_usd?: number;
}

export interface ChatResponse {
  conversation_id: string;
  status: "completed" | "awaiting_approval";
  answer?: string | null;
  outcome?: string | null;
  citations: Citation[];
  confidence?: ConfidenceView | null;
  proposed_action?: ProposedAction | null;
  usage: Usage;
  retrieval?: RetrievalView | null;
  tool_results: ToolResultView[];
  latency_ms?: number | null;
}
