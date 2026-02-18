# Tekla MCP Server - Project Structure

```
TeklaMCPServer/
│
├── config/                           # Configuration files
│   ├── settings.json                 # Main settings (Tekla paths) - CONFIGURED FOR TEKLA 2023
│   ├── settings.sample.json          # Sample settings template
│   ├── element_types.json            # Tekla element class definitions
│   ├── element_types.sample.json     # Sample element types
│   ├── base_components.json          # Base component catalog
│   ├── base_components.sample.json   # Sample components
│   ├── lifting_anchor_types.json     # Lifting anchor definitions
│   └── lifting_anchor_types.sample.json  # Sample lifting anchors
│
├── tests/                            # Test suite
│   ├── conftest.py                   # Pytest configuration
│   ├── unit/                         # Unit tests (no Tekla required)
│   │   ├── __init__.py
│   │   ├── test_init.py              # Configuration loading tests
│   │   ├── test_models.py            # Data model tests
│   │   └── test_tekla_utils.py       # Tekla utilities tests (mocked)
│   └── functional/                   # Functional tests (require Tekla)
│       ├── __init__.py
│       └── test_mcp_server.py        # End-to-end integration tests
│
├── mcp_server.py                     # Main MCP server implementation
├── models.py                         # Pydantic data models
├── tekla_utils.py                    # Tekla API wrapper utilities
├── __init__.py                       # Package initialization
│
├── requirements.txt                  # Python dependencies
├── README.md                         # Main documentation
├── SETUP_GUIDE.md                    # Detailed setup instructions
├── LICENSE                           # GPLv3 license
└── .gitignore                        # Git ignore rules

```

## Quick Start

1. **Install dependencies:**
   ```powershell
   uv pip install -r requirements.txt
   ```

2. **Configure for Tekla 2023:**
   - Config files are already set up for Tekla 2023
   - Adjust paths in `config/settings.json` if needed

3. **Test the server:**
   ```powershell
   # With Tekla 2023 running and a model open:
   python mcp_server.py
   ```

4. **Run tests:**
   ```powershell
   uv run pytest tests/unit/
   ```

## Key Files

- **[mcp_server.py](mcp_server.py)**: Main server with all 14 MCP tools
- **[tekla_utils.py](tekla_utils.py)**: Tekla API wrapper using pythonnet
- **[models.py](models.py)**: Type-safe data structures
- **[README.md](README.md)**: Complete documentation
- **[SETUP_GUIDE.md](SETUP_GUIDE.md)**: Step-by-step setup instructions

## Configuration Overview

All configuration files are pre-configured for **Tekla Structures 2023**:

- **Tekla path**: `C:\Program Files\Tekla Structures\2023.0\bin`
- **Element classes**: Standard Tekla classes (beam=2, column=3, slab=8)
- **Components**: Sample component catalog (customize for your needs)

## Next Steps

1. Review [SETUP_GUIDE.md](SETUP_GUIDE.md) for detailed installation
2. Customize `config/*.json` files for your project
3. Configure your MCP client (Claude Desktop, DeepChat, etc.)
4. Start using natural language commands with Tekla!

## Documentation

- **[README.md](README.md)** - Features, architecture, usage examples
- **[SETUP_GUIDE.md](SETUP_GUIDE.md)** - Installation and configuration
- **[LICENSE](LICENSE)** - GPLv3 license terms

## Support

- Check test files for usage examples
- Review Tekla API documentation
- Ensure Tekla 2023 compatibility
