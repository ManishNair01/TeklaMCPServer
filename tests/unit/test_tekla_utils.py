"""Unit tests for Tekla utilities (mock-based tests)."""

import pytest
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock, patch
import sys

from pydantic import ValidationError

from models import Settings, ElementFilter
from tekla_utils import TeklaUtils, TeklaConnectionError, TeklaAPIError, ArrayList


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
    

class FakePart:
    """Stands in for Tekla.Structures.Model.Part."""

    def __init__(self, name="BEAM", profile="IPE300", material="S355JR",
                 finish="", tekla_class="2", phase=1):
        self.Name = name
        self.Profile = SimpleNamespace(ProfileString=profile)
        self.Material = SimpleNamespace(MaterialString=material)
        self.Finish = finish
        self.Class = tekla_class  # a string in the Tekla API
        self.phase = phase

    def GetPhase(self, phase):
        return True, SimpleNamespace(PhaseNumber=self.phase)


BEAM = FakePart()
COLUMN = FakePart(name="COLUMN", profile="HEA200", material="S235JR",
                  finish="PAINT", tekla_class="3", phase=2)
NOT_A_PART = SimpleNamespace(Name="BEAM", Class="2")
BEAM_GUID = "0f8fad5b-d9cb-469f-a165-70867728950e"
UNKNOWN_GUID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"


@pytest.fixture
def selection_utils():
    """TeklaUtils over a two-part model that records what gets selected."""
    with patch.object(TeklaUtils, '_load_tekla_assemblies'), \
         patch.object(TeklaUtils, '_initialize_model'):
        utils = TeklaUtils(Settings(tekla_path="unused",
                                    content_attributes_file_path="unused"))
    utils.selector = Mock()
    utils.TSM = SimpleNamespace(
        Part=FakePart,
        UI=SimpleNamespace(ModelObjectSelector=lambda: utils.selector))
    utils.TS = SimpleNamespace(Identifier=lambda guid: guid.ToString())
    utils.model = Mock()
    utils.model.GetModelObjectSelector.return_value.GetAllObjects.return_value = [
        BEAM, COLUMN, NOT_A_PART]
    utils.model.SelectModelObject.side_effect = {BEAM_GUID: BEAM}.get
    return utils


def selected_in_tekla(utils):
    """The objects in the .NET ArrayList handed to Tekla."""
    items = utils.selector.Select.call_args.args[0]
    assert isinstance(items, ArrayList)
    return list(items)


class TestSelectByFilter:
    """Filtered selection picks matching parts only."""

    @pytest.mark.parametrize("criteria, expected", [
        ({"profile": "IPE300"}, BEAM),
        ({"profile": "hea200"}, COLUMN),
        ({"material": "S235JR"}, COLUMN),
        ({"name": "BEAM"}, BEAM),
        ({"finish": "paint"}, COLUMN),
        ({"element_type": "column"}, COLUMN),
        ({"phase": 2}, COLUMN),
    ])
    def test_each_criterion(self, selection_utils, criteria, expected):
        assert selection_utils.select_by_filter(ElementFilter(**criteria)) == 1
        assert selected_in_tekla(selection_utils) == [expected]

    def test_all_criteria_must_match(self, selection_utils):
        mixed = ElementFilter(profile="IPE300", material="S235JR")
        assert selection_utils.select_by_filter(mixed) == 0
        selection_utils.selector.Select.assert_not_called()

    @pytest.mark.parametrize("criteria", [{}, {"element_type": "girder"}])
    def test_refuses_an_unusable_filter(self, selection_utils, criteria):
        with pytest.raises(ValueError):
            selection_utils.select_by_filter(ElementFilter(**criteria))
        selection_utils.selector.Select.assert_not_called()

    def test_refuses_a_misspelled_criterion(self):
        with pytest.raises(ValidationError):
            ElementFilter(profile="IPE300", materail="S355JR")


