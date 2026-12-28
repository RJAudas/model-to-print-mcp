"""Synthetic unrigged subjects for isolated pose checks. Run only inside background Blender."""

import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector


class Sculpt:
    """Build one unlabeled mesh, including rigid and disconnected details."""

    def __init__(self):
        self.mesh = bmesh.new()

    def oval(self, center, radii, tilt=0):
        matrix = (
            Matrix.Translation(center)
            @ Matrix.Rotation(tilt, 4, "Y")
            @ Matrix.Diagonal((*radii, 1))
        )
        bmesh.ops.create_uvsphere(self.mesh, u_segments=20, v_segments=12, radius=1, matrix=matrix)

    def limb(self, a, b, radius, end=None):
        delta = Vector(b) - Vector(a)
        rotate = delta.to_track_quat("Z", "Y").to_matrix().to_4x4()
        bmesh.ops.create_cone(
            self.mesh,
            cap_ends=True,
            segments=18,
            radius1=radius,
            radius2=radius if end is None else end,
            depth=delta.length,
            matrix=Matrix.Translation(Vector(a) + delta / 2) @ rotate,
        )

    def digit(self, a, b, radius):
        # Enough cross sections for skinning to produce curved fingers.
        delta = Vector(b) - Vector(a)
        rotate = delta.to_track_quat("Z", "Y").to_matrix()
        previous = []
        for i in range(17):
            center = Vector(a) + delta * (i / 16)
            ring = [
                self.mesh.verts.new(
                    center
                    + rotate
                    @ Vector(
                        (radius * math.cos(j * math.pi / 6), radius * math.sin(j * math.pi / 6), 0)
                    )
                )
                for j in range(12)
            ]
            if previous:
                for j in range(12):
                    self.mesh.faces.new([previous[j - 1], previous[j], ring[j], ring[j - 1]])
            else:
                self.mesh.faces.new(ring[::-1])
            previous = ring
        self.mesh.faces.new(previous)

    def build(self, name):
        data = bpy.data.meshes.new(name)
        self.mesh.to_mesh(data)
        self.mesh.free()
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        return obj


def wolf():
    animal = Sculpt()
    animal.oval((0, 0, 22), (19, 7, 8))
    animal.oval((12, 0, 24), (10, 8, 10))
    animal.oval((16, 0, 29), (6, 6, 9), 0.45)
    animal.oval((20, 0, 35), (7, 6, 6))
    animal.oval((26, 0, 34), (6, 3.5, 2.7))
    animal.oval((31, 0, 34.5), (1.5, 2.5, 1.4))
    for sign in (-1, 1):
        animal.limb((18, sign * 3, 38), (17, sign * 4, 46), 3, 0.08)
        animal.oval((24, sign * 4.3, 36), (1.2, 0.9, 1))
        for x in (-14, 14):
            y = sign * 5
            foot = 1.5 if x < 0 else 3.5
            knee = (x + (-3 if x > 0 else 3), y, 12)
            animal.limb((x, y, 22), knee, 3.6, 2.1)
            animal.oval(knee, (2.1, 2.1, 2.1))
            animal.limb(knee, (x, y, foot), 2.1, 1.2)
            animal.oval((x, y, foot), (2.4, 2, 1.5))
            for offset in (-1, 0, 1):
                animal.oval((x + 1.8, y + offset, foot - 0.4), (1.5, 0.8, 1))
    animal.limb((-14, 0, 24), (-28, 0, 17), 2, 4)
    animal.limb((-28, 0, 17), (-37, 0, 8), 4, 0.3)
    rock = Sculpt()
    for x, z in ((-14, 0), (14, 2)):
        rock.limb((x, 0, -7), (x, 0, z), 17, 13)
    rock.oval((0, 0, -5), (27, 14, 4))
    rock.build("Rock")
    return animal.build("Wolf")


