# backend/app/services/apple_models.py
"""
Сервис справочника Apple-моделей из https://api.appledb.dev/device/main.json.

- fetch_appledb()      — скачать JSON
- parse_name()         — разобрать имя на (category, family, variant)
- sync_apple_models()  — upsert в таблицу apple_models
- get_catalog()        — собрать вложенную структуру {category: {family: [variants]}}
"""
import json
import logging
import re
from typing import Optional

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AppleModel

logger = logging.getLogger(__name__)

APPLEDB_URL = "https://api.appledb.dev/device/main.json"

# ------------------------------------------------------------
# 1. Загрузка
# ------------------------------------------------------------

def fetch_appledb() -> list[dict]:
    with httpx.Client(timeout=60.0) as client:
        resp = client.get(APPLEDB_URL)
        resp.raise_for_status()
        data = resp.json()
    if not isinstance(data, list):
        raise ValueError("AppleDB вернул не список — формат изменился?")
    logger.info(f"AppleDB: получено {len(data)} устройств")
    return data


# ------------------------------------------------------------
# 2. Парсер имени
# ------------------------------------------------------------

def _extract_chip(n: str) -> str:
    """M5, M5 Pro, M5 Max, M6, M3 Ultra, M4 ..."""
    m = re.search(r'\bM\d+(?:\s+(?:Pro|Max|Ultra))?', n)
    return m.group(0) if m else ""


def parse_name(name: str, type_: Optional[str]) -> tuple[str, str, str]:
    """
    Возвращает (category, family, variant).
    category — для аккордеона верхнего уровня
    family   — группа внутри категории
    variant  — конкретный вариант (может совпадать с name)
    """
    n = (name or "").strip()
    t = (type_ or "").strip()
    low = n.lower()

    # ---------- КАТЕГОРИЯ ----------
    if t == "iPhone":
        category = "Смартфоны"
    elif t == "iPad":
        category = "Планшеты"
    elif t == "Watch":
        category = "Часы"
    elif t == "AirPods":
        category = "Наушники"
    elif t == "Vision":
        category = "Vision Pro"
    elif t == "Mac":
        category = "Ноутбуки" if "macbook" in low else "Компьютеры"
    elif t == "Cases":
        category = "Чехлы"
    elif t in ("Accessories", "Adapters"):
        if any(k in low for k in ("power adapter", "charger", "cable", "magsafe")):
            category = "Зарядки и кабели"
        elif "dock" in low:
            category = "Док-станции"
        elif any(k in low for k in ("strap", "band", "wrist")):
            category = "Ремешки"
        elif any(k in low for k in ("keyboard", "mouse", "pencil", "trackpad")):
            category = "Периферия"
        elif "case" in low or "folio" in low or "sleeve" in low:
            category = "Чехлы"
        else:
            category = "Прочие аксессуары"
    else:
        category = t or "Другое"

    # ---------- СЕМЕЙСТВО + ВАРИАНТ ----------

    # MacBook Air / Pro
    if low.startswith("macbook air"):
        m = re.search(r'macbook air\s+(\d+)', low)
        family = f"MacBook Air {m.group(1)}\"" if m else "MacBook Air"
        variant = _extract_chip(n) or n
        return category, family, variant

    if low.startswith("macbook pro"):
        m = re.search(r'macbook pro\s+(\d+)', low)
        family = f"MacBook Pro {m.group(1)}\"" if m else "MacBook Pro"
        variant = _extract_chip(n) or n
        return category, family, variant

    if low.startswith("macbook neo"):
        return category, "MacBook Neo", _extract_chip(n) or n

    if low.startswith("mac mini"):
        return category, "Mac mini", _extract_chip(n) or n

    if low.startswith("mac studio"):
        return category, "Mac Studio", _extract_chip(n) or n

    if low.startswith("mac pro"):
        return category, "Mac Pro", _extract_chip(n) or n

    if low.startswith("imac"):
        m = re.search(r'imac\s+(\d+)', low)
        family = f"iMac {m.group(1)}\"" if m else "iMac"
        return category, family, _extract_chip(n) or n

    # iPhone: iPhone 17, 17 Pro, 17 Pro Max, 17e, 18 ...
    if low.startswith("iphone"):
        m = re.search(r'iphone\s+(\d+)', low)
        if m:
            family = f"iPhone {m.group(1)}"
        else:
            family = "iPhone"
        return category, family, n

    # iPad: iPad Pro 11, iPad Air 13, iPad mini ...
    if low.startswith("ipad"):
        m = re.search(r'ipad\s+(pro|air|mini)?\s*(\d+)?', low)
        if m and (m.group(1) or m.group(2)):
            parts = ["iPad"]
            if m.group(1):
                parts.append(m.group(1).capitalize())
            if m.group(2):
                parts.append(f'{m.group(2)}"')
            family = " ".join(parts)
        else:
            family = "iPad"
        return category, family, n

    # Apple Watch
    if low.startswith("apple watch") or low.startswith("watch"):
        m = re.search(r'watch\s+(se|series)?\s*(\d+)?', low)
        if m and (m.group(1) or m.group(2)):
            parts = ["Apple Watch"]
            if m.group(1):
                parts.append(m.group(1).upper() if m.group(1) == "se" else m.group(1).capitalize())
            if m.group(2):
                parts.append(m.group(2))
            family = " ".join(parts)
        else:
            family = "Apple Watch"
        return category, family, n

    # AirPods
    if "airpods" in low or "air pods" in low:
        m = re.search(r'air\s*pods\s*(pro|max)?\s*(\d+)?', low)
        parts = ["AirPods"]
        if m:
            if m.group(1):
                parts.append(m.group(1).capitalize())
            if m.group(2):
                parts.append(m.group(2))
        family = " ".join(parts) if len(parts) > 1 else "AirPods"
        return category, family, n

    # Vision
    if "vision" in low:
        return category, "Apple Vision", n

    # --- Аксессуары: зарядки / кабели ---
    if category == "Зарядки и кабели":
        # 20W USB-C Power Adapter -> family="Power Adapter", variant="20W"
        m = re.search(r'(\d+)\s*W\s+USB-C\s+Power Adapter', n, re.IGNORECASE)
        if m:
            return category, "USB-C Power Adapter", f"{m.group(1)}W"
        if "magsafe" in low and "charger" in low:
            return category, "MagSafe Charger", n
        if "cable" in low:
            return category, n, n
        return category, n, n

    # --- Док-станции ---
    if category == "Док-станции":
        return category, n, n

    # --- Ремешки ---
    if category == "Ремешки":
        return category, n, n

    # --- Периферия ---
    if category == "Периферия":
        return category, n, n

    # --- Чехлы ---
    if category == "Чехлы":
        # "iPhone 12 Pro Max Clear Case with MagSafe" -> family="Clear Case with MagSafe", variant=name
        return category, n, n

    # --- Прочие аксессуары ---
    return category, n, n


