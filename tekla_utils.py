"""Tekla Structures API utilities and helper functions."""

import sys
import os
import glob
from operator import attrgetter
from typing import List, Optional, Dict, Any, Tuple
import clr
import System
from System.Collections import ArrayList, Hashtable

from models import Settings, ElementFilter, ElementProperties, ElementTypes
from exporters import PartRecord, SolidRecord, orient_face


# Material catalog types, as named in exports.
MATERIAL_TYPES = {
    "MATERIAL_STEEL": "Steel",
    "MATERIAL_CONCRETE": "Concrete",
    "MATERIAL_REBAR": "Rebar",
    "MATERIAL_TIMBER": "Timber",
    "MATERIAL_MISC": "Miscellaneous",
}


# Shear connection numbers. Tekla leaves a connection unnamed unless it is given
# one, and remove_components finds them by name.
CONNECTION_NAMES = {
    141: "Clip angle",
    142: "Two sided end plate",
    143: "Two sided clip angle",
    144: "End plate",
    146: "Shear plate simple",
    147: "Welded to top flange",
    149: "Welded to top flange S",
    184: "Full depth",
}


# Where each filter criterion is read from on a Tekla part (phase is a method call).
PART_FIELDS = {
    "tekla_class": attrgetter("Class"),
    "name": attrgetter("Name"),
    "profile": attrgetter("Profile.ProfileString"),
    "material": attrgetter("Material.MaterialString"),
    "finish": attrgetter("Finish"),
}


