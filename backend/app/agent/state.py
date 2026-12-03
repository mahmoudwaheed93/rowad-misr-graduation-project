from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph.message import add_messages
from pydantic import ValidationError

from app.schemas.contract import Property

logger = logging.getLogger("aqar_ai.agent")

PROPERTY_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "search_properties",
        "compare_properties",
        "get_price_stats",
    }
)


class AgentState(TypedDict):
    """Canonical LangGraph conversation state for the Aqar-AI real-estate agent."""

    messages: Annotated[list[AnyMessage], add_messages]
    session_id: str
    user_id: str | None
    intent: str
    guardrail_blocked: bool
    block_reason: str | None
    turn_properties: list[dict[str, Any]]
    grounding_warnings: list[str]


def _is_human_message(msg: Any) -> bool:
    if isinstance(msg, HumanMessage):
        return True
    if isinstance(msg, dict):
        return msg.get("type") == "human" or msg.get("role") in {"user", "human"}
    return getattr(msg, "type", None) == "human"


def _is_system_message(msg: Any) -> bool:
    if isinstance(msg, SystemMessage):
        return True
    if isinstance(msg, dict):
        return msg.get("type") == "system" or msg.get("role") == "system"
    return getattr(msg, "type", None) == "system"


def _is_ai_message(msg: Any) -> bool:
    if isinstance(msg, AIMessage):
        return True
    if isinstance(msg, dict):
        return msg.get("type") == "ai" or msg.get("role") in {"assistant", "ai"}
    return getattr(msg, "type", None) == "ai"


def _is_tool_message(msg: Any) -> bool:
    if isinstance(msg, ToolMessage):
        return True
    if isinstance(msg, dict):
        return msg.get("type") == "tool" or msg.get("role") == "tool"
    return getattr(msg, "type", None) == "tool"


def _get_tool_calls(msg: Any) -> list[Any]:
    if isinstance(msg, dict):
        calls = msg.get("tool_calls")
    else:
        calls = getattr(msg, "tool_calls", None)
    return list(calls) if isinstance(calls, Sequence) and not isinstance(calls, (str, bytes)) else []


def _get_msg_name(msg: Any) -> str | None:
    if isinstance(msg, dict):
        name = msg.get("name")
    else:
        name = getattr(msg, "name", None)
    return str(name) if name is not None else None


def _get_msg_content(msg: Any) -> Any:
    if isinstance(msg, dict):
        return msg.get("content")
    return getattr(msg, "content", None)


def _resolve_current_turn_messages(messages: Sequence[AnyMessage]) -> list[AnyMessage]:
    """Return turn messages strictly after the last HumanMessage if one exists, else messages as-is."""
    if any(_is_human_message(msg) for msg in messages):
        return extract_turn_messages(list(messages))
    return list(messages)


def _parse_json_content(content: Any) -> Any | None:
    """Safely parse ToolMessage content (str, dict, or content-block list) as JSON."""
    if content is None:
        return None
    if isinstance(content, (dict, list)):
        if (
            isinstance(content, list)
            and content
            and all(isinstance(block, dict) and "text" in block for block in content)
        ):
            joined = "\n".join(str(block.get("text", "")) for block in content).strip()
            if not joined:
                return None
            try:
                return json.loads(joined)
            except (json.JSONDecodeError, TypeError, ValueError):
                return None
        return content
    if isinstance(content, str):
        stripped = content.strip()
        if not stripped:
            return None
        try:
            return json.loads(stripped)
        except (json.JSONDecodeError, TypeError, ValueError):
            return None
    return None


def _extract_candidate_items(payload: Any) -> list[dict[str, Any]]:
    """Collect candidate property dicts from tool JSON 'results' or 'comparables' fields."""
    candidates: list[dict[str, Any]] = []
    if isinstance(payload, dict):
        for key in ("results", "comparables"):
            items = payload.get(key)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        candidates.append(item)
    elif isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                candidates.append(item)
    return candidates


