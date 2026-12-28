#!/usr/bin/env python3
"""
Tekla MCP Server - Model Context Protocol server for Tekla Structures automation.

This server provides AI-powered natural language interface to Tekla Structures,
enabling automated workflows and improved modeling efficiency.
"""

import asyncio
import json
import sys
import os
from typing import Any, Dict, List, Optional
import traceback

from mcp.server import Server
from mcp.types import Tool, TextContent, ImageContent, EmbeddedResource
from pydantic import BaseModel, Field

from models import (
    Settings, 
    ElementTypes, 
    BaseComponents, 
    LiftingAnchorTypes,
    ElementFilter,
    ComponentAttributes
)
from tekla_utils import TeklaUtils, TeklaConnectionError, TeklaAPIError
import drawings
import exporters
import reports


# Arguments shared by the export tools
EXPORT_ARGUMENTS = {
    "file_path": {
        "type": "string",
        "description": "File name to use. Files are always saved in the model folder's "
                       "Exports folder; leave out for a timestamped name."
    },
    "whole_model": {
        "type": "boolean",
        "description": "Export every part in the model instead of the selected parts",
        "default": False
    },
    "overwrite": {
        "type": "boolean",
        "description": "Replace the file if it already exists",
        "default": False
    }
}


DRAWING_TYPE = {"type": "string", "enum": list(drawings.KINDS)}


# Initialize MCP server
app = Server("tekla-mcp-server")

# Global variables for Tekla connection
tekla_utils: Optional[TeklaUtils] = None
element_types: Optional[ElementTypes] = None
base_components: Optional[BaseComponents] = None
lifting_anchors: Optional[LiftingAnchorTypes] = None

