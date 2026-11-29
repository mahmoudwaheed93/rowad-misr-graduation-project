import re
from typing import Any, Dict, Generator, List, Optional
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.prebuilt import create_react_agent
from app.rag.generation import get_llm, answer_property_query
from app.tools.property_tools import (
    search_egypt_properties,
    compare_properties,
    calculate_mortgage_installment,
    submit_property_purchase_order,
    reset_retrieved_meta,
    get_last_retrieved_meta,
)
from app.memory.session_memory import memory_saver

AGENT_SYSTEM_PROMPT = """You are Aqar-AI (عقار ذكي), an autonomous Egyptian Real Estate Buying & Search Agent connected to the local CSV/Qdrant dataset and live websites (Nawy, Aqarmap Egypt, Property Finder Egypt).
- When users search for properties, call `search_egypt_properties` (with `per_source_limit=9`). If the user asks for specific sources (e.g., "من Nawy and Aqarmap", "from Property Finder", "من ملف CSV"), pass `sources=[...]` to `search_egypt_properties`.
- Always clearly state each property's Resource Origin: **Website** (with its **exact clickable listing URL**, never a generic search URL) or **CSV File** (with `source_file` and `chunk_id`).
- When users ask to COMPARE properties (e.g., 'compare', 'قارن', 'الفرق بين'), call `compare_properties` to produce a side-by-side comparison table (price, price/sqm, area, bedrooms, installment, and resource origin).
- When users ask about installments, call `calculate_mortgage_installment`.
- When users ask to BUY, BOOK, or RESERVE a property (e.g., 'Buy property...', 'Reserve this unit', 'احجز العقار'), immediately call `submit_property_purchase_order` (passing `listing_url` if from a website, or `source_type='csv'` if from a CSV file) to return the Order ID, Down Payment breakdown, and either the exact listing URL or the exact CSV file chunk.
- Always reply in the user's language (Arabic or English)."""

tools = [
    search_egypt_properties,
    compare_properties,
    calculate_mortgage_installment,
    submit_property_purchase_order,
]


def _extract_quick_filters(message: str):
    beds = None
    max_p = None
    bed_match = re.search(r"(\d+)\s*(?:bedroom|bedrooms|bed|beds|غرف|غرفة)", message, re.IGNORECASE)
    if bed_match:
        beds = int(bed_match.group(1))
    if "٣ غرف" in message:
        beds = 3
    price_match = re.search(
        r"(?:under|below|max|تحت|أقل من)\s*(\d+(?:\.\d+)?)\s*(?:m|million|مليون)?",
        message,
        re.IGNORECASE,
    )
    if price_match:
        val = float(price_match.group(1))
        max_p = val * 1_000_000 if val < 100 else val
    return beds, max_p


def _extract_requested_sources(message: str) -> Optional[List[str]]:
    low = message.lower()
    srcs: List[str] = []
    if "nawy" in low or "ناوي" in low:
        srcs.append("Nawy")
    if "aqarmap" in low or "عقارماب" in low or "عقار ماب" in low:
        srcs.append("Aqarmap")
    if "property finder" in low or "propertyfinder" in low or "بروبرتي فايندر" in low:
        srcs.append("Property Finder")
    if "csv" in low or "ملف" in low:
        srcs.append("csv")
    return srcs or None


def _try_deterministic_purchase(message: str) -> str | None:
    if not any(
        k in message.lower()
        for k in ["buy property", "reserve unit", "book property", "شراء العقار", "احجز العقار"]
    ):
        return None
    id_m = re.search(r"ID:\s*([^\s|)]+)", message)
    price_m = re.search(r"priced at\s*(\d+(?:\.\d+)?)", message, re.IGNORECASE)
    src_m = re.search(r"from\s*(Nawy|Aqarmap|Property Finder|CSV Dataset)", message, re.IGNORECASE)
    title_m = re.search(r"titled:\s*(.+?)\s*\(ID:", message, re.IGNORECASE)
    url_m = re.search(r"URL:\s*(https?://\S+)", message, re.IGNORECASE)
    type_m = re.search(r"Resource:\s*(csv|website)", message, re.IGNORECASE)
    return submit_property_purchase_order.invoke(
        {
            "property_id": id_m.group(1) if id_m else "PROP-101",
            "property_title": title_m.group(1) if title_m else message[:60],
            "price_egp": float(price_m.group(1)) if price_m else 6500000.0,
            "source_portal": src_m.group(1) if src_m else "CSV Dataset",
            "listing_url": url_m.group(1) if url_m else "",
            "source_type": type_m.group(1).lower() if type_m else "auto",
        }
    )


def _create_agent():
    return create_react_agent(
        model=get_llm(),
        tools=tools,
        prompt=SystemMessage(content=AGENT_SYSTEM_PROMPT),
        checkpointer=memory_saver,
    )


