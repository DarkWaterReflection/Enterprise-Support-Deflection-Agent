"use client";

import { useEffect, useRef, useState } from "react";

import { ActivityPanel } from "@/components/ActivityPanel";
import { KpiBar } from "@/components/KpiBar";
import { ChatResponse } from "@/lib/types";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  citations?: ChatResponse["citations"];
}

const SUGGESTIONS = [
  "How long do I have to return an item?",
  "What are the shipping options?",
  "Refund my order ORD-1002 please",
  "I want to talk to a human",
];

export default function Home() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [last, setLast] = useState<ChatResponse | null>(null);
  const [pending, setPending] = useState<ChatResponse | null>(null); // awaiting approval
  const [metricsKey, setMetricsKey] = useState(0);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, pending]);

  function applyResponse(data: ChatResponse) {
    setConversationId(data.conversation_id);
    setLast(data);
    setMetricsKey((k) => k + 1);
    if (data.status === "awaiting_approval") {
      setPending(data);
    } else {
      setPending(null);
      if (data.answer) {
        setMessages((m) => [
          ...m,
          { role: "assistant", content: data.answer as string, citations: data.citations },
        ]);
      }
    }
  }

  async function send(text: string) {
    const message = text.trim();
    if (!message || busy) return;
    setMessages((m) => [...m, { role: "user", content: message }]);
    setInput("");
    setBusy(true);
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ message, conversation_id: conversationId }),
      });
      const data = (await res.json()) as ChatResponse & { detail?: string };
      if (!res.ok) {
        setMessages((m) => [
          ...m,
          { role: "assistant", content: `⚠️ ${data.detail || "Something went wrong."}` },
        ]);
      } else {
        applyResponse(data);
      }
    } catch {
      setMessages((m) => [
        ...m,
        { role: "assistant", content: "⚠️ Could not reach the agent." },
      ]);
    } finally {
      setBusy(false);
    }
  }

  async function decide(approved: boolean) {
    if (!conversationId || busy) return;
    setBusy(true);
    try {
      const res = await fetch("/api/approve", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ conversation_id: conversationId, approved }),
      });
      const data = (await res.json()) as ChatResponse & { detail?: string };
      if (!res.ok) {
        setMessages((m) => [
          ...m,
          { role: "assistant", content: `⚠️ ${data.detail || "Approval failed."}` },
        ]);
        setPending(null);
      } else {
        applyResponse(data);
      }
    } finally {
      setBusy(false);
    }
  }

  const action = pending?.proposed_action;

  return (
    <div className="app">
      <div className="topbar">
        <div>
          <h1>Enterprise Support Deflection Agent</h1>
          <div className="tagline">
            RAG · confidence gating · human-in-the-loop · fully observable
          </div>
        </div>
        <KpiBar refreshKey={metricsKey} />
      </div>

      {/* Chat */}
      <div className="panel">
        <header>Conversation</header>
        <div className="body" ref={scrollRef}>
          {messages.length === 0 && (
            <div className="empty">
              <p>Ask a support question. Try:</p>
              <div className="cites" style={{ justifyContent: "center" }}>
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    className="ghost"
                    style={{ fontSize: 12, padding: "6px 10px" }}
                    onClick={() => send(s)}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}
          <div className="messages">
            {messages.map((m, i) => (
              <div key={i} className={`msg ${m.role}`}>
                {m.content}
                {m.citations && m.citations.length > 0 && (
                  <div className="cites">
                    {m.citations.map((c, j) => (
                      <span className="chip" key={j}>
                        {c.title || c.filename}
                        {c.score != null ? ` · ${c.score.toFixed(2)}` : ""}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {busy && <div className="msg assistant muted">Thinking…</div>}
          </div>
        </div>

        {pending && action && (
          <div className="approval">
            <h4>⏸ Human approval required</h4>
            <div className="mono">
              {action.name}({JSON.stringify(action.input)})
            </div>
            <div className="muted" style={{ marginTop: 6, fontSize: 12 }}>
              The agent paused before this sensitive action. Approve to execute, or reject to
              escalate to a specialist.
            </div>
            <div className="actions">
              <button className="good" disabled={busy} onClick={() => decide(true)}>
                Approve
              </button>
              <button className="danger" disabled={busy} onClick={() => decide(false)}>
                Reject &amp; escalate
              </button>
            </div>
          </div>
        )}

        <div className="composer">
          <input
            value={input}
            placeholder={pending ? "Resolve the approval above…" : "Ask a support question…"}
            disabled={busy || !!pending}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && send(input)}
          />
          <button disabled={busy || !!pending} onClick={() => send(input)}>
            Send
          </button>
        </div>
      </div>

      {/* Activity */}
      <ActivityPanel last={last} />
    </div>
  );
}
