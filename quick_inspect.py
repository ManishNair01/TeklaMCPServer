"""
Quick Tekla Model Inspector
Simple script to quickly view information about selected elements
"""

import sys
sys.path.append('D:/VS/TeklaMCPServer')

from models import Settings
from tekla_utils import TeklaUtils

# Connect to Tekla
settings = Settings.load('config/settings.json')
tekla = TeklaUtils(settings)

# Get selected elements
selected = tekla.get_selected_objects()

if not selected:
    print("⚠️  No elements selected!")
    print("Please select elements in Tekla and try again.")
else:
    print(f"\n📦 {len(selected)} element(s) selected\n")
    
    for i, obj in enumerate(selected, 1):
        props = tekla.get_element_properties(obj)
        
        # Simple one-line summary
        profile = props.profile or "?"
        material = props.material or "?"
        weight = f"{props.weight:.1f}kg" if props.weight else "?"
        
        print(f"{i}. {props.name:15} | {profile:12} | {material:10} | {weight}")
    
    print()
