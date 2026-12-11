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


def _extract_size(n: str) -> Optional[str]:
    """Ищет размер экрана: '13"', '13-inch', '13 inch', '14-inch' и т.п.
    Возвращает строку вида '13"' или None."""
    m = re.search(r'(\d+)(?:"|-inch|\s*inch)', n, re.IGNORECASE)
    return f'{m.group(1)}"' if m else None


# ============================================================
# Соответствие type из AppleDB -> категория на фронте
# ============================================================
TYPE_TO_CATEGORY = {
    # --- Современные устройства ---
    "iPhone": "Смартфоны",
    "iPad": "Планшеты",
    "iPad Pro": "Планшеты",
    "iPad Air": "Планшеты",
    "iPad mini": "Планшеты",
    "Watch": "Часы",
    "Apple Watch": "Часы",
    "AirPods": "Наушники",
    "Vision": "Vision Pro",

    # --- Mac ---
    "Mac": "Компьютеры",
    "MacBook": "Ноутбуки",
    "MacBook Air": "Ноутбуки",
    "MacBook Pro": "Ноутбуки",
    "MacBook Neo": "Ноутбуки",
    "iMac": "Компьютеры",
    "Mac mini": "Компьютеры",
    "Mac Studio": "Компьютеры",
    "Mac Pro": "Компьютеры",
    "Xserve": "Компьютеры (архив)",
    "eMac": "Компьютеры (архив)",
    "Macintosh": "Компьютеры (архив)",
    "PowerMac": "Компьютеры (архив)",
    "PowerBook": "Ноутбуки (архив)",
    "iBook": "Ноутбуки (архив)",

    # --- Аксессуары / питание ---
    "Power": "Зарядки и кабели",
    "Batteries": "Зарядки и кабели",
    "Adapters": "Зарядки и кабели",
    "Keyboard": "Периферия",
    "Mouse": "Периферия",
    "Trackpad": "Периферия",
    "Apple Pencil": "Периферия",
    "Display": "Мониторы",
    "Graphics Cards": "Комплектующие",
    "Storage": "Комплектующие",
    "Network Card": "Комплектующие",
    "Compute Module": "Комплектующие",
    "Module": "Комплектующие",
    "Cases": "Чехлы",
    "Accessories": "Прочие аксессуары",
    "Remote": "Прочие аксессуары",
    "Security": "Прочие аксессуары",
    "Credit Cards": "Прочие аксессуары",
    "AirTag": "Прочие аксессуары",
    "Beddit": "Прочие аксессуары",
    "Apple HomeView": "Прочие аксессуары",
    "Simulator": "Прочие аксессуары",

    # --- Аудио ---
    "Audio": "Аудио",
    "Headset": "Аудио",
    "Beats Earbuds": "Наушники",
    "Beats Headphones": "Наушники",
    "Beats Speakers": "Аудио",
    "HomePod": "Аудио",

    # --- ТВ / медиа ---
    "Apple TV": "ТВ-приставки",

    # --- iPod ---
    "iPod": "Плееры (архив)",
    "iPod touch": "Плееры (архив)",
    "iPod shuffle": "Плееры (архив)",
    "iPod nano": "Плееры (архив)",
    "iPod mini": "Плееры (архив)",

    # --- Сеть / старое ---
    "AirPort": "Сетевое оборудование",
    "iBridge": "Сетевое оборудование",
    "Bluetooth": "Сетевое оборудование",

    # --- Софт / SDK / VM — не показываем ---
    "Software": None,
    "SDK": None,
    "Virtual Machine": None,

    # --- Разное ---
    "Other": "Прочее",
}


def parse_name(name: str, type_: Optional[str]) -> tuple[Optional[str], str, str]:
    """
    Возвращает (category, family, variant).
    category=None — запись не должна попадать в каталог (софт, SDK, VM).
    """
    n = (name or "").strip()
    t = (type_ or "").strip()
    low = n.lower()

    # ---------- КАТЕГОРИЯ ----------
    category = TYPE_TO_CATEGORY.get(t, "Прочее")
    if category is None:
        return None, n, n

    # ---------- СЕМЕЙСТВО + ВАРИАНТ ----------

    # MacBook Air — размер ищем в любом месте имени
    if low.startswith("macbook air") or low.startswith("unreleased macbook air"):
        size = _extract_size(n)
        family = f"MacBook Air {size}" if size else "MacBook Air"
        return category, family, _extract_chip(n) or n

    # MacBook Pro — аналогично
    if low.startswith("macbook pro"):
        size = _extract_size(n)
        family = f"MacBook Pro {size}" if size else "MacBook Pro"
        return category, family, _extract_chip(n) or n

    if low.startswith("macbook neo"):
        return category, "MacBook Neo", _extract_chip(n) or n

    if low.startswith("macbook"):
        return category, "MacBook", _extract_chip(n) or n

    if low.startswith("mac mini"):
        return category, "Mac mini", _extract_chip(n) or n

    if low.startswith("mac studio"):
        return category, "Mac Studio", _extract_chip(n) or n

    if low.startswith("mac pro"):
        return category, "Mac Pro", _extract_chip(n) or n

    # iMac — размер в любом месте имени
    if low.startswith("imac"):
        size = _extract_size(n)
        family = f"iMac {size}" if size else "iMac"
        return category, family, _extract_chip(n) or n

    if low.startswith("iphone"):
    # Специальные семейства без номера
        if "duo" in low:
            return category, "iPhone Duo", n
        if "air" in low:
            return category, "iPhone Air", n

        m = re.search(r'iphone\s+(\d+)', low)
        family = f"iPhone {m.group(1)}" if m else "iPhone"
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

    # Beats
    if "beats" in low:
        return category, n, n

    # Vision
    if "vision" in low:
        return category, "Apple Vision", n

    # --- Зарядки и кабели ---
    if category == "Зарядки и кабели":
        m = re.search(r'(\d+)\s*W\s+USB-C\s+Power Adapter', n, re.IGNORECASE)
        if m:
            return category, "USB-C Power Adapter", f"{m.group(1)}W"
        if "magsafe" in low and "charger" in low:
            return category, "MagSafe Charger", n
        return category, n, n

    # --- Всё остальное: family = name, variant = name ---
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
        if category is None:
            # софт, SDK, VM — не сохраняем
            continue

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

    # dedupe по (name, model_numbers)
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