"""Write model data to CSV, XLSX and STEP files.

IFC is not written here: Tekla has its own exporter (TeklaUtils.export_ifc).

Nothing here talks to Tekla: TeklaUtils reads the model into PartRecord objects
and face lists, and these functions turn them into files.
"""

import csv
import os
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass
class PartRecord:
    """One part of the model as it appears in a part list."""
    guid: str
    name: str
    profile: str
    material: str
    material_type: str  # "Steel", "Concrete", ... from the material catalog
    part_class: str
    length: Optional[float]  # mm
    weight: Optional[float]  # kg
    plate_thickness: Optional[float] = None  # mm, only for plate profiles


PART_COLUMNS = ("GUID", "Name", "Profile", "Material", "Material type",
                "Class", "Length (mm)", "Weight (kg)")
TOTAL_COLUMNS = ("Group", "Item", "Count", "Total length (m)", "Total weight (kg)")


def resolve_export_path(file_path: Optional[str], export_dir: str,
                        default_stem: str, extension: str,
                        overwrite: bool = False) -> str:
    """
    Decide where to write an export file, and create its folder.

    Args:
        file_path: File name asked for, inside export_dir (subfolders are
                   allowed). If None, a timestamped name is used.
        export_dir: The only folder that files are written to
        extension: Required extension, such as ".csv"

    Raises:
        ValueError: If the path leads out of export_dir, the extension is
                    wrong, or the file exists and overwrite is False
    """
    if not file_path:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        file_path = f"{default_stem}_{stamp}{extension}"

    path = os.path.abspath(os.path.join(export_dir, file_path))
    folder = os.path.normcase(os.path.realpath(export_dir)) + os.sep
    if not os.path.normcase(os.path.realpath(path)).startswith(folder):
        raise ValueError(f"Exports are only saved in {export_dir}. Give a file "
                         "name, or leave it out.")
    given = os.path.splitext(path)[1].lower()
    if not given:
        path += extension
    elif given != extension and not (extension == ".step" and given == ".stp"):
        raise ValueError(f"The file name must end in {extension}, not {given}.")

    check_free(path, overwrite)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def check_free(path: str, overwrite: bool) -> None:
    """Refuse to replace a file unless overwrite is set."""
    if os.path.exists(path) and not overwrite:
        raise ValueError(f"{path} already exists. Choose another name or set "
                         "overwrite to true.")


# Part lists and totals

def _sorted(records: Sequence[PartRecord]) -> List[PartRecord]:
    return sorted(records, key=lambda r: (r.material_type, r.profile, r.name, r.guid))


def _rounded(value: Optional[float], digits: int = 2) -> Optional[float]:
    return None if value is None else round(value, digits)


def _part_row(record: PartRecord) -> list:
    return [record.guid, record.name, record.profile, record.material,
            record.material_type, record.part_class,
            _rounded(record.length, 1), _rounded(record.weight)]


def _total(group: str, item: str, records: Sequence[PartRecord],
           with_length: bool = True) -> list:
    length = None
    if with_length:
        length = round(sum(r.length or 0 for r in records) / 1000, 2)
    weight = round(sum(r.weight or 0 for r in records), 2)
    return [group, item, len(records), length, weight]


def _grouped(records, key) -> Dict:
    groups = {}
    for record in records:
        groups.setdefault(key(record), []).append(record)
    return groups


def section_totals(records: Sequence[PartRecord]) -> List[list]:
    """Totals for each steel section (every steel part that is not a plate)."""
    sections = [r for r in records
                if r.material_type == "Steel" and r.plate_thickness is None]
    groups = _grouped(sections, lambda r: r.profile)
    return [_total("Steel section", profile, groups[profile])
            for profile in sorted(groups)]


def plate_totals(records: Sequence[PartRecord]) -> List[list]:
    """Totals for each steel plate thickness."""
    plates = [r for r in records
              if r.material_type == "Steel" and r.plate_thickness is not None]
    groups = _grouped(plates, lambda r: round(r.plate_thickness, 2))
    return [_total("Steel plate", f"{thickness:g} mm", groups[thickness], False)
            for thickness in sorted(groups)]


def material_totals(records: Sequence[PartRecord]) -> List[list]:
    """Totals for each kind of material, then for all parts together."""
    groups = _grouped(records, lambda r: r.material_type)
    rows = [_total("Material type", kind, groups[kind], False)
            for kind in sorted(groups)]
    rows.append(_total("Total", "All parts", records, False))
    return rows