class TestSelectByGuid:
    """Selection by GUID."""

    def test_selects_the_objects_that_exist(self, selection_utils):
        assert selection_utils.select_by_guid([BEAM_GUID, UNKNOWN_GUID]) == 1
        assert selected_in_tekla(selection_utils) == [BEAM]

    def test_bad_guid_selects_nothing(self, selection_utils):
        with pytest.raises(ValueError, match="not-a-guid"):
            selection_utils.select_by_guid([BEAM_GUID, "not-a-guid"])
        selection_utils.selector.Select.assert_not_called()

    def test_selection_tekla_rejects_is_an_error(self, selection_utils):
        selection_utils.selector.Select.return_value = False
        with pytest.raises(TeklaAPIError):
            selection_utils.select_by_guid([BEAM_GUID])


class TestElementProperties:
    """Properties read from a part."""

    def test_weight_comes_from_the_report_property(self, selection_utils):
        part = FakePart()
        part.Identifier = SimpleNamespace(GUID=SimpleNamespace(ToString=lambda: BEAM_GUID))
        part.GetReportProperty = lambda name, default: (name == "WEIGHT", 276.006)

        assert selection_utils.get_element_properties(part).weight == 276.01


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


class TestZoomToSelection:
    """Test zooming model views to the selected parts."""

    class Part:
        def __init__(self, low, high):
            self.solid = SimpleNamespace(
                MinimumPoint=SimpleNamespace(**dict(zip("XYZ", low))),
                MaximumPoint=SimpleNamespace(**dict(zip("XYZ", high))),
            )

        def GetSolid(self):
            return self.solid

    @staticmethod
    def views(*items):
        queue = list(items)
        enumerator = SimpleNamespace(Current=None)

        def move_next():
            if not queue:
                return False
            enumerator.Current = queue.pop(0)
            return True

        enumerator.MoveNext = move_next
        return enumerator

    @pytest.fixture
    def utils(self):
        with patch.object(TeklaUtils, '_load_tekla_assemblies'), \
             patch.object(TeklaUtils, '_initialize_model'):
            utils = TeklaUtils(Mock())
        utils.TSM = Mock()
        utils.TSM.Part = self.Part
        utils.TSG = Mock()
        utils.TSG.Point.side_effect = lambda x, y, z: (x, y, z)
        utils.TSG.AABB.side_effect = lambda low, high: (low, high)
        utils.get_selected_objects = Mock(return_value=[
            self.Part((0, 0, 0), (1000, 100, 300)),
            self.Part((-200, 50, 100), (500, 400, 200)),
        ])
        return utils

    def test_box_encloses_all_parts_in_visible_views(self, utils):
        handler = utils.TSM.UI.ViewHandler
        handler.GetSelectedViews.return_value = self.views()
        handler.GetVisibleViews.return_value = self.views("3d")
        handler.ZoomToBoundingBox.return_value = True

        assert utils.zoom_to_selection(margin=100) == 1
        handler.ZoomToBoundingBox.assert_called_once_with(
            "3d", ((-300, -100, -100), (1100, 500, 400)))

    def test_selected_views_take_priority(self, utils):
        handler = utils.TSM.UI.ViewHandler
        handler.GetSelectedViews.return_value = self.views("plan")
        handler.ZoomToBoundingBox.return_value = True

        assert utils.zoom_to_selection() == 1
        handler.GetVisibleViews.assert_not_called()

    def test_nothing_selected(self, utils):
        utils.get_selected_objects.return_value = []

        with pytest.raises(ValueError):
            utils.zoom_to_selection()
        utils.TSM.UI.ViewHandler.ZoomToBoundingBox.assert_not_called()

    def test_no_open_view(self, utils):
        handler = utils.TSM.UI.ViewHandler
        handler.GetSelectedViews.return_value = self.views()
        handler.GetVisibleViews.return_value = self.views()

        with pytest.raises(TeklaAPIError, match="No model view"):
            utils.zoom_to_selection()
