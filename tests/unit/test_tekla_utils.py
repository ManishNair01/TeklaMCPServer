"""Unit tests for Tekla utilities (mock-based tests)."""

import pytest
from unittest.mock import Mock, MagicMock, patch
import sys

from models import Settings, ElementFilter
from tekla_utils import TeklaUtils, TeklaConnectionError, TeklaAPIError


class TestTeklaUtilsInitialization:
    """Test TeklaUtils initialization."""
    
    @patch('tekla_utils.clr')
    @patch('tekla_utils.os.path.exists')
    def test_invalid_tekla_path(self, mock_exists, mock_clr):
        """Test handling of invalid Tekla path."""
        mock_exists.return_value = False
        
        settings = Settings(
            tekla_path="C:\\Invalid\\Path",
            content_attributes_file_path="C:\\test.lst"
        )
        
        with pytest.raises(FileNotFoundError):
            TeklaUtils(settings)
    
    @patch('tekla_utils.clr')
    @patch('tekla_utils.os.path.exists')
    def test_assembly_load_failure(self, mock_exists, mock_clr):
        """Test handling of assembly loading failure."""
        mock_exists.return_value = True
        mock_clr.AddReference.side_effect = Exception("Assembly not found")
        
        settings = Settings(
            tekla_path="C:\\Program Files\\Tekla Structures\\2023.0\\bin",
            content_attributes_file_path="C:\\test.lst"
        )
        
        with pytest.raises(TeklaConnectionError):
            TeklaUtils(settings)


class TestTeklaUtilsMocked:
    """Test TeklaUtils with mocked Tekla API."""
    
    @pytest.fixture
    def mock_tekla_utils(self):
        """Create a mocked TeklaUtils instance."""
        with patch('tekla_utils.clr'), \
             patch('tekla_utils.os.path.exists', return_value=True):
            
            settings = Settings(
                tekla_path="C:\\Program Files\\Tekla Structures\\2023.0\\bin",
                content_attributes_file_path="C:\\test.lst"
            )
            
            # Mock the initialization
            with patch.object(TeklaUtils, '_load_tekla_assemblies'), \
                 patch.object(TeklaUtils, '_initialize_model'):
                
                utils = TeklaUtils(settings)
                
                # Create mock model
                utils.model = Mock()
                utils.model.GetConnectionStatus.return_value = True
                
                # Create mock TSM module
                utils.TSM = Mock()
                
                return utils
    
    def test_get_selected_objects(self, mock_tekla_utils):
        """Test getting selected objects."""
        # Setup mock
        mock_selector = Mock()
        mock_selector.GetSelectedObjects.return_value = [Mock(), Mock()]
        mock_tekla_utils.TSM.UI.ModelObjectSelector.return_value = mock_selector
        
        # Test
        selected = mock_tekla_utils.get_selected_objects()
        assert len(selected) == 2
    
    def test_select_objects(self, mock_tekla_utils):
        """Test selecting objects."""
        # Setup mock
        mock_selector = Mock()
        mock_tekla_utils.TSM.UI.ModelObjectSelector.return_value = mock_selector
        
        # Test
        objects = [Mock(), Mock()]
        result = mock_tekla_utils.select_objects(objects)
        
        assert result is True
        mock_selector.Select.assert_called_once()
    
    def test_commit_changes(self, mock_tekla_utils):
        """Test committing changes."""
        mock_tekla_utils.model.CommitChanges.return_value = True
        
        result = mock_tekla_utils.commit_changes()
        assert result is True
        mock_tekla_utils.model.CommitChanges.assert_called_once()
    
    def test_zoom_to_selection(self, mock_tekla_utils):
        """Test zoom to selection."""
        mock_view = Mock()
        mock_tekla_utils.TSM.UI.ViewHandler.return_value = mock_view
        
        result = mock_tekla_utils.zoom_to_selection()
        assert result is True
        mock_view.ZoomToSelected.assert_called_once()
    
    def test_show_only_selected(self, mock_tekla_utils):
        """Test show only selected."""
        mock_view = Mock()
        mock_tekla_utils.TSM.UI.ViewHandler.return_value = mock_view
        
        result = mock_tekla_utils.show_only_selected()
        assert result is True
        mock_view.ShowOnlySelected.assert_called_once()


class TestErrorHandling:
    """Test error handling in TeklaUtils."""
    
    @pytest.fixture
    def mock_tekla_utils(self):
        """Create a mocked TeklaUtils instance."""
        with patch('tekla_utils.clr'), \
             patch('tekla_utils.os.path.exists', return_value=True):
            
            settings = Settings(
                tekla_path="C:\\Program Files\\Tekla Structures\\2023.0\\bin",
                content_attributes_file_path="C:\\test.lst"
            )
            
            with patch.object(TeklaUtils, '_load_tekla_assemblies'), \
                 patch.object(TeklaUtils, '_initialize_model'):
                
                utils = TeklaUtils(settings)
                utils.model = Mock()
                utils.TSM = Mock()
                return utils
    
    def test_api_error_handling(self, mock_tekla_utils):
        """Test handling of Tekla API errors."""
        mock_tekla_utils.model.CommitChanges.side_effect = Exception("API Error")
        
        with pytest.raises(TeklaAPIError):
            mock_tekla_utils.commit_changes()
    
    def test_get_selected_objects_error(self, mock_tekla_utils):
        """Test error handling in get_selected_objects."""
        mock_selector = Mock()
        mock_selector.GetSelectedObjects.side_effect = Exception("Selection error")
        mock_tekla_utils.TSM.UI.ModelObjectSelector.return_value = mock_selector
        
        with pytest.raises(TeklaAPIError):
            mock_tekla_utils.get_selected_objects()
