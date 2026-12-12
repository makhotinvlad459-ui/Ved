# backend/app/models.py
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from .database import Base
from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Text, Float, UniqueConstraint, JSON


class Category(Base):
    __tablename__ = "categories"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    name_eng = Column(String(100))
    prefix_ru = Column(String(255), nullable=False)
    prefix_eng = Column(String(255))
    
    collect_serials = Column(Boolean, default=True)
    serial_source = Column(String(50), default="serial_number")
    clean_serial_prefix = Column(Boolean, default=True)
    
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())
    
    products = relationship("Product", back_populates="category")


class Color(Base):
    __tablename__ = "colors"
    
    id = Column(Integer, primary_key=True, index=True)
    eng = Column(String(50), unique=True, nullable=False)
    rus = Column(String(50), nullable=False)
    
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())
    
    products = relationship("Product", back_populates="color")


class Product(Base):
    __tablename__ = "products"
    
    id = Column(Integer, primary_key=True, index=True)
    model_number = Column(String(50), nullable=True)
    part_number = Column(String(50), unique=True, nullable=False, index=True)
    description = Column(Text)
    model_name = Column(String(255))
    weight = Column(Float, nullable=True)
    honest_code = Column(String(100), nullable=True)
    
    category_id = Column(Integer, ForeignKey("categories.id"))
    color_id = Column(Integer, ForeignKey("colors.id"))
    
    coo = Column(String(100))
    upc = Column(String(50))
    
    override_prefix_ru = Column(String(255))
    override_serial_source = Column(String(50))
    override_collect_serials = Column(Boolean)
    override_clean_serial = Column(Boolean)
    
    custom_name_ru = Column(String(500))
    
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())
    
    category = relationship("Category", back_populates="products")
    color = relationship("Color", back_populates="products")


class ProcessingSession(Base):
    __tablename__ = "processing_sessions"
    
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(36), unique=True, nullable=False, index=True)
    status = Column(String(50), default="pending")
    
    invoice_file = Column(String(255))
    manifest_file = Column(String(255))
    template_file = Column(String(255))
    
    spec_number = Column(String(50))
    spec_date = Column(DateTime)
    
    invoice_date = Column(DateTime)
    result_file = Column(String(255))
    
    total_items = Column(Integer, default=0)
    processed_items = Column(Integer, default=0)
    errors = Column(Text, default="")
    
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())


class PendingModel(Base):
    __tablename__ = "pending_models"
    
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(36), nullable=False, index=True)
    
    part_number = Column(String(50), nullable=False)
    model_number = Column(String(50))
    description = Column(Text)
    coo = Column(String(100))
    
    suggested_category_id = Column(Integer, ForeignKey("categories.id"))
    suggested_color_id = Column(Integer, ForeignKey("colors.id"))
    suggested_name_ru = Column(String(500))
    
    status = Column(String(50), default="pending")
    
    custom_name_ru = Column(String(500))
    custom_category_id = Column(Integer, ForeignKey("categories.id"))
    custom_color_id = Column(Integer, ForeignKey("colors.id"))
    
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())
    
    suggested_category = relationship("Category", foreign_keys=[suggested_category_id])
    suggested_color = relationship("Color", foreign_keys=[suggested_color_id])
    custom_category = relationship("Category", foreign_keys=[custom_category_id])
    custom_color = relationship("Color", foreign_keys=[custom_color_id])


class PendingWeight(Base):
    __tablename__ = "pending_weights"
    
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(36), nullable=False, index=True)
    
    part_number = Column(String(50), nullable=False)
    qty = Column(Integer, nullable=False)
    pallet_no = Column(String(50))
    box_no = Column(String(50))
    
    model_number = Column(String(50))
    description = Column(Text)
    category_name = Column(String(100))
    color_name = Column(String(50))
    
    suggested_weight = Column(Float)
    custom_weight = Column(Float)
    
    status = Column(String(50), default="pending")
    
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())


class Shipment(Base):
    __tablename__ = "shipments"
    
    id = Column(Integer, primary_key=True, index=True)
    shipment_number = Column(String(50), unique=True, nullable=False)
    invoice_number = Column(String(50))
    invoice_date = Column(DateTime)
    supplier = Column(String(200))
    
    status = Column(String(50), default="in_progress")
    progress = Column(Integer, default=0)
    
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())
    
    tasks = relationship("ShipmentTask", back_populates="shipment", cascade="all, delete-orphan")


class ShipmentTask(Base):
    __tablename__ = "shipment_tasks"
    
    id = Column(Integer, primary_key=True, index=True)
    shipment_id = Column(Integer, ForeignKey("shipments.id", ondelete="CASCADE"), nullable=False)
    
    task_key = Column(String(50), nullable=False)
    task_name = Column(String(200), nullable=False)
    parent_task = Column(String(50))
    
    is_done = Column(Boolean, default=False)
    comment = Column(Text)
    order_index = Column(Integer, default=0)
    
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())
    
    shipment = relationship("Shipment", back_populates="tasks")


