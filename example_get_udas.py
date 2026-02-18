"""Example: Get all UDAs (User-Defined Attributes) from selected elements."""

import sys
sys.path.append('D:/VS/TeklaMCPServer')

from models import Settings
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

if selected:
    print("\n" + "="*60)
    print("Getting User-Defined Attributes (UDAs):")
    print("="*60)
    
    for i, obj in enumerate(selected, 1):
        props = tekla.get_element_properties(obj)
        print(f"\n{i}. Element: {props.name} ({props.profile})")
        print(f"   GUID: {props.guid}")
        
        # Get UDAs
        udas = tekla.get_user_defined_attributes(obj)
        
        if udas:
            print(f"   User-Defined Attributes:")
            for key, value in udas.items():
                print(f"     - {key}: {value}")
        else:
            print(f"   No UDAs found")
else:
    print("\nNo elements selected. Please select some elements in Tekla first.")
