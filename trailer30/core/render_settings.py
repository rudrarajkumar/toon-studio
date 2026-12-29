"""Render engine detection, toon color lock, Blender 5.x Compositor Normal-Kirsch ink pass, and presets."""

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

    print(f"[GPU CHECK] backend_kind={backend_kind} renderer={renderer}", flush=True)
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
    print(f"[ENGINE] Selected render engine={scene.render.engine} (available={engine_enum})", flush=True)
    return scene.render.engine


def enable_freestyle_ink(
    scene: bpy.types.Scene,
    thickness: float = 1.6,
    crease_angle_deg: float = 130.0,
) -> None:
    """Legacy Freestyle helper (disabled on wide shots; kept for compatibility)."""
    scene.render.use_freestyle = True
    scene.render.line_thickness_mode = "ABSOLUTE"
    scene.render.line_thickness = float(thickness)
    view_layer = bpy.context.view_layer
    view_layer.use_freestyle = True
    fs = view_layer.freestyle_settings
    if hasattr(fs, "crease_angle"):
        fs.crease_angle = math.radians(float(crease_angle_deg))


def _set_filter_edge_mode(filt_node) -> bool:
    """Set CompositorNodeFilter to Kirsch (8-dir) or Sobel across Blender 4.x and 5.x APIs."""
    if "Type" in filt_node.inputs:
        for label in ("Kirsch", "Sobel", "Prewitt", "KIRSCH", "SOBEL"):
            try:
                filt_node.inputs["Type"].default_value = label
                return True
            except Exception:
                continue
    if hasattr(filt_node, "filter_type"):
        for ident in ("KIRSCH", "SOBEL", "PREWITT"):
            try:
                filt_node.filter_type = ident
                return True
            except Exception:
                continue
    return False


def _rgba_in(mix_node, name: str):
    for sock in mix_node.inputs:
        if sock.type == "RGBA" and sock.name == name:
            return sock
    return mix_node.inputs[name]


def _rgba_out(mix_node):
    for sock in mix_node.outputs:
        if sock.type == "RGBA":
            return sock
    return mix_node.outputs["Result"]


def enable_compositor_ink(
    scene: bpy.types.Scene,
    edge_min: float = 0.42,
    edge_max: float = 0.95,
    ink_opacity: float = 0.56,
) -> bool:
    """Fast Blender 5.x Compositor Normal-Kirsch 2D comic line-art pass (remaps normals to [0,1] first)."""
    try:
        view_layer = bpy.context.view_layer
        view_layer.use_pass_normal = True

        scene.render.use_compositing = True
        if hasattr(scene.render, "compositor_device"):
            scene.render.compositor_device = "CPU"

        if hasattr(scene, "compositing_node_group"):
            tree = bpy.data.node_groups.new("ToonInkComp", "CompositorNodeTree")
            scene.compositing_node_group = tree
            tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
            out = tree.nodes.new("NodeGroupOutput")
            out_in = out.inputs.get("Image") or out.inputs[0]
        else:
            scene.use_nodes = True
            tree = scene.node_tree
            tree.nodes.clear()
            out = tree.nodes.new("CompositorNodeComposite")
            out_in = out.inputs.get("Image") or out.inputs[0]

        nodes, links = tree.nodes, tree.links
        out.location = (1180, 0)

        rl = nodes.new("CompositorNodeRLayers")
        rl.location = (-520, 0)

        normal_sock = rl.outputs.get("Normal")
        image_sock = rl.outputs.get("Image")
        if normal_sock is None or image_sock is None:
            raise RuntimeError(f"Missing RenderLayers sockets: {[o.name for o in rl.outputs]}")

        # Remap Normal from [-1, 1] into [0, 1] so negative-axis faces are never clipped before edge filtering
        remap = nodes.new("ShaderNodeVectorMath")
        remap.operation = "MULTIPLY_ADD"
        remap.location = (-260, -200)
        remap.inputs[1].default_value = (0.5, 0.5, 0.5)
        remap.inputs[2].default_value = (0.5, 0.5, 0.5)
        links.new(normal_sock, remap.inputs[0])

        filt = nodes.new("CompositorNodeFilter")
        filt.location = (-20, -200)
        if not _set_filter_edge_mode(filt):
            raise RuntimeError("Could not set Kirsch/Sobel mode on CompositorNodeFilter")
        if "Factor" in filt.inputs:
            filt.inputs["Factor"].default_value = 1.0
        links.new(remap.outputs["Vector"], filt.inputs["Image"])

        vlen = nodes.new("ShaderNodeVectorMath")
        vlen.operation = "LENGTH"
        vlen.location = (220, -200)
        links.new(filt.outputs["Image"], vlen.inputs[0])

        mr = nodes.new("ShaderNodeMapRange")
        mr.clamp = True
        mr.location = (460, -200)
        mr.inputs["From Min"].default_value = float(edge_min)
        mr.inputs["From Max"].default_value = float(edge_max)
        mr.inputs["To Min"].default_value = 0.0
        mr.inputs["To Max"].default_value = float(ink_opacity)
        links.new(vlen.outputs["Value"], mr.inputs["Value"])

        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MIX"
        mix.clamp_factor = True
        mix.location = (760, 20)
        _rgba_in(mix, "B").default_value = (0.014, 0.018, 0.028, 1.0)
        fac_in = mix.inputs.get("Factor") or mix.inputs[0]
        links.new(mr.outputs["Result"], fac_in)
        links.new(image_sock, _rgba_in(mix, "A"))
        links.new(_rgba_out(mix), out_in)

        print(f"[COMP] Enabled Normal-Kirsch ink pass (min={edge_min}, max={edge_max}, opacity={ink_opacity})", flush=True)
        return True
    except Exception as exc:
        print(f"[COMP] Warning: compositor ink skipped cleanly ({exc})", flush=True)
        scene.render.use_compositing = False
        if hasattr(scene, "compositing_node_group"):
            scene.compositing_node_group = None
        return False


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

    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    # Keep contact_sheet stills razor sharp (no Frame-1 camera-dive smear); enable motion blur for animated renders
    use_mb = mode != "contact_sheet"
    scene.render.use_motion_blur = use_mb
    scene.render.motion_blur_shutter = float(shutter)
    if hasattr(scene, "eevee"):
        if hasattr(scene.eevee, "use_motion_blur"):
            scene.eevee.use_motion_blur = use_mb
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
