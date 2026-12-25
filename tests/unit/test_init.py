"""Unit tests for configuration and initialization."""

import pytest
import os
import json
from pathlib import Path

from models import Settings, ElementTypes, LiftingAnchorTypes, BaseComponents


class TestConfigurationLoading:
    """Test configuration file loading."""
    
    def test_settings_load(self):
        """Test loading settings from JSON file."""
        settings = Settings.load("config/settings.json")
        assert settings.tekla_path is not None
        assert settings.content_attributes_file_path is not None
        assert "Tekla" in settings.tekla_path
        # Both settings must point at the same Tekla install, whatever its version
        assert settings.content_attributes_file_path.startswith(settings.tekla_path)

    def test_default_paths_work_from_any_folder(self, tmp_path, monkeypatch):
        """An MCP client may start the server from any folder."""
        monkeypatch.chdir(tmp_path)

        assert Settings.load().tekla_path
        assert ElementTypes.load().element_types
        assert LiftingAnchorTypes.load().lifting_anchors
        assert BaseComponents.load().base_components

    def test_element_types_load(self):
        """Test loading element types."""
        element_types = ElementTypes.load("config/element_types.json")
        assert len(element_types.element_types) > 0
        assert "beam" in element_types.element_types
        assert element_types.element_types["beam"].tekla_class == 2
    
    def test_lifting_anchors_load(self):
        """Test loading lifting anchor types."""
        anchors = LiftingAnchorTypes.load("config/lifting_anchor_types.json")
        assert len(anchors.lifting_anchors) > 0
        assert anchors.lifting_anchors[0].name is not None
        assert anchors.lifting_anchors[0].component_number is not None
    
    def test_base_components_load(self):
        """Test loading base components."""
        components = BaseComponents.load("config/base_components.json")
        assert len(components.base_components) > 0
        assert components.base_components[0].name is not None


class TestElementTypes:
    """Test element types functionality."""
    
    def test_get_class_by_type_valid(self):
        """Test getting Tekla class by element type name."""
        element_types = ElementTypes.load("config/element_types.json")
        tekla_class = element_types.get_class_by_type("beam")
        assert tekla_class == 2
    
    def test_get_class_by_type_invalid(self):
        """Test getting class for non-existent type."""
        element_types = ElementTypes.load("config/element_types.json")
        tekla_class = element_types.get_class_by_type("nonexistent")
        assert tekla_class is None
    
    def test_get_type_by_class_valid(self):
        """Test getting element type by Tekla class."""
        element_types = ElementTypes.load("config/element_types.json")
        type_name = element_types.get_type_by_class(2)
        assert type_name == "beam"
    
    def test_get_type_by_class_invalid(self):
        """Test getting type for non-existent class."""
        element_types = ElementTypes.load("config/element_types.json")
        type_name = element_types.get_type_by_class(9999)
        assert type_name is None


class TestBaseComponents:
    """Test base components functionality."""
    
    def test_get_component_by_name_valid(self):
        """Test getting component by name."""
        components = BaseComponents.load("config/base_components.json")
        component = components.get_component_by_name("Base Plate")
        assert component is not None
        assert component.name == "Base Plate"
    
    def test_get_component_by_name_case_insensitive(self):
        """Test case-insensitive component lookup."""
        components = BaseComponents.load("config/base_components.json")
        component = components.get_component_by_name("base plate")
        assert component is not None
    
    def test_get_component_by_name_invalid(self):
        """Test getting non-existent component."""
        components = BaseComponents.load("config/base_components.json")
        component = components.get_component_by_name("NonExistent")
        assert component is None


class TestErrorHandling:
    """Test error handling for configuration."""
    
    def test_missing_config_file(self):
        """Test handling of missing configuration file."""
        with pytest.raises(FileNotFoundError):
            Settings.load("nonexistent.json")
    
    def test_invalid_json(self, tmp_path):
        """Test handling of invalid JSON."""
        invalid_file = tmp_path / "invalid.json"
        invalid_file.write_text("{invalid json}")
        
        with pytest.raises(json.JSONDecodeError):
            Settings.load(str(invalid_file))
