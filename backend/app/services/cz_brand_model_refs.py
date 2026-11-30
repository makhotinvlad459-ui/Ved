# backend/app/services/cz_brand_model_refs.py
"""
Справочник «Товарный знак и модель для целей технологического сбора».

- load_brand_model_refs_from_xlsx — парсит xlsx, наполняет cz_brand_model_refs.
- resolve_brand_model — по tnved + brand + description возвращает
  (tovarny_znak, brand_model_value) для колонок E и V в K3.
"""
import os
import re
from typing import Optional, Tuple, List

import openpyxl
from sqlalchemy.orm import Session

from app.models import CzBrandModelRef


# ============================================================
# НОРМАЛИЗАЦИЯ БРЕНДА
# ============================================================

_BRAND_ALIASES = {
    "apple": "APPLE",
    "samsung": "SAMSUNG",
    "lenovo": "LENOVO",
    "beats": "BEATS",
    "honor": "HONOR",
    "huawei": "HUAWEI",
    "xiaomi": "XIAOMI",
    "mi": "MI (XIAOMI)",
    "google": "GOOGLE",
    "google pixel": "GOOGLE",
    "oneplus": "ONEPLUS",
    "oppo": "OPPO",
    "vivo": "VIVO",
    "iqoo": "IQOO (VIVO)",
    "realme": "REALME",
    "motorola": "MOTOROLA",
    "nokia": "NOKIA",
    "nothing": "NOTHING",
    "asus": "ASUS",
    "acer": "ACER",
    "dell": "DELL",
    "hp": "HP",
    "msi": "MSI",
    "sony": "SONY",
    "dyson": "DYSON",
    "dji": "DJI",
    "insta360": "INSTA360",
    "gopro": "GOPRO",
    "bq": "BQ",
    "infinix": "INFINIX",
    "tecno": "TECNO",
    "itel": "ITEL",
    "doogee": "DOOGEE",
    "blackview": "BLACKVIEW",
    "ulefone": "ULEFONE",
    "cubot": "CUBOT",
    "oukitel": "OUKITEL",
    "hotwav": "HOTWAV",
    "fossibot": "FOSSIBOT",
    "agm": "AGM",
    "aoro": "AORO",
    "dexp": "DEXP",
    "digma": "DIGMA",
    "irbis": "IRBIS",
    "inoi": "INOI",
    "ginzzu": "GINZZU",
    "arktel": "ARKTEL",
    "astarry": "ASTARRY",
    "afitelis": "AFITELIS",
    "coolpad": "COOLPAD",
    "meizu": "MEIZU",
    "nubia": "NUBIA (ZTE)",
    "zte": "NUBIA (ZTE)",
    "lava": "LAVA",
    "elari": "ELARI",
    "archos": "ARCHOS",
    "ayya": "AYYA",
    "bigme": "BIGME",
    "alcatel": "ALCATEL",
    "armaphon": "ARMAPHON (АРМАФОН)",
    "fplus": "F+ (FPLUS)",
    "f+": "F+ (FPLUS)",
    "kenhsi": "KENSHI",
    "kenshi": "KENSHI",
}


def normalize_brand(brand_raw: Optional[str]) -> Optional[str]:
    """Apple → APPLE, Samsung → SAMSUNG, Mi → MI (XIAOMI), ..."""
    if not brand_raw:
        return None
    key = str(brand_raw).strip().lower()
    if not key:
        return None
    # точное совпадение с алиасом
    if key in _BRAND_ALIASES:
        return _BRAND_ALIASES[key]
    # иначе — просто upper (может совпасть с брендом в справочнике)
    return str(brand_raw).strip().upper()


# ============================================================
# ЗАГРУЗЧИК XLSX
# ============================================================

def _is_junk_row(tnved: str, brand: str, model: str) -> bool:
    """Пропускаем мусор: пустой бренд, 'APPLE | SUPER ZX' и т.п."""
    if not tnved or not brand or not model:
        return True
    if brand.upper() == "APPLE" and model.upper() == "SUPER ZX":
        return True
    # пустая модель или бренд
    if not brand.strip() or not model.strip():
        return True
    return False


