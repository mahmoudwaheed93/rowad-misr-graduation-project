import json
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from app.schemas.property import PropertyFilter, ChatRequest, ChatResponse, PropertyMetadata
from app.rag.retrieval import retrieve_properties
from app.rag.generation import answer_property_query
from app.agents.real_estate_agent import run_agent_chat, stream_agent_chat
from app.tools.property_tools import get_purchase_orders, fetch_multi_source_properties

router = APIRouter(prefix="/api/v1", tags=["Aqar-AI"])


def _to_property_metadata(items: list[dict]) -> list[PropertyMetadata]:
    out: list[PropertyMetadata] = []
    for m in items:
        try:
            out.append(PropertyMetadata(**m))
        except Exception:
            continue
    return out


@router.post("/search", response_model=list[PropertyMetadata])
def search_listings(payload: PropertyFilter):
    if not payload.include_live:
        docs = retrieve_properties(
            query=payload.query,
            k=payload.k,
            min_price=payload.min_price,
            max_price=payload.max_price,
            bedrooms=payload.bedrooms,
            min_area=payload.min_area,
            location_keyword=payload.location_keyword,
            property_type=payload.property_type,
        )
        return _to_property_metadata([d.metadata for d in docs])

    items = fetch_multi_source_properties(
        query=payload.query,
        per_source_limit=payload.k,
        min_price=payload.min_price,
        max_price=payload.max_price,
        bedrooms=payload.bedrooms,
        min_area=payload.min_area,
        location_keyword=payload.location_keyword,
        property_type=payload.property_type,
        sources=payload.sources,
        include_live=True,
    )
    return _to_property_metadata(items)


@router.post("/rag", response_model=ChatResponse)
def rag_query(payload: PropertyFilter):
    result = answer_property_query(
        query=payload.query,
        k=payload.k,
        min_price=payload.min_price,
        max_price=payload.max_price,
        bedrooms=payload.bedrooms,
        location_keyword=payload.location_keyword,
    )
    return ChatResponse(
        session_id="stateless_rag",
        answer=result["answer"],
        properties=_to_property_metadata(result["retrieved_properties"]),
        steps=["Retrieve Qdrant", "Synthesize RAG Answer"],
    )


@router.post("/chat", response_model=ChatResponse)
def agent_chat(payload: ChatRequest):
    try:
        result = run_agent_chat(message=payload.message, session_id=payload.session_id)
        return ChatResponse(
            session_id=payload.session_id,
            answer=result["answer"],
            properties=_to_property_metadata(result.get("properties", [])),
            steps=result.get("steps", []),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/chat/stream")
def agent_chat_stream(payload: ChatRequest):
    def event_generator():
        try:
            for event in stream_agent_chat(message=payload.message, session_id=payload.session_id):
                if event.get("type") == "properties":
                    validated = [p.model_dump() for p in _to_property_metadata(event.get("properties", []))]
                    event = {"type": "properties", "properties": validated}
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'detail': str(e)})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/orders")
def list_orders():
    return {"orders": get_purchase_orders()}
