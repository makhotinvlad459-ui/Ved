# backend/app/services/spec_fetcher.py
"""
Сервис поиска официальных технических характеристик через Tavily.
Трёхуровневый поиск:
  1. Официальные сайты производителей (apple.com, samsung.com, ...)
  2. PDF-мануалы (filetype:pdf, исключая магазины)
  3. Магазины (dns-shop.ru, citilink.ru, ...) — fallback

Дополнительно:
  - include_raw_content=True — полный текст страницы (а не сниппет)
  - og:image — если Tavily не вернул картинку
  - SKU из URL (для apple.com/.../mk854fe/a/...)
  - Кэш в БД
"""
import hashlib
import os
import re
from typing import Optional

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import TechSpecCache

TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY")
TAVILY_URL = "https://api.tavily.com/search"

# ============================================================
# ДОМЕНЫ
# ============================================================
OFFICIAL_DOMAINS = [
    "apple.com",
    "samsung.com",
    "dyson.com",
    "ray-ban.com",
    "meta.com",
    "lenovo.com",
    "hp.com",
    "dell.com",
    "asus.com",
    "acer.com",
    "sony.com",
    "xiaomi.com",
    "huawei.com",
    "google.com",
    "microsoft.com",
    "beatsbydre.com",
    "store.google.com",
]

SHOP_DOMAINS = [
    "dns-shop.ru",
    "citilink.ru",
    "mvideo.ru",
    "ozon.ru",
    "wildberries.ru",
    "eldorado.ru",
    "technopark.ru",
    "regard.ru",
    "onlinetrade.ru",
]

BAD_IMAGE_WORDS = (
    "icon", "logo", "banner", "sprite", "favicon",
    "diagram", "schematic", "scheme", "blueprint",
    "arrow", "badge", "label", "sticker",
)


# ============================================================
# КЭШ
# ============================================================
def _cache_key(name: str) -> str:
    normalized = name.strip().lower()
    return hashlib.sha256(normalized.encode()).hexdigest()


# ============================================================
# TAVILY
# ============================================================
def _search_tavily(
    query: str,
    include_domains: Optional[list] = None,
    exclude_domains: Optional[list] = None,
    max_results: int = 3,
) -> dict:
    """Один запрос к Tavily. Возвращает сырой JSON."""
    if not TAVILY_API_KEY:
        raise RuntimeError("TAVILY_API_KEY не задан в окружении")

    payload = {
        "api_key": TAVILY_API_KEY,
        "query": query,
        "search_depth": "advanced",
        "include_images": True,
        "include_image_descriptions": True,
        "include_raw_content": True,   # полный текст страницы
        "max_results": max_results,
    }
    if include_domains:
        payload["include_domains"] = include_domains
    if exclude_domains:
        payload["exclude_domains"] = exclude_domains

    with httpx.Client(timeout=30.0) as client:
        resp = client.post(TAVILY_URL, json=payload)
        resp.raise_for_status()
        return resp.json()


def _pick_image(images: list) -> Optional[str]:
    """Выбирает лучшую картинку: пропускает иконки/логотипы/схемы."""
    if not images:
        return None

    candidates = []
    for img in images:
        if isinstance(img, dict):
            url = img.get("url") or ""
            desc = (img.get("description") or "").lower()
        elif isinstance(img, str):
            url = img
            desc = ""
        else:
            continue

        if not url:
            continue

        url_low = url.lower()
        if any(bad in url_low for bad in BAD_IMAGE_WORDS):
            continue
        if desc and any(bad in desc for bad in BAD_IMAGE_WORDS):
            continue

        candidates.append(url)

    return candidates[0] if candidates else None


