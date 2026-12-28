# Tekla MCP Server

> **Original creator:** this project was created by [YuriyKirillov](https://github.com/YuriyKirillov). The original repository is [YuriyKirillov/TeklaMCPServer](https://github.com/YuriyKirillov/TeklaMCPServer).
>
> This is a copy of that work, shared under the same [GPLv3 license](LICENSE). Changes in this copy (25 December 2026):
>
> - Added this credit notice.
> - `select_elements_by_filter` now applies its criteria to parts. Before, every object in the model matched. Empty filters and unknown criteria are refused.
> - `select_elements_by_guid` no longer fails on every call.
> - Selections are now passed to Tekla as the .NET `ArrayList` it expects, instead of a Python list.
> - The server can be started from any folder, and `mcp` is held below 2.0, which the server does not support.
> - Tools that did nothing used to report success. All of the listed tools are now built.
> - Added Tekla Structures 2026 support, and fixed the model name and part weight.
> - `zoom_to_selection` now works.
> - Added `create_connection`, `export_to_csv`, `export_to_xlsx`, `export_to_step`, `export_to_ifc` and `generate_reports`.
>
> Selection by filter and GUID, element properties, setting attributes, adding and removing components and zoom were checked against Tekla Structures 2026 (Education).

This server facilitates interaction with Tekla Structures, helping users speed up modeling processes. It acts as a bridge between users and Tekla, enabling automated workflows and improving efficiency.

## 📌 What is MCP?

MCP stands for **Model Context Protocol**, a communication protocol introduced by Anthropic to enable more efficient and secure interactions between large language models and other systems.

Tekla MCP Server uses AI-powered natural language processing to make interactions more human-readable, allowing you to work with Tekla Structures using plain text commands.

## 🚀 Features

### Tools Available

| Tool | Description |
|------|-------------|
| `create_steel_members` | Create beams, columns and a grid from a list, such as one read from a drawing |
| `create_plates` | Create contour plates and concrete slabs from a list of outlines |
| `modify_elements` | Change profile, material, name, class or finish of selected parts |
| `move_elements` | Move selected parts by an offset |
| `copy_elements` | Copy selected parts, once or several times |
| `mirror_elements` | Mirror selected parts, as copies or in place |
| `delete_elements` | Delete selected parts, after listing them for confirmation |
| `run_numbering` | Run Tekla numbering, so parts and assemblies get position marks |
| `list_drawings` | List the drawings and whether each is up to date |
| `create_drawings` | Create single part, assembly and general arrangement drawings |
| `add_report_to_drawing` | Draw a report, such as the material summary, on a drawing sheet |
| `print_drawings` | Print drawings to PDF |
| `put_components` | Put a one-part detail, such as a base plate, on selected beams or columns |
| `remove_components` | Remove components from selected elements by name or number |
| `create_connection` | Connect a main part and secondary parts with a Tekla connection |
| `select_elements_by_filter` | Select parts by type, name, profile, material, finish, phase |
| `select_elements_by_filter_name` | Select what a saved Tekla selection filter matches |
| `select_elements_by_guid` | Select elements by their GUID |
| `select_elements_assemblies_or_main_parts` | Select the whole assemblies, or main parts, of the selected parts |
| `draw_elements_labels` | Draw temporary labels showing element properties |
| `zoom_to_selection` | Zoom view to fit selected elements |
| `show_only_selected` | Show only selected elements in the active view |
| `cut_elements_with_zero_class_parts` | Cut the selected parts with overlapping class 0 parts |
| `convert_cut_parts_to_real_parts` | Make real parts from the part cuts on the selected parts |
| `set_elements_udas` | Set custom attributes on selected elements |
| `get_all_elements_udas` | Retrieve all custom attributes from elements |
| `get_elements_properties` | Get detailed element properties including weight and custom fields |
| `export_to_csv` | Part list and section/plate totals as CSV |
| `export_to_xlsx` | Part list and totals as an Excel workbook |
| `export_to_step` | Part solids as a STEP (AP214) file |
| `export_to_ifc` | IFC4 file from Tekla's own exporter |
| `generate_reports` | Run the report templates in the model folder |

See [TOOLS_GUIDE.md](TOOLS_GUIDE.md#-export-tools) for the export tools, [Members from a list](TOOLS_GUIDE.md#-members-from-a-list) for `create_steel_members`, [Plates and slabs](TOOLS_GUIDE.md#-plates-and-slabs) for `create_plates`, [Editing parts](TOOLS_GUIDE.md#-editing-parts), [Drawings](TOOLS_GUIDE.md#-drawings) and [Connections](TOOLS_GUIDE.md#-connections) for `create_connection`.

## 📋 Requirements

- **Tekla Structures 2023** (or compatible version)
- **Python 3.11 or newer**
- Required Python packages (see `requirements.txt`)

## 🔧 Installation

### 1. Install Dependencies

```bash
# Using uv (recommended)
uv pip install -r requirements.txt

# Using pip
pip install -r requirements.txt
```

⚠️ **Note**: You may experience a naming conflict with the `clr` string styling package. If this happens, rename or delete the folder:
```
C:\Users\<User>\AppData\Local\Programs\Python\Python311\Lib\site-packages\clr
```

### 2. Configure Settings

The configuration files are set up for **Tekla 2026**. If you need to adjust paths:

1. Edit `config/settings.json`:
```json
{
  "tekla_path": "C:\\Program Files\\Tekla Structures\\2023.0\\bin",
  "content_attributes_file_path": "C:\\Program Files\\Tekla Structures\\2023.0\\bin\\applications\\Tekla\\Tools\\TplEd\\settings\\contentattributes_global.lst"
}
```

2. Customize `config/element_types.json` for your Tekla classes
3. Customize `config/base_components.json` with your component catalog numbers
4. Customize `config/lifting_anchor_types.json` for lifting anchor components

### 3. Set Up MCP Client

Configure `mcp_server.py` as a custom MCP server in your MCP client:

**For Claude Desktop** (`claude_desktop_config.json`):
```json
{
  "mcpServers": {
    "tekla": {
      "command": "python",
      "args": ["d:\\VS\\TeklaMCPServer\\mcp_server.py"]
    }
  }
}
```

**For other MCP clients**: Consult your client's documentation for custom server configuration.

## 🧪 Testing

The project includes comprehensive unit and functional tests:

```bash
# Run all unit tests
uv run pytest tests/unit/

# Run all tests (functional tests skip if Tekla not running)
uv run pytest tests/

# Run specific test file
uv run pytest tests/unit/test_models.py

# Run functional tests (requires Tekla running)
uv run pytest tests/functional/ --run-functional
```

⚠️ **Warning**: Functional tests modify the actual Tekla model. Run them only in test/development environment.

## 📦 Distribution

Create a standalone executable using PyInstaller:

```bash
# Install PyInstaller
uv pip install pyinstaller

# Build executable
uv run pyinstaller mcp_server.py
```

The executable will be in `dist/mcp_server/`. Include the `_internals` directory when distributing.

**Note**: When using the executable, copy configuration files to `_internals/config/`.

## 💡 Usage Examples

### With Natural Language (via MCP Client)

```
"Select all beams with IPE300 profile and add lifting anchors"
"Get properties of selected columns"
```

### Direct Tool Usage

The server exposes MCP tools that can be called programmatically:

```python
# Example: Select elements by filter
{
  "tool": "select_elements_by_filter",
  "arguments": {
    "element_type": "beam",
    "profile": "IPE300",
    "material": "S355"
  }
}
```

## 🔍 How It Works

### Architecture

```
┌─────────────────┐
│   MCP Client    │  (Claude Desktop, DeepChat, etc.)
│   (AI Model)    │
└────────┬────────┘
         │ MCP Protocol
         │
┌────────▼────────┐
│  mcp_server.py  │  ← Main server implementation
└────────┬────────┘
         │
         ├─→ models.py         (Data structures)
         ├─→ tekla_utils.py    (Tekla API wrapper)
         └─→ config/*.json     (Configuration)
                │
                ▼
         ┌──────────────┐
         │    Tekla     │  (via .NET API)
         │  Structures  │
         └──────────────┘
```

### Key Components

1. **MCP Server** ([mcp_server.py](mcp_server.py)): Handles MCP protocol communication and routes tool calls
2. **Tekla Utilities** ([tekla_utils.py](tekla_utils.py)): Wraps Tekla .NET API for Python access via pythonnet
3. **Data Models** ([models.py](models.py)): Pydantic models for type-safe data handling
4. **Configuration**: JSON files for customizing behavior per project

### MCP Protocol Integration

The server uses the `mcp` Python package to:
- Register available tools via `@app.list_tools()`
- Handle tool execution requests via `@app.call_tool()`
- Communicate over stdio with MCP clients
- Provide structured responses using Pydantic models

### Tekla API Usage

Tekla integration uses `pythonnet` (CLR) to:
- Load Tekla .NET assemblies dynamically
- Access Tekla.Structures.Model namespace
- Perform modeling operations (select, modify, insert components)
- Query element properties and user-defined attributes

## ✅ Verified Compatibility

**Tekla Version**: 2023

**MCP Clients**:
- DeepChat
- chatmcp

**AI Models**:
- GPT-4o
- DeepSeek
- Gemini 2.0 Flash
- Qwen3

## 📝 License

This software is open-source and released under the **GPLv3 license**. You are free to use, modify, and distribute it, as long as all modifications remain open-source under the same license.

See [LICENSE](LICENSE) for full details.

## ⚠️ Disclaimer

This software is provided **as is**, without any warranties or guarantees of functionality, reliability, or security. The developer assumes no responsibility for any damages, data loss, or other issues arising from its use.

**Use at your own risk.**

## 🤝 Contributing

Contributions are welcome! Please ensure:
- All tests pass before submitting PR
- New features include appropriate tests
- Code follows existing style conventions
- Configuration remains backward compatible

## 📞 Support

For issues and questions:
- Check existing GitHub issues
- Review test files for usage examples
- Consult Tekla API documentation for advanced usage

## 🗺️ Roadmap

Future enhancements (contributions welcome):
- Support for Tekla 2024+
- Additional intelligent components
- Enhanced filtering capabilities
- Drawing automation tools
- Report generation features
