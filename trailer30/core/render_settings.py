"""Render engine detection, toon color lock, Freestyle ink, and preset configuration."""

from __future__ import annotations

import math

import bpy
import gpu


def detect_gpu_renderer() -> str:
    """Detect active GPU/OpenGL renderer string and log NVIDIA vs llvmpipe status."""
    renderer = "unknown"
    try:
        renderer = str(gpu.platform.renderer_get())
    except Exception as exc:
        renderer = f"unavailable ({exc})"

    lower = renderer.lower()
    if "nvidia" in lower:
        backend_kind = "NVIDIA_HARDWARE"
    elif "llvmpipe" in lower or "softpipe" in lower or "swrast" in lower:
        backend_kind = "MESA_LLVMPIPE_SOFTWARE"
    else:
        backend_kind = "OTHER"

    print(f"[GPU CHECK] backend_kind={backend_kind} renderer={renderer}")
    return renderer


def select_eevee_engine(scene: bpy.types.Scene) -> str:
    """Auto-detect BLENDER_EEVEE_NEXT vs BLENDER_EEVEE via scene.render.bl_rna enum."""
    engine_enum = [item.identifier for item in scene.render.bl_rna.properties["engine"].enum_items]
    if "BLENDER_EEVEE_NEXT" in engine_enum:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    elif "BLENDER_EEVEE" in engine_enum:
        scene.render.engine = "BLENDER_EEVEE"
    else:
        scene.render.engine = engine_enum[0]
    print(f"[ENGINE] Selected render engine={scene.render.engine} (available={engine_enum})")
    return scene.render.engine


def enable_freestyle_ink(
    scene: bpy.types.Scene,
    thickness: float = 1.6,
    crease_angle_deg: float = 130.0,
) -> None:
    """Enable clean solid dark-ink Freestyle line art (no node-based textures)."""
    scene.render.use_freestyle = True
    scene.render.line_thickness_mode = "ABSOLUTE"
    scene.render.line_thickness = float(thickness)

    view_layer = bpy.context.view_layer
    view_layer.use_freestyle = True
    fs = view_layer.freestyle_settings
    if hasattr(fs, "crease_angle"):
        fs.crease_angle = math.radians(float(crease_angle_deg))

    lineset = fs.linesets.get("ToonInkLineset")
    if lineset is None:
        if len(fs.linesets) > 0:
            lineset = fs.linesets[0]
            lineset.name = "ToonInkLineset"
        else:
            lineset = fs.linesets.new("ToonInkLineset")

    lineset.select_silhouette = True
    lineset.select_border = True
    lineset.select_crease = True
    lineset.select_contour = True
    lineset.select_external_contour = True
    lineset.select_edge_mark = False
    lineset.select_material_boundary = False

    if lineset.linestyle is None:
        linestyle = bpy.data.linestyles.new("ToonInkStyle")
        lineset.linestyle = linestyle
    else:
        linestyle = lineset.linestyle

    linestyle.color = (0.04, 0.04, 0.06)
    linestyle.alpha = 1.0
    linestyle.thickness = float(thickness)
    if hasattr(linestyle, "use_chaining"):
        linestyle.use_chaining = True
    if hasattr(linestyle, "chaining"):
        linestyle.chaining = "PLAIN"


def apply_render_preset(
    scene: bpy.types.Scene,
    mode: str = "contact_sheet",
    shutter: float = 0.5,
    fps: int = 24,
    full_hd: bool = False,
) -> dict:
    """Apply speed + toon color lock and one of: contact_sheet, draft, final."""
    engine = select_eevee_engine(scene)
    scene.render.fps = int(fps)
    scene.render.resolution_percentage = 100

    # Toon color & speed lock
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    # Blender 5.2 LTS motion blur lives on scene.render (guard legacy eevee attr)
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = float(shutter)
    if hasattr(scene, "eevee"):
        if hasattr(scene.eevee, "use_motion_blur"):
            scene.eevee.use_motion_blur = True
        if hasattr(scene.eevee, "use_raytracing"):
            scene.eevee.use_raytracing = False

    if mode == "contact_sheet":
        width, height = 1280, 720
        samples = 16
        frame_step = 1
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGBA"
        scene.render.image_settings.compression = 15
    elif mode == "draft":
        width, height = 640, 360
        samples = 8
        frame_step = 2
        scene.render.image_settings.file_format = "JPEG"
        scene.render.image_settings.color_mode = "RGB"
        scene.render.image_settings.quality = 90
    elif mode == "final":
        width, height = (1920, 1080) if full_hd else (1280, 720)
        samples = 12
        frame_step = 1
        scene.render.image_settings.file_format = "JPEG"
        scene.render.image_settings.color_mode = "RGB"
        scene.render.image_settings.quality = 95
    else:
        raise ValueError(f"Unsupported render mode: {mode!r} (expected contact_sheet, draft, final)")

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.frame_step = frame_step

    if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = samples

    return {
        "engine": engine,
        "mode": mode,
        "resolution": f"{width}x{height}",
        "samples": samples,
        "frame_step": frame_step,
        "format": scene.render.image_settings.file_format,
        "shutter": float(shutter),
    }
