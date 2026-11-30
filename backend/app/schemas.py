# backend/app/schemas.py
from pydantic import BaseModel
from datetime import datetime
from typing import Optional, List, Dict, Any


# === Category ===
class CategoryBase(BaseModel):
    name: str
    name_eng: Optional[str] = None
    prefix_ru: Optional[str] = ""
    prefix_eng: Optional[str] = None
    collect_serials: bool = True
    serial_source: str = "serial_number"
    clean_serial_prefix: bool = True


class CategoryCreate(CategoryBase):
    pass


class CategoryUpdate(BaseModel):
    name: Optional[str] = None
    name_eng: Optional[str] = None
    prefix_ru: Optional[str] = None
    prefix_eng: Optional[str] = None
    collect_serials: Optional[bool] = None
    serial_source: Optional[str] = None
    clean_serial_prefix: Optional[bool] = None
    is_active: Optional[bool] = None


class CategoryResponse(CategoryBase):
    id: int
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    serial_source: Optional[str] = None
    class Config:
        from_attributes = True


# === Color ===
class ColorBase(BaseModel):
    eng: str
    rus: str


class ColorCreate(ColorBase):
    pass


class ColorUpdate(BaseModel):
    eng: Optional[str] = None
    rus: Optional[str] = None
    is_active: Optional[bool] = None


class ColorResponse(ColorBase):
    id: int
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True


# === Product ===
class ProductBase(BaseModel):
    model_number: str
    part_number: str
    description: Optional[str] = None
    model_name: Optional[str] = None
    category_id: Optional[int] = None
    color_id: Optional[int] = None
    coo: Optional[str] = None
    upc: Optional[str] = None
    override_prefix_ru: Optional[str] = None
    override_serial_source: Optional[str] = None
    override_collect_serials: Optional[bool] = None
    override_clean_serial: Optional[bool] = None
    weight: Optional[float] = None
    honest_code: Optional[str] = None


class ProductCreate(ProductBase):
    pass


class ProductUpdate(BaseModel):
    model_number: Optional[str] = None
    part_number: Optional[str] = None
    description: Optional[str] = None
    model_name: Optional[str] = None
    category_id: Optional[int] = None
    color_id: Optional[int] = None
    coo: Optional[str] = None
    upc: Optional[str] = None
    override_prefix_ru: Optional[str] = None
    override_serial_source: Optional[str] = None
    override_collect_serials: Optional[bool] = None
    override_clean_serial: Optional[bool] = None
    is_active: Optional[bool] = None
    weight: Optional[float] = None
    honest_code: Optional[str] = None


class ProductResponse(ProductBase):
    id: int
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    category: Optional[CategoryResponse] = None
    color: Optional[ColorResponse] = None
    
    class Config:
        from_attributes = True


# === Processing Session ===
class ProcessingSessionResponse(BaseModel):
    session_id: str
    status: str
    spec_number: Optional[str] = None
    spec_date: Optional[datetime] = None
    invoice_date: Optional[datetime] = None
    total_items: int = 0
    processed_items: int = 0
    errors: Optional[str] = None
    result_file: Optional[str] = None
    created_at: datetime
    
    class Config:
        from_attributes = True


class PendingModelBase(BaseModel):
    part_number: str
    model_number: Optional[str] = None
    description: Optional[str] = None
    coo: Optional[str] = None
    suggested_category_id: Optional[int] = None
    suggested_color_id: Optional[int] = None
    suggested_name_ru: Optional[str] = None


class PendingModelResponse(PendingModelBase):
    id: int
    session_id: str
    status: str
    custom_name_ru: Optional[str] = None
    custom_category_id: Optional[int] = None
    custom_color_id: Optional[int] = None
    created_at: datetime
    
    class Config:
        from_attributes = True


class PendingModelApprove(BaseModel):
    custom_name_ru: Optional[str] = None
    custom_category_id: Optional[int] = None
    custom_color_id: Optional[int] = None


