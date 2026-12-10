# backend/app/api/v1/apple.py
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db
from app.models import AppleModel
from app.celery.tasks import sync_apple_models_task

router = APIRouter(prefix="/apple", tags=["Apple Models"])


@router.post("/sync")
async def trigger_sync():
    task = sync_apple_models_task.delay()
    return {"status": "queued", "task_id": task.id}


@router.get("/catalog")
async def get_catalog_endpoint(db: AsyncSession = Depends(get_db)):
    # читаем синхронно через sync-сессию, чтобы переиспользовать get_catalog
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    import os
    engine = create_engine(os.getenv("DATABASE_URL"))
    Session = sessionmaker(bind=engine)
    try:
        from app.services.apple_models import get_catalog
        with Session() as db_sync:
            data = get_catalog(db_sync)
    finally:
        engine.dispose()
    return data


@router.get("/models")
async def list_models(
    q: str | None = None,
    category: str | None = None,
    limit: int = 500,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AppleModel).where(AppleModel.is_active == True)
    if category:
        stmt = stmt.where(AppleModel.category == category)
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            (AppleModel.name.ilike(pattern))
            | (AppleModel.family.ilike(pattern))
            | (AppleModel.variant.ilike(pattern))
        )
    stmt = stmt.order_by(AppleModel.category, AppleModel.family, AppleModel.variant).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "category": r.category,
            "family": r.family,
            "variant": r.variant,
            "model_numbers": r.model_numbers,
            "identifier": r.identifier,
            "released": r.released,
        }
        for r in rows
    ]


@router.get("/models/{model_number}")
async def get_by_model_number(model_number: str, db: AsyncSession = Depends(get_db)):
    mn = model_number.strip().upper()
    stmt = select(AppleModel).where(AppleModel.is_active == True)
    rows = (await db.execute(stmt)).scalars().all()
    for r in rows:
        if mn in (r.model_numbers or []):
            return {
                "name": r.name,
                "category": r.category,
                "family": r.family,
                "variant": r.variant,
                "model_numbers": r.model_numbers,
                "identifier": r.identifier,
                "released": r.released,
            }
    raise HTTPException(status_code=404, detail="Модель не найдена")