# ------------------------------------------------------------
# 3. Синхронизация
# ------------------------------------------------------------

def sync_apple_models(db: Session, replace: bool = False) -> dict:
    devices = fetch_appledb()

    rows: list[dict] = []
    for dev in devices:
        name = dev.get("name")
        if not name:
            continue
        models = dev.get("model") or []
        # даже если models пустой — сохраняем (Зарядки — models[])
        model_numbers = sorted({str(m).strip().upper() for m in models if m})

        type_ = dev.get("type")
        category, family, variant = parse_name(name, type_)

        identifiers = dev.get("identifier") or []
        identifier = identifiers[0] if identifiers else None

        rows.append({
            "name": name,
            "category": category,
            "family": family,
            "variant": variant,
            "model_numbers": model_numbers,
            "identifier": identifier,
            "released": str(dev.get("released")) if dev.get("released") else None,
            "raw_json": json.dumps(dev, ensure_ascii=False),
        })

    # dedupe по (name, model_numbers) — на всякий случай
    seen = set()
    unique_rows = []
    for r in rows:
        key = (r["name"], tuple(r["model_numbers"]))
        if key in seen:
            continue
        seen.add(key)
        unique_rows.append(r)

    logger.info(f"AppleDB: подготовлено {len(unique_rows)} строк")

    if replace:
        db.query(AppleModel).delete()
        db.commit()

    existing = {
        (r.name, tuple(r.model_numbers or [])): r
        for r in db.execute(select(AppleModel)).scalars().all()
    }

    added = updated = 0
    for r in unique_rows:
        key = (r["name"], tuple(r["model_numbers"]))
        obj = existing.get(key)
        if obj is None:
            db.add(AppleModel(**r))
            added += 1
        else:
            changed = False
            for field in ("category", "family", "variant", "identifier", "released", "raw_json"):
                if getattr(obj, field) != r[field]:
                    setattr(obj, field, r[field])
                    changed = True
            if changed:
                updated += 1
            obj.is_active = True

    # Помечаем пропавшие
    present = {(r["name"], tuple(r["model_numbers"])) for r in unique_rows}
    deactivated = 0
    if not replace:
        for key, obj in existing.items():
            if key not in present and obj.is_active:
                obj.is_active = False
                deactivated += 1

    db.commit()
    return {
        "total": len(unique_rows),
        "added": added,
        "updated": updated,
        "deactivated": deactivated,
    }


# ------------------------------------------------------------
# 4. Каталог для фронта
# ------------------------------------------------------------

def get_catalog(db: Session) -> dict:
    """
    Возвращает {category: {family: [{variant, model_numbers, identifier, released}]}}
    Только is_active=True.
    """
    rows = db.execute(
        select(AppleModel).where(AppleModel.is_active == True)
    ).scalars().all()

    result: dict[str, dict[str, list[dict]]] = {}
    for r in rows:
        cat = r.category or "Другое"
        fam = r.family or r.name
        result.setdefault(cat, {}).setdefault(fam, []).append({
            "variant": r.variant or r.name,
            "model_numbers": r.model_numbers or [],
            "identifier": r.identifier,
            "released": r.released,
        })

    # сортировка для стабильного вывода
    ordered: dict[str, dict[str, list[dict]]] = {}
    for cat in sorted(result.keys()):
        ordered[cat] = {}
        for fam in sorted(result[cat].keys()):
            ordered[cat][fam] = sorted(
                result[cat][fam],
                key=lambda x: (x["variant"] or ""),
            )
    return ordered