def totals_path_for(path: str) -> str:
    """The totals file that goes with a CSV part list."""
    stem, extension = os.path.splitext(path)
    return f"{stem}_totals{extension}"


def _csv_cell(value):
    # Keep Excel from running a name as a formula
    if isinstance(value, str) and value.startswith(("=", "@")):
        return "'" + value
    return "" if value is None else value


def _write_csv_file(path: str, header: Sequence[str], rows) -> None:
    # utf-8-sig so that Excel reads non-ASCII text correctly
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows([_csv_cell(v) for v in row] for row in rows)


def write_csv(records: Sequence[PartRecord], path: str,
              overwrite: bool = False) -> List[str]:
    """
    Write the part list to path and the totals to a second file beside it.

    Returns:
        The two paths written
    """
    totals_path = totals_path_for(path)
    check_free(totals_path, overwrite)
    _write_csv_file(path, PART_COLUMNS, [_part_row(r) for r in _sorted(records)])
    _write_csv_file(totals_path, TOTAL_COLUMNS,
                    section_totals(records) + plate_totals(records)
                    + material_totals(records))
    return [path, totals_path]


def write_xlsx(records: Sequence[PartRecord], path: str) -> str:
    """Write a workbook with the part list and the totals on separate sheets."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        raise RuntimeError("openpyxl is not installed. Run: "
                           "uv pip install -r requirements.txt")

    sheets = (
        ("Parts", PART_COLUMNS, [_part_row(r) for r in _sorted(records)]),
        ("Section totals", TOTAL_COLUMNS, section_totals(records)),
        ("Plate totals", TOTAL_COLUMNS, plate_totals(records)),
        ("Summary", TOTAL_COLUMNS, material_totals(records)),
    )

    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, header, rows in sheets:
        sheet = workbook.create_sheet(title)
        sheet.append(list(header))
        for row in rows:
            sheet.append(row)

        for cell in sheet[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="DDEBF7")
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions

        for index, name in enumerate(header, 1):
            column = [row[index - 1] for row in rows]
            width = max([len(name)] + [len(str(v)) for v in column if v is not None])
            sheet.column_dimensions[get_column_letter(index)].width = width + 3
            number_format = {"Length (mm)": "#,##0.0", "Weight (kg)": "#,##0.00",
                             "Total length (m)": "#,##0.00",
                             "Total weight (kg)": "#,##0.00"}.get(name)
            for cell in (c[0] for c in sheet.iter_rows(min_row=2, min_col=index,
                                                        max_col=index)):
                if number_format:
                    cell.number_format = number_format
                elif isinstance(cell.value, str):
                    cell.data_type = "s"  # a name starting "=" is not a formula

    workbook.save(path)
    return path


# STEP

Point = Tuple[float, float, float]
Loop = List[Point]
Face = List[Loop]  # outer loop first, anticlockwise seen from outside


@dataclass
class SolidRecord:
    """The faces of one part's solid, in global coordinates (mm)."""
    guid: str
    name: str
    faces: List[Face]


def newell(loop: Sequence[Point]) -> Point:
    """Area vector of a planar polygon: its normal, with length twice the area."""
    x = y = z = 0.0
    for a, b in zip(loop, list(loop[1:]) + [loop[0]]):
        x += (a[1] - b[1]) * (a[2] + b[2])
        y += (a[2] - b[2]) * (a[0] + b[0])
        z += (a[0] - b[0]) * (a[1] + b[1])
    return (x, y, z)


def _dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def orient_face(loops: Sequence[Loop], normal: Point) -> Face:
    """
    Turn each loop the way STEP needs it: the outer one (the largest)
    anticlockwise about the outward normal, holes clockwise.
    """
    areas = [_dot(newell(loop), normal) for loop in loops]
    order = sorted(range(len(loops)), key=lambda i: -abs(areas[i]))
    face = []
    for position, i in enumerate(order):
        wanted_positive = position == 0
        loop = list(loops[i])
        if (areas[i] > 0) != wanted_positive:
            loop.reverse()
        face.append(loop)
    return face


