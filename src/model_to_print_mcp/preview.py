"""Offscreen diagnostic projections from checked triangles and actual extrusion paths."""

import base64
import zlib
from collections import Counter
from io import BytesIO
from math import ceil, sqrt

from PIL import Image, ImageDraw, ImageFont

INK, PAPER, MUTED = "#122D46", "#EFF4F8", "#536E82"
TEAL, BLUE, RED = "#008478", "#2760C7", "#D43D31"


def label(draw, x, y, value, size=16, color=INK):
    draw.text((x, y), str(value), font=ImageFont.load_default(size=size), fill=color)


def fit(points, box):
    x, y, w, h = box
    xs, ys = zip(*points, strict=True)
    mid_x, mid_y = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    scale = min(w / max(max(xs) - min(xs), 0.001), h / max(max(ys) - min(ys), 0.001))
    return lambda a, b: (x + w / 2 + (a - mid_x) * scale, y + h / 2 - (b - mid_y) * scale)


def paths(image, d, v):
    x, y = v["corner"].real, v["corner"].imag
    label(
        d, 32, 22, f"WALL PATHS    /    {v['stage'].upper()}    /    PLATE {v['plate']}", 16, TEAL
    )
    label(d, 32, 51, f"{v['name']}    /    Layer {v['layer']}    /    Z {v['height']:g} mm", 23)
    pts = [(p.real, p.imag) for _, run in v["runs"] for p in run]
    d.rounded_rectangle((25, 110, 875, 440), 14, "white")
    for i, coords in enumerate((pts + [(x, y)], [(x - 3, y - 3), (x + 3, y + 3)])):
        # Draw zoom in a clipped panel so long moves never extend over annotations.
        panel = Image.new("RGB", (400, 275), "white")
        lines = ImageDraw.Draw(panel)
        project = fit(coords, (15, 10, 370, 255))
        for kind, run in v["runs"]:
            color = BLUE if kind == "Outer wall" else TEAL
            lines.line(
                [project(p.real, p.imag) for p in run], color, width=3 + i * 2, joint="curve"
            )
        a, b = project(x, y)
        lines.ellipse((a - 9, b - 9, a + 9, b + 9), outline=RED, width=3)
        left = 40 + i * 420
        image.paste(panel, (left, 150))
        label(
            d, left, 120, "Whole layer" if not i else f"Bend at X {x:.3f}, Y {y:.3f} mm", 16, MUTED
        )
    label(d, 32, 459, "Outer wall", 17, BLUE)
    label(d, 175, 459, "Inner wall", 17, TEAL)
    label(
        d,
        327,
        459,
        str(v["problem"] or "Checked bend").capitalize(),
        17,
        RED if v["problem"] else INK,
    )


def raster(image, faces, project):
    """Interpolate depth on each scanline. Sorting face centroids hides thin features."""
    pixels = image.load()
    depth = [[-float("inf")] * image.width for _ in range(image.height)]
    budget = 4_000_000
    for triangle, color in faces:
        pts = [(*project(*uv), z) for uv, z in triangle]
        ys = [y for _, y, _ in pts]
        for row in range(ceil(min(ys)), ceil(max(ys))):
            cuts = []
            for (x, y, z), (xx, yy, zz) in zip(pts, pts[1:] + pts[:1], strict=True):
                if min(y, yy) <= row < max(y, yy):
                    ratio = (row - y) / (yy - y)
                    cuts.append((x + ratio * (xx - x), z + ratio * (zz - z)))
            if len(cuts) != 2:
                continue
            (a, left), (b, right) = sorted(cuts)
            if b <= a:
                continue
            budget -= ceil(b) - ceil(a)
            if budget < 0:
                raise ValueError("Projection is too complex.")
            delta = (right - left) / (b - a)
            for col in range(ceil(a), ceil(b)):
                z = left + (col - a) * delta
                if z > depth[row][col]:
                    depth[row][col] = z
                    pixels[col, row] = color


