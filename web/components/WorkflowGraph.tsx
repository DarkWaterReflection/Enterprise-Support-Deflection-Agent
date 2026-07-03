"use client";

// Dependency-free visualization of the LangGraph workflow. The backend also exposes the
// canonical Mermaid definition at GET /workflow; this renders the same graph and highlights
// the stage the current turn reached.

const NODES = [
  { id: "planner", label: "Planner" },
  { id: "retriever", label: "Retriever" },
  { id: "tool_executor", label: "Tool Executor" },
  { id: "decision", label: "Decision / Confidence gate" },
  { id: "human_approval", label: "Human Approval", sensitive: true },
  { id: "responder", label: "Response Generator" },
  { id: "termination", label: "Termination" },
];

export function WorkflowGraph({ active }: { active?: string | null }) {
  return (
    <div className="flow">
      {NODES.map((n, i) => (
        <div key={n.id}>
          <div
            className={
              "node" +
              (active === n.id ? " active" : "") +
              (n.sensitive ? " sensitive" : "")
            }
          >
            <span>{n.label}</span>
            {n.sensitive && <span className="chip">approval</span>}
          </div>
          {i < NODES.length - 1 && <div className="arrow">↓</div>}
        </div>
      ))}
    </div>
  );
}
