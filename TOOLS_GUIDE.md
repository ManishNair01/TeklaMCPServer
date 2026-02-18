# 🎯 User-Friendly Tekla Tools

Quick reference for the easy-to-use Tekla automation tools.

## 🚀 Quick Start Tools

### 1. **Quick Inspect** - Fast overview of selected elements
```powershell
.venv\Scripts\python.exe quick_inspect.py
```
**What it does:** Shows a simple table of selected elements with name, profile, material, and weight.

**When to use:** When you need a quick summary of what's selected.

---

### 2. **Tekla Helper** - Interactive tool with multiple actions
```powershell
.venv\Scripts\python.exe tekla_helper.py
```
**What it does:**
- Shows detailed info about each selected element
- Groups elements by profile
- Calculates total weight
- Offers quick actions (zoom, show only selected)

**When to use:** When you want detailed analysis and interactive options.

---

### 3. **Select Elements** - Find and select elements by criteria
```powershell
.venv\Scripts\python.exe select_elements.py
```
**What it does:**
- Lets you select elements by type, profile, or material
- Interactive prompts guide you
- Optionally zooms to selection

**Example use cases:**
- "Select all HEA100 beams"
- "Find all S355 material elements"
- "Select all columns"

---

### 4. **Weight Calculator** - Analyze weight of selected elements
```powershell
.venv\Scripts\python.exe calculate_weight.py
```
**What it does:**
- Calculates total weight
- Groups by profile and material
- Shows weight in kg and tons

**When to use:** For material takeoff and weight estimation.

---

## 📋 Typical Workflows

### Workflow 1: Quick Element Check
```powershell
# 1. Select elements in Tekla
# 2. Run quick inspect
.venv\Scripts\python.exe quick_inspect.py
```

### Workflow 2: Material Quantity Takeoff
```powershell
# 1. Select elements in Tekla (or use select_elements.py)
# 2. Calculate weights
.venv\Scripts\python.exe calculate_weight.py
```

### Workflow 3: Find Specific Elements
```powershell
# Run selector (it will ask for criteria)
.venv\Scripts\python.exe select_elements.py

# Example responses:
# Element type: beam
# Profile: HEA100
# Material: S355
```

### Workflow 4: Detailed Analysis
```powershell
# 1. Select elements in Tekla
# 2. Run helper for interactive analysis
.venv\Scripts\python.exe tekla_helper.py

# Choose action:
# 1 = Zoom to selection
# 2 = Show only selected
# 3 = Exit
```

---

## 💡 Tips

### Before Running Any Tool:
1. ✅ **Tekla 2023 must be running**
2. ✅ **Model must be open**
3. ✅ **Run from:** `D:\VS\TeklaMCPServer`

### Selecting Elements in Tekla:
- Use Tekla's selection tools first
- Or use `select_elements.py` to select by criteria
- Selected elements will be highlighted in yellow/green

### Understanding Output:
- ✅ = Success
- ⚠️ = Warning (not critical)
- ❌ = Error
- 💡 = Helpful tip
- 📊 = Data/statistics

---

## 🔧 Customizing the Tools

All tools are Python scripts you can modify! Open them in any text editor.

**Example customizations:**
- Change output format
- Add new filters
- Calculate additional properties
- Export results to Excel/CSV

---

## 🆘 Troubleshooting

**"No elements selected"**
→ Select some elements in Tekla first

**"Connection error"**
→ Make sure Tekla 2023 is running with an open model

**"Module not found"**
→ Make sure you're running from `D:\VS\TeklaMCPServer`

**Weight shows as "?"**
→ Element doesn't have weight data (common for plates, cutting parts)

---

## 📚 More Tools

For the complete project with MCP server and advanced features, see:
- **[README.md](README.md)** - Full documentation
- **[QUICK_START.md](QUICK_START.md)** - Setup guide
- **[example_usage.py](example_usage.py)** - More examples

---

## 🎓 Next Steps

1. **Try the tools** with your model
2. **Modify them** for your specific needs
3. **Create new tools** based on these examples
4. **Share** useful tools with your team!

Happy modeling! 🏗️✨
