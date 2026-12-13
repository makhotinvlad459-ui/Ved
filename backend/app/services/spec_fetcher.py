# backend/app/services/spec_fetcher.py
"""
Сервис поиска технических характеристик через Tavily.
Логика:
  1. LLM определяет категорию товара (на русском).
  2. Tavily ищет в 3 источниках (DNS, магазины, официальный сайт).
  3. Результаты фильтруются по URL и по содержимому (на русском и английском).
"""
import os
import re
from typing import Optional
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY")
TAVILY_URL = "https://api.tavily.com/search"

SHOP_DOMAINS = [
    "dns-shop.ru", "citilink.ru", "mvideo.ru", "ozon.ru",
    "wildberries.ru", "eldorado.ru", "technopark.ru", "regard.ru", "onlinetrade.ru",
]
FALLBACK_DOMAINS = [
    "apple.com", "samsung.com", "dyson.com", "ray-ban.com", "meta.com",
    "lenovo.com", "hp.com", "dell.com", "asus.com", "acer.com", "sony.com",
    "mi.com", "huawei.com", "google.com", "microsoft.com", "beatsbydre.com",
    "shiftrobotics.io", "gigabyte.com",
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
    "processor", "memory", "display", "battery", "camera", "weight",
    "dimension", "resolution", "material", "port", "chip", "core",
)

# Двуязычный словарь "чужих" слов для каждой категории
FOREIGN_WORDS = {
    "ноутбук": [
        "наушники", "колонка", "корпус", "ролики", "стайлер", "пылесос", "мышь", "клавиатура",
        "headphones", "speaker", "case", "stroller", "styler", "vacuum", "mouse", "keyboard",
    ],
    "смартфон": [
        "ноутбук", "колонка", "корпус", "ролики", "стайлер", "пылесос", "мышь",
        "laptop", "notebook", "speaker", "case", "stroller", "styler", "vacuum", "mouse",
    ],
    "наушники": [
        "ноутбук", "корпус", "ролики", "стайлер", "пылесос", "смартфон", "часы",
        "laptop", "notebook", "case", "stroller", "styler", "vacuum", "smartphone", "watch",
    ],
    "часы": [
        "ноутбук", "корпус", "ролики", "стайлер", "пылесос", "наушники", "смартфон",
        "laptop", "notebook", "case", "stroller", "styler", "vacuum", "headphones", "smartphone",
    ],
    "колонка": [
        "ноутбук", "корпус", "ролики", "стайлер", "пылесос", "наушники", "смартфон",
        "laptop", "notebook", "case", "stroller", "styler", "vacuum", "headphones", "smartphone",
    ],
    "ролики": [
        "ноутбук", "корпус", "стайлер", "пылесос", "наушники", "смартфон", "часы",
        "laptop", "notebook", "case", "styler", "vacuum", "headphones", "smartphone", "watch",
    ],
    "стайлер": [
        "ноутбук", "корпус", "ролики", "наушники", "смартфон", "часы",
        "laptop", "notebook", "case", "stroller", "headphones", "smartphone", "watch",
    ],
    "корпус": [
        "ноутбук", "ролики", "стайлер", "наушники", "смартфон", "часы",
        "laptop", "notebook", "stroller", "styler", "headphones", "smartphone", "watch",
    ],
    "блок питания": [
        "ноутбук", "корпус", "ролики", "стайлер", "наушники", "смартфон", "часы",
        "laptop", "notebook", "case", "stroller", "styler", "headphones", "smartphone", "watch",
    ],
}


# ============================================================
# ФИЛЬТРЫ
# ============================================================
def _is_bad_url(url: str) -> bool:
    return any(bad in url.lower() for bad in BAD_URL_PATTERNS)


def _url_matches_product(url: str, product_name: str) -> bool:
    if _is_bad_url(url):
        return False
    u, p = url.lower(), product_name.lower()

    if any(k in p for k in ("band", "loop", "strap")):
        return any(k in u for k in ("band", "loop", "strap", "shop/product"))

    if "watch" in p and not any(k in p for k in ("band", "loop", "strap")):
        return "watch-series" in u or "apple-watch" in u

    if "macbook" in p: return "macbook" in u
    if "ноутбук" in p or "laptop" in p: return "noutbuk" in u or "laptop" in u
    if "iphone" in p: return "iphone" in u
    if "смартфон" in p or "smartphone" in p: return "smartfon" in u or "smartphone" in u
    if "ipad" in p: return "ipad" in u

    return True


