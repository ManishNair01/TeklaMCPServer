"""Tekla Structures API utilities and helper functions."""

import sys
import os
import glob
import math
import re
import time
from contextlib import contextmanager
from operator import attrgetter
from typing import List, Optional, Dict, Any, Tuple
import clr
import System
from System.Collections import ArrayList, Hashtable

from models import Settings, ElementFilter, ElementProperties, ElementTypes
from exporters import PartRecord, SolidRecord, orient_face


# User attribute that marks what create_members made.
MEMBER_BATCH = "MCP_BATCH"

# Material catalog types, as named in exports.
MATERIAL_TYPES = {
    "MATERIAL_STEEL": "Steel",
    "MATERIAL_CONCRETE": "Concrete",
    "MATERIAL_REBAR": "Rebar",
    "MATERIAL_TIMBER": "Timber",
    "MATERIAL_MISC": "Miscellaneous",
}


# Shear connection numbers. Tekla leaves a connection unnamed unless it is given
# one, and remove_components can then find them by name.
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


# The Open API has no call for numbering, so a macro runs Tekla's own command.
NUMBERING_MACROS = {
    False: ("MCP_NumberModified.cs", "Numbering.NumberModifiedObjects"),
    True: ("MCP_NumberSelected.cs", "Numbering.NumberSeriesOfSelectedObjects"),
}
MACRO_SOURCE = """// Written by the Tekla MCP server, which runs it to number the model.
#pragma warning disable 1633
#pragma reference "Tekla.Macros.Wpf.Runtime"
#pragma reference "Tekla.Macros.Runtime"
#pragma warning restore 1633

namespace UserMacros {
    public sealed class Macro {
        [Tekla.Macros.Runtime.MacroEntryPointAttribute()]
        public static void Run(Tekla.Macros.Runtime.IMacroRuntime runtime) {
            Tekla.Macros.Wpf.Runtime.IWpfMacroHost wpf =
                runtime.Get<Tekla.Macros.Wpf.Runtime.IWpfMacroHost>();
            wpf.InvokeCommand("CommandRepository", "COMMAND");
        }
    }
}
"""


