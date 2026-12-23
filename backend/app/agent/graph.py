from functools import lru_cache

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from ..config import settings
from .. import access, repo, workflow
from .context import candidate_context
from .prompts import build_system
from .tools import TOOLS


class AgentNotConfigured(RuntimeError):
    pass


@lru_cache
def _llm():
    if not settings.openrouter_api_key:
        raise AgentNotConfigured("OPENROUTER_API_KEY is not set (backend/.env).")
    return ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.openrouter_api_key,
        base_url=settings.openrouter_base_url,
        temperature=0,
    ).bind_tools(TOOLS)


async def agent_node(state: MessagesState, config: RunnableConfig):
    focus_id = (config.get("configurable") or {}).get("candidate_id")
    focus = await access.candidate(focus_id) if focus_id else None  # same visibility rules as everywhere else
    if focus:
        roster, stages = "(only the candidate below is in scope)", ""
        focus_text = await candidate_context(focus)
    else:
        rows = await repo.find("candidates", await access.candidate_filter(), limit=200)
        roster = "\n".join(f"{c['ref']}: {c['name']} - {c['role']} [{c['status']}]" for c in rows)
        stages = ", ".join(f"{s['key']} = {s['label']}" for s in await workflow.all_stages())
        focus_text = ""
    reply = await _llm().ainvoke([SystemMessage(build_system(roster, stages, focus_text))] + state["messages"])
    return {"messages": [reply]}


def build_graph():
    g = StateGraph(MessagesState)
    g.add_node("agent", agent_node)
    g.add_node("tools", ToolNode(TOOLS))
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: END})
    g.add_edge("tools", "agent")
    return g.compile()


_graph = None


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)


async def run_agent(user_text: str, candidate_id: str | None = None) -> dict:
    """Run one agent turn. Returns {"reply": str, "actions": [{tool, args, result}]}.
    With `candidate_id` the agent is told that candidate's own flow, current stage rules and recent thread."""
    global _graph
    _llm()  # fail fast if not configured
    if _graph is None:
        _graph = build_graph()
    try:
        out = await _graph.ainvoke({"messages": [HumanMessage(user_text)]}, {"recursion_limit": 14, "configurable": {"candidate_id": candidate_id}})
    except Exception as e:  # GraphRecursionError etc.
        if type(e).__name__ == "GraphRecursionError":
            return {"reply": "I got stuck in a loop and stopped. Check the activity log for what was done.", "actions": []}
        raise
    msgs = out["messages"]
    results = {m.tool_call_id: _text(m.content) for m in msgs if isinstance(m, ToolMessage)}
    actions = [
        {"tool": tc["name"], "args": tc["args"], "result": results.get(tc["id"], "")}
        for m in msgs
        if isinstance(m, AIMessage)
        for tc in m.tool_calls
    ]
    last = next((m for m in reversed(msgs) if isinstance(m, AIMessage)), None)
    return {"reply": _text(last.content) if last else "", "actions": actions}
