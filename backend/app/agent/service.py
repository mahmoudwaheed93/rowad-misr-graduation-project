from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import time
from collections.abc import Iterator, Sequence
from typing import Any
from uuid import UUID, uuid4

from langchain_core.messages import AIMessageChunk, AnyMessage, HumanMessage
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent import graph as agent_graph
from app.agent.graph import (
    content_to_text,
    get_agent,
    get_llm,
    get_msg_content,
    is_ai_msg,
    is_human_msg,
)
from app.agent.guardrails import (
    BILINGUAL_REFUSAL_MESSAGE,
    classify_intent,
    validate_user_input,
    verify_grounded_response,
)
from app.agent.memory import persist_chat_turn
from app.agent.observability import get_langfuse_callback, log_agent_run
from app.agent.state import (
    extract_turn_messages,
    extract_turn_properties,
    extract_turn_tool_calls,
)
from app.agent.tools import (
    calculate_installment,
    compare_properties,
    get_price_stats,
    register_interest,
    search_properties,
)
from app.core.config import settings
from app.db.models import ChatMessage, ChatSession
from app.rag.normalize import normalize_text, parse_budget
from app.schemas.contract import ChatEvent, Property

logger = logging.getLogger("aqar_ai.agent.service")

_ORIGINAL_GET_AGENT = get_agent
_ORIGINAL_GRAPH_GET_AGENT = agent_graph.get_agent
_ORIGINAL_GRAPH_GET_LLM = agent_graph.get_llm

_ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06FF]")
_PROPERTY_ID_RE = re.compile(r"\b([A-Za-z]{2,15}[-_]\d+(?:[-_]\d+)*)\b")
_PHONE_CANDIDATE_RE = re.compile(r"(?:\+20|0)[\s-]*1[0125](?:[\s-]*\d){8}\b")
_STRICT_PHONE_RE = re.compile(r"^(?:\+20|0)1[0125][0-9]{8}$")
_CONTACT_EMAIL_RE = re.compile(r"\b[\w.+%-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_CONTACT_PHONE_RE = re.compile(r"(?:\+?20|0)[\s().-]*1[0125](?:[\s().-]*\d){8}\b")
_BEDROOMS_RE = re.compile(
    r"\b(\d{1,2})\s*(?:bed(?:room)?s?|br|غرف|غرفه|اوض|اوضه)\b",
    re.IGNORECASE,
)
_AREA_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(?:sqm|m2|m²|sq\s*m|متر)\b",
    re.IGNORECASE,
)
_YEARS_RE = re.compile(
    r"\b(\d{1,2})\s*(?:years?|yrs?|سنه|سنين|سنوات)\b",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")

_DISTRICT_KEYWORDS: tuple[str, ...] = (
    "new administrative capital",
    "administrative capital",
    "العاصمه الاداريه الجديده",
    "العاصمه الاداريه",
    "new capital",
    "fifth settlement",
    "5th settlement",
    "التجمع الخامس",
    "القاهره الجديده",
    "new cairo",
    "el sheikh zayed",
    "sheikh zayed",
    "الشيخ زايد",
    "6th of october",
    "السادس من اكتوبر",
    "6th october",
    "6 october",
    "6 اكتوبر",
    "ain sokhna",
    "al ain al sokhna",
    "العين السخنه",
    "north coast",
    "الساحل الشمالي",
    "mostakbal city",
    "مستقبل سيتي",
    "مدينه المستقبل",
    "shorouk city",
    "el shorouk",
    "heliopolis",
    "مصر الجديده",
    "هليوبوليس",
    "هيليوبوليس",
    "mohandiseen",
    "mohandessin",
    "المهندسين",
    "nasr city",
    "مدينه نصر",
    "rehab city",
    "al rehab",
    "el rehab",
    "madinaty",
    "مدينتي",
    "obour city",
    "el obour",
    "hurghada",
    "الغردقه",
    "el gouna",
    "zamalek",
    "الزمالك",
    "mokattam",
    "المقطم",
    "التجمع",
    "المعادي",
    "maadi",
    "الرحاب",
    "الشروق",
    "الساحل",
    "السخنه",
    "اكتوبر",
    "زايد",
    "العبور",
    "الجونه",
    "الجيزه",
    "الاسكندريه",
    "اسكندريه",
    "alexandria",
    "dokki",
    "الدقي",
    "giza",
    "gouna",
    "sahel",
    "sokhna",
    "rehab",
    "shorouk",
    "obour",
    "القاهره",
    "cairo",
)

_PROPERTY_TYPE_PATTERNS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("twin house", "twinhouse", "توين هاوس"), "Twin House"),
    (("townhouse", "town house", "تاون هاوس"), "Townhouse"),
    (("penthouse", "بنتهاوس"), "Penthouse"),
    (("duplex", "دوبلكس"), "Duplex"),
    (("chalet", "شاليه", "شاليهات"), "Chalet"),
    (("studio", "استوديو"), "Studio"),
    (("villa", "villas", "فيلا", "فيلات"), "Villa"),
    (("apartment", "apartments", "flat", "flats", "شقه", "شقق"), "Apartment"),
)


def _resolve_user_id(user_id: UUID | str | None) -> UUID | None:
    if user_id is None:
        return None
    if isinstance(user_id, UUID):
        return user_id
    raw = str(user_id).strip()
    if not raw:
        return None
    return UUID(raw)