def initialize_server():
    """Initialize server with configuration and Tekla connection."""
    global tekla_utils, element_types, base_components, lifting_anchors
    
    try:
        # Load configuration
        print("Loading configuration...", file=sys.stderr)
        settings = Settings.load()
        element_types = ElementTypes.load()
        base_components = BaseComponents.load()
        lifting_anchors = LiftingAnchorTypes.load()
        
        # Connect to Tekla
        print("Connecting to Tekla Structures...", file=sys.stderr)
        tekla_utils = TeklaUtils(settings)
        
        # Get model info
        model_info = tekla_utils.get_model_info()
        print(f"✓ Connected to model: {model_info['name']}", file=sys.stderr)
        print(f"  Path: {model_info['path']}", file=sys.stderr)
        
        return True
        
    except FileNotFoundError as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        print("Please ensure config files are properly set up.", file=sys.stderr)
        return False
    except TeklaConnectionError as e:
        print(f"Tekla connection error: {e}", file=sys.stderr)
        print("Please ensure Tekla Structures 2023 is running with an open model.", file=sys.stderr)
        return False
    except Exception as e:
        print(f"Initialization error: {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return False


@app.list_tools()
async def list_tools() -> List[Tool]:
    """List all available MCP tools."""
    tools = [
        Tool(
            name="put_components",
            description="CHANGES THE MODEL. Put a one-part detail, such as base plate 1047 or 1014, "
                       "on each selected beam or column, at its start or end. For a connection "
                       "between parts use create_connection.",
            inputSchema={
                "type": "object",
                "properties": {
                    "component_number": {
                        "type": "integer",
                        "description": "Tekla component number, such as 1047"
                    },
                    "component_name": {
                        "type": "string",
                        "description": "Name to give it, so it can be removed by name (optional)"
                    },
                    "at": {
                        "type": "string",
                        "enum": ["start", "end"],
                        "description": "Which end of the part; a column's start is usually its foot",
                        "default": "start"
                    },
                    "attributes_file": {
                        "type": "string",
                        "description": "Saved setting to use, such as 'standard' (optional)"
                    },
                    "custom_attributes": {
                        "type": "object",
                        "description": "Attribute values to set on the component (optional)",
                        "additionalProperties": True
                    }
                },
                "required": ["component_number"]
            }
        ),
        Tool(
            name="remove_components",
            description="CHANGES THE MODEL. Remove the components on the selected parts that match "
                       "a name, a number or both.",
            inputSchema={
                "type": "object",
                "properties": {
                    "component_name": {
                        "type": "string",
                        "description": "Name of the component to remove"
                    },
                    "component_number": {
                        "type": "integer",
                        "description": "Number of the component to remove"
                    }
                }
            }
        ),
        Tool(
            name="create_steel_members",
            description="CHANGES THE MODEL. Create beams and columns, and optionally a grid, from "
                       "a list, such as one read from a drawing. The whole list is checked first "
                       "and nothing is created if any entry is wrong. Coordinates are model "
                       "millimetres. For a level given as top of steel, set depth to 'behind'.",
            inputSchema={
                "type": "object",
                "properties": {
                    "members": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "profile": {"type": "string"},
                                "material": {"type": "string"},
                                "start": {"type": "array", "items": {"type": "number"},
                                          "description": "[x, y, z]"},
                                "end": {"type": "array", "items": {"type": "number"},
                                        "description": "[x, y, z]"},
                                "name": {"type": "string"},
                                "class": {"type": "string"},
                                "depth": {"type": "string", "enum": ["middle", "front", "behind"]},
                                "plane": {"type": "string", "enum": ["middle", "left", "right"]},
                                "rotation": {"type": "number", "description": "Degrees"}
                            },
                            "required": ["profile", "start", "end"]
                        }
                    },
                    "members_file": {
                        "type": "string",
                        "description": "JSON file with 'members' and optionally 'grid' and "
                                       "'material', instead of passing them here"
                    },
                    "material": {"type": "string", "description": "For members without their own"},
                    "grid": {
                        "type": "object",
                        "description": "x, y, z positions in mm, with x_labels, y_labels, z_labels"
                    },
                    "replace_grid": {"type": "boolean", "default": False,
                                     "description": "Delete the model's other grids"},
                    "check_only": {"type": "boolean", "default": False,
                                   "description": "Check the list without changing the model"},
                    "remove_batch": {
                        "type": "string",
                        "description": "Instead of creating, delete the members of this batch"
                    }
                }
            }
        ),
        Tool(
            name="create_plates",
            description="CHANGES THE MODEL. Create contour plates and concrete slabs from a list "
                       "of outlines. The whole list is checked first and nothing is created if "
                       "any entry is wrong. Coordinates are model millimetres. Depth 'behind' "
                       "puts a flat plate below its points (points at top of steel), 'front' "
                       "above them; on an upright plate 'front' is towards +X or +Y.",
            inputSchema={
                "type": "object",
                "properties": {
                    "plates": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "points": {
                                    "type": "array",
                                    "items": {"type": "array", "items": {"type": "number"}},
                                    "description": "Corners [x, y, z] in order round the edge"
                                },
                                "thickness": {"type": "number", "description": "mm"},
                                "profile": {"type": "string",
                                            "description": "Instead of thickness, e.g. PL10"},
                                "material": {"type": "string"},
                                "name": {"type": "string"},
                                "class": {"type": "string"},
                                "depth": {"type": "string",
                                          "enum": ["middle", "front", "behind"]}
                            },
                            "required": ["points"]
                        }
                    },
                    "material": {"type": "string", "description": "For plates without their own"},
                    "check_only": {"type": "boolean", "default": False,
                                   "description": "Check the list without changing the model"},
                    "remove_batch": {
                        "type": "string",
                        "description": "Instead of creating, delete the plates of this batch"
                    }
                }
            }
        ),
        Tool(
            name="modify_elements",
            description="CHANGES THE MODEL. Change the profile, material, name, class or finish "
                       "of the selected parts. Give at least one.",
            inputSchema={
                "type": "object",
                "properties": {
                    "profile": {"type": "string",
                                "description": "e.g. HEA300, or PL12 for plates"},
                    "material": {"type": "string"},
                    "name": {"type": "string"},
                    "class": {"type": "string"},
                    "finish": {"type": "string"}
                }
            }
        ),
        Tool(
            name="move_elements",
            description="CHANGES THE MODEL. Move the selected parts by an offset in model "
                       "millimetres.",
            inputSchema={
                "type": "object",
                "properties": {
                    "offset": {"type": "array", "items": {"type": "number"},
                               "description": "[x, y, z] in mm"}
                },
                "required": ["offset"]
            }
        ),
        Tool(
            name="copy_elements",
            description="CHANGES THE MODEL. Copy the selected parts by an offset in model "
                       "millimetres, once or several times in a row. The copies are left "
                       "selected.",
            inputSchema={
                "type": "object",
                "properties": {
                    "offset": {"type": "array", "items": {"type": "number"},
                               "description": "[x, y, z] in mm from one copy to the next"},
                    "copies": {"type": "integer", "default": 1, "minimum": 1, "maximum": 100}
                },
                "required": ["offset"]
            }
        ),
        Tool(
            name="mirror_elements",
            description="CHANGES THE MODEL. Mirror the selected parts about the upright plane "
                       "through a line in plan. Makes mirrored copies unless copy is false.",
            inputSchema={
                "type": "object",
                "properties": {
                    "line": {
                        "type": "array",
                        "items": {"type": "array", "items": {"type": "number"}},
                        "description": "Two [x, y] points in model mm"
                    },
                    "copy": {"type": "boolean", "default": True,
                             "description": "Keep the originals"}
                },
                "required": ["line"]
            }
        ),
        Tool(
            name="delete_elements",
            description="CHANGES THE MODEL. Delete the selected parts. Without confirm it only "
                       "lists what would be deleted; show the user that list and set confirm "
                       "once they agree.",
            inputSchema={
                "type": "object",
                "properties": {
                    "confirm": {"type": "boolean", "default": False}
                }
            }
        ),
        Tool(
            name="run_numbering",
            description="CHANGES THE MODEL. Run Tekla numbering, which gives parts and "
                       "assemblies their position marks. Numbers everything that has changed, "
                       "or only the whole series of the selected parts. Tekla saves the model "
                       "when it numbers, including other unsaved changes, and may open a "
                       "Numbering window: ask the user to press Save numbers there before "
                       "anything else is changed.",
            inputSchema={
                "type": "object",
                "properties": {
                    "selected_only": {
                        "type": "boolean",
                        "description": "Number only the series of the selected parts",
                        "default": False
                    }
                }
            }
        ),
        Tool(
            name="list_drawings",
            description="List the drawings in the model: type, label, mark, name and whether "
                       "each is up to date.",
            inputSchema={"type": "object", "properties": {"drawing_type": DRAWING_TYPE}}
        ),
        Tool(
            name="create_drawings",
            description="CHANGES THE MODEL. Create drawings. single_part and assembly draw the "
                       "selected parts, one drawing per position number, and need numbering to "
                       "be up to date (run_numbering). general_arrangement makes one drawing "
                       "with plan and elevation views of the whole model, or of the space the "
                       "selected parts take up. No drawing may be open in Tekla. Save the model "
                       "afterwards to keep them.",
            inputSchema={
                "type": "object",
                "properties": {
                    "drawing_type": DRAWING_TYPE,
                    "attributes": {
                        "type": "string",
                        "description": "Name of saved drawing properties",
                        "default": "standard"
                    },
                    "name": {
                        "type": "string",
                        "description": "General arrangement only: the drawing's name",
                        "default": "GA"
                    },
                    "views": {
                        "type": "array",
                        "items": {"type": "string", "enum": ["plan", "front", "side"]},
                        "description": "General arrangement only; all three if left out"
                    },
                    "scale": {
                        "type": "number",
                        "description": "General arrangement only: 50 means 1:50; leave out to "
                                       "fit the model"
                    },
                    "selected_only": {
                        "type": "boolean",
                        "description": "General arrangement only: cover the selected parts",
                        "default": False
                    }
                },
                "required": ["drawing_type"]
            }
        ),
        Tool(
            name="add_report_to_drawing",
            description="CHANGES A DRAWING. Draw a report as a table on a drawing sheet, such "
                       "as the material summary on a general arrangement, and save the drawing. "
                       "Replaces the table it drew before from the same report. No drawing may "
                       "be open in Tekla.",
            inputSchema={
                "type": "object",
                "properties": {
                    "drawing": {
                        "type": "string",
                        "description": "Mark, name or label from list_drawings; leave out for "
                                       "the only general arrangement"
                    },
                    "report": {
                        "type": "string",
                        "description": "Report template in the model folder that writes an HTML "
                                       "table (.xls.rpt); leave out for the material summary"
                    },
                    "corner": {
                        "type": "string",
                        "enum": list(drawings.CORNERS),
                        "default": "top_right"
                    }
                }
            }
        ),
        Tool(
            name="print_drawings",
            description="Print drawings to PDF files, one each, in the folder the model's Print "
                       "drawings dialog uses, or PlotFiles if it has saved none. Returns each "
                       "file's path and page size, and why any drawing was not printed. Prints "
                       "every drawing unless some are named or a type is given. No drawing may "
                       "be open in Tekla.",
            inputSchema={
                "type": "object",
                "properties": {
                    "drawings": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Marks (P1, A1), names or labels from list_drawings"
                    },
                    "drawing_type": DRAWING_TYPE,
                    "paper_size": {
                        "type": "string",
                        "enum": ["Auto", "A0", "A1", "A2", "A3", "A4", "A5"],
                        "default": "Auto"
                    },
                    "color": {
                        "type": "string",
                        "enum": ["BlackAndWhite", "GreyScale", "Color"],
                        "default": "BlackAndWhite"
                    },
                    "overwrite": {
                        "type": "boolean",
                        "description": "Replace PDF files that already exist",
                        "default": False
                    }
                }
            }
        ),
        Tool(
            name="create_connection",
            description="Connect parts with a Tekla system connection: one main part and one or "
                       "more secondary parts. Shear connection numbers: 146 shear plate simple "
                       "(fin plate), 147 welded to top flange, 149 welded to top flange S, "
                       "184 full depth, 141 clip angle, 143 two sided clip angle, 144 end plate, "
                       "142 two sided end plate.",
            inputSchema={
                "type": "object",
                "properties": {
                    "component_number": {
                        "type": "integer",
                        "description": "Tekla component number, such as 146"
                    },
                    "main_part_guid": {
                        "type": "string",
                        "description": "GUID of the column or supporting beam"
                    },
                    "secondary_part_guids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                        "description": "GUIDs of the beams being connected (two for 142 and 143)"
                    },
                    "attributes_file": {
                        "type": "string",
                        "description": "Saved connection setting to use, such as 'standard'"
                    }
                },
                "required": ["component_number", "main_part_guid", "secondary_part_guids"]
            }
        ),
        Tool(
            name="select_elements_by_filter",
            description="Select parts in the Tekla model by type/class, name, profile, material, finish and phase. "
                       "Give at least one; a part must match all that are given. Matching ignores case.",
            inputSchema={
                "type": "object",
                "properties": {
                    "element_type": {
                        "type": "string",
                        "description": "Element type (beam, column, slab, etc.)"
                    },
                    "name": {
                        "type": "string",
                        "description": "Element name filter"
                    },
                    "profile": {
                        "type": "string",
                        "description": "Profile filter"
                    },
                    "material": {
                        "type": "string",
                        "description": "Material filter"
                    },
                    "finish": {
                        "type": "string",
                        "description": "Finish filter"
                    },
                    "phase": {
                        "type": "integer",
                        "description": "Phase number filter"
                    }
                }
            }
        ),
        Tool(
            name="select_elements_by_filter_name",
            description="Select the objects matched by a saved Tekla selection filter. "
                       "An unknown name gets the list of filters that exist.",
            inputSchema={
                "type": "object",
                "properties": {
                    "filter_name": {
                        "type": "string",
                        "description": "Name of the saved selection filter, such as 'standard'"
                    }
                },
                "required": ["filter_name"]
            }
        ),
        Tool(
            name="select_elements_by_guid",
            description="Select elements in Tekla model by their GUID.",
            inputSchema={
                "type": "object",
                "properties": {
                    "guids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of element GUIDs to select"
                    }
                },
                "required": ["guids"]
            }
        ),
        Tool(
            name="select_elements_assemblies_or_main_parts",
            description="From the selected parts, select either every part of their assemblies "
                       "or just the main part of each assembly.",
            inputSchema={
                "type": "object",
                "properties": {
                    "selection_type": {
                        "type": "string",
                        "enum": ["assemblies", "main_parts"],
                        "description": "Type of selection: assemblies or main_parts"
                    }
                },
                "required": ["selection_type"]
            }
        ),
        Tool(
            name="draw_elements_labels",
            description="Draw temporary labels for the selected parts in the currently active rendered view. "
                       "Labels can show: position (part mark), guid, name, profile, material, finish, class, "
                       "weight, or a custom property (UDA) by name. Redrawing the view removes them.",
            inputSchema={
                "type": "object",
                "properties": {
                    "label_properties": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of properties to display in labels"
                    }
                },
                "required": ["label_properties"]
            }
        ),
        Tool(
            name="zoom_to_selection",
            description="Zoom the selected model views (or all visible views if none is selected) "
                       "to fit the selected parts. Changes only the camera.",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),
        Tool(
            name="show_only_selected",
            description="Show only the currently selected elements in the currently active "
                       "rendered view. Changes only the view; redrawing it shows everything again.",
            inputSchema={
                "type": "object",
                "properties": {
                    "unselected": {
                        "type": "string",
                        "enum": ["hidden", "transparent", "sticks"],
                        "description": "What happens to everything else",
                        "default": "hidden"
                    }
                }
            }
        ),
        Tool(
            name="cut_elements_with_zero_class_parts",
            description="CHANGES THE MODEL. Cut the selected parts with overlapping class 0 parts, with "
                       "optional deletion of the cutting parts. Class 0 parts in the selection do the "
                       "cutting; if none is selected, any overlapping class 0 part in the model does.",
            inputSchema={
                "type": "object",
                "properties": {
                    "delete_cutting_parts": {
                        "type": "boolean",
                        "description": "Whether to delete cutting parts after operation",
                        "default": False
                    }
                }
            }
        ),
        Tool(
            name="convert_cut_parts_to_real_parts",
            description="CHANGES THE MODEL. Make a real part from each part cut on the selected parts. "
                       "The cuts stay unless remove_cuts is true.",
            inputSchema={
                "type": "object",
                "properties": {
                    "remove_cuts": {
                        "type": "boolean",
                        "description": "Also remove each cut that now has a real part",
                        "default": False
                    }
                }
            }
        ),
        Tool(
            name="set_elements_udas",
            description="Set custom attributes (UDAs) on selected Tekla elements. "
                       "Can keep existing values or replace them with new ones.",
            inputSchema={
                "type": "object",
                "properties": {
                    "attributes": {
                        "type": "object",
                        "description": "Dictionary of attribute names and values",
                        "additionalProperties": True
                    },
                    "keep_existing": {
                        "type": "boolean",
                        "description": "If true, don't overwrite existing non-empty values",
                        "default": False
                    }
                },
                "required": ["attributes"]
            }
        ),
        Tool(
            name="get_all_elements_udas",
            description="Retrieve structured data about all custom attributes for the selected Tekla elements.",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),
        Tool(
            name="get_elements_properties",
            description="Retrieve structured data about selected elements including key properties "
                       "(position, GUID, name, profile, material, finish, class), weight, and custom properties.",
            inputSchema={
                "type": "object",
                "properties": {
                    "include_custom_properties": {
                        "type": "boolean",
                        "description": "Whether to include custom properties",
                        "default": False
                    }
                }
            }
        ),
        Tool(
            name="export_to_csv",
            description="Export a part list (GUID, name, profile, material, class, length, weight) "
                       "to CSV, plus a second _totals.csv with totals per steel section and plate "
                       "thickness. Exports the selected parts unless whole_model is true. "
                       "Bolts and welds are not parts and are not listed.",
            inputSchema={"type": "object", "properties": EXPORT_ARGUMENTS}
        ),
        Tool(
            name="export_to_xlsx",
            description="Export a part list to an Excel workbook with sheets for the parts, steel "
                       "section totals, plate thickness totals and a material summary. "
                       "Exports the selected parts unless whole_model is true.",
            inputSchema={"type": "object", "properties": EXPORT_ARGUMENTS}
        ),
        Tool(
            name="export_to_step",
            description="Export part geometry to a STEP (AP214) file, one named solid per part, "
                       "in global coordinates (mm), with cuts and holes. Built from the part "
                       "solids, not by Tekla's own STEP exporter; bolts, welds and reinforcement "
                       "are left out. Exports the selected parts unless whole_model is true.",
            inputSchema={"type": "object", "properties": EXPORT_ARGUMENTS}
        ),
        Tool(
            name="export_to_ifc",
            description="Export to IFC4 (Reference View) with Tekla's own IFC exporter, including "
                       "bolts, welds, assemblies and weights. Exports what is selected in Tekla "
                       "unless whole_model is true. Tekla also writes its export log (.htm, "
                       "ifc4export.js) and a part report beside the file.",
            inputSchema={"type": "object", "properties": EXPORT_ARGUMENTS}
        ),
        Tool(
            name="generate_reports",
            description="Generate Tekla reports from the report templates (.rpt) in the model "
                       "folder into the model's Reports folder. Runs every template unless some "
                       "are named, and reports on the whole model unless selected_only is true. "
                       "A report with the same name is replaced.",
            inputSchema={
                "type": "object",
                "properties": {
                    "templates": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Template names, with or without .rpt; leave out for all"
                    },
                    "selected_only": {
                        "type": "boolean",
                        "description": "Report on the objects selected in Tekla only",
                        "default": False
                    }
                }
            }
        ),
    ]

    return tools


