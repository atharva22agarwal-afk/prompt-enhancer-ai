import os
import logging
from typing import Union, Dict, Any
from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from dotenv import load_dotenv

from engine.models import EnhanceRequest, SurgeryResponse
from engine.provider import adapter, get_configured_providers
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

# Enable CORS for Next.js and desktop clients
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["x-posture", "x-provider", "x-degraded"],
)

API_PORT = int(os.environ.get("API_PORT", 8000))


@app.get("/health")
@app.get("/api/health")
def health_check() -> Dict[str, Any]:
    """Health check endpoint reporting engine status, active providers, and configured port."""
    return {
        "status": "ok",
        "service": "prompt-enhancer-engine",
        "port": API_PORT,
        "providers": get_configured_providers(),
        "skills_count": len(skill_registry.list_skills()),
    }


@app.get("/v1/models")
def list_openai_compatible_models() -> Dict[str, Any]:
    """OpenAI-compatible models listing so local port-8000 health/model scanners receive 200 OK instead of 404."""
    return {
        "object": "list",
        "data": [
            {
                "id": adapter.gemini_model if adapter.gemini_key else "prompt-enhancer",
                "object": "model",
                "owned_by": "prompt-enhancer-engine",
            }
        ],
    }


@app.get("/api/skills")
def list_skills(q: str = "", reload: bool = False) -> Dict[str, Any]:
    """Lists available custom and auto-discovered ~/.gemini skills and slash commands."""
    if reload:
        skill_registry.reload()
    skills = skill_registry.list_skills(query=q)
    return {
        "skills": [s.model_dump() for s in skills],
        "total": len(skills),
    }


@app.post("/api/enhance", response_model=None)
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
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Prompt too long ({len(clean_prompt)}/4000 characters)",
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
        stream_gen = adapter.enhance_fast_stream(
            prompt=clean_prompt,
            posture=req.posture,
            selected_skills=req.selected_skills,
        )
        return StreamingResponse(
            stream_gen,
            media_type="text/plain; charset=utf-8",
            headers={
                "x-posture": req.posture,
                "x-provider": "gemini" if adapter.gemini_key else "freellmapi",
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