def _enforce_session_ownership(
    db: Session | None,
    session_id: str,
    user_id: UUID | str | None,
    session_token: str | None = None,
) -> tuple[UUID | None, str]:
    """Bind chat history to an owner or a guest capability and a server-side checkpoint generation."""
    resolved_user_id = _resolve_user_id(user_id)
    if db is None:
        # Without durable ownership data, allow a stateless turn but never resume a stored checkpoint.
        return resolved_user_id, f"ephemeral:{uuid4().hex}"

    try:
        existing = db.get(ChatSession, session_id)
    except SQLAlchemyError:
        logger.error("Cannot verify chat session ownership while the database is unavailable.")
        raise

    guest_secret_hash = (
        hashlib.sha256(session_token.encode("ascii")).hexdigest()
        if resolved_user_id is None and session_token
        else None
    )
    if existing is None:
        if resolved_user_id is None and guest_secret_hash is None:
            raise PermissionError("A guest session token is required to start a chat session")
        existing = ChatSession(
            id=session_id,
            user_id=resolved_user_id,
            session_secret_hash=guest_secret_hash,
        )
        db.add(existing)
        try:
            db.commit()
            db.refresh(existing)
        except IntegrityError:
            db.rollback()
            existing = db.get(ChatSession, session_id)
            if existing is None:
                raise
        except SQLAlchemyError:
            db.rollback()
            logger.error("Cannot persist chat session ownership while the database is unavailable.")
            raise

    if existing.user_id != resolved_user_id:
        raise PermissionError("Session belongs to another user")
    if resolved_user_id is None:
        stored_hash = existing.session_secret_hash or ""
        supplied_hash = guest_secret_hash or ""
        if not stored_hash or not supplied_hash or not hmac.compare_digest(stored_hash, supplied_hash):
            raise PermissionError("Invalid guest session token")

    return resolved_user_id, existing.checkpoint_id


def _contains_contact_data(value: Any) -> bool:
    """Detect contact data recursively so sensitive traces can be suppressed."""
    if isinstance(value, str):
        return bool(_CONTACT_EMAIL_RE.search(value) or _CONTACT_PHONE_RE.search(value))
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).strip().lower() in {"phone", "buyer_phone", "email", "buyer_email"} and child:
                return True
            if _contains_contact_data(child):
                return True
    elif isinstance(value, (list, tuple, set)):
        return any(_contains_contact_data(item) for item in value)
    return False


def _session_contains_contact_data(db: Session | None, session_id: str) -> bool:
    """Return True when this session has stored contact data or could not be checked."""
    if db is None:
        return False
    try:
        rows = db.execute(
            select(ChatMessage.content, ChatMessage.tool_calls_json).where(
                ChatMessage.session_id == session_id
            )
        ).all()
    except SQLAlchemyError as exc:
        logger.warning(
            "Suppressing Langfuse trace because session privacy could not be checked (%s).",
            type(exc).__name__,
        )
        return True

    for content, tool_calls in rows:
        if _contains_contact_data(content) or _contains_contact_data(tool_calls):
            return True
        if isinstance(tool_calls, list) and any(
            isinstance(call, dict) and call.get("name") == "register_interest" for call in tool_calls
        ):
            return True
    return False


def _has_configured_llm_or_mock() -> bool:
    """Return True if an LLM API key is configured or an agent/LLM test mock is active."""
    if (settings.LLM_API_KEY or "").strip():
        return True
    if get_agent is not _ORIGINAL_GET_AGENT:
        return True
    if agent_graph.get_agent is not _ORIGINAL_GRAPH_GET_AGENT:
        return True
    if get_llm is not _ORIGINAL_GRAPH_GET_LLM or agent_graph.get_llm is not _ORIGINAL_GRAPH_GET_LLM:
        return True
    return False


def _resolve_agent() -> Any:
    if get_agent is not _ORIGINAL_GET_AGENT:
        return get_agent()
    return agent_graph.get_agent()