def _keys(table) -> List:
    """The keys of a .NET Hashtable (or of a dict)."""
    return list(table.Keys) if hasattr(table, "Keys") else list(table)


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

        # Tekla 2026 keeps Tekla.Structures.dll here instead of in bin
        net48_runtime = os.path.join(tekla_bin, "Net48Runtime")
        if os.path.isdir(net48_runtime) and net48_runtime not in sys.path:
            sys.path.append(net48_runtime)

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
            import Tekla.Structures.Catalogs as TSC
            import Tekla.Structures.Model.Operations as TSO

            self.TSM = TSM
            self.TS = TS
            self.TSG = TSG
            self.TSC = TSC
            self.TSO = TSO
            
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
            # A new ModelInfo() is blank; the open model's details come from GetInfo()
            info = self.model.GetInfo()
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

    def zoom_to_selection(self, margin: float = 500.0) -> int:
        """
        Zoom model views to fit the selected parts.

        The selected views are zoomed, or every visible view if none is
        selected. Only the camera changes, never the model.

        Args:
            margin: Space to leave around the parts, in mm

        Returns:
            Number of views zoomed

        Raises:
            ValueError: If no part is selected
            TeklaAPIError: If no view is open or Tekla does not zoom any
        """
        parts = [obj for obj in self.get_selected_objects()
                 if isinstance(obj, self.TSM.Part)]
        if not parts:
            raise ValueError("No parts are selected. Select parts first.")

        try:
            solids = [part.GetSolid() for part in parts]
            low = [min(getattr(s.MinimumPoint, axis) for s in solids) - margin
                   for axis in "XYZ"]
            high = [max(getattr(s.MaximumPoint, axis) for s in solids) + margin
                    for axis in "XYZ"]
            box = self.TSG.AABB(self.TSG.Point(*low), self.TSG.Point(*high))

            handler = self.TSM.UI.ViewHandler
            views = (self._read_all(handler.GetSelectedViews())
                     or self._read_all(handler.GetVisibleViews()))
            zoomed = sum(bool(handler.ZoomToBoundingBox(view, box))
                         for view in views)
        except Exception as e:
            raise TeklaAPIError(f"Failed to zoom to selection: {str(e)}")

        if not views:
            raise TeklaAPIError("No model view is open.")
        if not zoomed:
            raise TeklaAPIError("Tekla did not zoom any view.")
        return zoomed

    @staticmethod
    def _read_all(enumerator) -> List:
        """Read a Tekla enumerator into a list."""
        items = []
        while enumerator.MoveNext():
            items.append(enumerator.Current)
        return items

    def select_objects(self, objects: List) -> bool:
        """
        Select objects in Tekla model.
        
        Args:
            objects: List of Tekla model objects to select
            
        Returns:
            True if selection was successful

        Raises:
            TeklaAPIError: If Tekla does not accept the selection
        """
        try:
            # Tekla takes a .NET ArrayList; a Python list is rejected.
            items = ArrayList()
            for obj in objects:
                items.Add(obj)
            accepted = self.TSM.UI.ModelObjectSelector().Select(items)
        except Exception as e:
            raise TeklaAPIError(f"Failed to select objects: {str(e)}")
        if not accepted:
            raise TeklaAPIError("Tekla did not accept the selection.")
        return True

    def select_by_guid(self, guids: List[str]) -> int:
        """
        Select elements by their GUIDs.
        
        Args:
            guids: List of GUID strings
            
        Returns:
            Number of objects found and selected

        Raises:
            ValueError: If a string is not a GUID (nothing is selected)
        """
        identifiers = []
        for guid_str in guids:
            try:
                identifiers.append(self.TS.Identifier(System.Guid(guid_str)))
            except System.FormatException:
                raise ValueError(f"Not a valid GUID: {guid_str!r}")

        try:
            objects = []
            for identifier in identifiers:
                obj = self.model.SelectModelObject(identifier)
                if obj is not None:
                    objects.append(obj)

            if objects:
                self.select_objects(objects)

            return len(objects)
        except Exception as e:
            raise TeklaAPIError(f"Failed to select by GUID: {str(e)}")

    def select_by_filter(self, filter_criteria: ElementFilter,
                         element_types: Optional[ElementTypes] = None) -> int:
        """
        Select the parts that meet every filter criterion.

        Text is compared ignoring case. If no part matches, the current
        selection is left as it is.

        Args:
            filter_criteria: ElementFilter object with selection criteria
            element_types: Maps element type names to Tekla classes;
                           read from config/element_types.json if not given

        Returns:
            Number of parts selected

        Raises:
            ValueError: If no criterion is given or the element type is unknown
        """
        wanted = filter_criteria.model_dump(exclude_none=True)
        if not wanted:
            raise ValueError("Give at least one filter criterion; an empty filter "
                             "would select the whole model.")

        type_name = wanted.pop("element_type", None)
        if type_name is not None:
            element_types = element_types or ElementTypes.load()
            classes = {name.casefold(): element_type.tekla_class
                       for name, element_type in element_types.element_types.items()}
            if type_name.strip().casefold() not in classes:
                raise ValueError(f"Unknown element type {type_name!r}. "
                                 f"Known types: {', '.join(classes)}.")
            wanted["tekla_class"] = classes[type_name.strip().casefold()]

        try:
            all_objects = self.model.GetModelObjectSelector().GetAllObjects()
            matches = [obj for obj in all_objects if self._matches_filter(obj, wanted)]

            if matches:
                self.select_objects(matches)

            return len(matches)
        except Exception as e:
            raise TeklaAPIError(f"Failed to select by filter: {str(e)}")

    def _matches_filter(self, obj, wanted: Dict[str, Any]) -> bool:
        """Check whether obj is a part that meets every criterion."""
        if not isinstance(obj, self.TSM.Part):
            return False

        for field, value in wanted.items():
            if field == "phase":
                found, phase = obj.GetPhase(None)  # .NET out parameter
                actual = phase.PhaseNumber if found else None
            else:
                actual = PART_FIELDS[field](obj)

            if str(actual).strip().casefold() != str(value).strip().casefold():
                return False

        return True

    def get_export_parts(self, whole_model: bool = False) -> List:
        """
        Get the parts to export: the selected ones, or every part in the model.

        Raises:
            ValueError: If there is no part to export
        """
        if whole_model:
            try:
                objects = self.model.GetModelObjectSelector().GetAllObjects()
                parts = [obj for obj in objects if isinstance(obj, self.TSM.Part)]
            except Exception as e:
                raise TeklaAPIError(f"Failed to read the model: {str(e)}")
            if not parts:
                raise ValueError("The model has no parts.")
        else:
            parts = [obj for obj in self.get_selected_objects()
                     if isinstance(obj, self.TSM.Part)]
            if not parts:
                raise ValueError("No parts are selected. Select parts first, or "
                                 "set whole_model to true.")
        return parts

    def get_part_records(self, parts: List) -> List[PartRecord]:
        """Read the part list data of each part. Does not change the model."""
        material_types = {}
        records = []
        try:
            for part in parts:
                material = part.Material.MaterialString
                if material not in material_types:
                    material_types[material] = self._material_type(material)

                # Profile type "B" is a plate; its smaller side is the thickness
                thickness = None
                if self._report(part, "PROFILE_TYPE", "") == "B":
                    sides = [self._report(part, side, 0.0)
                             for side in ("HEIGHT", "WIDTH")]
                    thickness = min((s for s in sides if s), default=None)

                records.append(PartRecord(
                    guid=part.Identifier.GUID.ToString(),
                    name=part.Name,
                    profile=part.Profile.ProfileString,
                    material=material,
                    material_type=material_types[material],
                    part_class=part.Class,
                    length=self._report(part, "LENGTH", 0.0),
                    weight=self._report(part, "WEIGHT", 0.0),
                    plate_thickness=thickness,
                ))
        except Exception as e:
            raise TeklaAPIError(f"Failed to read part data: {str(e)}")
        return records

    @staticmethod
    def _report(obj, name: str, default):
        """A report property of a model object, or None if it has none."""
        found, value = obj.GetReportProperty(name, default)  # .NET ref parameter
        return value if found else None

    def _material_type(self, material: str) -> str:
        """Steel, Concrete, etc. as the material catalog has it."""
        item = self.TSC.MaterialItem()
        if not item.Select(material):
            return "Unknown"
        return MATERIAL_TYPES.get(item.Type.ToString(), "Unknown")

    def get_part_solids(self, parts: List) -> List[SolidRecord]:
        """
        Read the faces of each part's solid, cuts and holes included, in global
        coordinates. Does not change the model or its work plane.
        """
        try:
            # Solids come in work plane coordinates
            to_global = (self.model.GetWorkPlaneHandler()
                         .GetCurrentTransformationPlane()
                         .TransformationMatrixToGlobal)
            solids = []
            for part in parts:
                faces = []
                face_enumerator = part.GetSolid().GetFaceEnumerator()
                while face_enumerator.MoveNext():
                    faces.append(self._read_face(face_enumerator.Current, to_global))
                solids.append(SolidRecord(
                    guid=part.Identifier.GUID.ToString(),
                    name=f"{part.Name} {part.Profile.ProfileString}".strip(),
                    faces=faces,
                ))
        except Exception as e:
            raise TeklaAPIError(f"Failed to read part solids: {str(e)}")
        return solids

    def _read_face(self, face, to_global) -> List:
        """The loops of a solid face as lists of global (x, y, z) points."""
        loops, moved = [], {}
        loop_enumerator = face.GetLoopEnumerator()
        while loop_enumerator.MoveNext():
            vertices = loop_enumerator.Current.GetVertexEnumerator()
            loop = []
            while vertices.MoveNext():
                vertex = vertices.Current
                local = (vertex.X, vertex.Y, vertex.Z)
                point = to_global.Transform(self.TSG.Point(*local))
                moved[local] = (point.X, point.Y, point.Z)
                loop.append(local)
            loops.append(loop)

        # Orient against the face normal before leaving work plane coordinates
        normal = (face.Normal.X, face.Normal.Y, face.Normal.Z)
        return [[moved[p] for p in loop] for loop in orient_face(loops, normal)]

    def export_ifc(self, path: str, whole_model: bool = False) -> bool:
        """
        Write an IFC4 Reference View file with Tekla's own IFC exporter.

        Exports the whole model, or whatever is selected in Tekla. Does not
        change the model.

        Args:
            path: Full path of the .ifc file

        Returns:
            True if Tekla's default property sets, which carry weights and
            other quantities, were found and included

        Raises:
            TeklaAPIError: If Tekla does not write the file
        """
        operation = self.TSO.Operation
        property_file = self._ifc_property_file()
        written_before = self._modified_time(path)
        try:
            flags = operation.IFCExportFlags()
            flags.IsBoltsEnabled = True
            flags.IsWeldsEnabled = True
            flags.IsRebarsEnabled = True
            flags.IncludeAssemblyHierarchy = True

            property_sets = System.Collections.Generic.List[System.String]()
            if property_file:
                property_sets.Add(property_file)

            export = (operation.CreateIFC4ExportFromAll if whole_model
                      else operation.CreateIFC4ExportFromSelected)
            exported = export(
                path,
                operation.IFCExportViewTypeEnum.REFERENCE_VIEW,
                operation.IFCExportVersionEnum.IFC4,
                System.Collections.Generic.List[System.String](),  # no overrides
                property_sets,
                operation.ExportBasePoint.GLOBAL,
                "__Name__",       # layer names
                "ByObjectClass",  # colours
                flags,
                "")               # no base point
        except Exception as e:
            raise TeklaAPIError(f"Failed to export IFC: {str(e)}")

        if not exported or self._modified_time(path) in (None, written_before):
            raise TeklaAPIError("Tekla did not write the IFC file. "
                                "See Tekla's session history log.")
        return property_file is not None

    def _ifc_property_file(self) -> Optional[str]:
        """Tekla's default IFC4 Reference View property sets, if installed."""
        found, data_dir = self.TS.TeklaStructuresSettings.GetAdvancedOption(
            "XSDATADIR", System.String(""))
        if not found:
            return None
        path = os.path.join(data_dir, "Environments", "common", "collaboration",
                            "ifc", "Reference view default properties (IFC4).xml")
        return path if os.path.isfile(path) else None

    @staticmethod
    def _modified_time(path: str) -> Optional[int]:
        return os.stat(path).st_mtime_ns if os.path.exists(path) else None

    def create_report(self, template: str, path: str,
                      selected_only: bool = False) -> bool:
        """
        Ask Tekla for a report from a template in the model or template folder.

        Tekla writes the file in the background, so it may not exist yet when
        this returns. Does not change the model.

        Returns:
            True if Tekla accepted the request
        """
        operation = self.TSO.Operation
        create = (operation.CreateReportFromSelected if selected_only
                  else operation.CreateReportFromAll)
        try:
            return bool(create(template, path, "", "", ""))
        except Exception as e:
            raise TeklaAPIError(f"Failed to create report {template!r}: {str(e)}")

    def is_numbering_up_to_date(self) -> bool:
        """False if parts or assemblies still need numbering."""
        try:
            return bool(self.TSO.Operation.IsNumberingUpToDateAll())
        except Exception as e:
            raise TeklaAPIError(f"Failed to check numbering: {str(e)}")

    def select_by_filter_name(self, filter_name: str) -> int:
        """
        Select what a saved Tekla selection filter matches.

        If nothing matches, the current selection is left as it is.

        Args:
            filter_name: Name of a saved filter, without ".SObjGrp"

        Returns:
            Number of objects selected

        Raises:
            ValueError: If there is no filter with that name
        """
        folders = self._settings_folders()
        if not any(os.path.isfile(os.path.join(folder, f"{filter_name}.SObjGrp"))
                   for folder in folders):
            known = sorted({os.path.splitext(os.path.basename(path))[0]
                            for folder in folders
                            for path in glob.glob(os.path.join(
                                glob.escape(folder), "*.SObjGrp"))})
            raise ValueError(f"There is no selection filter {filter_name!r}. "
                             f"Known filters: {', '.join(known) or 'none found'}.")

        try:
            selector = self.model.GetModelObjectSelector()
            matches = self._read_all(selector.GetObjectsByFilterName(filter_name))
            if not matches:
                return 0
            self.select_objects(matches)
            return len(self.get_selected_objects())
        except Exception as e:
            raise TeklaAPIError(f"Failed to apply filter {filter_name!r}: {str(e)}")

    def show_only_selected(self, unselected: str = "hidden") -> int:
        """
        Show only the selected objects in the current view.

        Only the view changes, never the model.

        Args:
            unselected: What happens to everything else: "hidden",
                        "transparent" or "sticks"

        Returns:
            Number of selected objects

        Raises:
            ValueError: If nothing is selected or the mode is unknown
            TeklaAPIError: If no model view is active
        """
        modes = {"hidden": "Hidden", "transparent": "Transparent",
                 "sticks": "AsSticks"}
        if unselected not in modes:
            raise ValueError(f"Unknown mode {unselected!r}. "
                             f"Use one of: {', '.join(modes)}.")
        count = len(self.get_selected_objects())
        if not count:
            raise ValueError("Nothing is selected. Select objects first.")

        try:
            view = self.TSM.UI.ViewHandler.GetActiveView()
            if view is not None:
                operation = self.TSO.Operation
                # Returns nothing, so there is no result to check
                operation.ShowOnlySelected(
                    getattr(operation.UnselectedModeEnum, modes[unselected]))
        except Exception as e:
            raise TeklaAPIError(f"Failed to show only the selection: {str(e)}")
        if view is None:
            raise TeklaAPIError("No model view is active.")
        return count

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
            
            # Weight (kg) is a report property; Tekla parts have no GetWeight()
            found, weight = obj.GetReportProperty("WEIGHT", 0.0)  # .NET ref parameter
            properties["weight"] = round(weight, 2) if found else None

            return ElementProperties(**properties)
        except Exception as e:
            raise TeklaAPIError(f"Failed to get element properties: {str(e)}")

    def create_connection(self, number: int, main_guid: str,
                          secondary_guids: List[str],
                          attributes_file: Optional[str] = None) -> Dict[str, Any]:
        """
        Connect secondary parts to a main part with a Tekla system connection.

        Args:
            number: Component number, such as 146 (shear plate simple)
            main_guid: GUID of the part that is connected to
            secondary_guids: GUIDs of the parts being connected
            attributes_file: Name of a saved connection setting, such as "standard"

        Returns:
            The new connection's "guid", "name", "status" ("ok", "warning",
            "error" or "unknown") and how many "parts", "bolt_groups" and
            "welds" Tekla built for it

        Raises:
            ValueError: If the GUIDs or the setting cannot be used
                (the model is not changed)
            TeklaAPIError: If Tekla does not create the connection, or builds
                no parts, bolts or welds for it (it is then removed)
        """
        number = int(number)
        if not secondary_guids:
            raise ValueError("Give at least one secondary part.")
        guids = [main_guid] + list(secondary_guids)
        if len({guid.lower() for guid in guids}) != len(guids):
            raise ValueError("The main and secondary parts must all be different.")

        main, *secondaries = [self._get_part(guid) for guid in guids]

        # Tekla "loads" a setting that does not exist and uses its defaults
        if attributes_file and not self._setting_exists(number, attributes_file):
            raise ValueError(
                f"There is no setting {attributes_file!r} for connection "
                f"{number}. Nothing was changed."
            )

        try:
            connection = self.TSM.Connection()
            connection.Number = number
            connection.Name = CONNECTION_NAMES.get(number, f"Connection {number}")
            connection.SetPrimaryObject(main)
            if len(secondaries) == 1:
                connection.SetSecondaryObject(secondaries[0])
            else:
                items = ArrayList()
                for part in secondaries:
                    items.Add(part)
                connection.SetSecondaryObjects(items)

            if attributes_file and not connection.LoadAttributesFromFile(attributes_file):
                raise ValueError(
                    f"Tekla could not load the setting {attributes_file!r} for "
                    f"connection {number}. Nothing was changed."
                )

            if not connection.Insert():
                raise TeklaAPIError(
                    f"Tekla did not create connection {number}. "
                    "Check that the number exists and suits these parts."
                )
            self.model.CommitChanges()

            # Read it back: Tekla sets the status while creating it
            connection.Select()
            status = str(connection.Status).replace("STATUS_", "").lower()
            built = self._count_built(connection)

            # Tekla accepts unknown numbers and unsuitable parts, leaving an
            # empty connection (or just a trimmed beam end) behind
            if not any(built.values()):
                removed = connection.Delete()
                self.model.CommitChanges()
                raise TeklaAPIError(
                    f"Connection {number} built no plates, bolts or welds "
                    f"(status {status}), so it does not suit these parts or the "
                    "number does not exist. " +
                    ("It was removed." if removed else
                     "Removing it FAILED: delete it in the model.")
                )

            return {
                "guid": connection.Identifier.GUID.ToString(),
                "name": connection.Name,
                "status": status,
                **built,
            }
        except (ValueError, TeklaAPIError):
            raise
        except Exception as e:
            raise TeklaAPIError(f"Failed to create connection {number}: {str(e)}")

    def _count_built(self, connection) -> Dict[str, int]:
        """How many parts, bolt groups and welds a connection made."""
        kinds = {"parts": self.TSM.Part, "bolt_groups": self.TSM.BoltGroup,
                 "welds": self.TSM.BaseWeld}
        counts = dict.fromkeys(kinds, 0)
        children = connection.GetChildren()
        while children.MoveNext():
            for key, kind in kinds.items():
                if isinstance(children.Current, kind):
                    counts[key] += 1
        return counts

    def _setting_exists(self, number: int, name: str) -> bool:
        """Whether a saved setting (name.j<number>) is where Tekla looks."""
        return any(os.path.isfile(os.path.join(folder, f"{name}.j{number}"))
                   for folder in self._settings_folders())

    def _settings_folders(self) -> List[str]:
        """The folders Tekla reads saved settings and filters from."""
        model = self.model.GetInfo().ModelPath
        folders = [os.path.join(model, "attributes"), model]
        for option in ("XS_PROJECT", "XS_FIRM", "XS_SYSTEM"):
            found, value = self.TS.TeklaStructuresSettings.GetAdvancedOption(option, "")
            if found:
                folders += [folder for folder in value.split(";") if folder]
        return folders

    def _get_part(self, guid: str):
        """The part with this GUID. Raises ValueError if there is none."""
        try:
            identifier = self.TS.Identifier(System.Guid(guid))
        except System.FormatException:
            raise ValueError(f"Not a valid GUID: {guid!r}")
        obj = self.model.SelectModelObject(identifier)
        if not isinstance(obj, self.TSM.Part):
            raise ValueError(f"No part with GUID {guid} in the model.")
        return obj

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
            # .NET ref parameter: pythonnet hands back the filled table
            _, values = obj.GetAllUserProperties(Hashtable())
            return {str(key): values[key] for key in _keys(values)}
        except Exception as e:
            raise TeklaAPIError(f"Failed to get UDAs: {str(e)}")

    def commit_changes(self) -> bool:
        """Commit all pending changes to the model."""
        try:
            return self.model.CommitChanges()
        except Exception as e:
            raise TeklaAPIError(f"Failed to commit changes: {str(e)}")
