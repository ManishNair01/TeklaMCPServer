"""
Tekla Element Selector - Select elements by criteria
"""

import sys
sys.path.append('D:/VS/TeklaMCPServer')

from models import Settings, ElementFilter
from tekla_utils import TeklaUtils

print("\n🎯 Tekla Element Selector")
print("=" * 60)

# Connect to Tekla
settings = Settings.load('config/settings.json')
tekla = TeklaUtils(settings)

print("\nWhat would you like to select?\n")
print("Examples:")
print("  1. All beams")
print("  2. Specific profile (e.g., HEA100)")
print("  3. Specific material (e.g., S355)")
print("  4. Custom combination")
print()

# Get user input
element_type = input("Element type (beam/column/slab) or press Enter to skip: ").strip().lower()
profile = input("Profile (e.g., HEA100) or press Enter to skip: ").strip().upper()
material = input("Material (e.g., S355) or press Enter to skip: ").strip().upper()

# Build filter
filter_criteria = ElementFilter(
    element_type=element_type if element_type else None,
    profile=profile if profile else None,
    material=material if material else None
)

# Select elements
print("\n⏳ Searching for matching elements...")

try:
    count = tekla.select_by_filter(filter_criteria)
    
    if count > 0:
        print(f"✅ Selected {count} element(s)!")
        
        # Ask if user wants to zoom
        zoom = input("\nZoom to selected elements? (y/n): ").strip().lower()
        if zoom == 'y':
            tekla.zoom_to_selection()
            print("✅ Zoomed to selection!")
    else:
        print("⚠️  No elements found matching the criteria.")
        print("\n💡 TIP: Try broader search criteria")
        
except Exception as e:
    print(f"❌ Error: {e}")
