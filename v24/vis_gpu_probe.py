"""Standalone Blender 4.3+ headless NVIDIA EGL/Vulkan verification probe."""
import time
import bpy
import gpu

info = {"renderer": "", "vendor": ""}


def _grab(_sc=None, *_a):
    try:
        r = str(gpu.platform.renderer_get() or "")
        v = str(gpu.platform.vendor_get() or "")
        if r and r != "Unknown":
            info["renderer"] = r
        if v and v != "Unknown":
            info["vendor"] = v
    except Exception as exc:
        info["renderer"] = f"ERR:{exc}"


if hasattr(gpu, "init"):
    try:
        gpu.init()
    except Exception:
        pass

bpy.app.handlers.render_pre.append(_grab)
bpy.app.handlers.render_post.append(_grab)
bpy.app.handlers.render_write.append(_grab)

sc = bpy.context.scene
for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    try:
        sc.render.engine = eng
        break
    except TypeError:
        pass

sc.render.resolution_x = 64
sc.render.resolution_y = 64
if hasattr(sc.eevee, "taa_render_samples"):
    sc.eevee.taa_render_samples = 1
sc.render.filepath = "/tmp/vis_probe.png"

t0 = time.time()
bpy.ops.render.render(write_still=True)
dt = round(time.time() - t0, 3)
_grab(sc)

print(f"GPU_VENDOR={info['vendor']}", flush=True)
print(f"GPU_RENDERER={info['renderer']}", flush=True)
print(f"PROBE_SEC={dt}", flush=True)
