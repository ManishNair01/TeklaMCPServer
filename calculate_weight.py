"""
Tekla Weight Calculator - Calculate total weight of selected elements
"""

import sys
sys.path.append('D:/VS/TeklaMCPServer')

from models import Settings
from tekla_utils import TeklaUtils

print("\n⚖️  Tekla Weight Calculator")
print("=" * 60)

# Connect to Tekla
settings = Settings.load('config/settings.json')
tekla = TeklaUtils(settings)

# Get selected elements
selected = tekla.get_selected_objects()

if not selected:
    print("\n⚠️  No elements selected!")
    print("Please select elements in Tekla and run again.")
else:
    print(f"\n📊 Analyzing {len(selected)} element(s)...\n")
    
    # Calculate weights by category
    by_profile = {}
    by_material = {}
    total_weight = 0
    elements_with_weight = 0
    
    for obj in selected:
        props = tekla.get_element_properties(obj)
        
        if props.weight and props.weight > 0:
            weight = props.weight
            total_weight += weight
            elements_with_weight += 1
            
            # By profile
            profile = props.profile or "Unknown"
            if profile not in by_profile:
                by_profile[profile] = {"count": 0, "weight": 0}
            by_profile[profile]["count"] += 1
            by_profile[profile]["weight"] += weight
            
            # By material
            material = props.material or "Unknown"
            if material not in by_material:
                by_material[material] = {"count": 0, "weight": 0}
            by_material[material]["count"] += 1
            by_material[material]["weight"] += weight
    
    # Display results
    if total_weight > 0:
        print("📦 Weight by Profile:")
        print("-" * 60)
        for profile, data in sorted(by_profile.items()):
            print(f"  {profile:20} {data['count']:3} pcs    {data['weight']:10.2f} kg")
        
        print("\n🔧 Weight by Material:")
        print("-" * 60)
        for material, data in sorted(by_material.items()):
            print(f"  {material:20} {data['count']:3} pcs    {data['weight']:10.2f} kg")
        
        print("\n" + "=" * 60)
        print(f"  TOTAL WEIGHT:  {total_weight:10.2f} kg")
        print(f"                 {total_weight/1000:10.3f} tons")
        print("=" * 60)
        
        print(f"\n✅ {elements_with_weight}/{len(selected)} elements had weight data")
        
    else:
        print("⚠️  No weight information available for selected elements")
        print("\n💡 TIP: Make sure elements are properly modeled with profiles")