class PendingWeightBase(BaseModel):
    part_number: str
    qty: int
    pallet_no: Optional[str] = None
    box_no: Optional[str] = None
    model_number: Optional[str] = None
    description: Optional[str] = None
    category_name: Optional[str] = None
    color_name: Optional[str] = None
    suggested_weight: Optional[float] = None


class PendingWeightResponse(PendingWeightBase):
    id: int
    session_id: str
    status: str
    custom_weight: Optional[float] = None
    created_at: datetime
    
    class Config:
        from_attributes = True


class PendingWeightApprove(BaseModel):
    custom_weight: float


# ============================================================
# ПОСТАВКИ (SHIPMENTS)
# ============================================================

class ShipmentBase(BaseModel):
    shipment_number: str
    invoice_number: Optional[str] = None
    invoice_date: Optional[datetime] = None
    supplier: Optional[str] = None


class ShipmentCreate(ShipmentBase):
    pass


class ShipmentUpdate(BaseModel):
    shipment_number: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[datetime] = None
    supplier: Optional[str] = None
    status: Optional[str] = None


class ShipmentResponse(ShipmentBase):
    id: int
    status: str
    progress: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True


class ShipmentTaskBase(BaseModel):
    task_key: str
    task_name: str
    parent_task: Optional[str] = None
    is_done: bool = False
    comment: Optional[str] = None
    order_index: int = 0


class ShipmentTaskCreate(ShipmentTaskBase):
    shipment_id: int


class ShipmentTaskUpdate(BaseModel):
    is_done: Optional[bool] = None
    comment: Optional[str] = None


class ShipmentTaskResponse(ShipmentTaskBase):
    id: int
    shipment_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True


ShipmentResponse.model_rebuild()


# ============================================================
# ЧЕСТНЫЙ ЗНАК (GTIN)
# ============================================================

class GtinProductBase(BaseModel):
    gtin: str
    part_number: Optional[str] = None
    model_number: Optional[str] = None
    coo: Optional[str] = None
    product_name: Optional[str] = None
    category_name: Optional[str] = None


class GtinProductCreate(GtinProductBase):
    pass


class GtinProductUpdate(BaseModel):
    part_number: Optional[str] = None
    model_number: Optional[str] = None
    coo: Optional[str] = None
    product_name: Optional[str] = None
    category_name: Optional[str] = None
    is_active: Optional[bool] = None


class GtinProductResponse(GtinProductBase):
    id: int
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True


class PendingGtinBase(BaseModel):
    gtin: str
    code_count: int
    suggested_name: Optional[str] = None


class PendingGtinResponse(PendingGtinBase):
    id: int
    session_id: str
    status: str
    part_number: Optional[str] = None
    model_number: Optional[str] = None
    coo: Optional[str] = None
    product_name: Optional[str] = None
    category_name: Optional[str] = None
    created_at: datetime
    
    class Config:
        from_attributes = True


class PendingGtinApprove(BaseModel):
    part_number: str
    model_number: str
    coo: str
    product_name: str
    category_name: Optional[str] = None


# ============================================================
# ЧЕСТНЫЙ ЗНАК — КАРТОЧКИ ТОВАРОВ (K3)
# ============================================================

# === CzCardProduct ===
class CzCardProductBase(BaseModel):
    model_config = {"protected_namespaces": ()}

    model_name: str
    brand: str
    screen_size: Optional[float] = None
    ram_gb: Optional[int] = None
    cpu_vendor: Optional[str] = None
    cpu_model: Optional[str] = None
    is_estimated: bool = False


class CzCardProductCreate(CzCardProductBase):
    pass


class CzCardProductUpdate(BaseModel):
    model_config = {"protected_namespaces": ()}

    model_name: Optional[str] = None
    brand: Optional[str] = None
    screen_size: Optional[float] = None
    ram_gb: Optional[int] = None
    cpu_vendor: Optional[str] = None
    cpu_model: Optional[str] = None
    is_estimated: Optional[bool] = None
    is_active: Optional[bool] = None