@app.call_tool()
async def call_tool(name: str, arguments: Any) -> List[TextContent]:
    """Handle tool execution requests."""
    
    if not tekla_utils:
        return [TextContent(
            type="text",
            text="Error: Tekla connection not initialized. Please restart the server."
        )]
    
    try:
        result = await handle_tool_call(name, arguments)
        return [TextContent(type="text", text=result)]
        
    except TeklaAPIError as e:
        return [TextContent(type="text", text=f"Tekla API Error: {str(e)}")]
    except Exception as e:
        traceback.print_exc()
        return [TextContent(type="text", text=f"Error: {str(e)}")]


async def handle_tool_call(name: str, arguments: Dict[str, Any]) -> str:
    """Route tool calls to appropriate handlers."""

    if name == "put_components":
        return await put_components(arguments)
    elif name == "create_connection":
        return await create_connection(arguments)
    elif name == "create_steel_members":
        return await create_steel_members(arguments)
    elif name == "create_plates":
        return await create_plates(arguments)
    elif name == "modify_elements":
        return await modify_elements(arguments)
    elif name == "move_elements":
        return await move_elements(arguments)
    elif name == "copy_elements":
        return await copy_elements(arguments)
    elif name == "mirror_elements":
        return await mirror_elements(arguments)
    elif name == "delete_elements":
        return await delete_elements(arguments)
    elif name == "run_numbering":
        return await run_numbering(arguments)
    elif name == "list_drawings":
        return await list_drawings(arguments)
    elif name == "create_drawings":
        return await create_drawings(arguments)
    elif name == "print_drawings":
        return await print_drawings(arguments)
    elif name == "add_report_to_drawing":
        return await add_report_to_drawing(arguments)
    elif name == "remove_components":
        return await remove_components(arguments)
    elif name == "select_elements_by_filter":
        return await select_elements_by_filter(arguments)
    elif name == "select_elements_by_guid":
        return await select_elements_by_guid(arguments)
    elif name == "set_elements_udas":
        return await set_elements_udas(arguments)
    elif name == "get_elements_properties":
        return await get_elements_properties(arguments)
    elif name == "select_elements_by_filter_name":
        return await select_elements_by_filter_name(arguments)
    elif name == "show_only_selected":
        return await show_only_selected(arguments)
    elif name == "get_all_elements_udas":
        return await get_all_elements_udas(arguments)
    elif name == "select_elements_assemblies_or_main_parts":
        return await select_elements_assemblies_or_main_parts(arguments)
    elif name == "draw_elements_labels":
        return await draw_elements_labels(arguments)
    elif name == "cut_elements_with_zero_class_parts":
        return await cut_elements_with_zero_class_parts(arguments)
    elif name == "convert_cut_parts_to_real_parts":
        return await convert_cut_parts_to_real_parts(arguments)
    elif name == "zoom_to_selection":
        return await zoom_to_selection(arguments)
    elif name == "export_to_csv":
        return await export_to_csv(arguments)
    elif name == "export_to_xlsx":
        return await export_to_xlsx(arguments)
    elif name == "export_to_step":
        return await export_to_step(arguments)
    elif name == "export_to_ifc":
        return await export_to_ifc(arguments)
    elif name == "generate_reports":
        return await generate_reports(arguments)
    else:
        return f"Unknown tool: {name}"


