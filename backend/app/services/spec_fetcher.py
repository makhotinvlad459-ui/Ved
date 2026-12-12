# backend/app/services/spec_fetcher.py
"""
Сервис поиска официальных технических характеристик через Tavily.
С кэшем в БД, чтобы не тратить кредиты на повторные запросы.
"""
import hashlib
import os
from typing import Optional

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import TechSpecCache

TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY")
TAVILY_URL = "https://api.tavily.com/search"


def _cache_key(name: str) -> str:
    normalized = name.strip().lower()
    return hashlib.sha256(normalized.encode()).hexdigest()


def fetch_product_spec(db: Session, product_name: str) -> Optional[dict]:
    """
    Ищет официальную страницу с ТТХ.
    Возвращает {"url": ..., "content": ..., "image_url": ..., "cached": bool} или None.
    """
    if not TAVILY_API_KEY:
        raise RuntimeError("TAVILY_API_KEY не задан в окружении")

    key = _cache_key(product_name)

    # 1. Кэш
    cached = db.execute(
        select(TechSpecCache).where(TechSpecCache.product_key == key)
    ).scalar_one_or_none()
    if cached:
        print(f"   📦 Кэш найден: {product_name}")
        return {
            "url": cached.source_url,
            "content": cached.raw_content,
            "image_url": cached.image_url,
            "cached": True,
        }

    # 2. Tavily
    payload = {
        "api_key": TAVILY_API_KEY,
        "query": f"{product_name} технические характеристики technical specifications",
        "search_depth": "advanced",
        "include_images": True,
        "max_results": 3,
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(TAVILY_URL, json=payload)
        resp.raise_for_status()
        data = resp.json()

    results = data.get("results") or []
    if not results:
        return None

    best = max(results, key=lambda r: r.get("score", 0))

    # Tavily кладёт картинки в data["images"] (список URL или список dict)
    images = data.get("images") or []
    image_url = None
    if images:
        first = images[0]
        image_url = first if isinstance(first, str) else first.get("url")

    # 3. Сохраняем в кэш
    db.add(TechSpecCache(
        product_key=key,
        source_url=best.get("url"),
        image_url=image_url,
        raw_content=best.get("content"),
    ))
    db.commit()

    return {
        "url": best.get("url"),
        "content": best.get("content"),
        "image_url": image_url,
        "cached": False,
    }