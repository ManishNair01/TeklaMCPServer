"""Example: Use various Tekla tools via Python."""

import sys
sys.path.append('D:/VS/TeklaMCPServer')

from models import Settings, ElementFilter
from tekla_utils import TeklaUtils

# Load configuration
settings = Settings.load('config/settings.json')

# Connect to Tekla
tekla = TeklaUtils(settings)

print("="*60)
print("Tekla API Tools Demo")
print("="*60)

# Tool 1: Get selected objects
selected = tekla.get_selected_objects()
print(f"\n1. Currently selected: {len(selected)} objects")

# Tool 2: Get element properties
if selected:
    print("\n2. Element Properties:")
    for obj in selected[:3]:  # Show first 3
        props = tekla.get_element_properties(obj)
        print(f"   - {props.name} | {props.profile} | {props.material}")

# Tool 3: Zoom to selection
if selected:
    print("\n3. Zooming to selection...")
    tekla.zoom_to_selection()
    print("   ✓ Zoomed!")

# Tool 4: Get model info
model_info = tekla.get_model_info()
print(f"\n4. Model Info:")
print(f"   - Name: {model_info['name']}")
print(f"   - Path: {model_info['path']}")

# Tool 5: Select by filter (example - commented out to avoid changing selection)
# print("\n5. Selecting beams with profile IPE300...")
# filter_criteria = ElementFilter(element_type="beam", profile="IPE300")
# count = tekla.select_by_filter(filter_criteria)
# print(f"   ✓ Selected {count} beams")

print("\n" + "="*60)
print("Demo complete!")
print("="*60)