# ============================================================
# TAVILY
# ============================================================
def _search_tavily(
    query: str,
    include_domains: Optional[list] = None,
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
    if include_domains:
        payload["include_domains"] = include_domains

    with httpx.Client(timeout=30.0) as client:
        resp = client.post(TAVILY_URL, json=payload)
        resp.raise_for_status()
        return resp.json()


# ============================================================
# ОЦЕНКА И КАРТИНКИ
# ============================================================
def _score_result(result: dict) -> int:
    url = (result.get("url") or "").lower()
    content = (result.get("raw_content") or result.get("content") or "").lower()
    score = 0
    if "/product/" in url: score += 50
    if any(bad in url for bad in ("/tags/", "/blog/", "/news/", "/catalog/", "/recipe/", "obzory")): score -= 100
    score += min(len(content) // 100, 30)
    score += min(sum(1 for kw in QUALITY_KEYWORDS if kw in content) * 2, 40)
    if "characteristic" in url or "specification" in url or "specs" in url: score += 20
    return score


def _pick_image(images: list) -> Optional[str]:
    if not images: return None
    for img in images:
        url = img.get("url") if isinstance(img, dict) else img if isinstance(img, str) else ""
        if not url: continue
        if any(bad in url.lower() for bad in BAD_IMAGE_WORDS): continue
        return url
    return None


def _extract_og_image(url: str) -> Optional[str]:
    try:
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            html = client.get(url, headers={"User-Agent": "Mozilla/5.0"}).text
    except Exception:
        return None
    m = re.search(r'<meta\s+property=["\']og:image["\']\s+content=["\']([^"\']+)["\']', html, re.IGNORECASE)
    if m: return m.group(1)
    return None


def _extract_sku_from_url(url: str) -> Optional[str]:
    m = re.search(r'/product/([a-z0-9]{6})/a/', url, re.IGNORECASE)
    if m: return m.group(1).upper() + "/A"
    return None


# ============================================================
# ОПРЕДЕЛЕНИЕ КАТЕГОРИИ И ДОМЕНА
# ============================================================
def _detect_category(product_name: str) -> str:
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key: return ""
    model = os.environ.get("OPENROUTER_MODEL", "anthropic/claude-haiku-5.5")
    try:
        resp = httpx.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": "Определи ОДНИМ СЛОВОМ категорию товара (на русском). Примеры: ноутбук, смартфон, наушники, часы, колонка, ролики, стайлер, корпус, блок питания, кабель. Отвечай ТОЛЬКО одним словом."},
                    {"role": "user", "content": product_name}
                ],
                "max_tokens": 10,
                "temperature": 0,
            },
            timeout=15.0,
        )
        cat = resp.json()["choices"][0]["message"]["content"].strip().lower()
        print(f"   🏷️ Категория: {cat}")
        return cat
    except Exception as e:
        print(f"   ⚠️ Ошибка определения категории: {e}")
        return ""


def _find_official_domain(search_name: str) -> Optional[str]:
    try:
        data = _search_tavily(query=f"{search_name} official website", max_results=5)
    except Exception:
        return None
    bad_domains = (
        "dns-shop.ru", "mvideo.ru", "citilink.ru", "ozon.ru", "wildberries.ru",
        "regard.ru", "onlinetrade.ru", "apps.apple.com", "youtube.com",
        "wikipedia.org", "amazon.com",
    )
    for r in (data.get("results") or []):
        url = r.get("url", "")
        if not url: continue
        domain = urlparse(url).netloc.replace("www.", "")
        if any(bad in domain for bad in bad_domains): continue
        return domain
    return None


# ============================================================
# ОСНОВНАЯ ФУНКЦИЯ
# ============================================================
def fetch_product_spec(db: Session, product_name: str) -> Optional[list[dict]]:
    category = _detect_category(product_name)
    search_name = f"{product_name} {category}" if category else product_name
    is_band = any(k in product_name.lower() for k in ("band", "loop", "strap"))
    if is_band:
        print(f"   🔄 Это ремешок, ищем строго ремешки")

    official_domain = _find_official_domain(product_name)

    candidates = []
    queries = {
        "dns": {"q": f"{search_name} характеристики", "domains": ["dns-shop.ru"], "strict_domain": "dns-shop.ru"},
        "shop": {"q": f"{search_name} характеристики", "domains": ["mvideo.ru", "citilink.ru", "ozon.ru", "regard.ru", "onlinetrade.ru"], "strict_domain": None},
    }

    if official_domain:
        queries["official"] = {"q": f"{product_name} specifications", "domains": [official_domain, f"www.{official_domain}"], "strict_domain": official_domain}
    else:
        queries["official"] = {"q": f"{product_name} technical specifications", "domains": FALLBACK_DOMAINS, "strict_domain": None}

    for level, cfg in queries.items():
        print(f"   🔎 Tavily: {level}...")
        try:
            data = _search_tavily(query=cfg["q"], include_domains=cfg["domains"], max_results=5)
        except Exception as e:
            print(f"      ⚠️ Ошибка {level}: {e}")
            continue

        results = data.get("results") or []
        images = data.get("images") or []

        for r in results:
            url = r.get("url") or ""
            url_low = url.lower()

            if cfg["strict_domain"] and cfg["strict_domain"] not in url_low: continue
            if level in ("dns", "shop") and "/product/" not in url_low: continue
            if level == "official" and not _url_matches_product(url, product_name): continue

            if is_band and "watch" in url_low and not any(k in url_low for k in ("band", "loop", "strap", "shop/product")):
                continue

            content = (r.get("raw_content") or r.get("content") or "")[:15000]
            if len(content) < 500: continue
            content_low = content.lower()

            # Проверка на чужие категории (русские + английские)
            if category and category in FOREIGN_WORDS:
                if any(fw in content_low for fw in FOREIGN_WORDS[category]):
                    print(f"      ⏭️ Пропуск (чужая категория '{category}'): {url}")
                    continue

            candidates.append({"level": level, "url": url, "content": content, "images": images, "score": _score_result(r), "sku": _extract_sku_from_url(url)})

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