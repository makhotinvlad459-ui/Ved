# backend/app/services/spec_fetcher.py
"""
Сервис поиска технических характеристик через Tavily.
Приоритет:
  1. DNS-shop.ru (и другие магазины) — ВСЕГДА первый шаг.
  2. Официальные страницы производителей (apple.com, samsung.com и т.д.)
  3. Официальные страницы поддержки (support.apple.com)
  4. PDF-мануалы

Дополнительно:
  - Нормализация названий Apple (ремешки)
  - Фильтр URL: отсекаем страницы "buy", "shop/buy", "liquid-retina"
  - Извлечение og:image и SKU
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

PRODUCT_DOMAINS = [
    "www.apple.com",
    "apple.com",
    "samsung.com",
    "www.samsung.com",
    "dyson.com",
    "www.dyson.com",
    "ray-ban.com",
    "www.ray-ban.com",
    "meta.com",
    "www.meta.com",
    "lenovo.com",
    "www.lenovo.com",
    "hp.com",
    "www.hp.com",
    "dell.com",
    "www.dell.com",
    "asus.com",
    "www.asus.com",
    "acer.com",
    "www.acer.com",
    "sony.com",
    "www.sony.com",
    "xiaomi.com",
    "www.mi.com",
    "huawei.com",
    "www.huawei.com",
    "google.com",
    "store.google.com",
    "microsoft.com",
    "www.microsoft.com",
    "beatsbydre.com",
]

SUPPORT_DOMAINS = ["support.apple.com"]

BAD_IMAGE_WORDS = (
    "icon", "logo", "banner", "sprite", "favicon",
    "diagram", "schematic", "scheme", "blueprint",
    "arrow", "badge", "label", "sticker",
)

BAD_URL_PATTERNS = ("/buy-", "/shop/buy", "liquid-retina", "display/specs", "configure")


# ============================================================
# КЭШ
# ============================================================
def _cache_key(name: str) -> str:
    normalized = name.strip().lower()
    return hashlib.sha256(normalized.encode()).hexdigest()


# ============================================================
# НОРМАЛИЗАЦИЯ НАЗВАНИЙ APPLE
# ============================================================
def _normalize_apple_name(name: str) -> str:
    n = name
    n = re.sub(r'Apple\s+Band\s+for\s+Apple\s+Watch\s*', '', n, flags=re.IGNORECASE)
    n = re.sub(r'Apple\s+Watch\s+Band\s*', '', n, flags=re.IGNORECASE)
    n = re.sub(r'Apple\s+Band\s*', '', n, flags=re.IGNORECASE)
    return n.strip()


# ============================================================
# ФИЛЬТР URL
# ============================================================
def _is_bad_url(url: str) -> bool:
    u = url.lower()
    return any(bad in u for bad in BAD_URL_PATTERNS)


def _url_matches_product(url: str, product_name: str) -> bool:
    if _is_bad_url(url):
        return False
    u = url.lower()
    p = product_name.lower()

    if any(k in p for k in ("band", "loop", "strap")):
        if not any(k in u for k in ("band", "loop", "strap", "shop/product")):
            return False
        return True

    if "watch" in p and not any(k in p for k in ("band", "loop", "strap")):
        return "watch-series" in u or "apple-watch" in u or "/watch/" in u

    if "macbook" in p:
        return "macbook" in u

    if "iphone" in p:
        return "iphone" in u

    if "ipad" in p:
        return "ipad" in u

    return True


# ============================================================
# TAVILY
# ============================================================
def _search_tavily(
    query: str,
    include_domains: Optional[list] = None,
    exclude_domains: Optional[list] = None,
    max_results: int = 3,
) -> dict:
    if not TAVILY_API_KEY:
        raise RuntimeError("TAVILY_API_KEY не задан в окружении")

    payload = {
        "api_key": TAVILY_API_KEY,
        "query": query,
        "search_depth": "advanced",
        "include_images": True,
        "include_image_descriptions": True,
        "include_raw_content": True,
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
    if not url:
        return None
    try:
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            html = resp.text
    except Exception as e:
        print(f"   ⚠️ Не удалось скачать HTML для og:image: {e}")
        return None
    m = re.search(r'<meta\s+property=["\']og:image["\']\s+content=["\']([^"\']+)["\']', html, re.IGNORECASE)
    if m:
        return m.group(1)
    m = re.search(r'<meta\s+name=["\']twitter:image["\']\s+content=["\']([^"\']+)["\']', html, re.IGNORECASE)
    if m:
        return m.group(1)
    return None


def _extract_sku_from_url(url: str) -> Optional[str]:
    if not url:
        return None
    m = re.search(r'/product/([a-z0-9]{6})/a/', url, re.IGNORECASE)
    if m:
        return m.group(1).upper() + "/A"
    m = re.search(r'/product/([a-z0-9]+)/a/', url, re.IGNORECASE)
    if m:
        return m.group(1).upper() + "/A"
    return None


# ============================================================
# ОСНОВНАЯ ФУНКЦИЯ
# ============================================================
def fetch_product_spec(db: Session, product_name: str) -> Optional[dict]:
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

    search_name = product_name
    if "apple" in product_name.lower() and any(k in product_name.lower() for k in ("band", "loop", "strap")):
        search_name = _normalize_apple_name(product_name)
        print(f"   🔄 Нормализация Apple: '{product_name}' → '{search_name}'")

    # ========================================================
    # УРОВЕНЬ 1: DNS (ВСЕГДА ПЕРВЫЙ)
    # ========================================================
    print(f"   🔎 Tavily (1/4): DNS-магазин...")
    data = _search_tavily(
        query=f"{search_name} характеристики",
        include_domains=["dns-shop.ru"],
        max_results=5,
    )
    results = data.get("results") or []
    print(f"      DNS результатов: {len(results)}")
    if results:
        print(f"      DNS URL: {[r.get('url') for r in results[:2]]}")

    # ========================================================
    # УРОВЕНЬ 2: Другие магазины
    # ========================================================
    if not results:
        print(f"   🔎 Tavily (2/4): другие магазины...")
        data = _search_tavily(
            query=f"{search_name} характеристики",
            include_domains=[d for d in SHOP_DOMAINS if d != "dns-shop.ru"],
            max_results=5,
        )
        results = data.get("results") or []
        print(f"      Магазины результатов: {len(results)}")
        source_level = "shop"
    else:
        source_level = "dns"

    # ========================================================
    # УРОВЕНЬ 3: Официальные сайты
    # ========================================================
    if not results:
        print(f"   🔎 Tavily (3/4): официальные сайты...")
        data = _search_tavily(
            query=f"{search_name} technical specifications",
            include_domains=PRODUCT_DOMAINS,
            max_results=5,
        )
        results = [r for r in data.get("results", []) if _url_matches_product(r.get("url", ""), product_name)]
        print(f"      Официальных результатов: {len(results)}")
        source_level = "official"

    # ========================================================
    # УРОВЕНЬ 4: PDF-мануалы / поддержка
    # ========================================================
    if not results:
        print(f"   🔎 Tavily (4/4): PDF-мануалы...")
        data = _search_tavily(
            query=f"{search_name} filetype:pdf manual specifications",
            exclude_domains=SHOP_DOMAINS,
            max_results=3,
        )
        results = data.get("results") or []
        source_level = "pdf"

    if not results:
        print(f"   ❌ Tavily ничего не нашёл для {product_name}")
        return None

    best = max(results, key=lambda r: r.get("score", 0))
    print(f"   ✅ Источник ({source_level}): {best.get('url')}")

    content = (best.get("raw_content") or best.get("content") or "")[:15000]

    image_url = _pick_image(data.get("images") or [])
    if image_url:
        print(f"   🖼️ Картинка (Tavily): {image_url}")
    else:
        best_url = best.get("url") or ""
        if "support.apple.com" not in best_url:
            image_url = _extract_og_image(best_url)
            if image_url:
                print(f"   🖼️ Картинка (og:image): {image_url}")
            else:
                print(f"   ⚠️ Картинка не найдена")
        else:
            print(f"   ⚠️ Картинка не найдена (support)")

    sku = _extract_sku_from_url(best.get("url") or "")
    if sku:
        print(f"   🏷️ SKU из URL: {sku}")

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