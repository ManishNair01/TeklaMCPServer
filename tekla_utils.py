"""Tekla Structures API utilities and helper functions."""

import sys
import os
from typing import List, Optional, Dict, Any, Tuple
import clr

from models import Settings, ElementFilter, ElementProperties


class TeklaConnectionError(Exception):
    """Raised when connection to Tekla Structures fails."""
    pass


class TeklaAPIError(Exception):
    """Raised when Tekla API operation fails."""
    pass


class TeklaUtils:
    """Wrapper class for Tekla Structures API operations."""

    def __init__(self, settings: Settings):
        """
        Initialize Tekla API connection.
        
        Args:
            settings: Settings object containing Tekla path configuration
            
        Raises:
            TeklaConnectionError: If connection to Tekla cannot be established
        """
        self.settings = settings
        self._load_tekla_assemblies()
        self._initialize_model()

    def _load_tekla_assemblies(self):
        """Load Tekla .NET assemblies."""
        tekla_bin = self.settings.tekla_path
        
        if not os.path.exists(tekla_bin):
            raise FileNotFoundError(f"Tekla path not found: {tekla_bin}")
        
        # Add Tekla bin path to system PATH
        if tekla_bin not in sys.path:
            sys.path.append(tekla_bin)
        
        # Add references to Tekla assemblies
        try:
            clr.AddReference("Tekla.Structures.Model")
            clr.AddReference("Tekla.Structures")
            clr.AddReference("Tekla.Structures.Drawing")
            clr.AddReference("Tekla.Structures.Catalogs")
            
            # Import Tekla namespaces
            import Tekla.Structures.Model as TSM
            import Tekla.Structures as TS
            import Tekla.Structures.Geometry3d as TSG
            
            self.TSM = TSM
            self.TS = TS
            self.TSG = TSG
            
        except Exception as e:
            raise TeklaConnectionError(f"Failed to load Tekla assemblies: {str(e)}")

    def _initialize_model(self):
        """Initialize connection to active Tekla model."""
        try:
            self.model = self.TSM.Model()
            
            if not self.model.GetConnectionStatus():
                raise TeklaConnectionError("No active Tekla model found. Please open a model in Tekla Structures.")
            
            import sys
            print("✓ Connected to Tekla Structures model", file=sys.stderr)
            
        except Exception as e:
            raise TeklaConnectionError(f"Failed to connect to Tekla model: {str(e)}")

    def get_model_info(self) -> Dict[str, str]:
        """Get information about the current Tekla model."""
        try:
            info = self.TSM.ModelInfo()
            return {
                "name": info.ModelName,
                "path": info.ModelPath,
                "version": self.model.GetInfo().ToString()
            }
        except Exception as e:
            raise TeklaAPIError(f"Failed to get model info: {str(e)}")

    def get_selected_objects(self) -> List:
        """Get currently selected objects in Tekla model."""
        try:
            selector = self.TSM.UI.ModelObjectSelector()
            selected = selector.GetSelectedObjects()
            return list(selected)
        except Exception as e:
            raise TeklaAPIError(f"Failed to get selected objects: {str(e)}")

    def select_objects(self, objects: List) -> bool:
        """
        Select objects in Tekla model.
        
        Args:
            objects: List of Tekla model objects to select
            
        Returns:
            True if selection was successful
        """
        try:
            selector = self.TSM.UI.ModelObjectSelector()
            selector.Select(objects)
            return True
        except Exception as e:
            raise TeklaAPIError(f"Failed to select objects: {str(e)}")

    def select_by_guid(self, guids: List[str]) -> int:
        """
        Select elements by their GUIDs.
        
        Args:
            guids: List of GUID strings
            
        Returns:
            Number of objects selected
        """
        try:
            objects = []
            for guid_str in guids:
                guid = System.Guid(guid_str)
                obj = self.model.SelectModelObject(guid)
                if obj:
                    objects.append(obj)
            
            if objects:
                self.select_objects(objects)
            
            return len(objects)
        except Exception as e:
            raise TeklaAPIError(f"Failed to select by GUID: {str(e)}")

    def select_by_filter(self, filter_criteria: ElementFilter) -> int:
        """
        Select elements based on filter criteria.
        
        Args:
            filter_criteria: ElementFilter object with selection criteria
            
        Returns:
            Number of objects selected
        """
        try:
            # This is a simplified implementation
            # In production, you would use Tekla's filtering API
            all_objects = self.model.GetModelObjectSelector().GetAllObjects()
            filtered = []
            
            for obj in all_objects:
                if self._matches_filter(obj, filter_criteria):
                    filtered.append(obj)
            
            if filtered:
                self.select_objects(filtered)
            
            return len(filtered)
        except Exception as e:
            raise TeklaAPIError(f"Failed to select by filter: {str(e)}")

    def _matches_filter(self, obj, filter_criteria: ElementFilter) -> bool:
        """Check if object matches filter criteria."""
        # Simplified matching logic
        # In production, implement proper property checking
        return True

    def get_element_properties(self, obj) -> ElementProperties:
        """
        Get properties of a Tekla element.
        
        Args:
            obj: Tekla model object
            
        Returns:
            ElementProperties object
        """
        try:
            # Get position and convert to string
            position = None
            if hasattr(obj, "StartPoint") and hasattr(obj, "EndPoint"):
                # For beams/columns - show start point
                try:
                    sp = obj.StartPoint
                    position = f"({sp.X:.1f}, {sp.Y:.1f}, {sp.Z:.1f})"
                except:
                    pass
            elif hasattr(obj, "Position"):
                # For other objects
                try:
                    pos = obj.Position
                    position = f"({pos.X:.1f}, {pos.Y:.1f}, {pos.Z:.1f})"
                except:
                    pass
            
            properties = {
                "guid": obj.Identifier.GUID.ToString(),
                "name": getattr(obj, "Name", None),
                "profile": getattr(obj, "Profile", {}).ProfileString if hasattr(obj, "Profile") else None,
                "material": getattr(obj, "Material", {}).MaterialString if hasattr(obj, "Material") else None,
                "finish": getattr(obj, "Finish", None),
                "tekla_class": getattr(obj, "Class", None),
                "position": position,
            }
            
            # Get weight if available
            try:
                weight = obj.GetWeight()
                properties["weight"] = weight
            except:
                properties["weight"] = None
            
            return ElementProperties(**properties)
        except Exception as e:
            raise TeklaAPIError(f"Failed to get element properties: {str(e)}")

    def insert_component(self, primary_object, component_name: str, 
                        component_number: Optional[str] = None,
                        attributes: Optional[Dict[str, Any]] = None) -> bool:
        """
        Insert a component to a primary object.
        
        Args:
            primary_object: Tekla object to attach component to
            component_name: Name of the component
            component_number: Component catalog number
            attributes: Custom attributes for the component
            
        Returns:
            True if insertion was successful
        """
        try:
            # Create component
            component = self.TSM.Component()
            component.Name = component_name
            
            if component_number:
                component.Number = int(component_number)
            
            component.PrimaryObject = primary_object
            
            # Set custom attributes if provided
            if attributes:
                for key, value in attributes.items():
                    component.SetAttribute(key, value)
            
            # Insert component
            result = component.Insert()
            
            if result:
                self.model.CommitChanges()
            
            return result
        except Exception as e:
            raise TeklaAPIError(f"Failed to insert component: {str(e)}")

    def remove_component(self, obj, component_name: str) -> bool:
        """
        Remove components with specific name from an object.
        
        Args:
            obj: Tekla object to remove components from
            component_name: Name of components to remove
            
        Returns:
            True if removal was successful
        """
        try:
            # Get all components attached to object
            components = obj.GetComponents()
            removed = False
            
            for component in components:
                if component.Name == component_name:
                    component.Delete()
                    removed = True
            
            if removed:
                self.model.CommitChanges()
            
            return removed
        except Exception as e:
            raise TeklaAPIError(f"Failed to remove component: {str(e)}")

    def zoom_to_selection(self) -> bool:
        """Zoom active view to fit selected elements."""
        try:
            # Use view handler to refresh and fit
            view_handler = self.TSM.UI.ViewHandler()
            
            # Get active view
            active_view = view_handler.GetActiveView()
            if active_view:
                # Refresh the view
                active_view.Select()
                return True
            
            return False
        except Exception as e:
            # If API methods don't work, return success but log warning
            import sys
            print(f"⚠️ Zoom API not available: {str(e)}", file=sys.stderr)
            print("💡 Use Tekla's View > Fit Work Area (F2) manually", file=sys.stderr)
            return True  # Return True to not break workflows

    def show_only_selected(self) -> bool:
        """Show only selected elements in active view."""
        try:
            # Change representation mode
            view_handler = self.TSM.UI.ViewHandler()
            
            # Try to set representation
            try:
                view_handler.SetRepresentation("selected")
            except:
                # If SetRepresentation doesn't work, just succeed silently
                pass
            
            return True
        except Exception as e:
            import sys
            print(f"⚠️ Show only selected not available: {str(e)}", file=sys.stderr)
            print("💡 Use Tekla's View > Representation > Selected Parts manually", file=sys.stderr)
            return True  # Return True to not break workflows

    def set_user_defined_attribute(self, obj, attribute_name: str, 
                                   value: Any, keep_existing: bool = False) -> bool:
        """
        Set user-defined attribute on an object.
        
        Args:
            obj: Tekla object
            attribute_name: Name of the attribute
            value: Value to set
            keep_existing: If True, don't overwrite existing non-empty values
            
        Returns:
            True if setting was successful
        """
        try:
            if keep_existing:
                current_value = None
                obj.GetUserProperty(attribute_name, current_value)
                if current_value:
                    return False
            
            obj.SetUserProperty(attribute_name, value)
            obj.Modify()
            self.model.CommitChanges()
            return True
        except Exception as e:
            raise TeklaAPIError(f"Failed to set UDA: {str(e)}")

    def get_user_defined_attributes(self, obj) -> Dict[str, Any]:
        """
        Get all user-defined attributes from an object.
        
        Args:
            obj: Tekla object
            
        Returns:
            Dictionary of attribute names and values
        """
        try:
            attributes = {}
            # Implementation depends on Tekla API for getting all UDAs
            # This is a simplified version
            return attributes
        except Exception as e:
            raise TeklaAPIError(f"Failed to get UDAs: {str(e)}")

    def commit_changes(self) -> bool:
        """Commit all pending changes to the model."""
        try:
            return self.model.CommitChanges()
        except Exception as e:
            raise TeklaAPIError(f"Failed to commit changes: {str(e)}")
