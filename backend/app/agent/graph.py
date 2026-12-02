from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from app.agent.guardrails import (
    BILINGUAL_REFUSAL_MESSAGE,
    classify_intent,
    validate_user_input,
    verify_grounded_response,
)
from app.agent.memory import get_checkpointer
from app.agent.prompts import build_system_message
from app.agent.state import (
    AgentState,
    extract_turn_messages,
    extract_turn_properties,
    extract_turn_tool_calls,
    trim_conversation_messages,
)
from app.agent.tools import TOOLS
from app.core.config import settings


def content_to_text(content: Any) -> str:
    """Convert string or structured content-block message payload to plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, Sequence) and not isinstance(content, (bytes, bytearray)):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    return str(content)


def is_human_msg(msg: Any) -> bool:
    """Return True if msg represents a user/human message."""
    if isinstance(msg, HumanMessage):
        return True
    if isinstance(msg, dict):
        return msg.get("type") == "human" or msg.get("role") in {"user", "human"}
    return getattr(msg, "type", None) == "human"


def is_ai_msg(msg: Any) -> bool:
    """Return True if msg represents an assistant/AI message."""
    if isinstance(msg, AIMessage):
        return True
    if isinstance(msg, dict):
        return msg.get("type") == "ai" or msg.get("role") in {"assistant", "ai"}
    return getattr(msg, "type", None) == "ai"


def get_msg_content(msg: Any) -> Any:
    """Extract raw content from a LangChain message or dict."""
    return msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", None)


def _get_msg_id(msg: Any) -> str | None:
    raw = msg.get("id") if isinstance(msg, dict) else getattr(msg, "id", None)
    return str(raw) if raw else None


@lru_cache(maxsize=1)
def get_llm() -> ChatOpenAI:
    """Return a cached streaming-enabled ChatOpenAI client configured from settings."""
    api_key = (settings.LLM_API_KEY or "").strip() or "unconfigured"
    kwargs: dict[str, Any] = {
        "model": settings.LLM_MODEL,
        "api_key": api_key,
        "temperature": 0.2,
        "timeout": 60,
        "max_retries": 2,
        "streaming": True,
    }
    base_url = (settings.LLM_BASE_URL or "").strip()
    if base_url:
        kwargs["base_url"] = base_url
    return ChatOpenAI(**kwargs)


def guardrail_input(state: AgentState) -> dict[str, Any]:
    """Validate the latest user message for safety/injection and classify turn intent."""
    messages = list(state.get("messages") or [])
    last_human: Any = None
    for msg in reversed(messages):
        if is_human_msg(msg):
            last_human = msg
            break

    text = content_to_text(get_msg_content(last_human)) if last_human is not None else ""
    is_safe, reason = validate_user_input(text)
    intent = classify_intent(text)

    if not is_safe:
        refusal = reason or BILINGUAL_REFUSAL_MESSAGE
        return {
            "intent": intent,
            "guardrail_blocked": True,
            "block_reason": refusal,
            "turn_properties": [],
            "grounding_warnings": [],
            "messages": [AIMessage(content=refusal)],
        }

    return {
        "intent": intent,
        "guardrail_blocked": False,
        "block_reason": None,
        "turn_properties": [],
        "grounding_warnings": [],
    }


def _route_after_guardrail_input(state: AgentState) -> str:
    if state.get("guardrail_blocked"):
        return END
    return "agent_model"


def agent_model(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Run the tool-bound LLM over trimmed conversation history with intent guidance."""
    trimmed = trim_conversation_messages(list(state.get("messages") or []), max_messages=16)
    system_msg = build_system_message(state.get("intent"))
    model_messages: list[AnyMessage] = [system_msg, *trimmed]

    llm_with_tools = get_llm().bind_tools(TOOLS)
    if config is not None:
        response = llm_with_tools.invoke(model_messages, config=config)
    else:
        response = llm_with_tools.invoke(model_messages)
    return {"messages": [response]}


def guardrail_output(state: AgentState) -> dict[str, Any]:
    """Extract current-turn properties/tool calls and verify URL & booking grounding."""
    messages = list(state.get("messages") or [])
    turn_properties = extract_turn_properties(messages)
    turn_tool_calls = extract_turn_tool_calls(messages)
    tool_names_called = [str(tc["name"]) for tc in turn_tool_calls if tc.get("name")]

    turn_msgs = extract_turn_messages(messages) if any(is_human_msg(m) for m in messages) else messages
    last_ai: Any = None
    for msg in reversed(turn_msgs):
        if is_ai_msg(msg):
            last_ai = msg
            break

    if last_ai is None:
        return {
            "turn_properties": turn_properties,
            "grounding_warnings": [],
        }

    orig_answer = content_to_text(get_msg_content(last_ai))
    clean_answer, warnings = verify_grounded_response(
        orig_answer,
        turn_properties,
        tool_names_called,
    )

    update: dict[str, Any] = {
        "turn_properties": turn_properties,
        "grounding_warnings": warnings,
    }
    if clean_answer != orig_answer:
        msg_id = _get_msg_id(last_ai)
        updated_ai = AIMessage(id=msg_id, content=clean_answer) if msg_id else AIMessage(content=clean_answer)
        update["messages"] = [updated_ai]

    return update


def build_agent_graph() -> StateGraph:
    """Construct the uncompiled LangGraph StateGraph for Aqar-AI."""
    graph = StateGraph(AgentState)
    graph.add_node("guardrail_input", guardrail_input)
    graph.add_node("agent_model", agent_model)
    graph.add_node("tools", ToolNode(TOOLS))
    graph.add_node("guardrail_output", guardrail_output)

    graph.add_edge(START, "guardrail_input")
    graph.add_conditional_edges(
        "guardrail_input",
        _route_after_guardrail_input,
        {END: END, "agent_model": "agent_model"},
    )
    graph.add_conditional_edges(
        "agent_model",
        tools_condition,
        {"tools": "tools", "__end__": "guardrail_output"},
    )
    graph.add_edge("tools", "agent_model")
    graph.add_edge("guardrail_output", END)
    return graph


@lru_cache(maxsize=1)
def get_agent() -> Any:
    """Compile and cache the LangGraph agent with the configured checkpointer."""
    return build_agent_graph().compile(checkpointer=get_checkpointer())