def load_brand_model_refs_from_xlsx(
    path: str,
    db: Session,
    mode: str = "replace",
) -> dict:
    """
    Читает xlsx (колонки: ТНВЭД | Товарный знак | Модель) и наполняет cz_brand_model_refs.

    mode="replace" — удалить всё и залить заново (файл = единственный источник истины).
    mode="upsert"  — обновить/добавить, ничего не удалять.

    Возвращает {"loaded": int, "skipped": int, "deleted": int}.
    """
    if not os.path.exists(path):
        raise FileNotFoundError(f"Файл не найден: {path}")

    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.active

    # Ищем строку-заголовок (где встречается «Товарный знак» и «Модель»)
    header_row = None
    for r in range(1, min(ws.max_row, 20) + 1):
        row_vals = [
            str(ws.cell(r, c).value or "").strip().lower()
            for c in range(1, ws.max_column + 1)
        ]
        joined = " | ".join(row_vals)
        if "товарный знак" in joined and "модель" in joined and ("тн" in joined or "вэд" in joined):
            header_row = r
            break

    if header_row is None:
        # fallback: первая строка
        header_row = 1

    # Определяем номера колонок
    cols = {}
    for c in range(1, ws.max_column + 1):
        v = str(ws.cell(header_row, c).value or "").strip().lower()
        if "тн" in v and "вэд" in v:
            cols["tnved"] = c
        elif "товарный знак" in v:
            cols["brand"] = c
        elif "модель" in v:
            cols["model"] = c

    if not all(k in cols for k in ("tnved", "brand", "model")):
        raise ValueError(
            f"Не найдены колонки ТНВЭД / Товарный знак / Модель. "
            f"Найдено: {cols}. Проверь заголовок файла."
        )

    # Читаем строки
    seen = set()
    rows_to_insert: List[dict] = []
    skipped = 0

    for r in range(header_row + 1, ws.max_row + 1):
        tnved_raw = ws.cell(r, cols["tnved"]).value
        brand_raw = ws.cell(r, cols["brand"]).value
        model_raw = ws.cell(r, cols["model"]).value

        if tnved_raw is None and brand_raw is None and model_raw is None:
            continue

        tnved = str(tnved_raw).strip() if tnved_raw is not None else ""
        brand = str(brand_raw).strip().upper() if brand_raw is not None else ""
        model = str(model_raw).strip().upper() if model_raw is not None else ""

        if _is_junk_row(tnved, brand, model):
            skipped += 1
            continue

        key = (tnved, brand, model)
        if key in seen:
            skipped += 1
            continue
        seen.add(key)

        rows_to_insert.append({"tnved": tnved, "brand": brand, "model": model})

    deleted = 0
    if mode == "replace":
        deleted = db.query(CzBrandModelRef).delete(synchronize_session=False)
        db.commit()

    # upsert вручную (универсально для SQLite/Postgres)
    existing = {
        (x.tnved, x.brand, x.model): x
        for x in db.query(CzBrandModelRef).all()
    }

    loaded = 0
    for row in rows_to_insert:
        key = (row["tnved"], row["brand"], row["model"])
        if key in existing:
            obj = existing[key]
            if not obj.is_active:
                obj.is_active = True
            loaded += 1
        else:
            db.add(CzBrandModelRef(**row))
            loaded += 1

    db.commit()

    print(f"✅ Справочник загружен: {loaded} записей, пропущено {skipped}, удалено {deleted}")
    return {"loaded": loaded, "skipped": skipped, "deleted": deleted}


# ============================================================
# РЕЗОЛВЕР: tnved + brand + description → (E, V)
# ============================================================

