# backend/app/api/v1/tech_spec.py
"""
API для генерации техописаний товаров.
POST /api/v1/tech-spec/create  — создать задачу
GET  /api/v1/tech-spec/{id}    — проверить статус и получить ссылку на PDF
"""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import TechSpecSession
from app.celery.tasks import process_tech_spec

router = APIRouter(prefix="/tech-spec", tags=["Tech Spec"])


class CreateRequest(BaseModel):
    product_name: str = Field(..., min_length=1, max_length=500)
    official_domain: Optional[str] = Field(None, max_length=255)  # ← новое поле


class StatusResponse(BaseModel):
    session_id: str
    status: str
    result_url: Optional[str] = None
    error: Optional[str] = None


def _to_url(file_path: Optional[str]) -> Optional[str]:
    if not file_path:
        return None
    name = file_path.split("/")[-1]
    return f"/output/{name}"


@router.post("/create", response_model=StatusResponse)
async def create_tech_spec(data: CreateRequest, db: AsyncSession = Depends(get_db)):
    session_id = str(uuid.uuid4())
    session = TechSpecSession(
        session_id=session_id,
        product_name=data.product_name.strip(),
        status="pending",
    )
    db.add(session)
    await db.commit()

    # Передаём official_domain вторым аргументом
    process_tech_spec.delay(session_id, data.official_domain)

    return StatusResponse(session_id=session_id, status="pending")


@router.get("/{session_id}", response_model=StatusResponse)
async def get_tech_spec_status(session_id: str, db: AsyncSession = Depends(get_db)):
    session = (await db.execute(
        select(TechSpecSession).where(TechSpecSession.session_id == session_id)
    )).scalar_one_or_none()

    if not session:
        raise HTTPException(404, "Сессия не найдена")

    return StatusResponse(
        session_id=session.session_id,
        status=session.status,
        result_url=_to_url(session.result_file),
        error=session.errors or None,
    )