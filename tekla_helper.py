"""
Tekla Model Helper - User-Friendly Tekla Automation
Run this to interact with your Tekla model easily!
"""

import sys
sys.path.append('D:/VS/TeklaMCPServer')

from models import Settings, ElementFilter
from tekla_utils import TeklaUtils

def print_header(text):
    """Print a nice header."""
    print("\n" + "="*70)
    print(f"  {text}")
    print("="*70)

def print_section(text):
    """Print a section title."""
    print(f"\n📌 {text}")
    print("-" * 70)

try:
    # Connect to Tekla
    print_header("🏗️  Tekla Model Helper")
    print("\n⏳ Connecting to Tekla Structures...")
    
    settings = Settings.load('config/settings.json')
    tekla = TeklaUtils(settings)
    
    model_info = tekla.get_model_info()
    print(f"✅ Connected to model: {model_info['name'] or 'Unnamed Model'}")
    if model_info['path']:
        print(f"📁 Location: {model_info['path']}")
    
    # Get selected elements
    print_section("Selected Elements")
    selected = tekla.get_selected_objects()
    
    if not selected:
        print("⚠️  No elements selected in Tekla.")
        print("\n💡 TIP: Select some elements in Tekla and run this script again!")
        sys.exit(0)
    
    print(f"✅ Found {len(selected)} selected element(s)")
    
    # Show detailed information for each element
    print_section("Element Details")
    
    for i, obj in enumerate(selected, 1):
        props = tekla.get_element_properties(obj)
        
        print(f"\n{i}. Element Information:")
        print(f"   Name:     {props.name or 'N/A'}")
        print(f"   Profile:  {props.profile or 'N/A'}")
        print(f"   Material: {props.material or 'N/A'}")
        
        if props.position:
            print(f"   Position: {props.position}")
        
        if props.weight:
            print(f"   Weight:   {props.weight:.2f} kg")
        
        print(f"   Class:    {props.tekla_class}")
        print(f"   GUID:     {props.guid}")
        
        # Try to get custom attributes
        try:
            udas = tekla.get_user_defined_attributes(obj)
            if udas:
                print(f"   Custom Attributes:")
                for key, value in udas.items():
                    print(f"     • {key}: {value}")
        except:
            pass
    
    # Summary
    print_section("Summary")
    
    # Group by profile
    profiles = {}
    total_weight = 0
    
    for obj in selected:
        props = tekla.get_element_properties(obj)
        profile = props.profile or "Unknown"
        
        if profile not in profiles:
            profiles[profile] = {"count": 0, "weight": 0}
        
        profiles[profile]["count"] += 1
        if props.weight:
            profiles[profile]["weight"] += props.weight
            total_weight += props.weight
    
    print(f"\n📊 Elements by Profile:")
    for profile, data in profiles.items():
        weight_info = f" ({data['weight']:.2f} kg)" if data['weight'] > 0 else ""
        print(f"   • {profile}: {data['count']} element(s){weight_info}")
    
    if total_weight > 0:
        print(f"\n⚖️  Total Weight: {total_weight:.2f} kg ({total_weight/1000:.3f} tons)")
    
    # Interactive options
    print_section("Quick Actions")
    print("\n🎯 Available actions:")
    print("   1. Get detailed report")
    print("   2. Export to text file")
    print("   3. Exit")
    
    choice = input("\n▶️  Choose an action (1-3): ").strip()
    
    if choice == "1":
        print("\n📄 Generating detailed report...")
        print("\n" + "="*70)
        for i, obj in enumerate(selected, 1):
            props = tekla.get_element_properties(obj)
            print(f"\n[Element {i}]")
            print(f"Name:     {props.name}")
            print(f"Profile:  {props.profile}")
            print(f"Material: {props.material}")
            print(f"Position: {props.position}")
            print(f"Weight:   {props.weight} kg" if props.weight else "Weight:   N/A")
            print(f"Class:    {props.tekla_class}")
            print(f"GUID:     {props.guid}")
        print("="*70)
        
    elif choice == "2":
        filename = f"tekla_elements_{len(selected)}_items.txt"
        with open(filename, "w", encoding="utf-8") as f:
            f.write("TEKLA ELEMENTS REPORT\n")
            f.write("="*70 + "\n\n")
            for i, obj in enumerate(selected, 1):
                props = tekla.get_element_properties(obj)
                f.write(f"Element {i}:\n")
                f.write(f"  Name:     {props.name}\n")
                f.write(f"  Profile:  {props.profile}\n")
                f.write(f"  Material: {props.material}\n")
                f.write(f"  Position: {props.position}\n")
                f.write(f"  Weight:   {props.weight} kg\n" if props.weight else "  Weight:   N/A\n")
                f.write(f"  Class:    {props.tekla_class}\n")
                f.write(f"  GUID:     {props.guid}\n\n")
        print(f"\n✅ Report saved to: {filename}")
    
    print_header("✨ Done!")
    
except FileNotFoundError as e:
    print(f"\n❌ Configuration Error: {e}")
    print("💡 Make sure you're running from D:\\VS\\TeklaMCPServer")
    
except Exception as e:
    print(f"\n❌ Error: {e}")
    print("\n💡 Make sure:")
    print("   • Tekla Structures 2023 is running")
    print("   • A model is open in Tekla")
    print("   • You're running from the project directory")
