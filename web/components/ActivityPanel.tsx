"use client";

import { ChatResponse } from "@/lib/types";

import { WorkflowGraph } from "./WorkflowGraph";

function pct(x: number | undefined | null): string {
  if (x === undefined || x === null) return "—";
  return `${Math.round(x * 100)}%`;
}

function ScoreBar({ score }: { score: number }) {
  return (
    <div className="score-bar">
      <span style={{ width: `${Math.min(100, Math.max(0, score * 100))}%` }} />
    </div>
  );
}

// Which workflow node the last turn effectively ended on — drives the graph highlight.
function activeNode(r: ChatResponse | null): string | null {
  if (!r) return null;
  if (r.status === "awaiting_approval") return "human_approval";
  return "responder";
}

export function ActivityPanel({ last }: { last: ChatResponse | null }) {
  const retrieval = last?.retrieval;
  const confidence = last?.confidence;
  const tools = last?.tool_results ?? [];
  const usage = last?.usage ?? {};

  return (
    <div className="panel">
      <header>
        Agent Activity
        {last?.outcome && (
          <span className={`badge ${last.outcome}`}>{last.outcome}</span>
        )}
      </header>
      <div className="body">
        {!last && (
          <div className="empty">
            Send a message to see the agent&apos;s retrieval, confidence, tool calls, cost,
            and workflow path.
          </div>
        )}

        {last && (
          <>
            {/* Confidence */}
            <div className="section">
              <h3>Confidence gate</h3>
              <div className="card">
                <div className="row">
                  <strong>{pct(confidence?.score)}</strong>
                  <span className="muted mono">
                    {confidence?.should_answer ? "answer" : "abstain"}
                    {confidence?.stage ? ` · ${confidence.stage}` : ""}
                  </span>
                </div>
                {typeof confidence?.score === "number" && (
                  <ScoreBar score={confidence.score} />
                )}
                {confidence?.components && (
                  <div className="row muted mono" style={{ marginTop: 8 }}>
                    <span>retrieval {pct(confidence.components.retrieval)}</span>
                    <span>coverage {pct(confidence.components.coverage)}</span>
                    <span>llm {pct(confidence.components.llm)}</span>
                  </div>
                )}
                {confidence?.reason && (
                  <div className="muted" style={{ marginTop: 6, fontSize: 12 }}>
                    {confidence.reason}
                  </div>
                )}
              </div>
            </div>

            {/* Retrieved docs */}
            <div className="section">
              <h3>
                Retrieved documents{" "}
                {retrieval && (
                  <span className="muted mono">
                    · {retrieval.n_chunks} chunks · {retrieval.latency_ms}ms
                  </span>
                )}
              </h3>
              {retrieval && retrieval.chunks.length > 0 ? (
                retrieval.chunks.map((c, i) => (
                  <div className="card" key={i}>
                    <div className="row">
                      <strong>
                        [{i + 1}] {c.title || c.filename || "source"}
                      </strong>
                      <span className="mono muted">{c.score.toFixed(3)}</span>
                    </div>
                    <ScoreBar score={c.score} />
                    <div className="muted" style={{ marginTop: 6, fontSize: 12 }}>
                      {c.section ? `${c.section} · ` : ""}
                      {c.filename}
                    </div>
                    <div style={{ marginTop: 6, fontSize: 12 }}>
                      {c.text.slice(0, 160)}
                      {c.text.length > 160 ? "…" : ""}
                    </div>
                  </div>
                ))
              ) : (
                <div className="muted mono">No chunks cleared the similarity floor.</div>
              )}
            </div>

            {/* Tool calls */}
            <div className="section">
              <h3>Tool calls</h3>
              {tools.length > 0 ? (
                tools.map((t, i) => (
                  <div className="card" key={i}>
                    <div className="row">
                      <span className="mono">{t.tool}</span>
                      <span className={`badge ${t.ok ? "ok" : "fail"}`}>
                        {t.ok ? "ok" : "fail"}
                      </span>
                    </div>
                    <div className="muted mono" style={{ marginTop: 6, fontSize: 12 }}>
                      {t.error
                        ? t.error
                        : JSON.stringify(t.data ?? {}).slice(0, 140)}
                    </div>
                    <div className="muted mono" style={{ marginTop: 4, fontSize: 11 }}>
                      {typeof t.latency_ms === "number" ? `${t.latency_ms}ms` : ""}
                      {t.attempts ? ` · ${t.attempts} attempt(s)` : ""}
                    </div>
                  </div>
                ))
              ) : (
                <div className="muted mono">No tools called this turn.</div>
              )}
            </div>

            {/* Cost / tokens / latency */}
            <div className="section">
              <h3>Cost &amp; latency</h3>
              <div className="card">
                <div className="row">
                  <span className="muted">Tokens (in/out)</span>
                  <span className="mono">
                    {usage.input_tokens ?? 0} / {usage.output_tokens ?? 0}
                  </span>
                </div>
                <div className="row">
                  <span className="muted">LLM cost</span>
                  <span className="mono">
                    ${(usage.cost_usd ?? 0).toFixed(6)}
                  </span>
                </div>
                <div className="row">
                  <span className="muted">End-to-end latency</span>
                  <span className="mono">
                    {last.latency_ms != null ? `${last.latency_ms}ms` : "—"}
                  </span>
                </div>
              </div>
            </div>

            {/* Workflow */}
            <div className="section">
              <h3>Workflow</h3>
              <WorkflowGraph active={activeNode(last)} />
            </div>
          </>
        )}
      </div>
    </div>
  );
}