# вспомогательные регэкспы
_IPHONE_RE = re.compile(
    r'iPhone\s+(?:\d+\s*)?'
    r'(?:Pro\s+Max|Pro|Plus|Air|Mini|Duo|e)?',
    re.IGNORECASE,
)
_GALAXY_RE = re.compile(
    r'Galaxy\s+(?:'
    r'[A-Z]\d+(?:\s*(?:Ultra|Plus|FE|Lite|5G|4G|\+))?'
    r'|Note\s*\d+(?:\s*(?:Ultra|Lite|5G))?'
    r'|Z\s+(?:Flip|Fold)\d*(?:\s*(?:FE|5G|Ultra))?'
    r'|Xcover\s*\d*(?:\s*Pro)?'
    r'|Quantum\s*\d+'
    r'|Book\s*\d+(?:\s*(?:Pro|360))?'
    r'|Tab\s+[A-Z]\d+(?:\s*[\d.]*)?(?:\s*(?:Plus|FE|Lite|Ultra|5G))?'
    r')',
    re.IGNORECASE,
)
_MACBOOK_RE = re.compile(r'MacBook\s+(Pro|Air|Neo)', re.IGNORECASE)
_IPAD_RE = re.compile(
    r'iPad\s+(?:(Pro|Air|Mini)\s*)?'
    r'(\d+(?:\.\d+)?)?',
    re.IGNORECASE,
)
_LENOVO_RE = re.compile(
    r'(IdeaPad(?:\s+Slim)?|Legion(?:\s+(?:Y\d+|5|Pro))?|ThinkPad(?:\s+X\d+)?'
    r'|ThinkBook(?:\s+\d+)?|Yoga(?:\s+Pro|\s+Tab)?|Tab(?:\s+P\d+)?|LOQ|V\d*)\b',
    re.IGNORECASE,
)


def _normalize_model(raw: Optional[str]) -> str:
    """'iPhone 17 Pro Max' → 'IPHONE 17 PRO MAX', убираем двойные пробелы."""
    if not raw:
        return ""
    s = str(raw).strip()
    s = re.sub(r'\s+', ' ', s)
    return s.upper()


def _find_exact(refs_by_key: dict, tnved: str, brand: str, model_norm: str) -> Optional[str]:
    key = (tnved, brand, model_norm)
    if key in refs_by_key:
        return refs_by_key[key]
    return None


def _find_prefix(refs_by_key: dict, tnved: str, brand: str, model_norm: str) -> Optional[str]:
    """Найти самый длинный ref-модель, который начинается с model_norm (или наоборот)."""
    best = None
    best_len = 0
    for (t, b, m), value in refs_by_key.items():
        if t != tnved or b != brand:
            continue
        if m.startswith(model_norm) or model_norm.startswith(m):
            if len(m) > best_len:
                best = value
                best_len = len(m)
    return best


def _pick_last_year(refs_by_key: dict, tnved: str, brand: str, prefix: str) -> Optional[str]:
    """
    Для iPad: взять ref с максимальным годом.
    prefix='IPAD AIR 11' → ищем 'IPAD AIR 11 (2026)'.
    """
    best = None
    best_year = -1
    for (t, b, m), value in refs_by_key.items():
        if t != tnved or b != brand:
            continue
        if not m.startswith(prefix):
            continue
        m_year = re.search(r'\((\d{4})\)', m)
        year = int(m_year.group(1)) if m_year else 0
        # если год не указан — считаем как 0, но включаем как fallback
        if year > best_year:
            best = value
            best_year = year
    return best