class CzCardProductResponse(CzCardProductBase):
    id: int
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# === CzColorMapping ===
class CzColorMappingBase(BaseModel):
    eng: str
    cz_value: str


class CzColorMappingCreate(CzColorMappingBase):
    pass


class CzColorMappingUpdate(BaseModel):
    eng: Optional[str] = None
    cz_value: Optional[str] = None
    is_active: Optional[bool] = None


class CzColorMappingResponse(CzColorMappingBase):
    id: int
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# === CzCategoryMapping ===
class CzCategoryMappingBase(BaseModel):
    name: str
    k3: str
    tnved: str
    okpd2: str
    vid_tovara: str
    keywords: str


class CzCategoryMappingCreate(CzCategoryMappingBase):
    pass


class CzCategoryMappingUpdate(BaseModel):
    name: Optional[str] = None
    k3: Optional[str] = None
    tnved: Optional[str] = None
    okpd2: Optional[str] = None
    vid_tovara: Optional[str] = None
    keywords: Optional[str] = None
    is_active: Optional[bool] = None


class CzCategoryMappingResponse(CzCategoryMappingBase):
    id: int
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ============================================================
# ЧЕСТНЫЙ ЗНАК — ПАРСИНГ ИНВОЙСА
# ============================================================

class CzParsedItem(BaseModel):
    model_config = {"protected_namespaces": ()}

    num: Optional[int] = None
    part_number: str
    model_number: Optional[str] = None
    description: str
    brand: Optional[str] = None
    category: Optional[str] = None
    qty: int = 0
    coo: Optional[str] = None
    upc: Optional[str] = None
    gtin: str

    screen_size: Optional[float] = None
    ram_gb: Optional[int] = None
    rom_gb: Optional[int] = None
    cpu_vendor: Optional[str] = None
    cpu_model: Optional[str] = None


class CzParseResponse(BaseModel):
    session_id: str
    total: int
    items: List[CzParsedItem]


class CzGenerateRequest(BaseModel):
    session_id: str
    part_numbers: List[str]


class CzGenerateResponse(BaseModel):
    session_id: str
    status: str
    files: dict
    zip_name: str

# ============================================================
# AI-АССИСТЕНТ
# ============================================================

class AICommandRequest(BaseModel):
    text: str
    history: Optional[List[Dict[str, Any]]] = None 


class AICommandResponse(BaseModel):
    type: str  # "answer" | "confirmation" | "error"
    text: Optional[str] = None
    action_id: Optional[str] = None
    preview: Optional[dict] = None
    tools_used: Optional[List[str]] = None


class AIConfirmRequest(BaseModel):
    action_id: str
    approved: bool = True


class AIConfirmResponse(BaseModel):
    type: str  # "result" | "cancelled" | "error"
    text: Optional[str] = None
    result: Optional[dict] = None    

# ============================================================
# ЧЕСТНЫЙ ЗНАК — СПРАВОЧНИК «ТОВАРНЫЙ ЗНАК И МОДЕЛЬ»
# ============================================================

class CzBrandModelRefBase(BaseModel):
    tnved: str
    brand: str
    model: str


class CzBrandModelRefCreate(CzBrandModelRefBase):
    pass


class CzBrandModelRefUpdate(BaseModel):
    tnved: Optional[str] = None
    brand: Optional[str] = None
    model: Optional[str] = None
    is_active: Optional[bool] = None


class CzBrandModelRefResponse(CzBrandModelRefBase):
    id: int
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class CzBrandModelRefUploadResponse(BaseModel):
    loaded: int
    skipped: int
    deleted: int
    mode: str


class CzBrandModelRefStats(BaseModel):
    total: int
    by_tnved: Dict[str, int]
    by_brand: Dict[str, int]    