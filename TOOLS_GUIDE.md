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

## 📤 Export Tools

These are MCP server tools: ask your MCP client, for example "export the whole model to Excel".

| Tool | What you get |
|------|--------------|
| `export_to_csv` | `<name>.csv` (part list) and `<name>_totals.csv` |
| `export_to_xlsx` | One workbook with sheets `Parts`, `Section totals`, `Plate totals`, `Summary` |
| `export_to_step` | One STEP AP214 file with a named solid for each part |
| `export_to_ifc` | One IFC4 (Reference View) file, written by Tekla |

Files are always saved in the `Exports` folder inside the model folder; a path leading anywhere else is refused.

All four take the same optional arguments:

| Argument | Default | Meaning |
|----------|---------|---------|
| `whole_model` | `false` | `false` exports the selected parts; `true` exports every part |
| `file_path` | timestamped name | File name to use inside the model folder's `Exports` folder |
| `overwrite` | `false` | An existing file is only replaced when this is `true` |

**Part list columns:** GUID, name, profile, material, material type, class, length (mm), weight (kg). Length and weight are Tekla's `LENGTH` and `WEIGHT` report properties.

**Totals:**
- Steel or concrete comes from the material catalog type, not the profile or class.
- Steel sections are totalled by profile.
- Steel plates (profile type `B`, which includes flat bars) are totalled by thickness.
- Concrete parts appear in the part list and the material summary only.

**STEP:**
- Tekla 2026 has its own STEP/IGES export in the user interface, but the Open API has no method for it. This tool builds the file from the part solids instead, so it can differ from Tekla's own export.
- Units are mm in the model's global coordinates. Cuts and bolt holes are included.
- Faces are flat, so curved surfaces come out as facets.
- Bolts, welds and reinforcement are left out. There are no colours or assembly structure.

**IFC:**
- Uses Tekla's own IFC exporter through the Open API, so it carries bolts, welds, assemblies, materials and Tekla's default property sets, including weights.
- With `whole_model` false, Tekla exports what is selected, so bolts are included only if they are selected.
- Tekla decides the IFC type from how a part was modelled: a footing modelled as a column comes out as `IfcColumn`.
- Tekla also writes `<name>.htm` (export log), `<name>.partReport` and `ifc4export.js` beside the file.

Exports only read the model; they never change it.

---

## 🧾 Reports

`generate_reports` runs Tekla report templates (`.rpt`) and saves the results in the model's `Reports` folder. Ask, for example, "generate all the reports" or "generate the bolt list".

1. Copy your `.rpt` templates into the model folder.
2. Run numbering in Tekla. Without it, position numbers show as `(?)` and reports grouped by position are wrong.
3. Ask for the reports.

| Argument | Default | Meaning |
|----------|---------|---------|
| `templates` | all in the model folder | Template names, with or without `.rpt` |
| `selected_only` | `false` | `true` reports on the selected objects only |

- A template named `Name.xls.rpt` produces `Name.xls`; other templates produce `Name.xsr`, a text file.
- A report with the same name is replaced, as in Tekla's report dialog.
- What a report contains is decided by its template.

---

## 👁️ Filters, views and custom attributes

| Tool | What it does |
|------|--------------|
| `select_elements_by_filter_name` | Selects what a saved selection filter (`.SObjGrp`) matches, such as `Steel-columns`. An unknown name gets the list of filters that exist. |
| `show_only_selected` | Hides everything but the selection in the active view. `unselected` can be `hidden` (default), `transparent` or `sticks`. Redraw the view in Tekla to undo. |
| `get_all_elements_udas` | Lists the custom attributes (UDAs) of the selected objects. |

A filter can match more than its name suggests: Tekla's `beam_filter`, for one, also matched assemblies and grids in testing.

---

## ✂️ Assemblies, labels and cuts

| Tool | What it does |
|------|--------------|
| `select_elements_assemblies_or_main_parts` | `assemblies` selects every part of the assemblies the selection belongs to, subassemblies included. `main_parts` selects only each assembly's main part. |
| `draw_elements_labels` | Writes labels on the selected parts in the active view. `label_properties` takes `position` (part mark), `guid`, `name`, `profile`, `material`, `finish`, `class`, `weight` or a UDA name. Redraw the view to remove them. |
| `cut_elements_with_zero_class_parts` | **Changes the model.** Cuts the selected parts with class 0 parts. |
| `convert_cut_parts_to_real_parts` | **Changes the model.** Makes a real part from each part cut on the selected parts. |

