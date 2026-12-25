"""Data models for Tekla MCP Server."""

from typing import Optional, Dict, Any, List
from pydantic import BaseModel, ConfigDict, Field
import json
import os


# Found from this file, so the server can be started from any folder.
CONFIG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config")


class Settings(BaseModel):
    """Application settings loaded from config/settings.json."""
    tekla_path: str
    content_attributes_file_path: str

    @classmethod
    def load(cls, config_path: str = os.path.join(CONFIG_DIR, "settings.json")) -> "Settings":
        """Load settings from JSON file."""
        with open(config_path, "r") as f:
            data = json.load(f)
        return cls(**data)


class LiftingAnchor(BaseModel):
    """Lifting anchor component definition."""
    name: str
    component_number: str
    attributes: Dict[str, Any] = Field(default_factory=dict)


class LiftingAnchorTypes(BaseModel):
    """Collection of lifting anchor types."""
    lifting_anchors: List[LiftingAnchor]

    @classmethod
    def load(cls, config_path: str = os.path.join(CONFIG_DIR, "lifting_anchor_types.json")) -> "LiftingAnchorTypes":
        """Load lifting anchor types from JSON file."""
        with open(config_path, "r") as f:
            data = json.load(f)
        return cls(**data)


class ElementType(BaseModel):
    """Tekla element type definition."""
    tekla_class: int
    description: str


class ElementTypes(BaseModel):
    """Collection of element types."""
    element_types: Dict[str, ElementType]

    @classmethod
    def load(cls, config_path: str = os.path.join(CONFIG_DIR, "element_types.json")) -> "ElementTypes":
        """Load element types from JSON file."""
        with open(config_path, "r") as f:
            data = json.load(f)
        return cls(**data)

    def get_class_by_type(self, type_name: str) -> Optional[int]:
        """Get Tekla class number by element type name."""
        elem_type = self.element_types.get(type_name)
        return elem_type.tekla_class if elem_type else None

    def get_type_by_class(self, tekla_class: int) -> Optional[str]:
        """Get element type name by Tekla class number."""
        for name, elem_type in self.element_types.items():
            if elem_type.tekla_class == tekla_class:
                return name
        return None


class BaseComponent(BaseModel):
    """Base component definition."""
    name: str
    component_number: str


class BaseComponents(BaseModel):
    """Collection of base components."""
    base_components: List[BaseComponent]

    @classmethod
    def load(cls, config_path: str = os.path.join(CONFIG_DIR, "base_components.json")) -> "BaseComponents":
        """Load base components from JSON file."""
        with open(config_path, "r") as f:
            data = json.load(f)
        return cls(**data)

    def get_component_by_name(self, name: str) -> Optional[BaseComponent]:
        """Get base component by name."""
        for component in self.base_components:
            if component.name.lower() == name.lower():
                return component
        return None


class ElementFilter(BaseModel):
    """Filter criteria for selecting Tekla elements."""
    # A misspelled criterion must fail, not be dropped and widen the selection.
    model_config = ConfigDict(extra="forbid")

    element_type: Optional[str] = None
    name: Optional[str] = None
    profile: Optional[str] = None
    material: Optional[str] = None
    finish: Optional[str] = None
    phase: Optional[int] = None


class ElementProperties(BaseModel):
    """Properties of a Tekla element."""
    guid: str
    name: Optional[str] = None
    profile: Optional[str] = None
    material: Optional[str] = None
    finish: Optional[str] = None
    tekla_class: Optional[int] = None
    position: Optional[str] = None
    weight: Optional[float] = None
    custom_properties: Dict[str, Any] = Field(default_factory=dict)


class ComponentAttributes(BaseModel):
    """Component attributes for insertion."""
    component_name: str
    component_number: Optional[str] = None
    custom_attributes: Dict[str, Any] = Field(default_factory=dict)
    keep_existing: bool = False
