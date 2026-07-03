"""LangGraph assembly, checkpointing, and the human-in-the-loop interrupt.

The graph is compiled with a checkpointer. When the decision node routes to
``human_approval`` for a sensitive action, that node calls LangGraph's ``interrupt()``,
which pauses the run and persists the partial state under the conversation's thread id.
The API surfaces the pending action; ``POST /approve`` resumes the run with
``Command(resume={"approved": ..., "note": ...})`` and the node continues from the
interrupt, executing the action only if approved.

Checkpointer: an in-process MemorySaver for portability. For multi-replica production,
swap in a Postgres/Redis checkpointer (langgraph-checkpoint-postgres) — the graph is
unchanged.
"""
from __future__ import annotations

from functools import lru_cache

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agent import nodes
from agent.state import AgentState


def build_graph() -> StateGraph:
    g = StateGraph(AgentState)

    g.add_node("planner", nodes.planner)
    g.add_node("retriever", nodes.retriever)
    g.add_node("tool_executor", nodes.tool_executor)
    g.add_node("decision", nodes.decision)
    g.add_node("human_approval", nodes.human_approval)
    g.add_node("responder", nodes.responder)
    g.add_node("termination", nodes.termination)

    g.add_edge(START, "planner")
    g.add_edge("planner", "retriever")
    g.add_edge("retriever", "tool_executor")
    g.add_edge("tool_executor", "decision")
    g.add_conditional_edges(
        "decision",
        nodes.route_after_decision,
        {"approval": "human_approval", "respond": "responder"},
    )
    g.add_edge("human_approval", "responder")
    g.add_edge("responder", "termination")
    g.add_edge("termination", END)
    return g


@lru_cache
def get_compiled_graph():
    checkpointer = MemorySaver()
    # ``human_approval`` pauses itself via LangGraph's dynamic ``interrupt()``; the run
    # resumes with ``Command(resume=...)`` carrying the human's decision. This is more
    # robust than ``interrupt_before`` + ``update_state``, which skips the node when the
    # injected state flips a conditional edge.
    return build_graph().compile(checkpointer=checkpointer)


def mermaid_diagram() -> str:
    """Return a Mermaid definition of the workflow for docs / the activity panel."""
    return (
        "graph TD\n"
        "    START([start]) --> planner[Planner]\n"
        "    planner --> retriever[Retriever]\n"
        "    retriever --> tool_executor[Tool Executor]\n"
        "    tool_executor --> decision{Decision / Confidence gate}\n"
        "    decision -- sensitive action --> human_approval[[Human Approval]]\n"
        "    decision -- proceed --> responder[Response Generator]\n"
        "    human_approval --> responder\n"
        "    responder --> termination[Termination]\n"
        "    termination --> END([end])\n"
    )