**Cutting:**
- Class 0 parts in the selection do the cutting. If none is selected, every class 0 part in the model that overlaps a selected part does.
- A cut that is already there is not repeated, and one that would remove nothing is taken back.
- `delete_cutting_parts` (default `false`) deletes the class 0 parts that cut something. The cuts stay.

**Converting:**
- The new part has the shape and place of the cutting part, which can reach beyond the part that was cut.
- Cuts are kept unless `remove_cuts` is `true`. Cut planes and fittings are not parts and are left alone.
- Where a part of the same profile and extent already is, no second one is made.

---

## 🏗️ Members from a list

`create_steel_members` creates beams, columns and a grid from a list of members. It does not read drawings itself: the list is written from the drawing first, by you or by the AI client. One way is to attach the DWG to the model as a reference model and read it on screen.

| Argument | Meaning |
|----------|---------|
| `members` | Each has `profile`, `material`, `start` and `end` as `[x, y, z]` in mm, and optionally `name`, `class`, `depth`, `plane`, `rotation` |
| `members_file` | JSON file with `members` and optionally `grid` and `material`, instead of passing them |
| `material` | Used for members without their own |
| `grid` | `x`, `y`, `z` positions in rising order, with optional `x_labels`, `y_labels`, `z_labels` (no spaces) |
| `replace_grid` | Delete the model's other grids |
| `check_only` | Check the list and change nothing |
| `remove_batch` | Delete the members one earlier call created |

```json
{
  "material": "S355JR",
  "grid": {"x": [0, 6000], "y": [0, 5000], "z": [0, 3000]},
  "members": [
    {"profile": "HEA300", "start": [0, 0, 0], "end": [0, 0, 3000], "name": "COLUMN"},
    {"profile": "IPE300", "start": [0, 0, 3000], "end": [6000, 0, 3000], "depth": "behind"}
  ]
}
```

- Nothing is created if any profile, material or point is wrong.
- For a level given as top of steel, use `depth: "behind"` so the beam hangs below its points.
- A member whose ends differ only in height becomes a column.
- `rotation` turns the profile, and the `depth` and `plane` offsets turn with it. To mirror an angle, swap its `start` and `end` instead.
- Each call tags its members with the custom attribute `MCP_BATCH`. The reply gives the batch for `remove_batch`, which leaves the grid.
- Members run from point to point: no cuts, trimming or connections are added.

---

## ▭ Plates and slabs

`create_plates` makes contour plates from their corners. A concrete material makes a slab.

| Argument | Meaning |
|----------|---------|
| `plates` | Each has `points` as `[x, y, z]` corners in order round the edge, `material`, `thickness` in mm or `profile` (such as `PL10` or `200`), and optionally `name`, `class`, `depth` |
| `material` | Used for plates without their own |
| `check_only` | Check the list and change nothing |
| `remove_batch` | Delete the plates one earlier call created |

```json
{
  "material": "S355JR",
  "plates": [
    {"thickness": 20, "depth": "behind",
     "points": [[0, 0, 3000], [400, 0, 3000], [400, 400, 3000], [0, 400, 3000]]}
  ]
}
```

- Coordinates are model millimetres, whatever work plane is set.
- On a flat plate `behind` hangs below the points and `front` sits above them. On an upright plate `front` is towards +X or +Y, `behind` towards -X or -Y. The order of the corners (clockwise or not) makes no difference.
- Nothing is created if any outline is not flat or crosses itself, or a name is unknown.
- Corners are sharp: chamfers, curved edges and openings are not supported.

---

## ✏️ Editing parts

These work on the parts selected in Tekla. Select first, for example with `select_elements_by_filter`. All of them change the model.

| Tool | Arguments | Notes |
|------|-----------|-------|
| `modify_elements` | `profile`, `material`, `name`, `class`, `finish` | Give at least one. A new profile needs a selection of only plates or only other parts |
| `move_elements` | `offset` `[x, y, z]` | mm in model coordinates |
| `copy_elements` | `offset`, `copies` | Each copy is one more offset on. The copies are left selected |
| `mirror_elements` | `line` `[[x1, y1], [x2, y2]]`, `copy` | Mirrors about the upright plane through the line. Copies unless `copy` is false |
| `delete_elements` | `confirm` | Without `confirm: true` it only lists what would go |

- Copies are not part of their original's batch, so `remove_batch` leaves them.
- Only parts are edited. Bolts, welds, grids and reference models are skipped.

---

## 🔢 Numbering

`run_numbering` gives parts and assemblies their position marks. Reports grouped by position and assembly drawings need it.

| Argument | Meaning |
|----------|---------|
| `selected_only` | Number only the series of the selected parts, instead of everything that has changed. Every part in those series is numbered, selected or not |

