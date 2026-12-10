"""Render a clean architectural orthographic 3D local warehouse bay for ORIJ Figure 1(a).

Faithful to the exact station coordinates of spatial_warehouse-16-6008 (K=3):
  s0=(0,0), s1=(3,0) [Task 13], s2=(6,0) [Tasks 6 & 94], s3=(0,4), s4=(3,4) [Task 20].
Zero text inside Blender; all annotations and Panel (b) live as native editable PPTX vectors.
"""
import math
import os
from pathlib import Path
import bpy
from mathutils import Vector, Euler

_BASE_DIR = Path(__file__).resolve().parent.parent
_DEFAULT_MASTERS = _BASE_DIR / "masters"
_MASTERS_DIR = Path(os.environ.get("FAPR_MASTERS_DIR", str(_DEFAULT_MASTERS)))
_MASTERS_DIR.mkdir(parents=True, exist_ok=True)
OUT_PNG = str(_MASTERS_DIR / "fig1a_warehouse_3d.png")
OUT_BLEND = str(_MASTERS_DIR / "fig1a_warehouse_3d.blend")


def hex_rgba(h, a=1.0):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4))
    # sRGB to linear for Blender Principled BSDF
    def to_lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (to_lin(r), to_lin(g), to_lin(b), a)


def make_mat(name, color_hex, roughness=0.45, metallic=0.05, alpha=1.0, emission=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    rgba = hex_rgba(color_hex, alpha)
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if alpha < 1.0:
        bsdf.inputs["Alpha"].default_value = alpha
    if emission > 0.0:
        bsdf.inputs["Emission Color"].default_value = rgba
        bsdf.inputs["Emission Strength"].default_value = emission
    return mat


def add_beveled_box(name, loc, scale, mat, bevel_w=0.04, rot_z=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    obj.rotation_euler = (0.0, 0.0, rot_z)
    bpy.ops.object.transform_apply(scale=True)
    if bevel_w > 0:
        mod = obj.modifiers.new(name="Bevel", type="BEVEL")
        mod.width = bevel_w
        mod.segments = 3
    obj.data.materials.append(mat)
    return obj


def add_cylinder(name, loc, radius, depth, mat, verts=40, rot=(0.0, 0.0, 0.0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=radius, depth=depth, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.rotation_euler = rot
    obj.data.materials.append(mat)
    return obj


def add_ring(name, loc, radius, tube_r, mat, seg_maj=64, seg_min=20):
    bpy.ops.mesh.primitive_torus_add(
        location=loc,
        major_radius=radius,
        minor_radius=tube_r,
        major_segments=seg_maj,
        minor_segments=seg_min,
    )
    obj = bpy.context.active_object
    obj.name = name
    obj.data.materials.append(mat)
    return obj


def add_station(name, xy, accent_mat, base_mat, dark_mat, light_mat, active=True, style="arm"):
    x, y = xy
    # Low-profile recessed docking pad
    add_beveled_box(f"{name}_pad", (x, y, 0.03), (1.55, 1.35, 0.06), base_mat, bevel_w=0.02)
    # Accent perimeter frame strips
    border_h = 0.065 if active else 0.045
    t = 0.075
    add_beveled_box(f"{name}_b1", (x, y - 0.67, border_h * 0.5), (1.60, t, border_h), accent_mat, bevel_w=0.01)
    add_beveled_box(f"{name}_b2", (x, y + 0.67, border_h * 0.5), (1.60, t, border_h), accent_mat, bevel_w=0.01)
    add_beveled_box(f"{name}_b3", (x - 0.77, y, border_h * 0.5), (t, 1.40, border_h), accent_mat, bevel_w=0.01)
    add_beveled_box(f"{name}_b4", (x + 0.77, y, border_h * 0.5), (t, 1.40, border_h), accent_mat, bevel_w=0.01)

    if not active:
        # Subtle context station table only
        add_beveled_box(f"{name}_bench", (x - 0.35, y + 0.32, 0.22), (0.55, 0.36, 0.38), light_mat, bevel_w=0.02)
        return

    # Rear compact industrial console / worktable (placed on far +y/-x back edge so front stays totally open!)
    bx, by = x - 0.22, y + 0.36
    add_beveled_box(f"{name}_pedestal", (bx, by, 0.24), (0.86, 0.42, 0.44), light_mat, bevel_w=0.025)
    add_beveled_box(f"{name}_top", (bx, by, 0.47), (0.90, 0.46, 0.05), dark_mat, bevel_w=0.012)
    # Status beacon pillar on back-right of station
    add_cylinder(f"{name}_pole", (x + 0.48, y + 0.42, 0.34), 0.045, 0.62, dark_mat)
    add_cylinder(f"{name}_beacon", (x + 0.48, y + 0.42, 0.68), 0.068, 0.12, accent_mat)

    if style == "arm":
        # Compact articulated transfer arm on pedestal (s2)
        add_cylinder(f"{name}_armbase", (bx + 0.15, by, 0.54), 0.11, 0.10, dark_mat)
        add_beveled_box(f"{name}_arm1", (bx + 0.18, by - 0.10, 0.72), (0.10, 0.10, 0.34), accent_mat, bevel_w=0.015)
        add_beveled_box(f"{name}_arm2", (bx + 0.25, by - 0.26, 0.84), (0.09, 0.36, 0.08), light_mat, bevel_w=0.012)
    elif style == "gantry":
        # Compact pallet bay + low frame (s1)
        add_beveled_box(f"{name}_crate", (bx - 0.12, by, 0.61), (0.34, 0.28, 0.24), accent_mat, bevel_w=0.02)
        add_beveled_box(f"{name}_crate2", (bx + 0.22, by, 0.57), (0.24, 0.24, 0.16), base_mat, bevel_w=0.018)
    elif style == "assembly":
        # Precision fixture arch (s4)
        add_beveled_box(f"{name}_p1", (bx - 0.32, by, 0.68), (0.08, 0.08, 0.38), dark_mat, bevel_w=0.01)
        add_beveled_box(f"{name}_p2", (bx + 0.32, by, 0.68), (0.08, 0.08, 0.38), dark_mat, bevel_w=0.01)
        add_beveled_box(f"{name}_bar", (bx, by, 0.87), (0.76, 0.10, 0.08), accent_mat, bevel_w=0.015)
        add_beveled_box(f"{name}_workpiece", (bx, by, 0.56), (0.32, 0.22, 0.14), light_mat, bevel_w=0.015)


def add_amr(name, xy, body_mat, trim_mat, wheel_mat, role=0, yaw_deg=0.0, halo_mat=None):
    x, y = xy
    yaw = math.radians(yaw_deg)
    # Create parent empty so whole AMR rotates cleanly
    empty = bpy.data.objects.new(f"{name}_root", None)
    bpy.context.collection.objects.link(empty)
    empty.location = (x, y, 0.0)
    empty.rotation_euler = (0.0, 0.0, yaw)

    def attach(obj):
        obj.parent = empty
        return obj

    if role == 0:
        # Heavy flatbed carrier (r0, r1)
        chassis = add_beveled_box(f"{name}_chassis", (0, 0, 0.15), (0.62, 0.44, 0.16), body_mat, bevel_w=0.03)
        deck = add_beveled_box(f"{name}_deck", (-0.04, 0, 0.25), (0.48, 0.36, 0.05), trim_mat, bevel_w=0.015)
        lidar = add_cylinder(f"{name}_lidar", (0.20, 0, 0.27), 0.07, 0.09, wheel_mat)
        for obj in (chassis, deck, lidar):
            attach(obj)
        for wx in (-0.20, 0.20):
            for wy in (-0.23, 0.23):
                w = add_cylinder(f"{name}_w", (wx, wy, 0.08), 0.08, 0.05, wheel_mat, rot=(math.pi / 2, 0, 0))
                attach(w)
    elif role == 1:
        # Precision handler AMR with cylindrical turret & mini-arm (r7 - the leased robot!)
        base = add_cylinder(f"{name}_base", (0, 0, 0.14), 0.28, 0.16, body_mat)
        band = add_cylinder(f"{name}_band", (0, 0, 0.23), 0.25, 0.05, trim_mat)
        turret = add_cylinder(f"{name}_turret", (0, 0, 0.34), 0.14, 0.18, wheel_mat)
        mast = add_beveled_box(f"{name}_mast", (0.14, 0, 0.40), (0.24, 0.08, 0.07), body_mat, bevel_w=0.015)
        cap = add_cylinder(f"{name}_cap", (0, 0, 0.45), 0.075, 0.05, trim_mat)
        for obj in (base, band, turret, mast, cap):
            attach(obj)
    else:
        # Role 2 compact courier AMR (r11, r12)
        chassis = add_beveled_box(f"{name}_chassis", (0, 0, 0.13), (0.44, 0.36, 0.15), body_mat, bevel_w=0.03)
        top = add_beveled_box(f"{name}_top", (0, 0, 0.23), (0.30, 0.24, 0.08), trim_mat, bevel_w=0.018)
        for obj in (chassis, top):
            attach(obj)
        for wx in (-0.14, 0.14):
            for wy in (-0.19, 0.19):
                w = add_cylinder(f"{name}_w", (wx, wy, 0.07), 0.07, 0.045, wheel_mat, rot=(math.pi / 2, 0, 0))
                attach(w)

    if halo_mat is not None:
        # Crisp flat floor lease ring around r7
        ring = add_ring(f"{name}_lease_halo", (x, y, 0.018), 0.48, 0.032, halo_mat)
        ring.scale = (1.0, 1.0, 0.35)


def add_corridor_strip(name, p1, p2, width, mat, z=0.008):
    v1 = Vector((p1[0], p1[1], z))
    v2 = Vector((p2[0], p2[1], z))
    mid = (v1 + v2) * 0.5
    diff = v2 - v1
    length = diff.length
    angle = math.atan2(diff.y, diff.x)
    add_beveled_box(name, (mid.x, mid.y, z), (length, width, 0.012), mat, bevel_w=0.003, rot_z=angle)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    # Use Cycles CPU with OpenImageDenoise (fast and ultra-clean studio shadows on Apple Silicon)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 64
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 2

    # Crisp high-res 600 DPI @ ~3.75 in wide panel -> 2400 x 1350 px
    scene.render.resolution_x = 2400
    scene.render.resolution_y = 1350
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.55

    # Pure white architectural studio world
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    bg.inputs["Strength"].default_value = 0.55

    # Materials harmonized 1:1 with ORIJ Okabe-Ito design tokens (calibrated for crisp contrast)
    m_studio_floor = make_mat("StudioFloor", "#FFFFFF", roughness=0.92, metallic=0.0)
    m_slab = make_mat("BaySlab", "#E6ECF2", roughness=0.72, metallic=0.0)
    m_slab_edge = make_mat("BayEdge", "#AEBAC7", roughness=0.55, metallic=0.05)
    m_grid = make_mat("GridLine", "#C2CDD8", roughness=0.80, metallic=0.0)
    m_pad_ctx = make_mat("PadCtx", "#D6DFE8", roughness=0.65)
    m_accent_ctx = make_mat("AccentCtx", "#8B9AA8", roughness=0.55)
    m_pad_act = make_mat("PadAct", "#F1F5F9", roughness=0.58)
    m_light = make_mat("MetalLight", "#CFD8E2", roughness=0.40, metallic=0.18)
    m_dark = make_mat("InkDark", "#1F2933", roughness=0.42, metallic=0.20)

    # Semantic Okabe-Ito accents
    m_cobalt = make_mat("Cobalt", "#0072B2", roughness=0.35, metallic=0.10)      # s2 / Role 0 carrier
    m_vermilion = make_mat("Vermilion", "#D55E00", roughness=0.35, metallic=0.10)  # s4 / Lease r7
    m_amber = make_mat("Amber", "#E69F00", roughness=0.38, metallic=0.08)      # s1 (Task 13)
    m_sky = make_mat("SkyBlue", "#56B4E9", roughness=0.38, metallic=0.08)      # Role 2 support
    m_slate = make_mat("Slate", "#626E79", roughness=0.45, metallic=0.12)
    m_white_trim = make_mat("WhiteTrim", "#F8FAFC", roughness=0.35, metallic=0.05)
    m_route_blue = make_mat("RouteBlue", "#A9CFE6", roughness=0.60, metallic=0.0)
    m_route_verm = make_mat("RouteVerm", "#F2B68E", roughness=0.60, metallic=0.0)
    m_halo = make_mat("LeaseHalo", "#D55E00", roughness=0.25, metallic=0.0, emission=0.35)

    # Transparent background without floor plane so the crisp raised slab floats cleanly on pure white PPTX slide
    # Clean raised architectural warehouse floor platform covering exact (0..6) x (0..4) bay + neat margin
    add_beveled_box("WarehouseSlab", (3.0, 2.0, -0.09), (8.4, 6.2, 0.18), m_slab, bevel_w=0.04)
    add_beveled_box("WarehousePlinth", (3.0, 2.0, -0.15), (8.55, 6.35, 0.06), m_slab_edge, bevel_w=0.02)

    # Subtle architectural floor grid lines at 1-unit spacing
    for gx in range(-1, 8):
        add_beveled_box(f"GridX_{gx}", (gx, 2.0, 0.002), (0.018, 6.0, 0.004), m_grid, bevel_w=0.0)
    for gy in range(-1, 6):
        add_beveled_box(f"GridY_{gy}", (3.0, gy, 0.002), (8.2, 0.018, 0.004), m_grid, bevel_w=0.0)

    # Subtle floor transport lanes showing resource contention between s2, s1, s4
    add_corridor_strip("Lane_s2_s1", (5.15, -0.25), (3.85, -0.25), 0.14, m_route_blue)
    add_corridor_strip("Lane_s2_s4", (5.30, 0.72), (3.70, 3.25), 0.14, m_route_verm)
    add_corridor_strip("Lane_s1_s4", (3.0, 0.75), (3.0, 3.25), 0.14, m_route_blue)

    # Five EXACT stations of spatial_warehouse-16-6008 (K=3)
    add_station("s0", (0.0, 0.0), m_accent_ctx, m_pad_ctx, m_dark, m_light, active=False)
    add_station("s3", (0.0, 4.0), m_accent_ctx, m_pad_ctx, m_dark, m_light, active=False)
    add_station("s1", (3.0, 0.0), m_amber, m_pad_act, m_dark, m_light, active=True, style="gantry")
    add_station("s2", (6.0, 0.0), m_cobalt, m_pad_act, m_dark, m_light, active=True, style="arm")
    add_station("s4", (3.0, 4.0), m_vermilion, m_pad_act, m_dark, m_light, active=True, style="assembly")

    # Heterogeneous AMRs positioned truthfully around their assigned stations/corridors:
    # r0 (Role 0): finishing trigger Task 6 at s2=(6,0)
    add_amr("r0", (6.30, -0.22), m_cobalt, m_white_trim, m_dark, role=0, yaw_deg=110)
    # r1 (Role 0, shared across Tasks 94, 13, 20): moving in corridor between s2, s1, s4
    add_amr("r1", (4.55, 0.35), m_cobalt, m_white_trim, m_dark, role=0, yaw_deg=165)
    # r7 (Role 1, SINGLE SELECTED LEASE, shared across Tasks 6, 94, 13, 20): central contention hub with lease ring
    add_amr("r7", (4.35, 1.95), m_vermilion, m_white_trim, m_dark, role=1, yaw_deg=135, halo_mat=m_halo)
    # r11 (Role 2): docked at s1=(3,0) for Task 13
    add_amr("r11", (2.62, -0.25), m_sky, m_white_trim, m_dark, role=2, yaw_deg=35)
    # r12 (Role 2): queued at s4=(3,4) for Task 20
    add_amr("r12", (2.60, 3.68), m_sky, m_white_trim, m_dark, role=2, yaw_deg=30)

    # Studio 3-point soft area lighting (bright, airy, zero harsh black shadows)
    def add_area_light(name, loc, target, energy, size, color=(1.0, 1.0, 1.0)):
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.size = size
        ldata.color = color
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        bpy.context.collection.objects.link(lobj)
        lobj.location = loc
        direction = Vector(target) - Vector(loc)
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        return lobj

    add_area_light("KeyLight", (9.5, -6.5, 11.5), (3.4, 1.7, 0.2), energy=900, size=7.0, color=(1.0, 0.99, 0.97))
    add_area_light("FillLight", (-5.5, -4.0, 9.0), (3.4, 1.7, 0.2), energy=500, size=9.0, color=(0.95, 0.98, 1.0))
    add_area_light("RimLight", (2.5, 11.0, 8.0), (3.4, 1.7, 0.2), energy=420, size=8.0, color=(1.0, 1.0, 1.0))

    # Crisp orthographic isometric camera framing the bay cleanly with tight balanced margins
    cam_data = bpy.data.cameras.new(name="OrthoIsoCam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = 10.2
    cam_obj = bpy.data.objects.new("OrthoIsoCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    target = Vector((3.05, 1.85, 0.18))
    # Classic clean architectural isometric angle (front-right-top looking toward back-left)
    cam_offset = Vector((9.0, -11.5, 9.6))
    cam_obj.location = target + cam_offset
    cam_obj.rotation_euler = (target - cam_obj.location).to_track_quat("-Z", "Y").to_euler()

    os.makedirs(os.path.dirname(OUT_PNG), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND)
    scene.render.filepath = OUT_PNG
    bpy.ops.render.render(write_still=True)
    print("Rendered:", OUT_PNG)


if __name__ == "__main__":
    main()
