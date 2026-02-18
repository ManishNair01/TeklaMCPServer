# Tekla MCP Server Setup Guide

This guide will walk you through setting up the Tekla MCP Server from scratch.

## Prerequisites

Before you begin, ensure you have:

1. **Tekla Structures 2023** installed and running
2. **Python 3.11 or newer** installed
3. An **MCP client** (Claude Desktop, DeepChat, or chatmcp)

## Step 1: Install Python Dependencies

### Option A: Using uv (Recommended)

```powershell
# Install uv if you don't have it
pip install uv

# Install dependencies
uv pip install -r requirements.txt
```

### Option B: Using pip

```powershell
pip install -r requirements.txt
```

### Troubleshooting: CLR Package Conflict

If you encounter an error about the `clr` package:

```powershell
# Find and rename/delete the conflicting clr package
# Location: C:\Users\<YourUsername>\AppData\Local\Programs\Python\Python311\Lib\site-packages\clr
```

## Step 2: Verify Tekla Installation Path

1. Open File Explorer
2. Navigate to: `C:\Program Files\Tekla Structures\`
3. Verify your Tekla version folder (should be `2023.0`)
4. Check that `bin` folder exists inside

If your Tekla is installed elsewhere, update [config/settings.json](config/settings.json):

```json
{
  "tekla_path": "YOUR_TEKLA_PATH\\bin",
  "content_attributes_file_path": "YOUR_TEKLA_PATH\\bin\\applications\\Tekla\\Tools\\TplEd\\settings\\contentattributes_global.lst"
}
```

## Step 3: Configure Element Types

Edit [config/element_types.json](config/element_types.json) to match your Tekla model classes:

```json
{
  "element_types": {
    "beam": {"tekla_class": 2, "description": "Beam elements"},
    "column": {"tekla_class": 3, "description": "Column elements"},
    "slab": {"tekla_class": 8, "description": "Slab/plate elements"}
  }
}
```

Common Tekla classes:
- `0` = Cutting parts
- `2` = Beams
- `3` = Columns  
- `8` = Plates/Slabs
- `99` = Components/Connections

## Step 4: Configure Components

### Base Components

Edit [config/base_components.json](config/base_components.json) with your component catalog:

```json
{
  "base_components": [
    {
      "name": "Base Plate",
      "component_number": "1001"
    },
    {
      "name": "Your Component Name",
      "component_number": "YOUR_CATALOG_NUMBER"
    }
  ]
}
```

To find component numbers in Tekla:
1. Open Tekla Structures
2. Applications & components → Component Catalog
3. Find your component and note its number

### Lifting Anchors

Edit [config/lifting_anchor_types.json](config/lifting_anchor_types.json):

```json
{
  "lifting_anchors": [
    {
      "name": "Lifting Anchor Type 1",
      "component_number": "1234",
      "attributes": {
        "P1": "value1",
        "P2": "value2"
      }
    }
  ]
}
```

## Step 5: Test the Server

### Quick Test

```powershell
# Make sure Tekla is running with a model open
python mcp_server.py
```

You should see:
```
============================================================
Tekla MCP Server
============================================================

Loading configuration...
Connecting to Tekla Structures...
✓ Connected to Tekla Structures model
✓ Connected to model: YourModelName
  Path: C:\TeklaModels\YourModel\

============================================================
Server ready and waiting for connections...
============================================================
```

Press `Ctrl+C` to stop.

### Run Tests

```powershell
# Unit tests (don't require Tekla running)
uv run pytest tests/unit/

# All tests
uv run pytest tests/
```

## Step 6: Configure MCP Client

### For Claude Desktop

1. Find your Claude Desktop config file:
   - Windows: `%APPDATA%\Claude\claude_desktop_config.json`

2. Add the Tekla server:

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

**Important**: Use your actual path to `mcp_server.py`!

3. Restart Claude Desktop

### For DeepChat or chatmcp

Consult your client's documentation for adding custom MCP servers.

## Step 7: Verify Integration

1. Open your MCP client
2. Look for "tekla" in available servers/tools
3. Try a command like: "List available tools for Tekla"
4. You should see all 14 tools listed

## Common Issues

### "No active Tekla model found"

**Solution**: Open Tekla Structures and open a model before starting the server.

### "Failed to load Tekla assemblies"

**Solutions**:
- Verify Tekla path in `config/settings.json`
- Check Tekla version (must be 2023 or compatible)
- Ensure Python can access Tekla's bin directory

### "Module 'clr' not found"

**Solutions**:
```powershell
# Install pythonnet
pip install pythonnet
```

### "Config file not found"

**Solution**: Ensure you're running from the project root directory:
```powershell
cd d:\VS\TeklaMCPServer
python mcp_server.py
```

## Testing the Setup

### Test 1: Check Configuration Loading

```powershell
python -c "from models import Settings; s = Settings.load(); print('Config OK')"
```

### Test 2: Check Tekla Connection

With Tekla running:
```powershell
python -c "from models import Settings; from tekla_utils import TeklaUtils; s = Settings.load(); t = TeklaUtils(s); print('Connected')"
```

### Test 3: Select Elements

1. Open Tekla model
2. Select some elements manually
3. Run:
```powershell
python -c "from models import Settings; from tekla_utils import TeklaUtils; s = Settings.load(); t = TeklaUtils(s); print(f'Selected: {len(t.get_selected_objects())} objects')"
```

## Next Steps

Once setup is complete:

1. **Customize configurations** for your projects
2. **Try example commands** via your MCP client
3. **Review the README** for usage examples
4. **Explore the code** to understand capabilities

## Getting Help

If you encounter issues:

1. Check [README.md](README.md) for architecture details
2. Review test files in `tests/` for usage examples
3. Check Tekla API documentation
4. Verify Python and Tekla versions match requirements

## Advanced: Creating a Standalone Executable

For distributing to users without Python:

```powershell
# Install PyInstaller
uv pip install pyinstaller

# Create executable
uv run pyinstaller mcp_server.py

# Result will be in dist/mcp_server/
```

Remember to copy `config/` folder to `dist/mcp_server/_internals/` when distributing!

---

**Congratulations!** Your Tekla MCP Server should now be fully configured and ready to use. 🎉