# Tool implementation functions
async def put_components(args: Dict[str, Any]) -> str:
    """Put a detail on each selected beam or column."""
    number = int(args["component_number"])
    name = args.get("component_name") or f"Component {number}"

    selected = tekla_utils.get_selected_objects()
    if not selected:
        return "No elements selected. Please select elements first."

    done, empty, refused = [], 0, []
    for obj in selected:
        try:
            result = tekla_utils.insert_detail(
                obj, number, name, args.get("at", "start"),
                args.get("attributes_file"), args.get("custom_attributes"))
        except ValueError as e:
            refused.append(str(e))
            continue
        if result:
            done.append(result)
        else:
            empty += 1

    reply = f"Put component {number} on {len(done)} of {len(selected)} selected object(s)."
    for status in ("warning", "error"):
        count = sum(result["status"] == status for result in done)
        if count:
            reply += f" Tekla reports {status.upper()} status on {count}: check them."
    if empty:
        reply += (f" It built nothing on {empty}, so it was removed there: the number "
                  "may not suit the part, or may not be a one-part detail.")
    if refused:
        reply += f" Skipped {len(refused)}: {' '.join(sorted(set(refused)))}"
    return reply


async def create_steel_members(args: Dict[str, Any]) -> str:
    """Create, check or remove members from a list."""
    if args.get("remove_batch"):
        count = tekla_utils.remove_members(args["remove_batch"])
        return f"Removed {count} member(s) of batch {args['remove_batch']}."

    data = {}
    if args.get("members_file"):
        with open(args["members_file"], encoding="utf-8") as handle:
            data = json.load(handle)
    data.update({key: args[key] for key in ("members", "grid", "material") if key in args})
    default = {"material": data["material"]} if data.get("material") else {}
    members = [{**default, **member} for member in data.get("members", [])]

    result = tekla_utils.create_members(
        members, data.get("grid"), check_only=args.get("check_only", False),
        replace_grid=args.get("replace_grid", False))
    grid = " and a grid" if result["grid"] else ""
    if result["batch"] is None:
        return f"Checked {result['members']} member(s){grid}: all can be created."
    return (f"Created {result['members']} member(s){grid}. Batch: {result['batch']} "
            "(pass it as remove_batch to delete the members).")


