# Tekla MCP Server - Quick Start Guide

## ✅ Current Status

Your Tekla MCP Server is **fully configured and working**!

- ✅ All dependencies installed
- ✅ Configuration set for Tekla 2026 at `C:\Program Files\Tekla Structures\2026.0`
- ✅ All 36 unit tests passing
- ✅ Direct Python API connection verified

## 🚀 How to Use

### Option 1: Direct Python Usage (Simplest)

Use the Tekla API directly from Python without MCP:

```powershell
# Make sure Tekla 2023 is running with a model open, then:
.venv\Scripts\python.exe example_usage.py
```

The [example_usage.py](example_usage.py) script shows how to:
- Connect to Tekla
- Get selected objects
- Read element properties
- Perform modeling operations

### Option 2: MCP Protocol (For AI Clients)

**Requirements:**
- Tekla 2023 running with an open model
- An MCP client (Claude Desktop, DeepChat, chatmcp)

#### A. With Claude Desktop

1. **Install Claude Desktop**: https://claude.ai/download

2. **Create config file**: `C:\Users\Таня и Юра\AppData\Roaming\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "tekla": {
      "command": "D:/VS/TeklaMCPServer/.venv/Scripts/python.exe",
      "args": ["D:/VS/TeklaMCPServer/mcp_server.py"]
    }
  }
}
```

3. **Restart Claude Desktop**

4. **Test with natural language**:
   - "Show me available Tekla tools"
   - "Select all beams"
   - "Get properties of selected elements"

#### B. Test MCP Server Locally

```powershell
# Ensure Tekla is running with a model open
.venv\Scripts\python.exe test_client.py
```

This will list all 14 available MCP tools.

#### C. With chatmcp (Command-line)

```powershell
# Install chatmcp
pip install chatmcp

# Run with Tekla server
chatmcp
```

Then configure the server path in chatmcp settings.

### Option 3: Run Server Standalone

Start the server and connect from external MCP clients:

```powershell
.venv\Scripts\python.exe mcp_server.py
```

The server will:
1. Load configuration
2. Connect to active Tekla model
3. Wait for MCP client connections via stdio

## 📋 Available Tools (31 total)

1. **put_components** - Put a detail such as a base plate on beams or columns
2. **remove_components** - Remove components by name or number
3. **select_elements_by_filter** - Select by type, profile, material, etc.
4. **select_elements_by_filter_name** - Use a saved selection filter
5. **select_elements_by_guid** - Select by GUID
6. **select_elements_assemblies_or_main_parts** - Get assemblies/main parts
7. **draw_elements_labels** - Draw property labels on elements
8. **zoom_to_selection** - Zoom view to selection
9. **show_only_selected** - Show only selected elements (redraw the view to undo)
10. **cut_elements_with_zero_class_parts** - Cut parts with class 0 parts (changes the model)
11. **convert_cut_parts_to_real_parts** - Make parts from cuts (changes the model)
12. **set_elements_udas** - Set custom attributes
13. **get_all_elements_udas** - Get custom attributes
14. **get_elements_properties** - Get detailed element info
15. **export_to_csv** - Part list and totals as CSV
16. **export_to_xlsx** - Part list and totals as an Excel workbook
17. **export_to_step** - Part solids as a STEP file
18. **export_to_ifc** - IFC4 from Tekla's own exporter
19. **generate_reports** - Run report templates into the model's Reports folder
20. **create_connection** - Connect parts with a Tekla connection
21. **create_steel_members** - Create beams, columns and a grid from a list (changes the model)
22. **create_plates** - Create plates and slabs from outlines (changes the model)
23. **modify_elements** - Change profile, material, name, class or finish (changes the model)
24. **move_elements** - Move selected parts (changes the model)
25. **copy_elements** - Copy selected parts (changes the model)
26. **mirror_elements** - Mirror selected parts (changes the model)
27. **delete_elements** - Delete selected parts once confirmed (changes the model)
28. **run_numbering** - Number the model (changes and saves the model)
29. **list_drawings** - List the drawings
30. **create_drawings** - Create single part, assembly and general arrangement drawings (changes the model)
31. **print_drawings** - Print drawings to PDF
32. **add_report_to_drawing** - Draw a report as a table on a drawing sheet (changes the drawing)

## ⚠️ Important Notes

### Before Running:
✅ **Tekla Structures 2023** must be running
✅ A **model must be open** in Tekla
✅ Run from project directory: `D:\VS\TeklaMCPServer`

### Common Issues:

**"No active Tekla model found"**
→ Open a model in Tekla before starting the server

**"Connection closed" in test_client**
→ Ensure Tekla is running with an open model

**MCP client can't find server**
→ Check paths in config use forward slashes `/` not backslashes `\`

## 📂 Project Files

- **[mcp_server.py](mcp_server.py)** - Main MCP server
- **[example_usage.py](example_usage.py)** - Direct Python API usage
- **[test_client.py](test_client.py)** - Test MCP protocol locally
- **[config/](config/)** - Configuration files (already set up for Tekla 2023)
- **[tests/](tests/)** - Test suite (run with `pytest`)

## 🧪 Testing

```powershell
# Run unit tests (no Tekla required)
.venv\Scripts\python.exe -m pytest tests/unit/

# Run all tests
.venv\Scripts\python.exe -m pytest tests/
```

All 36 unit tests should pass ✅

## 📞 Next Steps

1. **Open Tekla 2023** with a model
2. **Choose your workflow**:
   - Quick testing: `python example_usage.py`
   - MCP integration: Configure Claude Desktop or other client
   - Standalone: `python mcp_server.py`

## 🎯 Recommended: Start with Direct Python

The easiest way to get started:

```powershell
# 1. Open Tekla with a model
# 2. Run the example
.venv\Scripts\python.exe example_usage.py

# 3. Modify example_usage.py to automate your tasks
```

Once comfortable, move to MCP for AI-powered natural language control!
