# backend/app/services/spec_fetcher.py
"""
Сервис поиска технических характеристик через Tavily.
Логика: 
  1. Автоматически находим официальный домен через поиск "official website".
  2. Параллельно опрашиваем 3 источника (DNS, магазины, официальный сайт).
  3. Возвращаем список результатов (или список из одного, если найден только один).
Кэш НЕ используется — каждая генерация делает свежий поиск.
"""
import os
import re
from typing import Optional
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

# TAVILY
TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY")
TAVILY_URL = "https://api.tavily.com/search"

# ============================================================
# ДОМЕНЫ
# ============================================================
SHOP_DOMAINS = [
    "dns-shop.ru",
    "citilink.ru",
    "mvideo.ru",
]

# Широкий список как fallback, если не удалось найти официальный домен
FALLBACK_DOMAINS = [
    "apple.com", "samsung.com", "dyson.com", "ray-ban.com", "meta.com",
    "lenovo.com", "hp.com", "dell.com", "asus.com", "acer.com", "sony.com",
    "mi.com", "huawei.com", "google.com", "microsoft.com", "beatsbydre.com",
]

BAD_IMAGE_WORDS = (
    "icon", "logo", "banner", "sprite", "favicon",
    "diagram", "schematic", "scheme", "blueprint",
    "arrow", "badge", "label", "sticker",
)

BAD_URL_PATTERNS = (
    "/buy-", "/shop/buy", "liquid-retina", "display/specs",
    "configure", "/tags/", "/blog/", "/news/", "/catalog/",
    "obzory", "/recipe/",
)

QUALITY_KEYWORDS = (
    "процессор", "память", "ssd", "экран", "дисплей", "аккумулятор",
    "батарея", "камера", "вес", "размер", "разрешение", "ггц", "гб",
    "дюйм", "пиксел", "материал", "корпус", "порт", "wi-fi", "bluetooth",
    "оперативная", "накопитель", "чип", "ядер", "gpu", "cpu",
)


# ============================================================
# НОРМАЛИЗАЦИЯ И ФИЛЬТРЫ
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
        return any(k in u for k in ("band", "loop", "strap", "shop/product"))

    if "watch" in p and not any(k in p for k in ("band", "loop", "strap")):
        return "watch-series" in u or "apple-watch" in u or "/watch/" in u

    if "macbook" in p: return "macbook" in u
    if "ноутбук" in p or "laptop" in p: return "noutbuk" in u or "laptop" in u
    if "iphone" in p: return "iphone" in u
    if "смартфон" in p or "телефон" in p: return "smartfon" in u or "telefon" in u
    if "ipad" in p: return "ipad" in u
    if "планшет" in p: return "planshet" in u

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
        raise RuntimeError("TAVILY_API_KEY не задан")

    payload = {
        "api_key": TAVILY_API_KEY,
        "query": query,
        "search_depth": "advanced",
        "include_images": True,
        "include_image_descriptions": True,
        "include_raw_content": True,
        "max_results": max_results,
    }
    if include_domains: payload["include_domains"] = include_domains
    if exclude_domains: payload["exclude_domains"] = exclude_domains

    with httpx.Client(timeout=30.0) as client:
        resp = client.post(TAVILY_URL, json=payload)
        resp.raise_for_status()
        return resp.json()