async def create_plates(args: Dict[str, Any]) -> str:
    """Create, check or remove plates and slabs."""
    if args.get("remove_batch"):
        count = tekla_utils.remove_members(args["remove_batch"])
        return f"Removed {count} plate(s) of batch {args['remove_batch']}."

    default = {"material": args["material"]} if args.get("material") else {}
    plates = [{**default, **plate} for plate in args.get("plates", [])]
    result = tekla_utils.create_plates(plates, check_only=args.get("check_only", False))
    if result["batch"] is None:
        return f"Checked {result['plates']} plate(s): all can be created."
    return (f"Created {result['plates']} plate(s). Batch: {result['batch']} "
            "(pass it as remove_batch to delete them).")


def _refused(result: Dict[str, int]) -> str:
    return f" Tekla refused {result['refused']}." if result["refused"] else ""


async def modify_elements(args: Dict[str, Any]) -> str:
    """Change properties of the selected parts."""
    result = tekla_utils.modify_parts(
        {key: args.get(key) for key in ("profile", "material", "name", "class", "finish")})
    return f"Changed {result['changed']} part(s)." + _refused(result)


async def move_elements(args: Dict[str, Any]) -> str:
    """Move the selected parts."""
    result = tekla_utils.move_parts(args["offset"])
    return f"Moved {result['moved']} part(s)." + _refused(result)


async def copy_elements(args: Dict[str, Any]) -> str:
    """Copy the selected parts."""
    result = tekla_utils.copy_parts(args["offset"], args.get("copies", 1))
    return (f"Created {result['created']} copied part(s), now selected."
            + _refused(result))


async def mirror_elements(args: Dict[str, Any]) -> str:
    """Mirror the selected parts."""
    copy = args.get("copy", True)
    result = tekla_utils.mirror_parts(args["line"], copy)
    if copy:
        return (f"Created {result['created']} mirrored part(s), now selected."
                + _refused(result))
    return f"Mirrored {result['moved']} part(s)." + _refused(result)


async def delete_elements(args: Dict[str, Any]) -> str:
    """Delete the selected parts, once confirmed."""
    if args.get("confirm") is not True:
        lines = tekla_utils.describe_selected_parts()
        return ("Nothing was deleted. The selected parts are:\n"
                + "".join(f"  {line}\n" for line in lines)
                + "Call again with confirm set to true to delete them.")
    result = tekla_utils.delete_parts()
    return f"Deleted {result['deleted']} part(s)." + _refused(result)


