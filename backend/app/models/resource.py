"""资源缓存表 ORM 模型：按类型分表，共用字段经 ResourceMixin 声明。"""

from sqlalchemy import Column, Integer, String, Text
from sqlalchemy.orm import declarative_mixin, declared_attr

from app.db.session import Base


@declarative_mixin
class ResourceMixin:
    """五类资源表共有的列：ID、目录名、状态位与原始 YAML。"""

    __abstract__ = True

    id = Column(Integer, primary_key=True)
    model_folder = Column(String, nullable=False, index=True)
    preview_image = Column(String, nullable=True)
    debug_status = Column(String, nullable=True)
    added_status = Column(String, nullable=True)
    tags = Column(Text, nullable=True)
    raw_yaml = Column(Text, nullable=False)

    @declared_attr.directive
    def __tablename__(cls: type) -> str:  # noqa: N805
        """表名 = 类名小写复数（mounts / pets / npcs / costumes / items）。"""
        return cls.__name__.lower() + "s"


class Mount(Base, ResourceMixin):
    """坐骑缓存表。"""

    mount_type = Column(String, nullable=True)
    star_rating = Column(String, nullable=True)
    subtype = Column(String, nullable=True)


class Pet(Base, ResourceMixin):
    """小宠物缓存表。"""

    rarity = Column(String, nullable=True)
    pet_type = Column(String, nullable=True)
    subtype = Column(String, nullable=True)


class Npc(Base, ResourceMixin):
    """NPC 缓存表。"""

    rarity = Column(String, nullable=True)
    npc_type = Column(String, nullable=True)
    subtype = Column(String, nullable=True)


class Costume(Base, ResourceMixin):
    """变装缓存表；原生 display 款没有模型目录，model_folder 可空。"""

    model_folder = Column(String, nullable=True, index=True)
    costume_type = Column(String, nullable=True)


class Item(Base, ResourceMixin):
    """物品缓存表；物品没有模型目录，model_folder 恒为空。"""

    model_folder = Column(String, nullable=True, index=True)
    item_type = Column(String, nullable=True)