def knight(fused=False):
    figure = Sculpt()
    figure.oval((0, 0, 38), (10, 6, 15))
    figure.oval((0, 0, 58), (7, 6, 8))
    figure.oval((0, -4, 58), (6.6, 3, 3))
    for sign in (-1, 1):
        figure.limb((sign * 5, 0, 30), (sign * 6, 0, 4), 4, 3)
        figure.oval((sign * 6, -2, 3), (4, 6, 3))
        figure.oval((sign * 10, 0, 48), (5, 6, 5))
        figure.limb((sign * 10, 0, 48), (sign * 12, -5, 35), 3.5)
        figure.limb((sign * 12, -5, 35), (sign * 6, -14, 40 + sign * 5), 3.1, 2.6)
        z = 40 + sign * 5
        figure.oval((sign * 5, -16, z), (1.6, 3.5, 4))
        if not fused:
            for finger in range(4):
                h = z + 1.8 * (finger - 1.5)
                figure.digit((sign * 5, -18, h), (sign * 5, -25, h), 0.7)
            figure.digit((sign * 5, -15, z + 2.5), (sign * 0.3, -16, z + 3.5), 0.8)
        else:
            figure.oval((sign * 5, -20, z), (2.5, 4, 3.8))
    sword = Sculpt()
    sword.limb((0, -19, 30), (0, -19, 50), 2)
    sword.oval((0, -19, 29), (3, 3, 3))
    sword.limb((-10, -19, 51), (10, -19, 51), 1.5)
    sword.limb((0, -19, 51), (0, -19, 98), 3, 0)
    sword.build("Sword")
    return figure.build("Knight")


def dragon():
    beast = Sculpt()
    for i in range(18):
        x = 5 * i - 44
        z = 11 if x <= 20 else 11 + (x - 20) * 0.65
        r = min(5, 1 + i * 0.45) if x < 20 else 3
        beast.oval((x, -23, z), (5, r, r))
        beast.limb((x, -23, z + r * 0.8), (x - 1, -23, z + r * 1.8), r * 0.33, 0.05)
    for x in (-8, 8):
        beast.limb((x, -23, 11), (x, -29, 3), 2.5, 1.6)
        beast.oval((x, -29, 2), (3, 2, 2))
        beast.limb((x, -23, 11), (x, -21, 4), 2, 1.4)
        beast.oval((x, -21, 4), (2, 2, 1.5))
        for j in (-1, 0, 1):
            beast.limb((x + 1, -29 + j, 2), (x + 5, -29 + j, 0.5), 0.7, 0.05)
            beast.limb((x + j, -20, 4), (x + j, -18, 3.6), 0.6, 0.05)
    beast.oval((42, -23, 26), (7, 4, 4))
    beast.oval((46, -23, 21), (6, 3, 1), 0.21)
    beast.oval((48, -23, 21.8), (5, 1.4, 0.6), 0.15)
    for sign in (-1, 1):
        beast.limb((40, -23 + sign * 2, 28), (35, -23 + sign * 4, 35), 1.3, 0.04)
        for x in (44, 46, 48):
            beast.limb((x, -23 + sign * 1.7, 24), (x, -23 + sign * 1.7, 22.3), 0.65, 0.02)
    mountain = Sculpt()
    mountain.limb((0, 0, 0), (0, 0, 50), 19, 6)
    mountain.limb((-9, 0, 0), (-9, 0, 59), 10, 2)
    mountain.limb((9, 0, 0), (9, 0, 59), 10, 2)
    mountain.limb((0, 0, -5), (0, 0, 0), 39, 37)
    mountain.build("Mountain")
    return beast.build("Dragon")


if __name__ == "__main__":
    assert bpy.app.background and not bpy.data.filepath
    dest = Path(sys.argv[sys.argv.index("--") + 1])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Pose Bench"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.001
    subject = {"P1": wolf, "P2": lambda: knight(True), "P3": knight, "P4": dragon}[dest.stem]()
    subject.select_set(True)
    bpy.context.view_layer.objects.active = subject
    bpy.ops.wm.save_as_mainfile(filepath=str(dest))