async def run_numbering(args: Dict[str, Any]) -> str:
    """Number the model, or the series of the selected parts."""
    selected_only = args.get("selected_only", False)
    result = tekla_utils.run_numbering(selected_only)
    scope = "selected " if selected_only else ""
    if not result["ran"]:
        reply = f"Numbering of the {scope}parts is already up to date; nothing was run."
    else:
        reply = (f"Numbering finished for {result['parts']} {scope}part(s). If Tekla "
                 "shows its Numbering window, press Save numbers there before changing "
                 "anything else (it does so itself when the countdown ends). Its Cancel "
                 "button undoes the numbering AND every model change made since.")
    if result["unnumbered"]:
        reply += f" {result['unnumbered']} part(s) still have no number."
    return reply


async def list_drawings(args: Dict[str, Any]) -> str:
    """List the model's drawings."""
    found = drawings.list_drawings(tekla_utils, args.get("drawing_type"))
    if not found:
        return "There are no drawings of that kind in the model."
    lines = [f"{len(found)} drawing(s):"]
    for d in found:
        title = f", title {d['title']!r}" if d["title"] else ""
        mark = f", mark {d['mark']}" if d["mark"] else ""
        lines.append(f"  {d['label']} ({d['type']}{mark}{title}): {d['status']}")
    return "\n".join(lines)


async def create_drawings(args: Dict[str, Any]) -> str:
    """Create single part, assembly or general arrangement drawings."""
    kind = args["drawing_type"]
    attributes = args.get("attributes", "standard")
    if kind == "general_arrangement":
        made = drawings.create_general_arrangement(
            tekla_utils, args.get("name", "GA"), args.get("views"), args.get("scale"),
            attributes, args.get("selected_only", False))
        return (f"Created general arrangement drawing {made['label']!r} at 1:{made['scale']:g} "
                f"with {', '.join(made['views'])} views. Save the model to keep it.")

    result = drawings.create_part_drawings(tekla_utils, kind, attributes)
    what = "single part" if kind == "single_part" else "assembly"
    reply = f"Created {len(result['created'])} {what} drawing(s)"
    reply += f": {', '.join(result['created'])}." if result["created"] else "."
    if result["existed"]:
        reply += f" Already had a drawing: {', '.join(result['existed'])}."
    if result["failed"]:
        reply += f" Tekla did not create: {', '.join(result['failed'])}."
    if result["created"]:
        reply += " Save the model to keep them."
    return reply


async def print_drawings(args: Dict[str, Any]) -> str:
    """Print drawings to PDF."""
    result = drawings.print_drawings(
        tekla_utils, args.get("drawings"), args.get("drawing_type"),
        args.get("paper_size", "Auto"), args.get("color", "BlackAndWhite"),
        args.get("overwrite", False))
    asked = len(result["files"]) + len(result["failed"])
    reply = (f"Printed {len(result['files'])} of {asked} drawing(s) to PDF in "
             f"{result['folder']}\n")
    reply += "".join(f"  {path} ({size[0]} x {size[1]} mm)\n"
                     for path, size in zip(result["files"], result["sizes"]))
    if result["failed"]:
        reply += "Not printed:\n"
        reply += "".join(f"  {label}: {reason}\n" for label, reason in result["failed"])
    if result["warnings"]:
        reply += "".join(f"Warning, {warning}.\n" for warning in result["warnings"])
    if result["out_of_date"]:
        reply += f"Warning, not up to date: {', '.join(result['out_of_date'])}.\n"
    return reply


async def add_report_to_drawing(args: Dict[str, Any]) -> str:
    """Draw a report as a table on a drawing sheet."""
    made = drawings.add_report(tekla_utils, args.get("drawing"), args.get("report"),
                               args.get("corner", "top_right"))
    reply = (f"Put {made['template']} on {made['label']} as a table of {made['rows']} "
             "rows and saved the drawing. It does not update itself: run this again "
             "after the model changes.")
    if made["replaced"]:
        reply += " The earlier table from this report was replaced."
    if made["overlaps"]:
        reply += (f" Warning: it covers part of {', '.join(made['overlaps'])}. "
                  "Try another corner, or move it in Tekla.")
    return reply


async def create_connection(args: Dict[str, Any]) -> str:
    """Connect secondary parts to a main part."""
    number = args["component_number"]
    connection = tekla_utils.create_connection(
        number,
        args["main_part_guid"],
        args["secondary_part_guids"],
        args.get("attributes_file"),
    )

    outcome = {
        "ok": "Tekla reports it as OK.",
        "warning": "Tekla reports a WARNING: check it in the model.",
        "error": "Tekla reports that it FAILED (status error): it does not suit these "
                 "parts as they are. The failed connection is still in the model.",
    }.get(connection["status"],
          "Tekla gave no status for it: check it in the model.")

    return (f"Created connection {number} '{connection['name']}' "
            f"(GUID {connection['guid']}): {connection['parts']} part(s), "
            f"{connection['bolt_groups']} bolt group(s), "
            f"{connection['welds']} weld(s). {outcome}")


async def remove_components(args: Dict[str, Any]) -> str:
    """Remove components from selected elements."""
    selected = tekla_utils.get_selected_objects()
    if not selected:
        return "No elements selected. Please select elements first."

    number = args.get("component_number")
    removed, others = tekla_utils.remove_components(
        selected, args.get("component_name"), None if number is None else int(number))
    if removed:
        return f"Removed {removed} component(s)."
    if others:
        return ("Nothing was removed. No component matched; the selection has: "
                f"{', '.join(others)}.")
    return "Nothing was removed. The selection has no components."


async def select_elements_by_filter(args: Dict[str, Any]) -> str:
    """Select elements using filter criteria."""
    filter_criteria = ElementFilter(**args)
    count = tekla_utils.select_by_filter(filter_criteria, element_types)
    if not count:
        return "No parts match those criteria. The current selection was not changed."
    return f"Selected {count} parts matching filter criteria."