# Parts of this class are used to cut other parts
CUTTING_CLASS = "0"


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
            import Tekla.Structures.Drawing as TSD

            self.TSM = TSM
            self.TS = TS
            self.TSG = TSG
            self.TSC = TSC
            self.TSO = TSO
            self.TSD = TSD
            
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

    def run_numbering(self, selected_only: bool = False,
                      timeout: float = 300) -> Dict[str, Any]:
        """
        Run Tekla's numbering. Tekla saves the model when it does this, and
        may list the changed numbers in its Numbering window, which saves them
        when the user presses Save numbers or its countdown ends. While that
        window is open Tekla ignores further numbering, and its Cancel button
        undoes every model change made since the numbering.

        Args:
            selected_only: Number only the series of the selected parts (every
                           part in those series), not everything that has changed
            timeout: Seconds to wait for Tekla to finish

        Returns:
            "ran" (False if there was nothing to number), how many "parts"
            were looked at, and how many are still "unnumbered"

        Raises:
            ValueError: If selected_only and no part is selected
            TeklaAPIError: If numbering is not allowed, the macro cannot be
                           written or run, or Tekla does not finish
        """
        operation = self.TSO.Operation
        selected = self._selected_parts() if selected_only else None

        def up_to_date():
            if selected_only:
                return all(operation.IsNumberingUpToDate(part) for part in selected)
            return self.is_numbering_up_to_date()

        ran = False
        if not up_to_date():
            if not operation.IsNumberingAllowed():
                raise TeklaAPIError("Tekla does not allow numbering in this "
                                    "configuration.")
            name = self._numbering_macro(selected_only)
            try:
                if not operation.RunMacro(name):
                    raise TeklaAPIError(f"Tekla did not find the macro {name}.")
                deadline = time.monotonic() + timeout
                while operation.IsMacroRunning() and time.monotonic() < deadline:
                    time.sleep(0.5)
                # An ignored command looks like a finished one, so do not wait long
                settle = min(deadline, time.monotonic() + 10)
                while not up_to_date():
                    if time.monotonic() >= settle:
                        raise TeklaAPIError(
                            "Numbering did not finish. Tekla may still be showing its "
                            "Numbering window from an earlier run: press Save numbers "
                            "or Cancel there, then try again. Otherwise the numbering "
                            "settings may leave some objects out.")
                    time.sleep(0.5)
            except TeklaAPIError:
                raise
            except Exception as e:
                raise TeklaAPIError(f"Failed to run numbering: {str(e)}")
            ran = True

        parts = selected if selected_only else self._all_parts()
        unnumbered = sum("?" in str(self._report(part, "PART_POS", "") or "?")
                         for part in parts)
        return {"ran": ran, "parts": len(parts), "unnumbered": unnumbered}

    def _numbering_macro(self, selected_only: bool) -> str:
        """Put the numbering macro where Tekla looks for it; returns its name."""
        name, command = NUMBERING_MACROS[selected_only]
        source = MACRO_SOURCE.replace("COMMAND", command)
        found, folders = self.TS.TeklaStructuresSettings.GetAdvancedOption(
            "XS_MACRO_DIRECTORY", System.String(""))
        # RunMacro looks for modeling macros in this subfolder
        places = [os.path.join(os.path.normpath(folder), "modeling")
                  for folder in (folders.split(";") if found else []) if folder]
        place = next((folder for folder in places if os.path.isdir(folder)), None)
        if place is None:
            raise TeklaAPIError("Tekla's macro folder (XS_MACRO_DIRECTORY) was not found.")

        path = os.path.join(place, name)
        try:
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as handle:
                    if handle.read() == source:
                        return name
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(source)
        except OSError as e:
            raise TeklaAPIError(f"Could not write the numbering macro {path}: {e}")
        return name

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

    def select_assemblies_or_main_parts(self, selection_type: str) -> Tuple[int, int]:
        """
        Widen the selection to whole assemblies, or narrow it to main parts.

        Args:
            selection_type: "assemblies" (every part of each assembly) or
                            "main_parts"

        Returns:
            Number of assemblies, and number of parts selected

        Raises:
            ValueError: If no part is selected
        """
        if selection_type not in ("assemblies", "main_parts"):
            raise ValueError("selection_type must be 'assemblies' or 'main_parts'.")

        selected = [obj for obj in self.get_selected_objects()
                    if isinstance(obj, (self.TSM.Part, self.TSM.Assembly))]
        if not selected:
            raise ValueError("No parts are selected. Select parts first.")

        try:
            assemblies = {}
            for obj in selected:
                assembly = (obj if isinstance(obj, self.TSM.Assembly)
                            else obj.GetAssembly())
                # A part of a subassembly names that one, not the whole assembly
                while assembly.GetAssembly() is not None:
                    assembly = assembly.GetAssembly()
                assemblies[assembly.Identifier.ID] = assembly

            parts = {}
            for assembly in assemblies.values():
                found = (self._assembly_parts(assembly)
                         if selection_type == "assemblies"
                         else [assembly.GetMainPart()])
                for part in found:
                    if part is not None:
                        parts[part.Identifier.ID] = part
            if parts:
                self.select_objects(list(parts.values()))
        except Exception as e:
            raise TeklaAPIError(f"Failed to select {selection_type}: {str(e)}")
        return len(assemblies), len(parts)

    def _assembly_parts(self, assembly) -> List:
        """The main, secondary and subassembly parts of an assembly."""
        parts = [assembly.GetMainPart()]
        parts += [obj for obj in assembly.GetSecondaries()
                  if isinstance(obj, self.TSM.Part)]
        for sub_assembly in assembly.GetSubAssemblies():
            parts += self._assembly_parts(sub_assembly)
        return parts

    def draw_labels(self, properties: List[str]) -> Tuple[int, List[str]]:
        """
        Write temporary labels on the selected parts in the active view.

        The model is not changed; redrawing the view removes the labels.

        Args:
            properties: What to show: position (part mark), guid, name, profile,
                        material, finish, class, weight, or the name of a UDA

        Returns:
            Number of parts labelled, and the properties that no part had

        Raises:
            ValueError: If no part is selected or no property is given
            TeklaAPIError: If no model view is active
        """
        if not properties:
            raise ValueError("Say which properties to show.")
        parts = self._selected_parts()
        if self.TSM.UI.ViewHandler.GetActiveView() is None:
            raise TeklaAPIError("No model view is active.")

        try:
            drawer = self.TSM.UI.GraphicsDrawer()
            black = self.TSM.UI.Color(0, 0, 0)
            seen = set()
            for part in parts:
                values = [self._label_value(part, name) for name in properties]
                seen.update(n for n, v in zip(properties, values) if v)
                text = " | ".join(v or "-" for v in values)
                low, high = self._box(part)
                middle = self.TSG.Point(*[(a + b) / 2 for a, b in zip(low, high)])
                drawer.DrawText(middle, text[:511], black)  # Tekla's length limit
        except Exception as e:
            raise TeklaAPIError(f"Failed to draw labels: {str(e)}")
        return len(parts), [name for name in properties if name not in seen]

    def _label_value(self, part, name: str) -> str:
        """One property of a part as label text; empty if it has none."""
        key = name.strip().casefold()
        if key == "guid":
            return str(part.Identifier.GUID)
        if key == "weight":
            weight = self._report(part, "WEIGHT", 0.0)
            return "" if weight is None else f"{weight:.2f} kg"
        if key == "position":
            return str(self._report(part, "PART_POS", "") or "")
        field = "tekla_class" if key == "class" else key
        if field in PART_FIELDS:
            return str(PART_FIELDS[field](part) or "")
        value = self.get_user_defined_attributes(part).get(name)
        return "" if value is None else str(value)

    def cut_with_zero_class_parts(self, delete_cutting_parts: bool = False) -> Dict[str, Any]:
        """
        Cut the selected parts with the class 0 parts that overlap them.

        Class 0 parts in the selection do the cutting; if none is selected, any
        class 0 part in the model that overlaps does. A cut that is already
        there is not repeated, and one that removes no material is taken back.

        Returns:
            "cuts" made, "parts" cut, "cutters" used, cuts "already" there,
            "failed" cuts, cutting parts "deleted", and "from_selection"

        Raises:
            ValueError: If there is nothing to cut or to cut with
                        (the model is not changed)
        """
        selected = self._selected_parts()
        targets = [part for part in selected if part.Class != CUTTING_CLASS]
        if not targets:
            raise ValueError("Select at least one part to cut (one that is not class 0).")
        cutters = [part for part in selected if part.Class == CUTTING_CLASS]
        from_selection = bool(cutters)
        if not cutters:
            cutters = [part for part in self._all_parts() if part.Class == CUTTING_CLASS]
        if not cutters:
            raise ValueError("There are no class 0 parts to cut with. Nothing was changed.")

        try:
            cuts = already = failed = 0
            cut_parts, used = set(), {}
            for target in targets:
                done = [self._shape(cut.OperativePart) for cut in self._cuts_of(target)]
                box = self._box(target)
                for cutter in cutters:
                    if not self._overlap(box, self._box(cutter)):
                        continue
                    if self._shape(cutter) in done:
                        already += 1
                    else:
                        made = self._cut(target, cutter)
                        if made is None:
                            failed += 1
                        if not made:
                            continue
                        cuts += 1
                        cut_parts.add(target.Identifier.ID)
                    used[cutter.Identifier.ID] = cutter

            deleted = 0
            if delete_cutting_parts:
                for cutter in used.values():
                    deleted += bool(cutter.Delete())
                self.model.CommitChanges()
        except Exception as e:
            raise TeklaAPIError(f"Failed to cut parts: {str(e)}")

        return {"cuts": cuts, "parts": len(cut_parts), "cutters": len(used),
                "already": already, "failed": failed, "deleted": deleted,
                "from_selection": from_selection}

    def _cut(self, target, cutter) -> Optional[bool]:
        """Cut target with cutter. True if material went, None if Tekla refused."""
        before = self._report(target, "VOLUME", 0.0)
        # A fresh copy: its class is changed for the cut only, never saved
        operative = self.model.SelectModelObject(cutter.Identifier)
        operative.Class = self.TSM.BooleanPart.BooleanOperativeClassName
        cut = self.TSM.BooleanPart()
        cut.Father = target
        if not (cut.SetOperativePart(operative) and cut.Insert()):
            return None
        self.model.CommitChanges()

        after = self._report(self.model.SelectModelObject(target.Identifier),
                             "VOLUME", 0.0)
        if before is not None and after is not None and after > before - 1:
            cut.Delete()  # the boxes overlapped but the shapes did not
            self.model.CommitChanges()
            return False
        return True

    def convert_cuts_to_parts(self, remove_cuts: bool = False) -> Dict[str, int]:
        """
        Make a real part out of each part cut on the selected parts.

        Where a part of the same profile and extent already is, no second one is
        made. The new parts are left selected.

        Args:
            remove_cuts: Also remove each cut that now has a real part

        Returns:
            Parts "created", cuts whose part was already "existing",
            cuts "removed" and "failed"

        Raises:
            ValueError: If no part is selected
        """
        parts = self._selected_parts()
        try:
            cuts = [cut for part in parts for cut in self._cuts_of(part)]
            real = self._all_parts() if cuts else []
            profiles = {cut.OperativePart.Profile.ProfileString for cut in cuts}
            shapes = [self._shape(p) for p in real
                      if p.Profile.ProfileString in profiles]

            created, existing, removed, failed = [], 0, 0, 0
            for cut in cuts:
                operative = cut.OperativePart
                shape = self._shape(operative)
                if shape in shapes:
                    existing += 1
                else:
                    if operative.Class in ("", self.TSM.BooleanPart.BooleanOperativeClassName):
                        operative.Class = CUTTING_CLASS
                    if not operative.Insert():
                        failed += 1
                        continue
                    created.append(operative)
                    shapes.append(shape)
                if remove_cuts:
                    removed += bool(cut.Delete())

            if created or removed:
                self.model.CommitChanges()
            if created:
                self.select_objects(created)
        except Exception as e:
            raise TeklaAPIError(f"Failed to convert cuts: {str(e)}")

        return {"created": len(created), "existing": existing,
                "removed": removed, "failed": failed}

    def _selected_parts(self) -> List:
        """The selected parts. Raises ValueError if there are none."""
        parts = [obj for obj in self.get_selected_objects()
                 if isinstance(obj, self.TSM.Part)]
        if not parts:
            raise ValueError("No parts are selected. Select parts first.")
        return parts

    def _all_parts(self) -> List:
        """Every part in the model."""
        try:
            objects = self.model.GetModelObjectSelector().GetAllObjects()
            return [obj for obj in self._read_all(objects)
                    if isinstance(obj, self.TSM.Part)]
        except Exception as e:
            raise TeklaAPIError(f"Failed to read the model: {str(e)}")

    def _cuts_of(self, part) -> List:
        """The part cuts on a part (not cut planes, fittings or added material)."""
        cut_type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT
        return [item for item in self._read_all(part.GetBooleans())
                if isinstance(item, self.TSM.BooleanPart) and item.Type == cut_type]

    @staticmethod
    def _box(part) -> Tuple[tuple, tuple]:
        """The lowest and highest corner of a part's solid."""
        solid = part.GetSolid()
        return tuple((point.X, point.Y, point.Z)
                     for point in (solid.MinimumPoint, solid.MaximumPoint))

    def _shape(self, part) -> tuple:
        """Enough to tell whether two parts are the same piece in the same place."""
        low, high = self._box(part)
        return (part.Profile.ProfileString,
                tuple(round(value) for value in low + high))

    @staticmethod
    def _overlap(first, second) -> bool:
        """Whether two boxes share some volume, not just a face."""
        return all(min(first[1][i], second[1][i]) - max(first[0][i], second[0][i]) > 0.5
                   for i in range(3))

    @staticmethod
    def _report(obj, name: str, default):
        """A report property of a model object, or None if it has none."""
        found, value = obj.GetReportProperty(name, default)  # .NET ref parameter
        return value if found else None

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

    def insert_detail(self, part, number: int, name: str, at: str = "start",
                      attributes_file: Optional[str] = None,
                      attributes: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """
        Put a detail (a component on one part at one point) on a beam or column.

        Args:
            part: The part that gets the detail
            number: Component number, such as 1047 (a base plate)
            name: Name to give it, so it can be found again
            at: "start" or "end" of the part
            attributes_file: Name of a saved setting, such as "standard"
            attributes: Attribute values to set on it

        Returns:
            Its "status" and how many objects it "built", or None if Tekla
            built nothing (the empty detail is removed)

        Raises:
            ValueError: If the part or the setting cannot be used
                        (the model is not changed)
        """
        if at not in ("start", "end"):
            raise ValueError("'at' must be 'start' or 'end'.")
        point = getattr(part, "StartPoint" if at == "start" else "EndPoint", None)
        if point is None:
            raise ValueError("Put details on a beam or column; this object has no ends.")
        # Tekla "loads" a setting that does not exist and uses its defaults
        if attributes_file and not self._setting_exists(number, attributes_file):
            raise ValueError(f"There is no setting {attributes_file!r} for component "
                             f"{number}. Nothing was changed.")

        try:
            detail = self.TSM.Detail()
            detail.Number = number
            detail.Name = name
            if attributes_file:
                detail.LoadAttributesFromFile(attributes_file)
            for key, value in (attributes or {}).items():
                detail.SetAttribute(key, value)
            detail.SetPrimaryObject(part)
            detail.SetReferencePoint(point)

            if not detail.Insert():
                return None
            self.model.CommitChanges()
            detail.Select()  # Tekla sets the status while creating it

            # Control points alone mean the number does not suit this part
            built = sum(not isinstance(child, self.TSM.ControlPoint)
                        for child in self._read_all(detail.GetChildren()))
            if not built:
                detail.Delete()
                self.model.CommitChanges()
                return None
            status = str(detail.Status).replace("STATUS_", "").lower()
            return {"status": status, "built": built}
        except Exception as e:
            raise TeklaAPIError(f"Failed to insert component {number}: {str(e)}")

    def remove_components(self, parts: List, name: Optional[str] = None,
                          number: Optional[int] = None) -> Tuple[int, List[str]]:
        """
        Remove the components on these parts that match the name and number.

        Args:
            parts: Objects to look at; those that are not parts are skipped
            name: Component name, matched ignoring case
            number: Component number

        Returns:
            How many were removed, and what else was found on the parts

        Raises:
            ValueError: If neither a name nor a number is given
        """
        if not name and number is None:
            raise ValueError("Give a component name or a component number.")
        try:
            found = {}
            for part in parts:
                if hasattr(part, "GetComponents"):
                    for component in self._read_all(part.GetComponents()):
                        found[component.Identifier.ID] = component

            removed, others = 0, []
            for component in found.values():
                if ((name and component.Name.casefold() != name.casefold())
                        or (number is not None and component.Number != number)):
                    others.append(f"{component.Number} '{component.Name}'")
                elif component.Delete():
                    removed += 1
            if removed:
                self.model.CommitChanges()
            return removed, others
        except Exception as e:
            raise TeklaAPIError(f"Failed to remove components: {str(e)}")

    def create_members(self, members: List[Dict[str, Any]],
                       grid: Optional[Dict[str, Any]] = None,
                       batch: Optional[str] = None, check_only: bool = False,
                       replace_grid: bool = False) -> Dict[str, Any]:
        """
        Create beams and columns from a list, with an optional grid.

        Args:
            members: Each has "profile", "material", "start" and "end" (model
                     millimetres), and may have "name", "class", "depth"
                     (middle, front or behind), "plane" (middle, left or right)
                     and "rotation" (degrees)
            grid: "x", "y" and "z" positions in millimetres, with optional
                  "x_labels", "y_labels" and "z_labels"
            batch: Tag written to each member, so remove_members can find them
            check_only: Check the list and change nothing
            replace_grid: Delete the model's other grids first

        Returns:
            How many "members" were created (or checked), their "batch", and
            whether a "grid" was made

        Raises:
            ValueError: If anything in the list cannot be used
                        (the model is not changed)
        """
        if not members:
            raise ValueError("The member list is empty.")
        specs = self._member_specs(members)
        grid_values = self._grid_values(grid) if grid else None
        if check_only:
            return {"members": len(specs), "batch": None, "grid": bool(grid_values)}

        batch = batch or time.strftime("%Y%m%d-%H%M%S")
        made = []
        with self._model_coordinates():
            try:
                for spec in specs:
                    made.append(self._insert_member(spec, batch))
                if grid_values:
                    self._insert_grid(grid_values, replace_grid)
                self.model.CommitChanges()
            except Exception as e:
                for member in made:
                    member.Delete()
                self.model.CommitChanges()
                raise TeklaAPIError(f"Failed to create members, nothing was kept: {str(e)}")
        return {"members": len(made), "batch": batch, "grid": bool(grid_values)}

    def remove_members(self, batch: str) -> int:
        """Delete the parts that create_members tagged with this batch."""
        try:
            parts = [part for part in self._all_parts()
                     if self.get_user_defined_attributes(part).get(MEMBER_BATCH) == batch]
            for part in parts:
                part.Delete()
            if parts:
                self.model.CommitChanges()
            return len(parts)
        except Exception as e:
            raise TeklaAPIError(f"Failed to remove members: {str(e)}")

    def _catalog_names(self) -> Tuple[Dict[str, str], set, Dict[str, str]]:
        """Library profiles and materials by upper-case name, and parametric prefixes."""
        catalog = self.TSC.CatalogHandler()
        profiles = {item.ProfileName.upper(): item.ProfileName
                    for item in self._read_all(catalog.GetLibraryProfileItems())}
        prefixes = {item.ProfilePrefix.upper()
                    for item in self._read_all(catalog.GetParametricProfileItems())}
        materials = {item.MaterialName.upper(): item.MaterialName
                     for item in self._read_all(catalog.GetMaterialItems())}
        return profiles, prefixes, materials

    @staticmethod
    def _profile_name(profile: str, profiles: Dict[str, str],
                      prefixes: set) -> Optional[str]:
        """The profile as Tekla spells it, or None if the catalog cannot make it."""
        if profile.upper() in profiles:
            return profiles[profile.upper()]
        prefix = re.match(r"([A-Za-z_]+)[0-9]", profile)
        if (prefix and prefix.group(1).upper() in prefixes) or re.match(
                r"[0-9.]+\*[0-9.]+$", profile):
            return profile
        return None

    def _member_specs(self, members: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Check every member and use the catalog's spelling of its names."""
        profiles, prefixes, materials = self._catalog_names()
        specs, errors = [], []
        for number, member in enumerate(members, 1):
            label = f"member {number} ({member.get('name') or member.get('profile')})"
            profile = str(member.get("profile", "")).strip()
            material = str(member.get("material", "")).strip()
            found = self._profile_name(profile, profiles, prefixes)
            if not found:
                errors.append(f"{label}: unknown profile {profile!r}")
            if material.upper() not in materials:
                errors.append(f"{label}: unknown material {material!r}")

            ends = [member.get("start"), member.get("end")]
            if not all(isinstance(point, (list, tuple)) and len(point) == 3
                       and all(isinstance(value, (int, float)) for value in point)
                       for point in ends):
                errors.append(f"{label}: start and end need three numbers each")
            elif list(ends[0]) == list(ends[1]):
                errors.append(f"{label}: start and end are the same point")

            depth = str(member.get("depth", "middle")).upper()
            plane = str(member.get("plane", "middle")).upper()
            if depth not in ("MIDDLE", "FRONT", "BEHIND"):
                errors.append(f"{label}: depth must be middle, front or behind")
            if plane not in ("MIDDLE", "LEFT", "RIGHT"):
                errors.append(f"{label}: plane must be middle, left or right")

            specs.append({**member, "profile": found,
                          "material": materials.get(material.upper()),
                          "depth": depth, "plane": plane})
        if errors:
            raise ValueError("Nothing was created. " + "; ".join(errors[:10])
                             + (f"; and {len(errors) - 10} more" if len(errors) > 10 else ""))
        return specs

    def _insert_member(self, spec: Dict[str, Any], batch: str):
        """Insert one checked member; vertical ones become columns."""
        start, end = spec["start"], spec["end"]
        if list(start[:2]) == list(end[:2]):
            beam = self.TSM.Beam(self.TSM.Beam.BeamTypeEnum.COLUMN)
        else:
            beam = self.TSM.Beam()
        beam.StartPoint = self.TSG.Point(*map(float, start))
        beam.EndPoint = self.TSG.Point(*map(float, end))
        beam.Profile.ProfileString = spec["profile"]
        beam.Material.MaterialString = spec["material"]
        beam.Name = str(spec.get("name") or "STEEL")
        if spec.get("class") is not None:
            beam.Class = str(spec["class"])
        position = beam.Position
        position.Depth = getattr(self.TSM.Position.DepthEnum, spec["depth"])
        position.Plane = getattr(self.TSM.Position.PlaneEnum, spec["plane"])
        position.RotationOffset = float(spec.get("rotation", 0))
        if not beam.Insert():
            raise TeklaAPIError(f"Tekla did not insert {spec.get('name') or spec['profile']}")
        beam.SetUserProperty(MEMBER_BATCH, batch)
        return beam

    def _grid_values(self, grid: Dict[str, Any]) -> Dict[str, str]:
        """
        Tekla's grid strings: spacings along X and Y, levels along Z.

        Raises:
            ValueError: If positions or labels are missing or do not match
        """
        values = {}
        for axis in "xyz":
            positions = grid.get(axis) or []
            if not positions or list(positions) != sorted(set(positions)):
                raise ValueError(f"Grid {axis!r} needs positions in rising order.")
            shown = positions
            if axis != "z":
                shown = [positions[0]] + [b - a for a, b in zip(positions, positions[1:])]
            values[f"Coordinate{axis.upper()}"] = " ".join(f"{value:g}" for value in shown)

            labels = grid.get(f"{axis}_labels")
            if labels:
                if len(labels) != len(positions) or any(" " in str(x) for x in labels):
                    raise ValueError(f"Grid {axis}_labels needs one label without "
                                     "spaces for each position.")
                values[f"Label{axis.upper()}"] = " ".join(map(str, labels))
        return values

    def _insert_grid(self, values: Dict[str, str], replace: bool) -> None:
        if replace:
            kind = self.TSM.ModelObject.ModelObjectEnum.GRID
            selector = self.model.GetModelObjectSelector()
            for old in self._read_all(selector.GetAllObjectsWithType(kind)):
                old.Delete()
        grid = self.TSM.Grid()
        for name, value in values.items():
            setattr(grid, name, value)
        if not grid.Insert():
            raise TeklaAPIError("Tekla did not insert the grid")

    def create_plates(self, plates: List[Dict[str, Any]],
                      batch: Optional[str] = None,
                      check_only: bool = False) -> Dict[str, Any]:
        """
        Create contour plates and slabs from a list of outlines.

        Args:
            plates: Each has "points" (three or more [x, y, z] corners in model
                    millimetres, in order round the edge), "material" and either
                    "thickness" or "profile", and may have "name", "class" and
                    "depth" (middle, front or behind). Behind puts a flat plate
                    below its points, front above them; on an upright plate
                    front is towards +X or +Y.
            batch: Tag written to each plate, so remove_members can find them
            check_only: Check the list and change nothing

        Returns:
            How many "plates" were created (or checked) and their "batch"

        Raises:
            ValueError: If anything in the list cannot be used
                        (the model is not changed)
        """
        if not plates:
            raise ValueError("The plate list is empty.")
        specs = self._plate_specs(plates)
        if check_only:
            return {"plates": len(specs), "batch": None}

        batch = batch or time.strftime("P%Y%m%d-%H%M%S")
        made = []
        with self._model_coordinates():
            try:
                for spec in specs:
                    made.append(self._insert_plate(spec, batch))
                self.model.CommitChanges()
            except Exception as e:
                for plate in made:
                    plate.Delete()
                self.model.CommitChanges()
                raise TeklaAPIError(f"Failed to create plates, nothing was kept: {str(e)}")
        return {"plates": len(made), "batch": batch}

    def _plate_specs(self, plates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Check every plate and work out its profile and material names."""
        profiles, prefixes, materials = self._catalog_names()
        specs, errors = [], []
        for number, plate in enumerate(plates, 1):
            label = f"plate {number} ({plate.get('name') or 'unnamed'})"
            material = str(plate.get("material", "")).strip()
            found_material = materials.get(material.upper())
            if not found_material:
                errors.append(f"{label}: unknown material {material!r}")

            points = None
            try:
                points = self._outline(plate.get("points"))
            except ValueError as e:
                errors.append(f"{label}: {e}")

            thickness, profile = plate.get("thickness"), plate.get("profile")
            concrete = bool(found_material
                            and self._material_type(found_material) == "Concrete")
            found = None
            if (thickness is None) == (profile is None):
                errors.append(f"{label}: give either thickness or profile")
            elif thickness is not None:
                if isinstance(thickness, (int, float)) and thickness > 0:
                    found = f"{thickness:g}" if concrete else f"PL{thickness:g}"
                else:
                    errors.append(f"{label}: thickness must be a positive number")
            else:
                found = self._plate_profile(str(profile).strip(), profiles, prefixes)
                if not found:
                    errors.append(f"{label}: {profile!r} is not a plate thickness "
                                  "such as PL10 or 200")

            depth = str(plate.get("depth", "middle")).upper()
            if depth not in ("MIDDLE", "FRONT", "BEHIND"):
                errors.append(f"{label}: depth must be middle, front or behind")

            specs.append({**plate, "points": points, "profile": found,
                          "material": found_material, "depth": depth,
                          "name": str(plate.get("name") or
                                      ("SLAB" if concrete else "PLATE"))})
        if errors:
            raise ValueError("Nothing was created. " + "; ".join(errors[:10])
                             + (f"; and {len(errors) - 10} more" if len(errors) > 10 else ""))
        return specs

    @staticmethod
    def _plate_profile(profile: str, profiles: Dict[str, str],
                       prefixes: set) -> Optional[str]:
        """A profile that is only a thickness (PL10, 200), or None."""
        if profile.upper() in profiles:
            return None  # a library section, not a plate
        parts = re.match(r"([A-Za-z_]*)[0-9]+(\.[0-9]+)?$", profile)
        if parts and (not parts.group(1) or parts.group(1).upper() in prefixes):
            return profile
        return None

    @staticmethod
    def _outline(points) -> List[List[float]]:
        """
        Check a plate's corners, and order them so "front" always means the same side.

        The corners come back anticlockwise seen from above; for an upright
        plate, seen from the +X side (or the +Y side).

        Raises:
            ValueError: If they are not a flat outline that does not cross itself
        """
        if not (isinstance(points, (list, tuple)) and all(
                isinstance(point, (list, tuple)) and len(point) == 3
                and all(isinstance(value, (int, float)) for value in point)
                for point in points)):
            raise ValueError("points must be a list of [x, y, z]")
        corners = [[float(value) for value in point] for point in points]
        if len(corners) > 1 and corners[0] == corners[-1]:
            corners.pop()  # closing the outline is optional
        if len(corners) < 3:
            raise ValueError("at least three different points are needed")
        if len({tuple(corner) for corner in corners}) != len(corners):
            raise ValueError("a point is given twice")

        edges = list(zip(corners, corners[1:] + corners[:1]))
        normal = [sum((a[i] - b[i]) * (a[j] + b[j]) for a, b in edges)
                  for i, j in ((1, 2), (2, 0), (0, 1))]  # Newell's method
        length = math.sqrt(sum(value * value for value in normal))
        if length < 1:
            raise ValueError("the points enclose no area")
        normal = [value / length for value in normal]
        if any(abs(sum(n * (p - o) for n, p, o in zip(normal, corner, corners[0]))) > 1
               for corner in corners):
            raise ValueError("the points are not all in one flat plane")

        # Look along the axis the plate faces most, and test for crossing edges
        drop = max(range(3), key=lambda i: abs(normal[i]))
        flat = [[c[i] for i in range(3) if i != drop] for c in corners]

        def side(a, b, c):
            return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

        sides = list(zip(flat, flat[1:] + flat[:1]))
        for first, (a, b) in enumerate(sides):
            for c, d in sides[first + 2:len(sides) - (first == 0)]:
                if side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0:
                    raise ValueError("the outline crosses itself; give the points "
                                     "in order round the edge")

        facing = next(normal[i] for i in (2, 0, 1) if abs(normal[i]) > 0.01)
        return corners if facing > 0 else corners[::-1]

    def _insert_plate(self, spec: Dict[str, Any], batch: str):
        """Insert one checked plate or slab."""
        plate = self.TSM.ContourPlate()
        for corner in spec["points"]:
            plate.AddContourPoint(
                self.TSM.ContourPoint(self.TSG.Point(*corner), self.TSM.Chamfer()))
        plate.Profile.ProfileString = spec["profile"]
        plate.Material.MaterialString = spec["material"]
        plate.Name = spec["name"]
        if spec.get("class") is not None:
            plate.Class = str(spec["class"])
        plate.Position.Depth = getattr(self.TSM.Position.DepthEnum, spec["depth"])
        if not plate.Insert():
            raise TeklaAPIError(f"Tekla did not insert {spec['name']}")
        plate.SetUserProperty(MEMBER_BATCH, batch)
        return plate

    @contextmanager
    def _model_coordinates(self):
        """Work in global coordinates, then put the user's work plane back."""
        handler = self.model.GetWorkPlaneHandler()
        saved = handler.GetCurrentTransformationPlane()
        handler.SetCurrentTransformationPlane(self.TSM.TransformationPlane())
        try:
            yield
        finally:
            handler.SetCurrentTransformationPlane(saved)

    def modify_parts(self, changes: Dict[str, Any]) -> Dict[str, int]:
        """
        Change the profile, material, name, class or finish of the selected parts.

        Args:
            changes: Any of "profile", "material", "name", "class" and "finish"

        Returns:
            How many parts were "changed" and how many Tekla "refused"

        Raises:
            ValueError: If there is nothing to change, or the profile or
                        material cannot be used (the model is not changed)
        """
        changes = {key: str(value).strip() for key, value in changes.items()
                   if value is not None}
        if not changes:
            raise ValueError("Give a profile, material, name, class or finish.")
        parts = self._selected_parts()

        if "profile" in changes or "material" in changes:
            profiles, prefixes, materials = self._catalog_names()
        if "material" in changes:
            found = materials.get(changes["material"].upper())
            if not found:
                raise ValueError(f"Unknown material {changes['material']!r}. "
                                 "Nothing was changed.")
            changes["material"] = found
        if "profile" in changes:
            plates = sum(isinstance(part, self.TSM.ContourPlate) for part in parts)
            if plates and plates != len(parts):
                raise ValueError("The selection has plates and other parts, which take "
                                 "different profiles. Select one kind. Nothing was changed.")
            check = self._plate_profile if plates else self._profile_name
            found = check(changes["profile"], profiles, prefixes)
            if not found:
                raise ValueError(f"{changes['profile']!r} is not a profile for "
                                 f"{'a plate' if plates else 'these parts'}. "
                                 "Nothing was changed.")
            changes["profile"] = found

        try:
            changed = 0
            for part in parts:
                if "profile" in changes:
                    part.Profile.ProfileString = changes["profile"]
                if "material" in changes:
                    part.Material.MaterialString = changes["material"]
                for key, attribute in (("name", "Name"), ("class", "Class"),
                                       ("finish", "Finish")):
                    if key in changes:
                        setattr(part, attribute, changes[key])
                changed += bool(part.Modify())
            if changed:
                self.model.CommitChanges()
        except Exception as e:
            raise TeklaAPIError(f"Failed to modify parts: {str(e)}")
        return {"changed": changed, "refused": len(parts) - changed}

    def move_parts(self, offset: List[float]) -> Dict[str, int]:
        """
        Move the selected parts by [x, y, z] millimetres in model coordinates.

        Returns:
            How many parts were "moved" and how many Tekla "refused"
        """
        vector = self._vector(offset)
        parts = self._selected_parts()
        try:
            with self._model_coordinates():
                move = self.TSO.Operation.MoveObject
                moved = sum(bool(move(part, vector)) for part in parts)
                if moved:
                    self.model.CommitChanges()
        except Exception as e:
            raise TeklaAPIError(f"Failed to move parts: {str(e)}")
        return {"moved": moved, "refused": len(parts) - moved}

    def copy_parts(self, offset: List[float], copies: int = 1) -> Dict[str, int]:
        """
        Copy the selected parts, each copy a further offset on, and select the copies.

        Args:
            offset: [x, y, z] millimetres from one copy to the next
            copies: How many copies of each part, up to 100

        Returns:
            How many parts were "created" and how many copies Tekla "refused"
        """
        if not 1 <= int(copies) <= 100:
            raise ValueError("copies must be between 1 and 100.")
        vectors = [self._vector(offset, step) for step in range(1, int(copies) + 1)]
        parts = self._selected_parts()
        copy = self.TSO.Operation.CopyObject
        return self._make_copies(
            [lambda part=part, vector=vector: copy(part, vector)
             for vector in vectors for part in parts])

    def mirror_parts(self, line: List[List[float]], copy: bool = True) -> Dict[str, int]:
        """
        Mirror the selected parts about the upright plane through a line in plan.

        Args:
            line: Two [x, y] points in model millimetres
            copy: Keep the originals and select the mirrored copies; otherwise
                  move the parts themselves

        Returns:
            With copy, as copy_parts; otherwise "moved" and "refused"
        """
        if not (isinstance(line, (list, tuple)) and len(line) == 2 and all(
                isinstance(point, (list, tuple)) and len(point) == 2
                and all(isinstance(value, (int, float)) for value in point)
                for point in line)):
            raise ValueError("line must be two [x, y] points.")
        (x1, y1), (x2, y2) = line
        if (x1, y1) == (x2, y2):
            raise ValueError("The two points of the mirror line are the same.")
        where = (float(x1), float(y1), math.atan2(y2 - y1, x2 - x1))
        parts = self._selected_parts()

        operation = self.TSO.Operation
        if copy:
            return self._make_copies(
                [lambda part=part: operation.CopyObjectMirror(part, *where)
                 for part in parts])
        try:
            with self._model_coordinates():
                moved = sum(bool(operation.MoveObjectMirror(part, *where))
                            for part in parts)
                if moved:
                    self.model.CommitChanges()
        except Exception as e:
            raise TeklaAPIError(f"Failed to mirror parts: {str(e)}")
        return {"moved": moved, "refused": len(parts) - moved}

    def _make_copies(self, actions: List) -> Dict[str, int]:
        """Run copying calls, then find, untag and select what they made."""
        try:
            before = {part.Identifier.ID for part in self._all_parts()}
            with self._model_coordinates():
                refused = sum(not action() for action in actions)
                self.model.CommitChanges()
            new = [part for part in self._all_parts()
                   if part.Identifier.ID not in before]
            for part in new:
                # A copy is not part of the batch that made its original
                if self.get_user_defined_attributes(part).get(MEMBER_BATCH):
                    part.SetUserProperty(MEMBER_BATCH, "")
            if new:
                self.select_objects(new)
        except Exception as e:
            raise TeklaAPIError(f"Failed to copy parts: {str(e)}")
        return {"created": len(new), "refused": refused}

    def delete_parts(self) -> Dict[str, int]:
        """
        Delete the selected parts.

        Returns:
            How many parts were "deleted" and how many Tekla "refused"
        """
        parts = self._selected_parts()
        try:
            deleted = sum(bool(part.Delete()) for part in parts)
            if deleted:
                self.model.CommitChanges()
        except Exception as e:
            raise TeklaAPIError(f"Failed to delete parts: {str(e)}")
        return {"deleted": deleted, "refused": len(parts) - deleted}

    def describe_selected_parts(self) -> List[str]:
        """One line for each kind of selected part, with how many there are."""
        counts = {}
        for part in self._selected_parts():
            kind = f"{part.Name} {part.Profile.ProfileString}".strip()
            counts[kind] = counts.get(kind, 0) + 1
        return [f"{count} x {kind}" for kind, count in sorted(counts.items())]

    def _vector(self, offset, step: int = 1):
        """A Tekla vector of step times an [x, y, z] offset."""
        if not (isinstance(offset, (list, tuple)) and len(offset) == 3
                and all(isinstance(value, (int, float)) for value in offset)):
            raise ValueError("offset must be [x, y, z] in millimetres.")
        if not any(offset):
            raise ValueError("The offset is zero.")
        return self.TSG.Vector(*[float(value) * step for value in offset])

    def set_user_defined_attribute(self, obj, attribute_name: str, 
                                   value: Any,
                                   keep_existing: bool = False) -> Optional[bool]:
        """
        Set user-defined attribute on an object.
        
        Args:
            obj: Tekla object
            attribute_name: Name of the attribute
            value: Value to set
            keep_existing: If True, don't overwrite existing non-empty values
            
        Returns:
            True if set, False if Tekla refused it, None if the existing
            value was kept
        """
        try:
            if keep_existing:
                current = self.get_user_defined_attributes(obj).get(attribute_name)
                if current not in (None, ""):  # 0 is a value too
                    return None
            
            if not obj.SetUserProperty(attribute_name, value):
                return False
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