def resolve_brand_model(
    tnved: str,
    brand_raw: Optional[str],
    description: str,
    model_name: Optional[str],
    refs: List[CzBrandModelRef],
) -> Tuple[Optional[str], Optional[str]]:
    """
    Возвращает (tovarny_znak, brand_model_value) для колонок E и V.

    - (None, None)          — бренда нет в справочнике (обе колонки пустые)
    - (brand, None)          — бренд есть, но модель не нашли (V пусто, E = brand)
       (на самом деле по ТЗ: <BRAND> ИНАЯ МОДЕЛЬ — если модель не найдена)
    - (brand, "<BRAND> <MODEL>") — нашли точную модель
    - (brand, "<BRAND> ИНАЯ МОДЕЛЬ") — модель не найдена
    """
    brand = normalize_brand(brand_raw)
    if not brand:
        return None, None

    # Индексируем только записи этого tnved + brand
    refs_by_key = {}
    brand_exists = False
    other_model_fallback = None  # <BRAND> ИНАЯ МОДЕЛЬ

    for r in refs:
        if r.tnved != tnved:
            continue
        if r.brand != brand:
            continue
        brand_exists = True
        value = r.model  # только модель, без бренда
        refs_by_key[(r.tnved, r.brand, r.model)] = value
        if r.model.upper() == "ИНАЯ МОДЕЛЬ":
            other_model_fallback = value

    if not brand_exists:
        return None, None

    desc = description or ""

    # === Смартфоны: iPhone / Galaxy ===
    if tnved == "8517130000":
        model_candidates = []

        # 1. iPhone
        m = _IPHONE_RE.search(desc)
        if m:
            model_candidates.append(_normalize_model(m.group(0)))

        # 2. Galaxy (все семейства)
        m = _GALAXY_RE.search(desc)
        if m:
            model_candidates.append(_normalize_model(m.group(0)))

        # 3. model_name из парсера
        if model_name:
            model_candidates.append(_normalize_model(model_name))

        for cand in model_candidates:
            if not cand:
                continue
            v = _find_exact(refs_by_key, tnved, brand, cand)
            if v:
                return brand, v
            v = _find_prefix(refs_by_key, tnved, brand, cand)
            if v:
                return brand, v

        # fallback
        if other_model_fallback:
            return brand, other_model_fallback
        return brand, None

    # === Планшеты + Ноутбуки (8471300000) ===
    if tnved == "8471300000":
        # --- Apple MacBook ---
        mac = _MACBOOK_RE.search(desc)
        if mac:
            line = mac.group(1).upper()  # PRO / AIR / NEO

            if line == "NEO":
                v = _find_exact(refs_by_key, tnved, brand, "MACBOOK NEO")
                if v:
                    return brand, v
                if other_model_fallback:
                    return brand, other_model_fallback
                return brand, None

            # Pro / Air — нужен процессор M2..M5
            cpu_match = re.search(r'\bM([2-9])\b', desc)
            if cpu_match:
                cpu = f"M{cpu_match.group(1)}"
                # у Apple в справочнике опечатка: MACKBOOK AIR (с K)
                if line == "PRO":
                    candidate = f"MACBOOK PRO {cpu}"
                else:
                    candidate = f"MACKBOOK AIR {cpu}"
                v = _find_exact(refs_by_key, tnved, brand, candidate)
                if v:
                    return brand, v

            # нет процессора / нет точного совпадения — fallback
            if other_model_fallback:
                return brand, other_model_fallback
            return brand, None

        # --- Apple iPad ---
        ipad = _IPAD_RE.search(desc)
        if ipad:
            sub = (ipad.group(1) or "").upper()  # PRO / AIR / MINI / ""
            size = (ipad.group(2) or "").strip()  # 11 / 13 / 12.9 / ""

            if sub in ("PRO", "AIR"):
                if size:
                    prefix = f"IPAD {sub} {size}"
                else:
                    prefix = f"IPAD {sub}"
                v = _pick_last_year(refs_by_key, tnved, brand, prefix)
                if v:
                    return brand, v
            elif sub == "MINI":
                v = _pick_last_year(refs_by_key, tnved, brand, "IPAD MINI")
                if v:
                    return brand, v
            else:
                # обычный IPAD
                v = _pick_last_year(refs_by_key, tnved, brand, "IPAD")
                if v:
                    return brand, v

            if other_model_fallback:
                return brand, other_model_fallback
            return brand, None

        # --- Samsung Galaxy Book / Tab ---
        if brand == "SAMSUNG":
            m = _GALAXY_RE.search(desc)
            if m:
                cand = _normalize_model(m.group(0))
                v = _find_exact(refs_by_key, tnved, brand, cand)
                if v:
                    return brand, v
                v = _find_prefix(refs_by_key, tnved, brand, cand)
                if v:
                    return brand, v
            if other_model_fallback:
                return brand, other_model_fallback
            return brand, None

        # --- Lenovo ---
        if brand == "LENOVO":
            m = _LENOVO_RE.search(desc)
            if m:
                cand = _normalize_model(m.group(0))
                v = _find_exact(refs_by_key, tnved, brand, cand)
                if v:
                    return brand, v
                v = _find_prefix(refs_by_key, tnved, brand, cand)
                if v:
                    return brand, v
            if other_model_fallback:
                return brand, other_model_fallback
            return brand, None

        # --- другие бренды на 8471300000 ---
        if model_name:
            cand = _normalize_model(model_name)
            v = _find_exact(refs_by_key, tnved, brand, cand)
            if v:
                return brand, v
            v = _find_prefix(refs_by_key, tnved, brand, cand)
            if v:
                return brand, v
        if other_model_fallback:
            return brand, other_model_fallback
        return brand, None

    # === Прочие ТНВЭД (на будущее) ===
    if model_name:
        cand = _normalize_model(model_name)
        v = _find_exact(refs_by_key, tnved, brand, cand)
        if v:
            return brand, v
    if other_model_fallback:
        return brand, other_model_fallback
    return brand, None