async def select_elements_by_guid(args: Dict[str, Any]) -> str:
    """Select elements by GUID."""
    guids = args["guids"]
    count = tekla_utils.select_by_guid(guids)
    if not count:
        return "No elements found for those GUIDs. The current selection was not changed."
    return f"Selected {count} of {len(guids)} elements by GUID."


async def set_elements_udas(args: Dict[str, Any]) -> str:
    """Set user-defined attributes on elements."""
    attributes = args["attributes"]
    keep_existing = args.get("keep_existing", False)
    
    selected = tekla_utils.get_selected_objects()
    if not selected:
        return "No elements selected. Please select elements first."
    
    results = [tekla_utils.set_user_defined_attribute(obj, name, value, keep_existing)
               for obj in selected
               for name, value in attributes.items()]
    
    reply = f"Set {results.count(True)} value(s) on {len(selected)} element(s)."
    if results.count(None):
        reply += f" Kept {results.count(None)} existing value(s)."
    if results.count(False):
        reply += f" Tekla refused {results.count(False)}."
    return reply


async def get_elements_properties(args: Dict[str, Any]) -> str:
    """Get properties of selected elements."""
    include_custom = args.get("include_custom_properties", False)
    
    selected = tekla_utils.get_selected_objects()
    if not selected:
        return "No elements selected. Please select elements first."
    
    results = []
    for obj in selected:
        props = tekla_utils.get_element_properties(obj)
        if include_custom:
            props.custom_properties = tekla_utils.get_user_defined_attributes(obj)
        results.append(props.model_dump())
    
    # Format output
    output = f"Retrieved properties for {len(selected)} elements:\n\n"
    for i, props in enumerate(results, 1):
        output += f"{i}. {props['name']} ({props['profile']})\n"
        output += f"   GUID: {props['guid']}\n"
        output += f"   Material: {props['material']}\n"
        output += f"   Class: {props['tekla_class']}\n"
        if props['finish']:
            output += f"   Finish: {props['finish']}\n"
        if props['position']:
            output += f"   Start point: {props['position']}\n"
        if props['weight']:
            output += f"   Weight: {props['weight']} kg\n"
        if include_custom:
            custom = props['custom_properties']
            output += "   Custom properties:" + ("\n" if custom else " none\n")
            for key in sorted(custom):
                output += f"     {key}: {custom[key]}\n"
        output += "\n"
    
    return output


async def zoom_to_selection(args: Dict[str, Any]) -> str:
    """Zoom model views to the selected parts."""
    views = tekla_utils.zoom_to_selection()
    return f"Zoomed {views} view(s) to the selected parts."


def _prepare_export(args: Dict[str, Any], extension: str):
    """The parts to export and the path to write them to."""
    parts = tekla_utils.get_export_parts(args.get("whole_model", False))
    info = tekla_utils.get_model_info()
    path = exporters.resolve_export_path(
        args.get("file_path"),
        export_dir=os.path.join(info["path"], "Exports"),
        default_stem=os.path.splitext(info["name"])[0],
        extension=extension,
        overwrite=args.get("overwrite", False),
    )
    return parts, path


def _part_list_summary(records, files: List[str]) -> str:
    """What was exported, for the reply to a part list export."""
    summary = f"Exported {len(records)} parts:\n"
    for _, kind, count, _, weight in exporters.material_totals(records):
        summary += f"  {kind}: {count} parts, {weight:,.2f} kg\n"
    no_weight = sum(r.weight is None for r in records)
    if no_weight:
        summary += f"Warning: {no_weight} parts have no weight; totals leave them out.\n"
    unknown = sorted({r.material for r in records if r.material_type == "Unknown"})
    if unknown:
        summary += ("Warning: not in the material catalog, so counted as neither steel "
                    f"nor concrete: {', '.join(unknown)}\n")
    return summary + "Written to:\n" + "\n".join(f"  {f}" for f in files)


async def export_to_csv(args: Dict[str, Any]) -> str:
    """Export the part list and totals to CSV."""
    parts, path = _prepare_export(args, ".csv")
    records = tekla_utils.get_part_records(parts)
    files = exporters.write_csv(records, path, args.get("overwrite", False))
    return _part_list_summary(records, files)


async def export_to_xlsx(args: Dict[str, Any]) -> str:
    """Export the part list and totals to an Excel workbook."""
    parts, path = _prepare_export(args, ".xlsx")
    records = tekla_utils.get_part_records(parts)
    exporters.write_xlsx(records, path)
    return _part_list_summary(records, [path])


async def select_elements_by_filter_name(args: Dict[str, Any]) -> str:
    """Select what a saved selection filter matches."""
    filter_name = args["filter_name"]
    count = tekla_utils.select_by_filter_name(filter_name)
    if not count:
        return (f"Filter '{filter_name}' matches nothing. "
                "The current selection was not changed.")
    return f"Selected {count} objects with filter '{filter_name}'."


async def show_only_selected(args: Dict[str, Any]) -> str:
    """Show only the selected objects in the current view."""
    unselected = args.get("unselected", "hidden")
    count = tekla_utils.show_only_selected(unselected)
    others = {"hidden": "hidden", "transparent": "transparent",
              "sticks": "drawn as sticks"}[unselected]
    return (f"Showing {count} selected objects; everything else is {others}. "
            "Redraw the view in Tekla to show everything again.")


async def get_all_elements_udas(args: Dict[str, Any]) -> str:
    """List the custom attributes of the selected objects."""
    selected = tekla_utils.get_selected_objects()
    if not selected:
        return "No elements selected. Please select elements first."

    output = f"Custom attributes of {len(selected)} elements:\n\n"
    for i, obj in enumerate(selected, 1):
        name = getattr(obj, "Name", None) or type(obj).__name__
        output += f"{i}. {name} (GUID {obj.Identifier.GUID.ToString()})\n"
        attributes = tekla_utils.get_user_defined_attributes(obj)
        if not attributes:
            output += "   no custom attributes\n"
        for key in sorted(attributes):
            output += f"   {key}: {attributes[key]}\n"
        output += "\n"
    return output


