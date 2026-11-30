# backend/app/api/v1/cz_brand_model_refs.py
"""
API для справочника «Товарный знак и модель для целей технологического сбора».

- POST /cz/brand-model-refs/upload?mode=replace  — загрузить xlsx (полная замена)
- GET  /cz/brand-model-refs                       — список (с фильтрами)
- GET  /cz/brand-model-refs/stats                 — статистика по БД
- POST /cz/brand-model-refs                       — добавить одну запись
- PUT  /cz/brand-model-refs/{id}                  — изменить
- DELETE /cz/brand-model-refs/{id}                — soft delete (is_active=False)
"""
import os
import uuid
from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_

from app.database import get_db
from app.models import CzBrandModelRef
from app.schemas import (
    CzBrandModelRefCreate,
    CzBrandModelRefUpdate,
    CzBrandModelRefResponse,
    CzBrandModelRefUploadResponse,
    CzBrandModelRefStats,
)
from app.services.cz_brand_model_refs import load_brand_model_refs_from_xlsx


router = APIRouter(prefix="/cz/brand-model-refs", tags=["Chestny Znak — Brand/Model Refs"])

UPLOAD_DIR = "/app/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)


# ============================================================
# ЗАГРУЗКА XLSX
# ============================================================

@router.post("/upload", response_model=CzBrandModelRefUploadResponse)
async def upload_brand_model_refs(
    file: UploadFile = File(...),
    mode: str = Query("replace", regex="^(replace|upsert)$"),
    db: AsyncSession = Depends(get_db),
):
    """
    Загрузить xlsx-справочник (колонки: ТНВЭД | Товарный знак | Модель).

    mode=replace (по умолчанию) — полностью заменить содержимое таблицы.
    mode=upsert — дополнить/обновить, ничего не удаляя.
    """
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Ожидается .xlsx файл")

    session_id = str(uuid.uuid4())
    file_path = os.path.join(UPLOAD_DIR, f"{session_id}_brand_model_refs.xlsx")

    try:
        with open(file_path, "wb") as f:
            content = await file.read()
            f.write(content)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Не удалось сохранить файл: {e}")

    # Загрузчик синхронный, но чтение xlsx быстрое.
    # Чтобы не блокировать event loop — используем sync-сессию через threadpool.
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker as sync_sessionmaker

    DATABASE_URL = os.getenv("DATABASE_URL")
    if not DATABASE_URL:
        raise HTTPException(status_code=500, detail="DATABASE_URL не задан")

    sync_engine = create_engine(DATABASE_URL)
    SyncSession = sync_sessionmaker(bind=sync_engine)

    try:
        with SyncSession() as sync_db:
            result = load_brand_model_refs_from_xlsx(
                path=file_path,
                db=sync_db,
                mode=mode,
            )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Ошибка загрузки: {e}")
    finally:
        sync_engine.dispose()
        try:
            os.remove(file_path)
        except Exception:
            pass

    return {
        "loaded": result["loaded"],
        "skipped": result["skipped"],
        "deleted": result["deleted"],
        "mode": mode,
    }


# ============================================================
# СПИСОК + ФИЛЬТРЫ
# ============================================================

@router.get("", response_model=List[CzBrandModelRefResponse])
async def list_brand_model_refs(
    tnved: Optional[str] = None,
    brand: Optional[str] = None,
    q: Optional[str] = None,
    include_inactive: bool = False,
    skip: int = 0,
    limit: int = 500,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(CzBrandModelRef)
    if not include_inactive:
        stmt = stmt.where(CzBrandModelRef.is_active == True)
    if tnved:
        stmt = stmt.where(CzBrandModelRef.tnved == tnved)
    if brand:
        stmt = stmt.where(CzBrandModelRef.brand == brand.upper())
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                CzBrandModelRef.brand.ilike(pattern),
                CzBrandModelRef.model.ilike(pattern),
            )
        )
    stmt = stmt.order_by(
        CzBrandModelRef.tnved,
        CzBrandModelRef.brand,
        CzBrandModelRef.model,
    ).offset(skip).limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()


# ============================================================
# СТАТИСТИКА
# ============================================================

@router.get("/stats", response_model=CzBrandModelRefStats)
async def get_brand_model_refs_stats(db: AsyncSession = Depends(get_db)):
    total_stmt = select(func.count(CzBrandModelRef.id)).where(
        CzBrandModelRef.is_active == True
    )
    total = (await db.execute(total_stmt)).scalar() or 0

    by_tnved_stmt = (
        select(CzBrandModelRef.tnved, func.count(CzBrandModelRef.id))
        .where(CzBrandModelRef.is_active == True)
        .group_by(CzBrandModelRef.tnved)
    )
    by_tnved_rows = (await db.execute(by_tnved_stmt)).all()
    by_tnved = {r[0]: r[1] for r in by_tnved_rows}

    by_brand_stmt = (
        select(CzBrandModelRef.brand, func.count(CzBrandModelRef.id))
        .where(CzBrandModelRef.is_active == True)
        .group_by(CzBrandModelRef.brand)
        .order_by(func.count(CzBrandModelRef.id).desc())
    )
    by_brand_rows = (await db.execute(by_brand_stmt)).all()
    by_brand = {r[0]: r[1] for r in by_brand_rows}

    return {
        "total": total,
        "by_tnved": by_tnved,
        "by_brand": by_brand,
    }


# ============================================================
# CRUD ОДНОЙ ЗАПИСИ
# ============================================================

@router.post("", response_model=CzBrandModelRefResponse)
async def create_brand_model_ref(
    data: CzBrandModelRefCreate,
    db: AsyncSession = Depends(get_db),
):
    tnved = data.tnved.strip()
    brand = data.brand.strip().upper()
    model = data.model.strip().upper()

    if not tnved or not brand or not model:
        raise HTTPException(status_code=400, detail="Все поля обязательны")

    stmt = select(CzBrandModelRef).where(
        CzBrandModelRef.tnved == tnved,
        CzBrandModelRef.brand == brand,
        CzBrandModelRef.model == model,
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="Такая запись уже существует")

    obj = CzBrandModelRef(tnved=tnved, brand=brand, model=model)
    db.add(obj)
    await db.commit()
    await db.refresh(obj)
    return obj


@router.put("/{ref_id}", response_model=CzBrandModelRefResponse)
async def update_brand_model_ref(
    ref_id: int,
    data: CzBrandModelRefUpdate,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(CzBrandModelRef).where(CzBrandModelRef.id == ref_id)
    obj = (await db.execute(stmt)).scalar_one_or_none()
    if not obj:
        raise HTTPException(status_code=404, detail="Запись не найдена")

    update_data = data.dict(exclude_unset=True)
    if "tnved" in update_data and update_data["tnved"]:
        update_data["tnved"] = update_data["tnved"].strip()
    if "brand" in update_data and update_data["brand"]:
        update_data["brand"] = update_data["brand"].strip().upper()
    if "model" in update_data and update_data["model"]:
        update_data["model"] = update_data["model"].strip().upper()

    for k, v in update_data.items():
        setattr(obj, k, v)

    await db.commit()
    await db.refresh(obj)
    return obj


@router.delete("/{ref_id}")
async def delete_brand_model_ref(
    ref_id: int,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(CzBrandModelRef).where(CzBrandModelRef.id == ref_id)
    obj = (await db.execute(stmt)).scalar_one_or_none()
    if not obj:
        raise HTTPException(status_code=404, detail="Запись не найдена")
    obj.is_active = False
    await db.commit()
    return {"message": "Запись деактивирована"}