class GtinProduct(Base):
    __tablename__ = "gtin_products"
    
    id = Column(Integer, primary_key=True, index=True)
    gtin = Column(String(14), unique=True, nullable=False, index=True)
    part_number = Column(String(50))
    model_number = Column(String(50))
    coo = Column(String(50))
    product_name = Column(String(200))
    category_name = Column(String(100))
    
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())


class PendingGtin(Base):
    __tablename__ = "pending_gtins"
    
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(36), nullable=False, index=True)
    gtin = Column(String(14), nullable=False, index=True)
    code_count = Column(Integer, default=0)
    suggested_name = Column(String(200))
    
    part_number = Column(String(50))
    model_number = Column(String(50))
    coo = Column(String(50))
    product_name = Column(String(200))
    category_name = Column(String(100))
    
    status = Column(String(50), default="pending")
    
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())


# ============================================================
# ЧЕСТНЫЙ ЗНАК — КАРТОЧКИ ТОВАРОВ (K3)
# ============================================================

class CzCardProduct(Base):
    __tablename__ = "cz_card_products"

    id = Column(Integer, primary_key=True, index=True)

    model_name = Column(String(100), unique=True, nullable=False, index=True)
    brand = Column(String(50), nullable=False)

    screen_size = Column(Float, nullable=True)
    ram_gb = Column(Integer, nullable=True)
    cpu_vendor = Column(String(50), nullable=True)
    cpu_model = Column(String(50), nullable=True)

    is_estimated = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)

    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())


class CzColorMapping(Base):
    """
    Маппинг англ. названия цвета → значение из справочника ЧЗ.
    Пример: 'Space Black' → 'ЧЕРНЫЙ'
    """
    __tablename__ = "cz_color_mappings"

    id = Column(Integer, primary_key=True, index=True)
    eng = Column(String(100), unique=True, nullable=False, index=True)   # Space Black
    cz_value = Column(String(50), nullable=False)                        # ЧЕРНЫЙ

    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())


class CzCategoryMapping(Base):
    """
    Категория ЧЗ: k3, ТНВЭД, ОКПД2, вид товара.
    Пример: Смартфоны → k3=30514, ТНВЭД=8517130000.
    """
    __tablename__ = "cz_category_mappings"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), unique=True, nullable=False)   # Смартфоны
    k3 = Column(String(20), nullable=False)                  # 30514
    tnved = Column(String(20), nullable=False)               # 8517130000
    okpd2 = Column(String(30), nullable=False)               # 26.30.22.110
    vid_tovara = Column(String(50), nullable=False)          # СМАРТФОН
    keywords = Column(String(255), nullable=False)           # iphone,samsung,galaxy

    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())

class CzBrandModelRef(Base):
    """
    Справочник «Товарный знак и модель для целей технологического сбора».
    Загружается из одного xlsx (все бренды: Apple, Samsung, Lenovo, ...).
    Поиск при генерации K3: tnved + brand + model.
    """
    __tablename__ = "cz_brand_model_refs"

    id = Column(Integer, primary_key=True, index=True)
    tnved = Column(String(20), nullable=False, index=True)    # 8517130000 / 8471300000
    brand = Column(String(100), nullable=False, index=True)   # APPLE / SAMSUNG / LENOVO
    model = Column(String(200), nullable=False, index=True)   # IPHONE 17 PRO MAX / ИНАЯ МОДЕЛЬ

    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("tnved", "brand", "model", name="uq_cz_brand_model_ref"),
    )

class AppleModel(Base):
    __tablename__ = "apple_models"
    id = Column(Integer, primary_key=True)
    name = Column(String)           # полное имя
    category = Column(String)       # "Ноутбуки", "Зарядки и кабели", ...
    family = Column(String)         # "MacBook Air 13\"", "iPhone 17", "20W USB-C Power Adapter"
    variant = Column(String)        # "M5", "17 Pro Max", "20W"
    model_numbers = Column(JSON)    # ["A3472", "A3713", ...]
    identifier = Column(String)
    released = Column(String)
    is_active = Column(Boolean, default=True)
    raw_json = Column(Text, nullable=True)

# ============================================================
# ТЕХОПИСАНИЯ ДЛЯ ТАМОЖНИ
# ============================================================

class TechSpecSession(Base):
    __tablename__ = "tech_spec_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(36), unique=True, nullable=False, index=True)
    status = Column(String(50), default="pending")

    product_name = Column(String(500), nullable=False)
    result_file = Column(String(255))
    source_url = Column(String(1000))
    image_url = Column(String(1000))
    raw_content = Column(Text)
    structured_json = Column(Text)
    errors = Column(Text, default="")

    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, onupdate=func.now())


class TechSpecCache(Base):
    """Кэш результатов Tavily, чтобы не тратить кредиты на повторные запросы."""
    __tablename__ = "tech_spec_cache"

    id = Column(Integer, primary_key=True, index=True)
    product_key = Column(String(64), unique=True, nullable=False, index=True)
    source_url = Column(String(1000))
    image_url = Column(String(1000))
    raw_content = Column(Text)
    created_at = Column(DateTime, server_default=func.now())