# ============================================================
# ОЦЕНКА КАЧЕСТВА
# ============================================================
def _score_result(result: dict) -> int:
    url = (result.get("url") or "").lower()
    content = (result.get("raw_content") or result.get("content") or "").lower()
    score = 0

    if "/product/" in url: score += 50
    if any(bad in url for bad in ("/tags/", "/blog/", "/news/", "/catalog/", "/recipe/", "obzory")):
        score -= 100

    score += min(len(content) // 100, 30)
    kw_hits = sum(1 for kw in QUALITY_KEYWORDS if kw in content)
    score += min(kw_hits * 4, 40)

    if "characteristic" in url or "specification" in url or "specs" in url:
        score += 20

    return score


# ============================================================
# КАРТИНКИ И SKU
# ============================================================
def _pick_image(images: list) -> Optional[str]:
    if not images: return None
    for img in images:
        if isinstance(img, dict):
            url = img.get("url") or ""
            desc = (img.get("description") or "").lower()
        elif isinstance(img, str):
            url = img
            desc = ""
        else:
            continue
        if not url: continue
        url_low = url.lower()
        if any(bad in url_low for bad in BAD_IMAGE_WORDS): continue
        if desc and any(bad in desc for bad in BAD_IMAGE_WORDS): continue
        return url
    return None


def _extract_og_image(url: str) -> Optional[str]:
    if not url: return None
    try:
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            html = resp.text
    except Exception:
        return None
    m = re.search(r'<meta\s+property=["\']og:image["\']\s+content=["\']([^"\']+)["\']', html, re.IGNORECASE)
    if m: return m.group(1)
    m = re.search(r'<meta\s+name=["\']twitter:image["\']\s+content=["\']([^"\']+)["\']', html, re.IGNORECASE)
    if m: return m.group(1)
    return None


def _extract_sku_from_url(url: str) -> Optional[str]:
    if not url: return None
    m = re.search(r'/product/([a-z0-9]{6})/a/', url, re.IGNORECASE)
    if m: return m.group(1).upper() + "/A"
    m = re.search(r'/product/([a-z0-9]+)/a/', url, re.IGNORECASE)
    if m: return m.group(1).upper() + "/A"
    return None


# ============================================================
# АВТООПРЕДЕЛЕНИЕ ОФИЦИАЛЬНОГО ДОМЕНА
# ============================================================
def _find_official_domain(search_name: str) -> Optional[str]:
    """
    Делает поисковый запрос, чтобы найти официальный домен бренда.
    Возвращает домен (например, 'shiftrobotics.io') или None.
    """
    print(f"   🔎 Ищем официальный домен для: {search_name}")
    try:
        data = _search_tavily(
            query=f"{search_name} official website",
            include_domains=None,
            max_results=5,
        )
    except Exception as e:
        print(f"      ⚠️ Ошибка поиска домена: {e}")
        return None

    results = data.get("results") or []
    if not results:
        return None

    bad_domains = (
        "dns-shop.ru", "mvideo.ru", "citilink.ru", "ozon.ru", "wildberries.ru",
        "regard.ru", "onlinetrade.ru", "apps.apple.com", "youtube.com",
        "wikipedia.org", "amazon.com", "ebay.com",
    )

    for r in results:
        url = r.get("url", "")
        if not url:
            continue
        parsed = urlparse(url)
        domain = parsed.netloc.replace("www.", "")
        if any(bad in domain for bad in bad_domains):
            print(f"      ⏭️ Пропуск (не официальный): {domain}")
            continue
        print(f"   ✅ Найден официальный домен: {domain}")
        return domain

    return None


# ============================================================
# ОСНОВНАЯ ФУНКЦИЯ
# ============================================================
def fetch_product_spec(db: Session, product_name: str) -> Optional[list[dict]]:
    """
    Возвращает СПИСОК лучших результатов из 3 источников.
    Официальный домен определяется автоматически через поиск.
    Фильтрация по типу товара — и по URL, и по содержимому страницы.
    """
    search_name = product_name
    is_band = any(k in product_name.lower() for k in ("band", "loop", "strap"))
    if is_band:
        print(f"   🔄 Это ремешок, ищем строго ремешки (исключаем часы)")

    # 1. Автоматически определяем официальный домен
    official_domain = _find_official_domain(search_name)

    candidates = []
    queries = {
        "dns": {
            "q": f"{search_name} характеристики",
            "domains": ["dns-shop.ru"],
            "strict_domain": "dns-shop.ru",
        },
        "shop": {
            "q": f"{search_name} характеристики",
            "domains": ["mvideo.ru", "citilink.ru", "ozon.ru", "regard.ru", "onlinetrade.ru"],
            "strict_domain": None,
        },
    }

    if official_domain:
        queries["official"] = {
            "q": f"{search_name} specifications",
            "domains": [official_domain, f"www.{official_domain}"],
            "strict_domain": official_domain,
        }
    else:
        queries["official"] = {
            "q": f"{search_name} technical specifications",
            "domains": FALLBACK_DOMAINS,
            "strict_domain": None,
        }

    for level, cfg in queries.items():
        print(f"   🔎 Tavily: {level}...")
        try:
            data = _search_tavily(
                query=cfg["q"],
                include_domains=cfg["domains"],
                max_results=5,
            )
        except Exception as e:
            print(f"      ⚠️ Ошибка {level}: {e}")
            continue

        results = data.get("results") or []
        images = data.get("images") or []

        for r in results:
            url = r.get("url") or ""
            url_low = url.lower()

            # Фильтр по строгому домену (для DNS)
            if cfg["strict_domain"] and cfg["strict_domain"] not in url_low:
                continue
            # Для магазинов — только карточки /product/
            if level in ("dns", "shop") and "/product/" not in url_low:
                continue
            # Для официальных — проверка по URL
            if level == "official" and not _url_matches_product(url, product_name):
                continue

            # Ремешки — только ремешки
            if is_band:
                if "watch" in url_low and not any(k in url_low for k in ("band", "loop", "strap", "shop/product")):
                    print(f"      ⏭️ Пропуск (часы, а не ремешок): {url}")
                    continue

            # Получаем контент страницы заранее (для проверки по тексту)
            content = (r.get("raw_content") or r.get("content") or "")[:15000]
            if len(content) < 500:
                continue
            content_low = content.lower()

            p_low = product_name.lower()

            # --- Проверка по URL (как было) ---
            if not any(k in p_low for k in ("ноутбук", "laptop", "macbook", "notebook")):
                if any(k in url_low for k in ("noutbuk", "laptop", "notebook", "macbook")):
                    print(f"      ⏭️ Пропуск (ноутбук по URL): {url}")
                    continue
            if not any(k in p_low for k in ("смартфон", "телефон", "iphone", "smartphone")):
                if any(k in url_low for k in ("smartfon", "telefon", "iphone", "smartphone")):
                    print(f"      ⏭️ Пропуск (телефон по URL): {url}")
                    continue

            # --- Проверка по КОНТЕНТУ (новое) ---
            # Если ищем НЕ ноутбук, а в тексте есть "ноутбук" и "процессор/ssd" — отбрасываем
            if not any(k in p_low for k in ("ноутбук", "laptop", "macbook", "notebook")):
                if ("ноутбук" in content_low or "laptop" in content_low) and \
                   ("процессор" in content_low or "ssd" in content_low or "видеокарта" in content_low):
                    print(f"      ⏭️ Пропуск (ноутбук по тексту): {url}")
                    continue

            # Если ищем НЕ телефон, а в тексте есть "смартфон" и "аккумулятор/экран" — отбрасываем
            if not any(k in p_low for k in ("смартфон", "телефон", "iphone", "smartphone")):
                if ("смартфон" in content_low or "smartphone" in content_low) and \
                   ("аккумулятор" in content_low or "экран" in content_low):
                    print(f"      ⏭️ Пропуск (телефон по тексту): {url}")
                    continue

            # Если ищем НЕ часы/ремешок, а в тексте есть "apple watch" и "ремешок" — отбрасываем
            if not any(k in p_low for k in ("watch", "часы", "band", "loop", "strap")):
                if ("apple watch" in content_low or "смарт-часы" in content_low) and \
                   ("ремешок" in content_low or "ремень" in content_low):
                    print(f"      ⏭️ Пропуск (часы/ремешок по тексту): {url}")
                    continue

            candidates.append({
                "level": level,
                "url": url,
                "content": content,
                "images": images,
                "score": _score_result(r),
                "sku": _extract_sku_from_url(url),
            })

    # Fallback: PDF
    if not candidates:
        print(f"   🔎 Tavily: PDF-мануалы...")
        try:
            data = _search_tavily(
                query=f"{search_name} filetype:pdf manual specifications",
                exclude_domains=SHOP_DOMAINS,
                max_results=3,
            )
            for r in (data.get("results") or []):
                if _is_bad_url(r.get("url") or ""):
                    continue
                content = (r.get("raw_content") or r.get("content") or "")[:15000]
                candidates.append({
                    "level": "pdf",
                    "url": r.get("url"),
                    "content": content,
                    "images": data.get("images") or [],
                    "score": _score_result(r),
                    "sku": _extract_sku_from_url(r.get("url") or ""),
                })
        except Exception as e:
            print(f"      ⚠️ Ошибка PDF: {e}")

    if not candidates:
        print(f"   ❌ Tavily ничего не нашёл для {product_name}")
        return None

    best_by_level = {}
    for c in candidates:
        lvl = c["level"]
        if lvl not in best_by_level or c["score"] > best_by_level[lvl]["score"]:
            best_by_level[lvl] = c

    final = list(best_by_level.values())
    for c in final:
        print(f"   ✅ {c['level']} (score={c['score']}): {c['url']}")

    return final