def _chunk_delta_text(msg_chunk: Any) -> str:
    """Extract incremental text delta from an AIMessageChunk when no tool call chunks exist."""
    if not isinstance(msg_chunk, AIMessageChunk) and getattr(msg_chunk, "type", None) not in {
        "AIMessageChunk",
        "ai",
    }:
        return ""
    if getattr(msg_chunk, "tool_call_chunks", None) or getattr(msg_chunk, "tool_calls", None):
        return ""

    content = getattr(msg_chunk, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") in {None, "text"}:
                text_val = block.get("text")
                if isinstance(text_val, str):
                    parts.append(text_val)
        return "".join(parts)
    return ""


def _extract_calls_from_message(msg: Any) -> list[dict[str, Any]]:
    raw_calls = msg.get("tool_calls") if isinstance(msg, dict) else getattr(msg, "tool_calls", None)
    if not isinstance(raw_calls, Sequence) or isinstance(raw_calls, (str, bytes)):
        return []
    calls: list[dict[str, Any]] = []
    for tc in raw_calls:
        if isinstance(tc, dict):
            name = str(tc.get("name") or "").strip()
            raw_args = tc.get("args")
        else:
            name = str(getattr(tc, "name", "") or "").strip()
            raw_args = getattr(tc, "args", None)
        if name:
            calls.append({"name": name, "args": dict(raw_args) if isinstance(raw_args, dict) else {}})
    return calls


def _normalize_property_dicts(raw_props: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_props, Sequence) or isinstance(raw_props, (str, bytes)):
        return []
    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in raw_props:
        try:
            prop = item if isinstance(item, Property) else Property.model_validate(item)
        except ValidationError:
            continue
        pid = prop.property_id.strip()
        if not pid or not prop.title.strip() or pid in seen_ids:
            continue
        seen_ids.add(pid)
        normalized.append(prop.model_dump(mode="json"))
    return normalized


def _extract_last_ai_answer(messages: list[AnyMessage]) -> str:
    turn_msgs = extract_turn_messages(messages) if any(is_human_msg(m) for m in messages) else messages
    for msg in reversed(turn_msgs):
        if is_ai_msg(msg):
            return content_to_text(get_msg_content(msg))
    for msg in reversed(messages):
        if is_ai_msg(msg):
            return content_to_text(get_msg_content(msg))
    return ""


def _finalize_turn(
    *,
    db: Session | None,
    session_id: str,
    resolved_user_id: UUID | None,
    user_message: str,
    assistant_message: str,
    intent: str,
    properties: list[dict[str, Any]],
    tool_calls: list[dict[str, Any]],
    warnings: list[str],
    started: float,
) -> None:
    """Persist chat turn to PostgreSQL (when db provided) and emit structured telemetry."""
    if db is not None:
        try:
            persist_chat_turn(
                db=db,
                session_id=session_id,
                user_id=resolved_user_id,
                user_message=user_message,
                assistant_message=assistant_message,
                properties=properties,
                tool_calls=tool_calls,
            )
        except PermissionError:
            raise
        except SQLAlchemyError as exc:
            logger.warning("Skipping chat turn DB persistence (DB unavailable): %s", exc)

    latency_ms = int((time.perf_counter() - started) * 1000)
    log_agent_run(
        session_id=session_id,
        intent=intent,
        tools=[str(tc.get("name") or "") for tc in tool_calls if tc.get("name")],
        latency_ms=latency_ms,
        property_count=len(properties),
        warnings=warnings,
    )


def _build_initial_state(message: str, session_id: str, user_id: UUID | None, intent: str) -> dict[str, Any]:
    return {
        "messages": [HumanMessage(content=message)],
        "session_id": session_id,
        "user_id": str(user_id) if user_id else None,
        "intent": intent,
        "guardrail_blocked": False,
        "block_reason": None,
        "turn_properties": [],
        "grounding_warnings": [],
    }


def _build_run_config(
    session_id: str,
    user_id: UUID | None,
    intent: str,
    *,
    checkpoint_thread_id: str | None = None,
    db: Session | None = None,
    user_message: str = "",
) -> dict[str, Any]:
    config: dict[str, Any] = {
        "recursion_limit": 12,
        "configurable": {"thread_id": checkpoint_thread_id or session_id},
    }
    sensitive_turn = intent == "register_interest" or _contains_contact_data(user_message)
    sensitive_history = _session_contains_contact_data(db, session_id)
    callback = None
    if not sensitive_turn and not sensitive_history:
        callback = get_langfuse_callback(
            session_id=session_id,
            user_id=str(user_id) if user_id else None,
            tags=[intent],
        )
    else:
        logger.info("Suppressing Langfuse trace for a session containing contact details.")
    if callback is not None:
        config["callbacks"] = [callback]
    return config


def _is_arabic(text: str) -> bool:
    return bool(_ARABIC_CHAR_RE.search(text or ""))


def _extract_location_from_text(message: str) -> str | None:
    norm = normalize_text(message)
    if not norm:
        return None

    generic_fallbacks = {"القاهره", "cairo"}
    for alias in _DISTRICT_KEYWORDS:
        if alias in generic_fallbacks:
            continue
        pattern = rf"(?:^|[\s,/،\-(\[\"'«:]){re.escape(alias)}(?:$|[\s,/،\-?!؟.\)\"'»:])"
        if re.search(pattern, norm):
            return alias

    for alias in generic_fallbacks:
        pattern = rf"(?:^|[\s,/،\-(\[\"'«:]){re.escape(alias)}(?:$|[\s,/،\-?!؟.\)\"'»:])"
        if re.search(pattern, norm):
            return alias
    return None


def _extract_property_type_from_text(message: str) -> str | None:
    norm = normalize_text(message)
    if not norm:
        return None
    for patterns, canonical in _PROPERTY_TYPE_PATTERNS:
        for token in patterns:
            pattern = rf"(?:^|[\s,/،\-(\[\"'«:]){re.escape(token)}(?:$|[\s,/،\-?!؟.\)\"'»:])"
            if re.search(pattern, norm):
                return canonical
    return None


def _extract_bedrooms_from_text(message: str) -> int | None:
    norm = normalize_text(message)
    match = _BEDROOMS_RE.search(norm)
    if not match:
        return None
    val = int(match.group(1))
    return val if 0 <= val <= 50 else None


def _extract_area_from_text(message: str) -> float | None:
    norm = normalize_text(message)
    match = _AREA_RE.search(norm)
    if not match:
        return None
    val = float(match.group(1))
    return val if val > 0 else None


def _extract_budget_egp(message: str) -> float | None:
    val = parse_budget(message)
    if val is not None and val >= settings.MIN_PRICE_EGP:
        return val
    return None


def _extract_property_ids(message: str) -> list[str]:
    seen: set[str] = set()
    ids: list[str] = []
    for match in _PROPERTY_ID_RE.findall(message or ""):
        if match not in seen:
            seen.add(match)
            ids.append(match)
    return ids


def _extract_phone(message: str) -> str | None:
    match = _PHONE_CANDIDATE_RE.search(message or "")
    if not match:
        return None
    cleaned = re.sub(r"[\s-]+", "", match.group(0))
    return cleaned if _STRICT_PHONE_RE.match(cleaned) else None


def _format_egp(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"{value:,.0f} EGP"


def _format_property_bullet(prop: dict[str, Any], arabic: bool) -> str:
    title = prop.get("title") or "Property Listing"
    pid = prop.get("property_id") or ""
    loc = prop.get("location") or ("غير محدد" if arabic else "N/A")
    price_val = prop.get("price")
    if price_val is None:
        price_str = "غير محدد" if arabic else "N/A"
    elif arabic:
        price_str = f"{price_val:,.0f} جنيه"
    else:
        price_str = _format_egp(price_val)
    area_val = prop.get("area_sqm")
    area_str = f"{area_val:g} m²" if area_val else ("غير محدد" if arabic else "N/A")
    beds = prop.get("bedrooms")
    beds_str = str(beds) if beds is not None else ("غير محدد" if arabic else "N/A")
    source = prop.get("source") or "Unknown"
    url = prop.get("url")

    if arabic:
        parts = [
            f"- **{title}** (`{pid}`)",
            f"  - الموقع: {loc} | السعر: {price_str} | المساحة: {area_str} | الغرف: {beds_str} | المصدر: {source}",
        ]
        if isinstance(url, str) and url.strip():
            parts.append(f"  - الرابط: {url.strip()}")
    else:
        parts = [
            f"- **{title}** (`{pid}`)",
            f"  - Location: {loc} | Price: {price_str} | Area: {area_str} | Bedrooms: {beds_str} | Source: {source}",
        ]
        if isinstance(url, str) and url.strip():
            parts.append(f"  - URL: {url.strip()}")
    return "\n".join(parts)


def _deterministic_fallback(message: str, intent: str) -> dict[str, Any]:
    """Execute a strictly tool-grounded deterministic fallback when the LLM is unavailable."""
    arabic = _is_arabic(message)
    tool_calls: list[dict[str, Any]] = []
    properties: list[dict[str, Any]] = []
    answer = ""

    location = _extract_location_from_text(message)
    property_type = _extract_property_type_from_text(message)
    bedrooms = _extract_bedrooms_from_text(message)
    min_area = _extract_area_from_text(message)
    budget = _extract_budget_egp(message)
    property_ids = _extract_property_ids(message)

    if intent == "price_stats":
        if not location:
            answer = (
                "يرجى تحديد المنطقة أو الكمبوند في مصر (مثل التجمع الخامس أو الشيخ زايد أو المعادي) "
                "لحساب متوسطات الأسعار الحقيقية وسعر المتر."
                if arabic
                else "Please specify an Egyptian district or compound (such as New Cairo, Sheikh Zayed, or Maadi) so I can fetch real market price statistics."
            )
        else:
            args = {"location": location, "property_type": property_type}
            tool_calls.append({"name": "get_price_stats", "args": args})
            raw = get_price_stats.invoke(args)
            stats = json.loads(raw)
            count = int(stats.get("count") or 0)
            if count == 0:
                answer = (
                    f"لم أجد عقارات مفهرسة كافية في **{location}** لحساب إحصائيات الأسعار حالياً."
                    if arabic
                    else f"No indexed listings were found in **{location}** to compute market price statistics."
                )
            else:
                med_ppsqm = stats.get("median_price_per_sqm")
                avg_ppsqm = stats.get("avg_price_per_sqm")
                med_price = stats.get("median_price")
                avg_price = stats.get("avg_price")
                if arabic:
                    lines = [
                        f"إحصائيات الأسعار الحقيقية في **{location}** (عدد الوحدات: {count}):",
                        f"- متوسط سعر الوحدة: {med_price:,.0f} جنيه (الوسيط) / {avg_price:,.0f} جنيه (المتوسط)"
                        if med_price and avg_price
                        else f"- عدد العقارات: {count}",
                    ]
                    if med_ppsqm is not None:
                        lines.append(
                            f"- سعر المتر: {med_ppsqm:,.0f} جنيه/م² (الوسيط) | {avg_ppsqm:,.0f} جنيه/م² (المتوسط)"
                            if avg_ppsqm is not None
                            else f"- وسيط سعر المتر: {med_ppsqm:,.0f} جنيه/م²"
                        )
                    if budget and min_area and med_ppsqm:
                        ask_ppsqm = budget / min_area
                        lines.append(
                            f"- سعر المتر المطلوب ({ask_ppsqm:,.0f} جنيه/م²) مقارنة بوسيط السوق ({med_ppsqm:,.0f} جنيه/م²)."
                        )
                else:
                    lines = [
                        f"Real market price statistics for **{location}** ({count} indexed listings):",
                    ]
                    if med_price is not None and avg_price is not None:
                        lines.append(
                            f"- Unit Price: {_format_egp(med_price)} (median) | {_format_egp(avg_price)} (average)"
                        )
                    if med_ppsqm is not None and avg_ppsqm is not None:
                        lines.append(
                            f"- Price per m²: {med_ppsqm:,.0f} EGP/m² (median) | {avg_ppsqm:,.0f} EGP/m² (average)"
                        )
                    if budget and min_area and med_ppsqm:
                        ask_ppsqm = budget / min_area
                        lines.append(
                            f"- Your asking price/m² is {ask_ppsqm:,.0f} EGP/m² vs. market median {med_ppsqm:,.0f} EGP/m²."
                        )
                answer = "\n".join(lines)

    elif intent == "installment":
        norm = normalize_text(message)
        years_match = _YEARS_RE.search(norm)
        dp_match = _PERCENT_RE.search(norm)
        years_val = int(years_match.group(1)) if years_match else 8
        years_val = max(1, min(40, years_val))
        dp_val = float(dp_match.group(1)) if dp_match else 10.0
        if dp_val >= 100.0:
            dp_val = 10.0

        if budget is None:
            answer = (
                "لحساب خطة التقسيط التقديرية، يرجى تزويدي بسعر العقار بالجنيه المصري "
                "(ونسبة المقدم وعدد السنوات إذا رغبت)."
                if arabic
                else "To estimate an installment plan, please provide the property price in EGP (and optional down payment % and duration in years)."
            )
        else:
            args = {
                "total_price": budget,
                "down_payment_percent": dp_val,
                "years": years_val,
                "annual_interest_rate": 0.0,
            }
            tool_calls.append({"name": "calculate_installment", "args": args})
            plan = json.loads(calculate_installment.invoke(args))
            if plan.get("status") == "error":
                answer = str(plan.get("detail") or "Invalid installment parameters.")
            elif arabic:
                answer = (
                    f"تقدير خطة السداد لسعر **{plan['total_price']:,.0f} جنيه** "
                    f"(مقدم {plan['down_payment_percent']:g}% لمدة {plan['years']} سنوات - تقدير استرشادي فقط):\n"
                    f"- المقدم: {plan['down_payment']:,.0f} جنيه\n"
                    f"- المبلغ الممول: {plan['financed_principal']:,.0f} جنيه\n"
                    f"- القسط الشهري: {plan['monthly']:,.0f} جنيه\n"
                    f"- القسط الربع سنوي: {plan['quarterly']:,.0f} جنيه\n"
                    f"- إجمالي السداد: {plan['total_payable']:,.0f} جنيه\n"
                    f"*ملاحظة: هذه الأرقام تقديرية فقط (estimate only) وقد تختلف حسب شروط المطور أو البنك.*"
                )
            else:
                answer = (
                    f"Indicative installment estimate for **{plan['total_price']:,.0f} EGP** "
                    f"({plan['down_payment_percent']:g}% down over {plan['years']} years — estimate only):\n"
                    f"- Down Payment: {plan['down_payment']:,.0f} EGP\n"
                    f"- Financed Principal: {plan['financed_principal']:,.0f} EGP\n"
                    f"- Monthly Payment: {plan['monthly']:,.0f} EGP\n"
                    f"- Quarterly Payment: {plan['quarterly']:,.0f} EGP\n"
                    f"- Total Payable: {plan['total_payable']:,.0f} EGP\n"
                    f"*Note: estimate only — actual developer or bank terms may vary.*"
                )

    elif intent == "compare":
        target_ids = list(property_ids)
        if len(target_ids) < 2 and (location or property_type or budget or bedrooms or min_area):
            search_args = {
                "query": message,
                "max_price": budget,
                "min_bedrooms": bedrooms,
                "min_area": min_area,
                "location_keyword": location,
                "property_type": property_type,
            }
            tool_calls.append({"name": "search_properties", "args": search_args})
            search_data = json.loads(search_properties.invoke(search_args))
            found_props = _normalize_property_dicts(search_data.get("results") or [])
            target_ids = [p["property_id"] for p in found_props[:4]]

        if len(target_ids) >= 2:
            cmp_args = {"property_ids": target_ids[:6]}
            tool_calls.append({"name": "compare_properties", "args": cmp_args})
            cmp_data = json.loads(compare_properties.invoke(cmp_args))
            cmp_results = cmp_data.get("results") or []
            properties = _normalize_property_dicts(cmp_results)
            if not cmp_results:
                answer = (
                    "لم أجد العقارات المطلوبة في قاعدة البيانات للمقارنة."
                    if arabic
                    else "None of the specified property IDs were found in the indexed listings."
                )
            else:
                header = (
                    f"مقارنة لـ **{len(cmp_results)}** عقارات:"
                    if arabic
                    else f"Comparison of **{len(cmp_results)}** listings:"
                )
                bullets = [_format_property_bullet(item, arabic) for item in cmp_results]
                highlights = cmp_data.get("highlights") or {}
                hl_lines: list[str] = []
                if highlights.get("lowest_price_id"):
                    hl_lines.append(
                        f"- أقل سعر: `{highlights['lowest_price_id']}`"
                        if arabic
                        else f"- Lowest price: `{highlights['lowest_price_id']}`"
                    )
                if highlights.get("best_value_per_sqm_id"):
                    hl_lines.append(
                        f"- أفضل قيمة للمتر: `{highlights['best_value_per_sqm_id']}`"
                        if arabic
                        else f"- Best value per m²: `{highlights['best_value_per_sqm_id']}`"
                    )
                missing_ids = cmp_data.get("missing_ids") or []
                if missing_ids:
                    joined_missing = ", ".join(str(m) for m in missing_ids)
                    hl_lines.append(
                        f"- معرفات غير موجودة: {joined_missing}"
                        if arabic
                        else f"- Not found IDs: {joined_missing}"
                    )
                answer = "\n".join([header, *bullets, *hl_lines])
        else:
            answer = (
                "يرجى تزويدي برقمي عقارين على الأقل (مثل `PF-101` و `PF-102`) أو تحديد المنطقة والنوع للمقارنة بينها."
                if arabic
                else "Please provide at least two `property_id` values (e.g., `PF-101` and `PF-102`) or search criteria to compare listings."
            )

    elif intent == "register_interest":
        phone = _extract_phone(message)
        pid = property_ids[0] if property_ids else None
        # Only auto-register if an explicit `name: <...>` or `الاسم: <...>` field is also present;
        # otherwise ask concisely so we never guess a buyer's name.
        name_match = re.search(
            r"(?:my\s+name\s+is|buyer_name|name\s*[:：\-]|الاسم\s*[:：\-]?)\s*"
            r"([^\n,;،0-9]+?)(?=\s*(?:[,;،\n]|phone|mobile|رقم|01\d|\+20|$))",
            message,
            re.IGNORECASE,
        )
        buyer_name = name_match.group(1).strip() if name_match else None

        if pid and phone and buyer_name and len(buyer_name) >= 3:
            reg_args = {
                "property_id": pid,
                "buyer_name": buyer_name,
                "buyer_phone": phone,
                "notes": None,
            }
            tool_calls.append({"name": "register_interest", "args": reg_args})
            reg_data = json.loads(register_interest.invoke(reg_args))
            if reg_data.get("status") == "registered":
                answer = (
                    f"تم تسجيل طلب الاهتمام بنجاح للوحدة `{reg_data['property_id']}` "
                    f"({reg_data['property_title']}). رقم الطلب: `{reg_data['interest_id']}`.\n"
                    f"ملاحظة: هذا طلب اهتمام مبدئي فقط وليس حجزاً نهائياً."
                    if arabic
                    else f"Your interest inquiry has been recorded for `{reg_data['property_id']}` ({reg_data['property_title']}). Reference ID: `{reg_data['interest_id']}`.\nNote: This is an interest inquiry only and is NOT a final booking."
                )
            else:
                detail = reg_data.get("detail") or "Unable to register interest."
                answer = (
                    f"تعذر تسجيل طلب الاهتمام: {detail}"
                    if arabic
                    else f"Could not register your interest inquiry: {detail}"
                )
        else:
            missing_ar: list[str] = []
            missing_en: list[str] = []
            if not pid:
                missing_ar.append("رقم العقار (`property_id`)")
                missing_en.append("the `property_id`")
            if not buyer_name:
                missing_ar.append("الاسم الكامل")
                missing_en.append("your full name")
            if not phone:
                missing_ar.append("رقم الموبايل المصري (`01XXXXXXXXX`)")
                missing_en.append("an Egyptian mobile number (`01XXXXXXXXX`)")

            answer = (
                f"يمكنني تسجيل طلب اهتمام مبدئي (وهو ليس حجزاً نهائياً). يرجى تزويدي بـ: {'، '.join(missing_ar)}."
                if arabic
                else f"I can log a non-binding interest inquiry (this is NOT a final booking). Please provide {', '.join(missing_en)}."
            )

    else:
        has_search_clues = bool(
            intent == "search"
            or location
            or property_type
            or budget is not None
            or bedrooms is not None
            or min_area is not None
        )
        if not has_search_clues:
            answer = (
                "أهلاً بك في **عقار ذكي (Aqar-AI)**! يمكنني مساعدتك في البحث عن العقارات في مصر، "
                "ومقارنة الوحدات، ومعرفة متوسطات الأسعار، وحساب الأقساط التقديرية، أو تسجيل طلب اهتمام مبدئي.\n"
                "ما المنطقة أو الميزانية التي تبحث عنها؟"
                if arabic
                else "Welcome to **Aqar-AI**! I can help you search Egyptian real-estate listings, compare properties, check district market prices, estimate installments, or record a non-binding viewing interest.\nWhat location, property type, or budget are you looking for?"
            )
        else:
            search_args = {
                "query": message,
                "max_price": budget,
                "min_bedrooms": bedrooms,
                "min_area": min_area,
                "location_keyword": location,
                "property_type": property_type,
            }
            tool_calls.append({"name": "search_properties", "args": search_args})
            raw = search_properties.invoke(search_args)
            data = json.loads(raw)
            properties = _normalize_property_dicts(data.get("results") or [])
            if not properties:
                answer = (
                    "لم أجد عقارات مطابقة تماماً لهذه المعايير في القوائم المفهرسة. "
                    "جرب تخفيف أحد الفلاتر مثل زيادة الميزانية (`max_price`) أو تقليل عدد الغرف."
                    if arabic
                    else "No matching properties were found in the indexed listings. Try relaxing one filter, such as increasing `max_price` or lowering `min_bedrooms`."
                )
            else:
                header = (
                    f"تم العثور على **{len(properties)}** عقار مطابق في القوائم المفهرسة:"
                    if arabic
                    else f"Found **{len(properties)}** matching listings from the indexed catalog:"
                )
                bullets = [_format_property_bullet(p, arabic) for p in properties]
                answer = "\n".join([header, *bullets])

    tool_names = [tc["name"] for tc in tool_calls if tc.get("name")]
    clean_answer, warnings = verify_grounded_response(answer, properties, tool_names)
    return {
        "answer": clean_answer,
        "properties": properties,
        "tool_calls": tool_calls,
        "warnings": warnings,
        "intent": intent,
    }


def run_chat(
    message: str,
    session_id: str,
    user_id: str | None = None,
    db: Session | None = None,
    session_token: str | None = None,
) -> dict[str, Any]:
    """Run one non-streaming conversational turn with grounding, persistence, and fallback."""
    started = time.perf_counter()
    resolved_user_id, checkpoint_thread_id = _enforce_session_ownership(
        db, session_id, user_id, session_token
    )
    intent = classify_intent(message)

    answer = ""
    props: list[dict[str, Any]] = []
    tool_calls: list[dict[str, Any]] = []
    warnings: list[str] = []
    out_intent = intent

    used_fallback = False
    if _has_configured_llm_or_mock():
        run_config = _build_run_config(
            session_id,
            resolved_user_id,
            intent,
            checkpoint_thread_id=checkpoint_thread_id,
            db=db,
            user_message=message,
        )
        input_state = _build_initial_state(message, session_id, resolved_user_id, intent)
        try:
            agent = _resolve_agent()
            try:
                out = agent.invoke(input_state, config=run_config)
            except TypeError:
                out = agent.invoke(input_state)

            if isinstance(out, dict):
                out_intent = str(out.get("intent") or intent)
                messages = list(out.get("messages") or [])
                props_from_msgs = extract_turn_properties(messages) if messages else []
                if props_from_msgs:
                    props = props_from_msgs
                elif out.get("turn_properties"):
                    props = _normalize_property_dicts(out.get("turn_properties"))

                calls_from_msgs = extract_turn_tool_calls(messages) if messages else []
                if calls_from_msgs:
                    tool_calls = calls_from_msgs
                elif out.get("tool_calls"):
                    tool_calls = list(out.get("tool_calls") or [])

                warnings = [str(w) for w in (out.get("grounding_warnings") or [])]

                if isinstance(out.get("answer"), str) and out["answer"]:
                    answer = out["answer"]
                else:
                    answer = _extract_last_ai_answer(messages)
                    if not answer and out.get("block_reason"):
                        answer = str(out["block_reason"])
            else:
                answer = str(out or "")
        except PermissionError:
            raise
        except Exception as exc:
            logger.warning("Agent invocation failed; using deterministic fallback: %s", exc)
            used_fallback = True
    else:
        is_safe, reason = validate_user_input(message)
        if not is_safe:
            answer = reason or BILINGUAL_REFUSAL_MESSAGE
            warnings = ["input_guardrail_blocked"]
        else:
            used_fallback = True

    if used_fallback:
        fb = _deterministic_fallback(message, intent)
        answer = fb["answer"]
        props = fb["properties"]
        tool_calls = fb["tool_calls"]
        warnings = fb["warnings"]
        out_intent = fb["intent"]

    _finalize_turn(
        db=db,
        session_id=session_id,
        resolved_user_id=resolved_user_id,
        user_message=message,
        assistant_message=answer,
        intent=out_intent,
        properties=props,
        tool_calls=tool_calls,
        warnings=warnings,
        started=started,
    )
    return {
        "answer": answer,
        "properties": props,
        "tool_calls": tool_calls,
        "intent": out_intent,
    }


def _emit_fallback_events(
    message: str,
    session_id: str,
    resolved_user_id: UUID | None,
    intent: str,
    db: Session | None,
    started: float,
) -> Iterator[ChatEvent]:
    fb = _deterministic_fallback(message, intent)
    for tc in fb["tool_calls"]:
        tc_name = str(tc.get("name") or "")
        if tc_name:
            yield ChatEvent(type="tool", data={"name": tc_name, "status": "started"})
            yield ChatEvent(type="tool", data={"name": tc_name, "status": "completed"})

    if fb["answer"]:
        yield ChatEvent(type="token", data=fb["answer"])

    if fb["properties"]:
        yield ChatEvent(type="properties", data=fb["properties"])

    _finalize_turn(
        db=db,
        session_id=session_id,
        resolved_user_id=resolved_user_id,
        user_message=message,
        assistant_message=fb["answer"],
        intent=fb["intent"],
        properties=fb["properties"],
        tool_calls=fb["tool_calls"],
        warnings=fb["warnings"],
        started=started,
    )
    yield ChatEvent(type="done", data={"session_id": session_id})


def _stream_chat_events(
    message: str,
    session_id: str,
    resolved_user_id: UUID | None,
    db: Session | None,
    checkpoint_thread_id: str,
) -> Iterator[ChatEvent]:
    started = time.perf_counter()
    intent = classify_intent(message)

    is_safe, reason = validate_user_input(message)
    if not is_safe:
        refusal = reason or BILINGUAL_REFUSAL_MESSAGE
        yield ChatEvent(type="token", data=refusal)
        _finalize_turn(
            db=db,
            session_id=session_id,
            resolved_user_id=resolved_user_id,
            user_message=message,
            assistant_message=refusal,
            intent=intent,
            properties=[],
            tool_calls=[],
            warnings=["input_guardrail_blocked"],
            started=started,
        )
        yield ChatEvent(type="done", data={"session_id": session_id})
        return

    if not _has_configured_llm_or_mock():
        yield from _emit_fallback_events(
            message=message,
            session_id=session_id,
            resolved_user_id=resolved_user_id,
            intent=intent,
            db=db,
            started=started,
        )
        return

    run_config = _build_run_config(
        session_id,
        resolved_user_id,
        intent,
        checkpoint_thread_id=checkpoint_thread_id,
        db=db,
        user_message=message,
    )
    input_state = _build_initial_state(message, session_id, resolved_user_id, intent)

    streamed_parts: list[str] = []
    accumulated_messages: list[Any] = [HumanMessage(content=message)]
    accumulated_tool_calls: list[dict[str, Any]] = []
    last_ai_text = ""
    final_props: list[dict[str, Any]] = []
    final_warnings: list[str] = []
    guardrail_output_seen = False
    guardrail_updated_answer: str | None = None
    out_intent = intent

    try:
        agent = _resolve_agent()
        try:
            stream_iter = agent.stream(
                input_state,
                config=run_config,
                stream_mode=["messages", "updates"],
            )
        except TypeError:
            stream_iter = agent.stream(input_state)

        for item in stream_iter:
            if isinstance(item, tuple) and len(item) == 2:
                mode, chunk = item
            elif isinstance(item, dict):
                mode, chunk = "updates", item
            else:
                continue

            if mode == "messages":
                if not (isinstance(chunk, tuple) and len(chunk) == 2):
                    continue
                msg_chunk, metadata = chunk
                node_name = metadata.get("langgraph_node") if isinstance(metadata, dict) else None
                if node_name != "agent_model":
                    continue
                delta = _chunk_delta_text(msg_chunk)
                if delta:
                    streamed_parts.append(delta)
                    yield ChatEvent(type="token", data=delta)

            elif mode == "updates" and isinstance(chunk, dict):
                gi = chunk.get("guardrail_input")
                if isinstance(gi, dict):
                    if gi.get("intent"):
                        out_intent = str(gi["intent"])
                    if gi.get("guardrail_blocked"):
                        block_msg = _extract_last_ai_answer(list(gi.get("messages") or [])) or str(
                            gi.get("block_reason") or BILINGUAL_REFUSAL_MESSAGE
                        )
                        if not streamed_parts and block_msg:
                            streamed_parts.append(block_msg)
                            yield ChatEvent(type="token", data=block_msg)
                        _finalize_turn(
                            db=db,
                            session_id=session_id,
                            resolved_user_id=resolved_user_id,
                            user_message=message,
                            assistant_message=block_msg,
                            intent=out_intent,
                            properties=[],
                            tool_calls=[],
                            warnings=["input_guardrail_blocked"],
                            started=started,
                        )
                        yield ChatEvent(type="done", data={"session_id": session_id})
                        return

                am = chunk.get("agent_model")
                if isinstance(am, dict):
                    for msg in am.get("messages") or []:
                        accumulated_messages.append(msg)
                        calls = _extract_calls_from_message(msg)
                        if calls:
                            for tc in calls:
                                accumulated_tool_calls.append(tc)
                                yield ChatEvent(
                                    type="tool",
                                    data={"name": tc["name"], "status": "started"},
                                )
                        else:
                            txt = content_to_text(get_msg_content(msg))
                            if txt:
                                last_ai_text = txt

                tm = chunk.get("tools")
                if isinstance(tm, dict):
                    for msg in tm.get("messages") or []:
                        accumulated_messages.append(msg)
                        tname = msg.get("name") if isinstance(msg, dict) else getattr(msg, "name", None)
                        if tname:
                            yield ChatEvent(
                                type="tool",
                                data={"name": str(tname), "status": "completed"},
                            )

                go = chunk.get("guardrail_output")
                if isinstance(go, dict):
                    guardrail_output_seen = True
                    if go.get("turn_properties") is not None:
                        final_props = _normalize_property_dicts(go.get("turn_properties"))
                    if go.get("grounding_warnings") is not None:
                        final_warnings = [str(w) for w in (go.get("grounding_warnings") or [])]
                    for msg in go.get("messages") or []:
                        txt = content_to_text(get_msg_content(msg))
                        if txt:
                            guardrail_updated_answer = txt
    except PermissionError:
        raise
    except Exception as exc:
        logger.warning("Agent stream failed (tokens_emitted=%s): %s", bool(streamed_parts), exc)
        if not streamed_parts:
            yield from _emit_fallback_events(
                message=message,
                session_id=session_id,
                resolved_user_id=resolved_user_id,
                intent=intent,
                db=db,
                started=started,
            )
            return
        yield ChatEvent(
            type="error",
            data={"detail": "An error occurred while streaming the response."},
        )
        return

    streamed_text = "".join(streamed_parts)

    if not guardrail_output_seen:
        final_props = extract_turn_properties(accumulated_messages)
        if not accumulated_tool_calls:
            accumulated_tool_calls = extract_turn_tool_calls(accumulated_messages)
    elif not final_props:
        final_props = extract_turn_properties(accumulated_messages)

    if guardrail_updated_answer is not None:
        final_answer = guardrail_updated_answer
    elif streamed_text:
        final_answer = streamed_text
    else:
        final_answer = last_ai_text

    if not streamed_text and final_answer:
        yield ChatEvent(type="token", data=final_answer)
    elif (
        streamed_text
        and guardrail_updated_answer is not None
        and guardrail_updated_answer.startswith(streamed_text.rstrip())
    ):
        suffix = guardrail_updated_answer[len(streamed_text.rstrip()) :]
        if suffix:
            yield ChatEvent(type="token", data=suffix)

    if final_props:
        yield ChatEvent(type="properties", data=final_props)

    _finalize_turn(
        db=db,
        session_id=session_id,
        resolved_user_id=resolved_user_id,
        user_message=message,
        assistant_message=final_answer,
        intent=out_intent,
        properties=final_props,
        tool_calls=accumulated_tool_calls,
        warnings=final_warnings,
        started=started,
    )
    yield ChatEvent(type="done", data={"session_id": session_id})


def stream_chat(
    message: str,
    session_id: str,
    user_id: str | None = None,
    db: Session | None = None,
    session_token: str | None = None,
) -> Iterator[ChatEvent]:
    """Stream Server-Sent Events for one conversational assistant turn."""
    resolved_user_id, checkpoint_thread_id = _enforce_session_ownership(
        db, session_id, user_id, session_token
    )
    return _stream_chat_events(
        message=message,
        session_id=session_id,
        resolved_user_id=resolved_user_id,
        db=db,
        checkpoint_thread_id=checkpoint_thread_id,
    )