def extract_turn_messages(messages: list[AnyMessage]) -> list[AnyMessage]:
    """Return ONLY messages strictly AFTER the last HumanMessage.

    Prevents historical tool outputs or prior-turn properties from bleeding into the current turn.
    """
    if not messages:
        return []
    for idx in range(len(messages) - 1, -1, -1):
        if _is_human_message(messages[idx]):
            return list(messages[idx + 1 :])
    return []


def extract_turn_properties(messages: list[AnyMessage]) -> list[dict[str, Any]]:
    """Extract, validate, and deduplicate Property dicts from current-turn ToolMessages."""
    turn_messages = _resolve_current_turn_messages(messages)
    if not turn_messages:
        return []

    properties: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for msg in turn_messages:
        if not _is_tool_message(msg):
            continue
        tool_name = _get_msg_name(msg)
        if tool_name not in PROPERTY_TOOL_NAMES:
            continue

        payload = _parse_json_content(_get_msg_content(msg))
        if payload is None:
            continue

        for raw_item in _extract_candidate_items(payload):
            candidate = dict(raw_item)
            if isinstance(candidate.get("url"), str) and not candidate["url"].strip():
                candidate["url"] = None

            try:
                prop = Property.model_validate(candidate)
            except ValidationError as exc:
                logger.warning("Skipping invalid property item from tool=%s: %s", tool_name, exc)
                continue

            prop_id = prop.property_id.strip()
            if not prop_id or not prop.title.strip():
                continue
            if prop_id in seen_ids:
                continue

            seen_ids.add(prop_id)
            properties.append(prop.model_dump(mode="json"))

    return properties


def extract_turn_tool_calls(messages: list[AnyMessage]) -> list[dict[str, Any]]:
    """Extract clean [{'name': ..., 'args': ...}] entries from current-turn AIMessage.tool_calls."""
    turn_messages = _resolve_current_turn_messages(messages)
    if not turn_messages:
        return []

    extracted: list[dict[str, Any]] = []
    for msg in turn_messages:
        if not _is_ai_message(msg):
            continue
        for tc in _get_tool_calls(msg):
            if isinstance(tc, dict):
                name = str(tc.get("name") or "").strip()
                raw_args = tc.get("args")
            else:
                name = str(getattr(tc, "name", "") or "").strip()
                raw_args = getattr(tc, "args", None)

            if not name:
                continue
            args = dict(raw_args) if isinstance(raw_args, dict) else {}
            extracted.append({"name": name, "args": args})

    return extracted


def trim_conversation_messages(messages: list[AnyMessage], max_messages: int = 16) -> list[AnyMessage]:
    """Safely trim conversation history for LLM input while preserving tool-call/tool-response pairing.

    Never splits an AIMessage with tool_calls from its corresponding ToolMessages, and drops
    orphaned ToolMessages so LLM provider message-ordering invariants remain valid.
    """
    if max_messages <= 0 or not messages:
        return []

    leading_system: list[AnyMessage] = []
    idx = 0
    while idx < len(messages) and _is_system_message(messages[idx]):
        leading_system.append(messages[idx])
        idx += 1

    if len(leading_system) >= max_messages:
        return list(leading_system[:max_messages])

    budget = max_messages - len(leading_system)
    body = messages[idx:]

    # Partition body into atomic blocks that cannot be split without breaking tool pairing.
    blocks: list[list[AnyMessage]] = []
    pos = 0
    total_body = len(body)
    while pos < total_body:
        current = body[pos]
        if _is_ai_message(current) and _get_tool_calls(current):
            group: list[AnyMessage] = [current]
            next_pos = pos + 1
            while next_pos < total_body and _is_tool_message(body[next_pos]):
                group.append(body[next_pos])
                next_pos += 1
            blocks.append(group)
            pos = next_pos
            continue

        if _is_tool_message(current):
            # Drop orphaned ToolMessage whose AIMessage was already trimmed or missing.
            pos += 1
            continue

        blocks.append([current])
        pos += 1

    selected_reversed: list[list[AnyMessage]] = []
    used = 0
    for block in reversed(blocks):
        if used + len(block) > budget:
            break
        selected_reversed.append(block)
        used += len(block)

    trimmed_body: list[AnyMessage] = []
    for block in reversed(selected_reversed):
        trimmed_body.extend(block)

    return [*leading_system, *trimmed_body]