def model(image, d, v):
    motion = "moving" in v
    title = (
        "Motion sample" if motion else ("Print orientation" if v.get("pose") else "Evaluated mesh")
    )
    label(d, 30, 20, "MODEL TO PRINT    /    " + title.upper(), 16, TEAL)
    if motion:
        state = "Overlap" if v["blocked"] else ("Inconclusive" if v["uncertain"] else "Sample")
        subtitle = f"{state} at {v['mm']:g} mm along {v['axis']}"
    elif v.get("pose"):
        subtitle = "Individual parts   /   Z up"
    else:
        subtitle = "World space   /   Z up"
    label(d, 30, 49, subtitle, 24)
    parts = list(v["parts"].items())
    boxes = [[p] for p in parts[:6]] if v.get("pose") else [parts]
    cols = min(3, len(boxes))
    rows = ceil(len(boxes) / cols)
    w, h = 840 / cols, 340 / rows
    highlighted = False
    for i, group in enumerate(boxes):
        left = 30 + i % cols * w
        top = 100 + i // cols * h
        d.rounded_rectangle((left, top, left + w - 8, top + h - 8), 12, "white")
        faces = []
        points = []
        defects = []
        for key, (verts, tris) in group:
            shift = v["offset"] if key == v.get("moving") else (0, 0, 0)
            xyz = [tuple(a + b for a, b in zip(pt, shift, strict=True)) for pt in verts]
            # Fixed unit camera. Project the evaluated triangles without changing Blender.
            uv = [(0.8 * x - 0.6 * y, 0.3 * x + 0.4 * y + 0.866025 * z) for x, y, z in xyz]
            depth = [-0.519615 * x - 0.69282 * y + 0.5 * z for x, y, z in xyz]
            points.extend(uv)
            if key in v.get("invalid", ()):
                # An interior triangulation edge has two incident faces. Draw
                # problem edges even if they face away from the camera.
                edges = Counter(
                    tuple(sorted((a, b)))
                    for tri in tris
                    for a, b in zip(tri, tri[1:] + tri[:1], strict=True)
                )
                defects.extend((uv[a], uv[b]) for (a, b), count in edges.items() if count != 2)
            alert = key in v.get("blocked", []) or key in v.get("invalid", [])
            base = (
                (216, 66, 52)
                if alert
                else ((38, 105, 208) if key == v.get("moving") else (17, 148, 139))
            )
            if key in v.get("temporary", ()):
                base = (232, 139, 30)
            for tri in tris:
                a, b, c = [xyz[j] for j in tri]
                u = [j - k for j, k in zip(b, a, strict=True)]
                t = [j - k for j, k in zip(c, a, strict=True)]
                nx, ny, nz = (
                    u[1] * t[2] - u[2] * t[1],
                    u[2] * t[0] - u[0] * t[2],
                    u[0] * t[1] - u[1] * t[0],
                )
                light = (0.4 * nx - 0.5 * ny + 0.76 * nz) / max(
                    1e-12, sqrt(nx * nx + ny * ny + nz * nz)
                )
                shade = tuple(min(255, int(k * (0.86 + 0.35 * light))) for k in base)
                faces.append(([(uv[j], depth[j]) for j in tri], shade))
        if not points:
            continue
        project = fit(points, (left + 24, top + 24, w - 56, h - 78))
        raster(image, faces, project)
        for start, end in defects:
            line = [project(*start), project(*end)]
            d.line(line, INK, width=6)
            d.line(line, "#FFE15C", width=3)
            highlighted = True
        if v.get("blocked"):
            for obstacle in v["blocked"]:
                verts = v["parts"][obstacle][0]
                if verts:
                    x, y, z = (sum(col) / len(verts) for col in zip(*verts, strict=True))
                    a, b = project(0.8 * x - 0.6 * y, 0.3 * x + 0.4 * y + 0.866025 * z)
                    d.ellipse((a - 14, b - 14, a + 14, b + 14), outline="white", width=5)
                    d.ellipse((a - 13, b - 13, a + 13, b + 13), outline=RED, width=3)
        names = [
            v.get("names", {}).get(k, str(k)) for k, _ in group if k not in v.get("temporary", ())
        ]
        if v.get("temporary"):
            count = len(v["temporary"])
            names.append(f"{count} temporary {'post' if count == 1 else 'posts'}")
        label(d, left + 14, top + h - 38, ", ".join(names)[: max(1, int((w - 42) / 9))], 15, MUTED)
    if motion:
        label(d, 30, 458, "Blue = mover     Teal = fixed     Red = overlapping obstacle", 17)
    elif v.get("temporary"):
        label(d, 30, 458, "Orange = removable supports     Teal = permanent parts", 17)
    elif v.get("invalid"):
        detail = (
            "Yellow = open or non-manifold edges"
            if highlighted
            else "See the issue counts for each part."
        )
        label(d, 30, 458, f"Red = invalid mesh     {detail}", 17, RED)
    else:
        label(
            d,
            30,
            458,
            "First six parts shown"
            if len(parts) > 6 and v.get("pose")
            else "Projected triangles   /   Use the report for measurements.",
            17,
            MUTED,
        )


def character_picture(view):
    n = view["size"]
    rgb = zlib.decompress(base64.b64decode(view["rgb"], validate=True))
    panel = Image.frombytes("RGB", (n, n), rgb)
    d = ImageDraw.Draw(panel)
    for name, a, b in view["guides"]:
        d.line([tuple(a), tuple(b)], fill=INK, width=5)
        d.line([tuple(a), tuple(b)], fill="#ffe05c", width=2)
        x, y = a
        d.ellipse((x - 3, y - 3, x + 3, y + 3), fill="#ffe05c", outline=INK)
        d.text(
            (x + 5, y - 10),
            name,
            font=ImageFont.load_default(size=12),
            fill=INK,
            stroke_width=2,
            stroke_fill="white",
        )
    card = Image.new("RGB", (n, n + 84), "white")
    card.paste(panel, (0, 40))
    draw = ImageDraw.Draw(card)
    label(draw, 12, 12, view["view"].replace("_", " ").upper(), 16)
    label(draw, n - 155, 13, f"{view['span_mm']:.4g} mm across", 14, TEAL)
    center = ", ".join(f"{x:.4g}" for x in view["center_mm"])
    label(draw, 12, n + 53, f"Center XYZ  ({center}) mm", 14, MUTED)
    out = BytesIO()
    card.save(out, "PNG")
    return out.getvalue()


def render(kind, view):
    if kind.startswith("character_"):
        return character_picture(view)
    image = Image.new("RGB", (900, 510), PAPER)
    draw = ImageDraw.Draw(image)
    if kind.startswith("walls_"):
        paths(image, draw, view)
    else:
        model(image, draw, view)
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
