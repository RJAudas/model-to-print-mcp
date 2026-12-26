"""Measure the fit examples on evaluated solids in the offline Blender scene."""

import bpy

from model_to_print_mcp.blender import core
from model_to_print_mcp.validation.sections import contours


def stepped_solid(name, rings):
    """Join rectangular rings in order from the bottom face to the closing face."""
    vertices = [
        (x * length / 2, y * width / 2, z)
        for length, width, z in rings
        for x, y in [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    ]
    faces = [(3, 2, 1, 0), (12, 13, 14, 15)]
    for base in (0, 4, 8):
        for i in range(4):
            a, b = base + i, base + (i + 1) % 4
            faces.append((a, b, b + 4, a + 4))
    return core.new_object(name, bpy.context.collection, vertices, faces)


def section(part_id, z):
    """Read distinct X and Y face positions at one height in these axis-aligned fixtures."""
    check = core.check([part_id], capture=True)
    assert check["passed"], check["parts"]
    vertices, triangles = check["_view"]["parts"][part_id]
    faces = ([vertices[i] for i in tri] for tri in triangles)
    points = [p for loop in contours(faces, z) for p in loop]
    return sorted({p.real for p in points}), sorted({p.imag for p in points})


def verify(part, opening, sizes, gaps):
    left, right = part
    low, high = opening
    actual = (right - left, high - low, left - low, high - right)
    assert tuple(round(v, 4) for v in actual) == (*sizes, *gaps), actual


def check_lid(tray, outside):
    # Move the empty tray clear of the slide. The lid request specifies 0.60 mm total.
    tray.location.y = 40
    rim_x, rim_y = section(core.object_id(tray), 3)
    plug = (rim_x[2] - rim_x[1] - 0.6, rim_y[2] - rim_y[1] - 0.6)
    lid = stepped_solid("Cover", [(*plug, 2), (*plug, 4), (*outside, 4), (*outside, 6)])
    try:
        lid.location = tray.location
        lid_id = core.object_id(lid)
        plug_x, plug_y = section(lid_id, 3)
        verify(plug_x, rim_x[1:-1], (36.4, 37), (0.3, 0.3))
        verify(plug_y, rim_y[1:-1], (16.4, 17), (0.3, 0.3))
        # Same sizes and total clearance, different side gaps.
        lid.location.x += 0.1
        shifted_x, _ = section(lid_id, 3)
        verify(shifted_x, rim_x[1:-1], (36.4, 37), (0.4, 0.2))
    finally:
        core.remove_object(lid)


def check_fit_allowances(rail, carriage):
    before = core.check([rail, carriage])["parts"]
    # The head and the channel flare. Compare their horizontal spans at the same Z.
    _, head = section(rail, 4)
    _, jaws = section(carriage, 4)
    verify(head, jaws[1:-1], (8, 8.5), (0.25, 0.25))

    # A lift-out pocket uses the existing rail's widest envelope instead.
    length, width, _ = before[rail]["dimensions_mm"]
    pocket = length + 1, width + 1
    outside = pocket[0] + 4, pocket[1] + 4
    tray = stepped_solid("Pocket", [(*outside, -2), (*outside, 4), (*pocket, 4), (*pocket, 0)])
    try:
        tray.location.x = length / 2
        base_x, base_y = section(rail, 1)
        walls_x, walls_y = section(core.object_id(tray), 1)
        verify(base_x, walls_x[1:-1], (36, 37), (0.5, 0.5))
        verify(base_y, walls_y[1:-1], (16, 17), (0.5, 0.5))
        check_lid(tray, outside)
    finally:
        core.remove_object(tray)
    assert core.check([rail, carriage])["parts"] == before
    print("PASS rail pocket, dovetail flanks, centered and offset lid allowances")