def run_agent_chat(message: str, session_id: str = "default_session") -> Dict[str, Any]:
    reset_retrieved_meta(session_id)
    steps: List[str] = ["Analyze Query"]

    purchase_result = _try_deterministic_purchase(message)
    if purchase_result is not None:
        steps.append("Tool: submit_property_purchase_order")
        return {
            "answer": purchase_result,
            "properties": [],
            "steps": steps,
        }

    try:
        agent = _create_agent()
        config = {"configurable": {"thread_id": session_id}}
        response = agent.invoke({"messages": [HumanMessage(content=message)]}, config=config)
        msgs = response.get("messages", [])
        for m in msgs:
            tool_calls = getattr(m, "tool_calls", None)
            if tool_calls:
                for tc in tool_calls:
                    name = tc.get("name") if isinstance(tc, dict) else getattr(tc, "name", "tool")
                    steps.append(f"Tool: {name}")
        content = msgs[-1].content if msgs else ""
        if content and str(content).strip():
            steps.append("Synthesize Answer")
            return {
                "answer": str(content),
                "properties": get_last_retrieved_meta(),
                "steps": steps,
            }
    except Exception as e:
        print(f"[Agent Fallback] {e}")
        steps.append("Fallback: Direct RAG")

    beds, max_p = _extract_quick_filters(message)
    req_sources = _extract_requested_sources(message)
    search_egypt_properties.invoke({"query": message, "bedrooms": beds, "max_price": max_p, "sources": req_sources, "per_source_limit": 9})
    if any(k in message.lower() for k in ["compare", "قارن", "مقارنة"]):
        ids = re.findall(r"ID:\s*([^\s,)]+)", message)
        cmp_answer = compare_properties.invoke({"property_ids": ids or None, "query": message})
        steps.append("Tool: compare_properties")
        return {
            "answer": cmp_answer,
            "properties": get_last_retrieved_meta(),
            "steps": steps,
        }
    rag_res = answer_property_query(query=message, k=6, bedrooms=beds, max_price=max_p)
    props = get_last_retrieved_meta() or rag_res.get("retrieved_properties", [])
    steps.append("Synthesize Answer")
    return {
        "answer": rag_res["answer"],
        "properties": props,
        "steps": steps,
    }


def stream_agent_chat(message: str, session_id: str = "default_session") -> Generator[Dict[str, Any], None, None]:
    """Yield real-time LangGraph pipeline events for SSE streaming."""
    reset_retrieved_meta(session_id)
    yield {"type": "step", "node": "node-1", "label": "Analyzing query & intent..."}

    purchase_result = _try_deterministic_purchase(message)
    if purchase_result is not None:
        yield {"type": "step", "node": "node-3", "label": "Executing purchase reservation..."}
        yield {"type": "answer", "content": purchase_result}
        yield {"type": "properties", "properties": []}
        yield {"type": "done"}
        return

    try:
        agent = _create_agent()
        config = {"configurable": {"thread_id": session_id}}
        final_answer = ""

        for update in agent.stream(
            {"messages": [HumanMessage(content=message)]},
            config=config,
            stream_mode="updates",
        ):
            for node_name, node_payload in update.items():
                if node_name == "tools":
                    yield {"type": "step", "node": "node-3", "label": "Running Qdrant & portal tools..."}
                elif node_name == "agent":
                    msgs = node_payload.get("messages", []) if isinstance(node_payload, dict) else []
                    last_msg = msgs[-1] if msgs else None
                    tool_calls = getattr(last_msg, "tool_calls", None) if last_msg else None
                    if tool_calls:
                        names = ", ".join(
                            (tc.get("name") if isinstance(tc, dict) else getattr(tc, "name", "tool"))
                            for tc in tool_calls
                        )
                        yield {"type": "step", "node": "node-2", "label": f"Agent calling: {names}"}
                    elif last_msg and getattr(last_msg, "content", None):
                        final_answer = str(last_msg.content)

        if final_answer.strip():
            yield {"type": "step", "node": "node-4", "label": "Syncing response & properties..."}
            yield {"type": "answer", "content": final_answer}
            yield {"type": "properties", "properties": get_last_retrieved_meta()}
            yield {"type": "done"}
            return
    except Exception as e:
        yield {"type": "step", "node": "node-2", "label": f"Agent fallback ({type(e).__name__}) -> Direct RAG"}

    beds, max_p = _extract_quick_filters(message)
    req_sources = _extract_requested_sources(message)
    search_egypt_properties.invoke({"query": message, "bedrooms": beds, "max_price": max_p, "sources": req_sources, "per_source_limit": 9})
    if any(k in message.lower() for k in ["compare", "قارن", "مقارنة"]):
        ids = re.findall(r"ID:\s*([^\s,)]+)", message)
        cmp_answer = compare_properties.invoke({"property_ids": ids or None, "query": message})
        yield {"type": "step", "node": "node-4", "label": "Comparing selected properties..."}
        yield {"type": "answer", "content": cmp_answer}
        yield {"type": "properties", "properties": get_last_retrieved_meta()}
        yield {"type": "done"}
        return
    rag_res = answer_property_query(query=message, k=6, bedrooms=beds, max_price=max_p)
    props = get_last_retrieved_meta() or rag_res.get("retrieved_properties", [])
    yield {"type": "step", "node": "node-4", "label": "Syncing RAG response & properties..."}
    yield {"type": "answer", "content": rag_res["answer"]}
    yield {"type": "properties", "properties": props}
    yield {"type": "done"}