- Tekla saves the model when it numbers, including any other unsaved changes.
- Tekla may then list the changed numbers in its **Numbering** window. Press **Save numbers** there; it does so itself when its countdown ends. Until the window is closed Tekla ignores further numbering, and the tool reports that it did not finish.
- **Cancel** in that window undoes the numbering *and every model change made since*, including parts other tools created. Close the window before changing anything else.
- It follows the model's numbering settings and does nothing if numbering is already up to date.
- The Open API has no numbering call, so the tool writes a small macro (`MCP_NumberModified.cs` or `MCP_NumberSelected.cs`) into the `modeling` folder of Tekla's macro directory and runs it. They also appear in Tekla's macro list.

---

## 📐 Drawings

| Tool | What it does |
|------|--------------|
| `list_drawings` | Lists the drawings, or those of one `drawing_type`, and whether each is up to date |
| `create_drawings` | Creates drawings (changes the model; save it afterwards) |
| `add_report_to_drawing` | Draws a report, such as the material summary, as a table on a drawing sheet (changes the drawing) |
| `print_drawings` | Prints drawings to PDF, one file each |

`create_drawings` takes a `drawing_type`:

- `single_part` and `assembly` draw the **selected** parts. There is one drawing per position number, so run numbering first; unnumbered parts are refused. A position that already has a drawing is left as it is.
- `general_arrangement` makes one drawing with `views` `plan`, `front` and `side` of the whole model, looking along the model's own axes. With `selected_only` the views cover the space the selected parts take up, and anything else inside it shows too. `scale` 50 means 1:50; leave it out to fit the model. `name` sets the drawing name.
- `attributes` names saved drawing properties (`standard` if left out).

`print_drawings` prints every drawing unless you give `drawings` (marks such as `P1`, names, or labels from the list) or a `drawing_type`. It also takes `paper_size` (`Auto`, `A0` to `A5`) and `color` (`BlackAndWhite`, `GreyScale`, `Color`). Existing PDFs are only replaced with `overwrite`.

PDFs go to the "File location" that Tekla's Print drawings dialog last saved for the model, such as `.\PDF\A4\`, or to `PlotFiles` if it has saved none. The dialog's file prefix and scale are not used. The reply gives each file's path and page size, and the reason for any drawing that was not printed. Nothing needs to be selected in the drawing list.

`add_report_to_drawing` runs a report template that writes an HTML table (`.xls.rpt`) and draws the result on a sheet. By default that is the model folder's material summary on the only general arrangement, in the `top_right` `corner`. The table is ordinary lines and text: run the tool again after the model changes, which replaces it.

- Creating and printing need the drawing editor closed; the tools never close a drawing you have open.
- Drawings are as Tekla's saved properties make them. Check them before issuing.
- The Education version puts a watermark on the PDFs.

---

## 🔩 Connections

`create_connection` joins one main part to one or more secondary parts with a Tekla system connection. Ask, for example, "connect the selected beam to this column with a fin plate".

| Argument | Meaning |
|----------|---------|
| `component_number` | Tekla component number (below) |
| `main_part_guid` | Column or supporting beam |
| `secondary_part_guids` | Beams being connected |
| `attributes_file` | Optional saved setting, such as `standard` |

| Number | Component | Use |
|--------|-----------|-----|
| 146 | Shear plate simple | Fin plate, general case |
| 147 | Welded to top flange | Fin plate welded to main web and top flange |
| 149 | Welded to top flange S | As 147, secondary cut short instead of notched |
| 184 | Full depth | Full-depth fin plate, beam to beam only |
| 141 | Clip angle | Web cleats, one secondary |
| 143 | Two sided clip angle | Web cleats, secondaries on both sides |
| 144 | End plate | End plate |
| 142 | Two sided end plate | End plates, beams on both sides |

- The reply gives Tekla's status (OK, warning or failed) and how many plates, bolt groups and welds were made. A warning usually means something such as bolt spacing needs checking in the model.
- A connection that makes no plates, bolts or welds is removed and reported as an error.
- To remove a connection, select the main part and use `remove_components` with the connection's name or number.
- Asking twice for the same parts makes two connections on top of each other.

### Details on one part

`put_components` puts a detail on each selected beam or column, at its `start` (usually a column's foot) or `end`. It takes a `component_number`, with an optional `component_name`, `attributes_file` and `custom_attributes`. Checked live: 1047 and 1014 on a column.

- A number that builds nothing on the part (1004 did) is removed again and reported.
- An `attributes_file` that does not exist is refused, because Tekla would silently use its defaults.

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
