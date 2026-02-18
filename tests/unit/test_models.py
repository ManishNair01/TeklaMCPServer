"""Unit tests for data models."""

import pytest
from pydantic import ValidationError

from models import (
    ElementFilter, 
    ElementProperties, 
    ComponentAttributes,
    LiftingAnchor,
    BaseComponent,
    ElementType
)


class TestElementFilter:
    """Test ElementFilter model."""
    
    def test_create_empty_filter(self):
        """Test creating filter with no criteria."""
        filter_obj = ElementFilter()
        assert filter_obj.element_type is None
        assert filter_obj.name is None
        assert filter_obj.profile is None
    
    def test_create_filter_with_criteria(self):
        """Test creating filter with criteria."""
        filter_obj = ElementFilter(
            element_type="beam",
            profile="IPE300",
            material="S355"
        )
        assert filter_obj.element_type == "beam"
        assert filter_obj.profile == "IPE300"
        assert filter_obj.material == "S355"
    
    def test_filter_phase_integer(self):
        """Test phase must be integer."""
        filter_obj = ElementFilter(phase=1)
        assert filter_obj.phase == 1


class TestElementProperties:
    """Test ElementProperties model."""
    
    def test_create_properties_minimal(self):
        """Test creating properties with only required fields."""
        props = ElementProperties(guid="test-guid-123")
        assert props.guid == "test-guid-123"
        assert props.name is None
    
    def test_create_properties_full(self):
        """Test creating properties with all fields."""
        props = ElementProperties(
            guid="test-guid-123",
            name="B1",
            profile="IPE300",
            material="S355",
            finish="Painted",
            tekla_class=2,
            position="A1",
            weight=150.5
        )
        assert props.guid == "test-guid-123"
        assert props.name == "B1"
        assert props.weight == 150.5
    
    def test_custom_properties(self):
        """Test custom properties dictionary."""
        props = ElementProperties(
            guid="test-guid",
            custom_properties={"custom1": "value1", "custom2": 123}
        )
        assert props.custom_properties["custom1"] == "value1"
        assert props.custom_properties["custom2"] == 123


class TestComponentAttributes:
    """Test ComponentAttributes model."""
    
    def test_create_component_minimal(self):
        """Test creating component with minimal fields."""
        comp = ComponentAttributes(component_name="Test Component")
        assert comp.component_name == "Test Component"
        assert comp.component_number is None
        assert comp.keep_existing is False
    
    def test_create_component_full(self):
        """Test creating component with all fields."""
        comp = ComponentAttributes(
            component_name="Test Component",
            component_number="1234",
            custom_attributes={"P1": "value1"},
            keep_existing=True
        )
        assert comp.component_name == "Test Component"
        assert comp.component_number == "1234"
        assert comp.keep_existing is True
        assert comp.custom_attributes["P1"] == "value1"


class TestLiftingAnchor:
    """Test LiftingAnchor model."""
    
    def test_create_anchor(self):
        """Test creating lifting anchor."""
        anchor = LiftingAnchor(
            name="Anchor Type 1",
            component_number="5678",
            attributes={"P1": "10", "P2": "20"}
        )
        assert anchor.name == "Anchor Type 1"
        assert anchor.component_number == "5678"
        assert anchor.attributes["P1"] == "10"


class TestBaseComponent:
    """Test BaseComponent model."""
    
    def test_create_base_component(self):
        """Test creating base component."""
        comp = BaseComponent(
            name="Base Plate",
            component_number="1001"
        )
        assert comp.name == "Base Plate"
        assert comp.component_number == "1001"


class TestElementType:
    """Test ElementType model."""
    
    def test_create_element_type(self):
        """Test creating element type."""
        elem_type = ElementType(
            tekla_class=2,
            description="Beam elements"
        )
        assert elem_type.tekla_class == 2
        assert elem_type.description == "Beam elements"
    
    def test_invalid_class_type(self):
        """Test that tekla_class must be integer."""
        with pytest.raises(ValidationError):
            ElementType(tekla_class="invalid", description="Test")


class TestModelValidation:
    """Test Pydantic validation."""
    
    def test_missing_required_field(self):
        """Test validation error for missing required field."""
        with pytest.raises(ValidationError):
            ElementProperties()  # Missing required 'guid'
    
    def test_invalid_type(self):
        """Test validation error for wrong type."""
        with pytest.raises(ValidationError):
            ElementFilter(phase="not a number")