async def select_elements_assemblies_or_main_parts(args: Dict[str, Any]) -> str:
    """Select whole assemblies, or main parts, from the selection."""
    selection_type = args["selection_type"]
    assemblies, parts = tekla_utils.select_assemblies_or_main_parts(selection_type)
    if selection_type == "main_parts":
        return f"Selected {parts} main part(s)."
    return f"Selected {parts} part(s) from {assemblies} assembly(ies)."


async def draw_elements_labels(args: Dict[str, Any]) -> str:
    """Label the selected parts in the active view."""
    count, empty = tekla_utils.draw_labels(args["label_properties"])
    reply = f"Labelled {count} parts. Redraw the view in Tekla to remove the labels."
    if empty:
        reply += f" No part had a value for: {', '.join(empty)} (shown as '-')."
    return reply


async def cut_elements_with_zero_class_parts(args: Dict[str, Any]) -> str:
    """Cut the selected parts with class 0 parts."""
    result = tekla_utils.cut_with_zero_class_parts(args.get("delete_cutting_parts", False))
    where = "the selection" if result["from_selection"] else "the whole model"
    reply = (f"Made {result['cuts']} cut(s) in {result['parts']} part(s). "
             f"Cutting parts were taken from {where}; {result['cutters']} overlapped.")
    if result["already"]:
        reply += f" {result['already']} cut(s) were already there and were not repeated."
    if result["failed"]:
        reply += f" Tekla refused {result['failed']} cut(s)."
    if result["deleted"]:
        reply += f" Deleted {result['deleted']} cutting part(s)."
    return reply


async def convert_cut_parts_to_real_parts(args: Dict[str, Any]) -> str:
    """Make real parts from the part cuts on the selected parts."""
    result = tekla_utils.convert_cuts_to_parts(args.get("remove_cuts", False))
    if not (result["created"] or result["existing"] or result["failed"]):
        return "The selected parts have no part cuts. Nothing was changed."
    reply = f"Created {result['created']} part(s) from cuts."
    if result["created"]:
        reply += " They are now selected."
    if result["existing"]:
        reply += f" {result['existing']} cut(s) already had a matching part."
    if result["removed"]:
        reply += f" Removed {result['removed']} cut(s)."
    if result["failed"]:
        reply += f" Tekla refused {result['failed']} part(s)."
    return reply


async def generate_reports(args: Dict[str, Any]) -> str:
    """Run report templates and wait for Tekla to write the reports."""
    selected_only = args.get("selected_only", False)
    if selected_only and not tekla_utils.get_selected_objects():
        return "Nothing is selected. Select objects first, or leave out selected_only."

    model_dir = tekla_utils.get_model_info()["path"]
    templates = reports.choose_templates(args.get("templates"), model_dir)
    folder = os.path.join(model_dir, "Reports")
    os.makedirs(folder, exist_ok=True)

    written, failed = [], []
    for template in templates:
        path = os.path.join(folder, reports.report_file_name(template))
        before = reports.modified_time(path)
        if (tekla_utils.create_report(template, path, selected_only)
                and reports.wait_for_report(path, before)):
            written.append(path)
        else:
            failed.append(template)

    reply = f"Generated {len(written)} of {len(templates)} reports:\n"
    reply += "".join(f"  {path}\n" for path in written)
    if failed:
        reply += (f"Tekla did not write: {'; '.join(failed)}. See Tekla's session "
                  "history log.\n")
    if not tekla_utils.is_numbering_up_to_date():
        reply += ("Warning: numbering is not up to date, so position numbers show as "
                  "(?) and reports grouped by position are wrong. Use run_numbering, "
                  "then generate the reports again.\n")
    return reply


async def export_to_ifc(args: Dict[str, Any]) -> str:
    """Export to IFC with Tekla's exporter."""
    parts, path = _prepare_export(args, ".ifc")
    # Tekla also writes a log and a part report named after the file
    for extension in (".htm", ".partReport"):
        exporters.check_free(os.path.splitext(path)[0] + extension,
                             args.get("overwrite", False))

    whole_model = args.get("whole_model", False)
    has_properties = tekla_utils.export_ifc(path, whole_model)
    what = "the whole model" if whole_model else "the selection"
    reply = f"Exported {what} ({len(parts)} parts) to IFC4:\n  {path}\n"
    if not has_properties:
        reply += ("Warning: Tekla's default IFC property file was not found, so the file "
                  "has no weights or other property sets.\n")
    return reply


async def export_to_step(args: Dict[str, Any]) -> str:
    """Export part solids to a STEP file."""
    parts, path = _prepare_export(args, ".step")
    result = exporters.write_step(tekla_utils.get_part_solids(parts), path)
    reply = f"Exported {len(result['solids'])} of {len(parts)} parts as solids to:\n  {path}\n"
    if result["surfaces"]:
        reply += (f"{len(result['surfaces'])} parts did not close up and were written as "
                  f"surfaces: {', '.join(result['surfaces'])}\n")
    if result["skipped"]:
        reply += (f"{len(result['skipped'])} parts had no geometry and were left out: "
                  f"{', '.join(result['skipped'])}\n")
    return reply


async def main():
    """Main entry point for the MCP server."""
    
    print("=" * 60, file=sys.stderr)
    print("Tekla MCP Server", file=sys.stderr)
    print("=" * 60, file=sys.stderr)
    print(file=sys.stderr)
    
    # Initialize server
    if not initialize_server():
        print("\nServer initialization failed. Exiting.", file=sys.stderr)
        sys.exit(1)
    
    print("\n" + "=" * 60, file=sys.stderr)
    print("Server ready and waiting for connections...", file=sys.stderr)
    print("=" * 60, file=sys.stderr)
    
    # Run MCP server
    from mcp.server.stdio import stdio_server
    
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options()
        )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\nServer stopped by user.", file=sys.stderr)
    except Exception as e:
        print(f"\n\nServer error: {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)