def _clean_face(face: Face) -> Face:
    """Round coordinates to 0.001 mm and drop repeated points and empty loops."""
    cleaned = []
    for loop in face:
        points = []
        for point in loop:
            point = tuple(round(c, 3) + 0.0 for c in point)  # + 0.0 removes -0.0
            if not points or point != points[-1]:
                points.append(point)
        if len(points) > 1 and points[0] == points[-1]:
            points.pop()
        if len(points) >= 3:
            cleaned.append(points)
        elif not cleaned:
            return []  # without its outer loop there is no face
    return cleaned


def _edges(face: Face):
    for loop in face:
        yield from zip(loop, loop[1:] + loop[:1])


def is_closed(faces: Sequence[Face]) -> bool:
    """True if every edge is shared by two faces running opposite ways."""
    edges = Counter(edge for face in faces for edge in _edges(face))
    return bool(edges) and all(count == 1 and edges.get((b, a)) == 1
                               for (a, b), count in edges.items())


def _lumps(faces: Sequence[Face]) -> List[List[Face]]:
    """Split faces into groups connected by shared edges."""
    parent = list(range(len(faces)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen = {}
    for i, face in enumerate(faces):
        for edge in _edges(face):
            parent[root(i)] = root(seen.setdefault(frozenset(edge), i))

    groups = {}
    for i, face in enumerate(faces):
        groups.setdefault(root(i), []).append(face)
    return list(groups.values())


def signed_volume(faces: Sequence[Face]) -> float:
    """Volume of a closed solid; negative if its faces point inwards."""
    return sum(_dot(loop[0], newell(loop)) for face in faces for loop in face) / 6


def _text(value: str) -> str:
    """Encode text for a STEP string."""
    encoded = []
    for char in value:
        if char == "'":
            encoded.append("''")
        elif char == "\\":
            encoded.append("\\\\")
        elif " " <= char <= "~":
            encoded.append(char)
        else:
            units = char.encode("utf-16-be").hex().upper()
            encoded.append(f"\\X2\\{units}\\X0\\")
    return "'" + "".join(encoded) + "'"


def _refs(ids) -> str:
    return "(" + ",".join(f"#{i}" for i in ids) + ")"


class _StepData:
    """Numbers STEP entities as they are added."""

    def __init__(self):
        self.lines = []

    def add(self, entity: str) -> int:
        self.lines.append(entity)
        return len(self.lines)

    def point(self, point: Point) -> int:
        x, y, z = point
        return self.add(f"CARTESIAN_POINT('',({x:.4f},{y:.4f},{z:.4f}))")

    def direction(self, vector: Point) -> int:
        length = _dot(vector, vector) ** 0.5
        x, y, z = (c / length + 0.0 for c in vector)
        return self.add(f"DIRECTION('',({x:.9f},{y:.9f},{z:.9f}))")

    def axis(self, origin: Point, z: Point, x: Point) -> int:
        return self.add(f"AXIS2_PLACEMENT_3D('',#{self.point(origin)},"
                        f"#{self.direction(z)},#{self.direction(x)})")

    def shell(self, faces: Sequence[Face], kind: str) -> int:
        """Add the faces of one lump as a CLOSED_SHELL or OPEN_SHELL."""
        vertices, edges = {}, {}

        def vertex(point):
            if point not in vertices:
                vertices[point] = self.add(f"VERTEX_POINT('',#{self.point(point)})")
            return vertices[point]

        def oriented_edge(a, b):
            forward = (a, b) in edges or (b, a) not in edges
            key = (a, b) if forward else (b, a)
            if key not in edges:
                start, end = key
                along = tuple(e - s for s, e in zip(start, end))
                vector = self.add(f"VECTOR('',#{self.direction(along)},1.)")
                line = self.add(f"LINE('',#{self.point(start)},#{vector})")
                edges[key] = self.add(f"EDGE_CURVE('',#{vertex(start)},"
                                      f"#{vertex(end)},#{line},.T.)")
            flag = ".T." if forward else ".F."
            return self.add(f"ORIENTED_EDGE('',*,*,#{edges[key]},{flag})")

        face_ids = []
        for face in faces:
            normal = newell(face[0])
            if _dot(normal, normal) == 0:
                continue
            bounds = []
            for i, loop in enumerate(face):
                loop_edges = [oriented_edge(a, b)
                              for a, b in zip(loop, loop[1:] + loop[:1])]
                edge_loop = self.add(f"EDGE_LOOP('',{_refs(loop_edges)})")
                bound = "FACE_OUTER_BOUND" if i == 0 else "FACE_BOUND"
                bounds.append(self.add(f"{bound}('',#{edge_loop},.T.)"))
            x = tuple(e - s for s, e in zip(face[0][0], face[0][1]))
            plane = self.add(f"PLANE('',#{self.axis(face[0][0], normal, x)})")
            face_ids.append(self.add(f"ADVANCED_FACE('',{_refs(bounds)},#{plane},.T.)"))

        return self.add(f"{kind}('',{_refs(face_ids)})")


def write_step(solids: Sequence[SolidRecord], path: str) -> Dict[str, list]:
    """
    Write part solids to a STEP AP214 file, one named body per part.

    A part whose faces do not close up is written as surfaces instead of a
    solid.

    Returns:
        GUIDs of the parts written as "solids", as "surfaces", and "skipped"
        because they had no faces

    Raises:
        ValueError: If no part has any faces
    """
    result = {"solids": [], "surfaces": [], "skipped": []}
    data = _StepData()

    app = data.add("APPLICATION_CONTEXT("
                   "'core data for automotive mechanical design processes')")
    data.add("APPLICATION_PROTOCOL_DEFINITION('international standard',"
             f"'automotive_design',2000,#{app})")
    product_context = data.add(f"PRODUCT_CONTEXT('',#{app},'mechanical')")
    definition_context = data.add(
        f"PRODUCT_DEFINITION_CONTEXT('part definition',#{app},'design')")
    mm = data.add("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))")
    radian = data.add("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))")
    steradian = data.add("(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())")
    tolerance = data.add("UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(0.001),"
                         f"#{mm},'distance_accuracy_value','')")
    context = data.add(
        "(GEOMETRIC_REPRESENTATION_CONTEXT(3)"
        f"GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{tolerance}))"
        f"GLOBAL_UNIT_ASSIGNED_CONTEXT((#{mm},#{radian},#{steradian}))"
        "REPRESENTATION_CONTEXT('','3D'))")
    origin = data.axis((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))

    products = []
    for solid in solids:
        faces = [face for face in map(_clean_face, solid.faces) if face]
        if not faces:
            result["skipped"].append(solid.guid)
            continue

        lumps = _lumps(faces)
        closed = is_closed(faces) and all(signed_volume(l) > 0 for l in lumps)
        name = _text(solid.name)
        if closed:
            shells = [data.shell(lump, "CLOSED_SHELL") for lump in lumps]
            items = [data.add(f"MANIFOLD_SOLID_BREP({name},#{s})") for s in shells]
            representation_type = "ADVANCED_BREP_SHAPE_REPRESENTATION"
        else:
            shells = [data.shell(lump, "OPEN_SHELL") for lump in lumps]
            items = [data.add(f"SHELL_BASED_SURFACE_MODEL({name},{_refs(shells)})")]
            representation_type = "MANIFOLD_SURFACE_SHAPE_REPRESENTATION"
        result["solids" if closed else "surfaces"].append(solid.guid)

        product = data.add(f"PRODUCT({_text(solid.guid)},{name},'',(#{product_context}))")
        formation = data.add(f"PRODUCT_DEFINITION_FORMATION('','',#{product})")
        definition = data.add(f"PRODUCT_DEFINITION('design','',#{formation},"
                              f"#{definition_context})")
        shape = data.add(f"PRODUCT_DEFINITION_SHAPE('','',#{definition})")
        representation = data.add(
            f"{representation_type}({name},{_refs([origin] + items)},#{context})")
        data.add(f"SHAPE_DEFINITION_REPRESENTATION(#{shape},#{representation})")
        products.append(product)

    if not products:
        raise ValueError("None of the parts has any geometry to export.")
    data.add(f"PRODUCT_RELATED_PRODUCT_CATEGORY('part',$,{_refs(products)})")

    stamp = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("ISO-10303-21;\nHEADER;\n"
                "FILE_DESCRIPTION(('Tekla Structures part solids'),'2;1');\n"
                f"FILE_NAME({_text(os.path.basename(path))},'{stamp}',(''),(''),"
                "'Tekla MCP Server','Tekla Structures','');\n"
                "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\n"
                "ENDSEC;\nDATA;\n")
        f.writelines(f"#{i}={line};\n" for i, line in enumerate(data.lines, 1))
        f.write("ENDSEC;\nEND-ISO-10303-21;\n")
    return result
