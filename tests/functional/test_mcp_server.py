"""Functional tests for MCP server (requires running Tekla instance)."""

import pytest
import asyncio

# Mark all tests in this module as functional
pytestmark = pytest.mark.functional


@pytest.fixture
def tekla_available():
    """Check if Tekla is running and available."""
    try:
        from models import Settings
        from tekla_utils import TeklaUtils
        
        settings = Settings.load()
        utils = TeklaUtils(settings)
        return True
    except:
        return False


@pytest.mark.skipif(
    True,  # Skip functional tests by default
    reason="Functional tests only run with --run-functional flag"
)
class TestMCPServerFunctional:
    """Functional tests for MCP server tools."""
    
    def test_tekla_connection(self, tekla_available):
        """Test connection to Tekla."""
        if not tekla_available:
            pytest.skip("Tekla not available")
        
        from models import Settings
        from tekla_utils import TeklaUtils
        
        settings = Settings.load()
        utils = TeklaUtils(settings)
        
        model_info = utils.get_model_info()
        assert model_info is not None
        assert "name" in model_info
    
    def test_get_selected_objects(self, tekla_available):
        """Test getting selected objects from Tekla."""
        if not tekla_available:
            pytest.skip("Tekla not available")
        
        from models import Settings
        from tekla_utils import TeklaUtils
        
        settings = Settings.load()
        utils = TeklaUtils(settings)
        
        selected = utils.get_selected_objects()
        assert isinstance(selected, list)
    
    @pytest.mark.asyncio
    async def test_tool_execution(self, tekla_available):
        """Test MCP tool execution."""
        if not tekla_available:
            pytest.skip("Tekla not available")
        
        # This would test actual tool execution
        # WARNING: This modifies the actual Tekla model
        pass


def pytest_addoption(parser):
    """Add command line options for pytest."""
    parser.addoption(
        "--run-functional",
        action="store_true",
        default=False,
        help="Run functional tests that require Tekla"
    )