def _extract_og_image(url: str) -> Optional[str]:
    """Скачивает HTML страницы и вытаскивает og:image / twitter:image."""
    if not url:
        return None
    try:
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; VEDBot/1.0)"},
            )
            resp.raise_for_status()
            html = resp.text
    except Exception as e:
        print(f"   ⚠️ Не удалось скачать HTML для og:image: {e}")
        return None

    m = re.search(
        r'<meta\s+property=["\']og:image["\']\s+content=["\']([^"\']+)["\']',
        html, re.IGNORECASE,
    )
    if m:
        return m.group(1)

    m = re.search(
        r'<meta\s+name=["\']twitter:image["\']\s+content=["\']([^"\']+)["\']',
        html, re.IGNORECASE,
    )
    if m:
        return m.group(1)

    return None


def _extract_sku_from_url(url: str) -> Optional[str]:
    """
    Для apple.com/.../mk854fe/a/... → 'MK854FE/A'.
    Также ловит /shop/product/XXXXX/A/...
    """
    if not url:
        return None
    # apple.com/au/shop/product/mk854fe/a/42-mm-...
    m = re.search(r'/product/([a-z0-9]+)/a/', url, re.IGNORECASE)
    if m:
        return m.group(1).upper() + "/A"
    # общий случай: /xxxxxx/a/ — 6-8 символов
    m = re.search(r'/([a-z]{2,3}\d{3,5}[a-z]{0,2})/a/', url, re.IGNORECASE)
    if m:
        return m.group(1).upper() + "/A"
    return None


# ============================================================
# ОСНОВНАЯ ФУНКЦИЯ
# ============================================================
def fetch_product_spec(db: Session, product_name: str) -> Optional[dict]:
    """
    Ищет официальную страницу с ТТХ.
    Возвращает {
      "url", "content", "image_url", "sku",
      "cached", "source_level"
    } или None.
    """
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
            "sku": _extract_sku_from_url(cached.source_url or ""),
            "cached": True,
            "source_level": "cache",
        }

    # 2. Трёхуровневый поиск
    print(f"   🔎 Tavily (1/3): официальные сайты...")
    data = _search_tavily(
        query=f"{product_name} technical specifications",
        include_domains=OFFICIAL_DOMAINS,
        max_results=3,
    )
    results = data.get("results") or []
    source_level = "official"

    if not results:
        print(f"   🔎 Tavily (2/3): PDF-мануалы...")
        data = _search_tavily(
            query=f"{product_name} filetype:pdf manual specifications",
            exclude_domains=SHOP_DOMAINS,
            max_results=3,
        )
        results = data.get("results") or []
        source_level = "pdf"

    if not results:
        print(f"   🔎 Tavily (3/3): магазины (fallback)...")
        data = _search_tavily(
            query=f"{product_name} характеристики",
            include_domains=SHOP_DOMAINS,
            max_results=3,
        )
        results = data.get("results") or []
        source_level = "shop"

    if not results:
        print(f"   ❌ Tavily ничего не нашёл для {product_name}")
        return None

    best = max(results, key=lambda r: r.get("score", 0))
    print(f"   ✅ Источник ({source_level}): {best.get('url')}")

    # Полный текст страницы, если есть; иначе — сниппет
    content = (best.get("raw_content") or best.get("content") or "")[:15000]

    # Картинка: сначала Tavily images, потом og:image
    image_url = _pick_image(data.get("images") or [])
    if image_url:
        print(f"   🖼️ Картинка (Tavily): {image_url}")
    else:
        image_url = _extract_og_image(best.get("url"))
        if image_url:
            print(f"   🖼️ Картинка (og:image): {image_url}")
        else:
            print(f"   ⚠️ Картинка не найдена")

    # SKU из URL (для Apple и подобных)
    sku = _extract_sku_from_url(best.get("url") or "")
    if sku:
        print(f"   🏷️ SKU из URL: {sku}")

    # 3. Сохраняем в кэш
    db.add(TechSpecCache(
        product_key=key,
        source_url=best.get("url"),
        image_url=image_url,
        raw_content=content,
    ))
    db.commit()

    return {
        "url": best.get("url"),
        "content": content,
        "image_url": image_url,
        "sku": sku,
        "cached": False,
        "source_level": source_level,
    }