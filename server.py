import os
import logging
import socket
from typing import Union, Dict, Any
from urllib.parse import urlparse
from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from dotenv import load_dotenv

from engine.models import EnhanceRequest, SurgeryResponse
from engine.provider import adapter, get_configured_providers
from engine.security import local_only
from engine.skills import skill_registry

load_dotenv()
load_dotenv(".env.local")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("enhancer.server")

app = FastAPI(
    title="Prompt Enhancer Intelligence Engine",
    description="FastAPI service powering fast streaming enhancements and deep prompt surgery via Instructor.",
    version="1.0.0",
)

# CORS: explicit allowlist for the local Next.js dev server and widget origin.
# No credentials are used, so wildcard credentialed requests are not possible.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3005", "http://127.0.0.1:3005"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["x-posture", "x-provider", "x-degraded", "x-request-id"],
)

API_PORT = int(os.environ.get("API_PORT", 8000))


def _local_reachable(base_url: str) -> bool:
    """Best-effort TCP probe for local provider endpoints (0.5s budget)."""
    parsed = urlparse(base_url)
    host = parsed.hostname
    if not host:
        return False
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def _provider_status() -> Dict[str, object]:
    configured = get_configured_providers()
    available: list[str] = []
    for name in configured:
        if name == "ollama" and not _local_reachable(adapter.ollama_base):
            continue
        if name == "freellmapi" and not _local_reachable(adapter.freellm_base):
            continue
        available.append(name)
    return {
        "configured_providers": configured,
        "available_providers": available,
        "last_provider": adapter.last_provider,
        "last_degraded": adapter.last_degraded,
    }


@app.get("/health")
@app.get("/api/health")
def health_check() -> Dict[str, Any]:
    """Health check endpoint reporting engine status, active providers, and configured port."""
    return {
        "status": "ok",
        "service": "prompt-enhancer-engine",
        "port": API_PORT,
        **_provider_status(),
        "skills_count": len(skill_registry.list_skills()),
    }


@app.get("/v1/models", dependencies=[Depends(local_only)])
def list_openai_compatible_models() -> Dict[str, Any]:
    """OpenAI-compatible models listing so local port-8000 health/model scanners receive 200 OK instead of 404."""
    data = []
    if adapter.gemini_key:
        data.append({"id": adapter.gemini_model, "object": "model", "owned_by": "prompt-enhancer-engine"})
    if adapter.openai_key:
        data.append({"id": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"), "object": "model", "owned_by": "prompt-enhancer-engine"})
    if adapter.anthropic_key:
        data.append({"id": os.environ.get("ANTHROPIC_MODEL", "claude-3-5-sonnet-20241022"), "object": "model", "owned_by": "prompt-enhancer-engine"})
    if adapter.freellm_key or adapter.freellm_base:
        data.append({"id": "auto", "object": "model", "owned_by": "prompt-enhancer-engine"})
    data.append({"id": adapter.ollama_model, "object": "model", "owned_by": "prompt-enhancer-engine"})
    return {"object": "list", "data": data}


@app.get("/api/skills", dependencies=[Depends(local_only)])
def list_skills(q: str = "", reload: bool = False) -> Dict[str, Any]:
    """Lists available custom and auto-discovered ~/.gemini skills and slash commands."""
    if reload:
        skill_registry.reload()
    skills = skill_registry.list_skills(query=q)
    return {
        "skills": [s.model_dump() for s in skills],
        "total": len(skills),
    }


@app.post("/api/enhance", response_model=None, dependencies=[Depends(local_only)])
def enhance_prompt(req: EnhanceRequest) -> Union[SurgeryResponse, StreamingResponse, Dict[str, Any]]:
    """
    Unified enhancement endpoint.
    - mode='fast': Returns instant text or streaming tokens for Desktop Widget & quick UI.
    - mode='surgery': Returns validated Pydantic SurgeryResponse via Instructor.
    """
    clean_prompt = req.prompt.strip()
    if not clean_prompt:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing prompt",
        )

    if len(clean_prompt) > 4000:
        raise HTTPException(
            status_code=413,
            detail=f"Prompt too long ({len(clean_prompt)}/4000 characters)",
        )

    if len(req.selected_skills) > 3:
        raise HTTPException(
            status_code=422,
            detail="Select at most 3 skills",
        )

    # Mode 1: Deep Surgery (Instructor structured JSON)
    if req.mode == "surgery":
        surgery_result: SurgeryResponse = adapter.enhance_surgery(
            prompt=clean_prompt,
            posture=req.posture,
            selected_skills=req.selected_skills,
        )
        return surgery_result

    # Mode 2: Fast Streaming
    if req.stream:
        stream_gen, provider, degraded = adapter.enhance_fast_stream_with_meta(
            prompt=clean_prompt,
            posture=req.posture,
            selected_skills=req.selected_skills,
        )
        return StreamingResponse(
            stream_gen,
            media_type="text/plain; charset=utf-8",
            headers={
                "x-posture": req.posture,
                "x-provider": provider,
                "x-degraded": "true" if degraded else "false",
            },
        )

    # Mode 3: Fast Synchronous (Widget standard JSON response)
    result_text, provider = adapter.enhance_fast_sync(
        prompt=clean_prompt,
        posture=req.posture,
        selected_skills=req.selected_skills,
    )
    return {
        "result": result_text,
        "enhanced_prompt": result_text,
        "provider": provider,
        "posture": req.posture,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="127.0.0.1", port=API_PORT, reload=True)
