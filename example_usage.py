"""Example: Using Tekla MCP Server directly from Python."""

import sys
sys.path.append('D:/VS/TeklaMCPServer')

from models import Settings, ElementFilter
from tekla_utils import TeklaUtils

# Load configuration
settings = Settings.load('config/settings.json')

# Connect to Tekla
tekla = TeklaUtils(settings)

# Get model info
model_info = tekla.get_model_info()
print(f"Connected to: {model_info['name']}")
print(f"Path: {model_info['path']}")

# Get selected objects
selected = tekla.get_selected_objects()
print(f"\nCurrently selected: {len(selected)} objects")

# Example: Get properties of selected elements
for obj in selected:
    props = tekla.get_element_properties(obj)
    print(f"\nElement: {props.name}")
    print(f"  Profile: {props.profile}")
    print(f"  Material: {props.material}")
    if props.position:
        print(f"  Position: {props.position}")
    if props.weight:
        print(f"  Weight: {props.weight} kg")
    print(f"  Class: {props.tekla_class}")
    print(f"  GUID: {props.guid}")
