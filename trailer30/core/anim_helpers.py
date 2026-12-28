"""Blender 4.2-5.x safe animation and camera helpers."""

from __future__ import annotations

import bpy


def get_fcurves(obj: bpy.types.Object) -> list:
    """Safely return F-curves for an object across Blender 3.6, 4.x, and 5.x.

    In Blender 5.0+, slotted Actions replace Action.fcurves with channelbags via
    bpy_extras.anim_utils.animdata_get_channelbag_for_assigned_slot().
    """
    anim_data = getattr(obj, "animation_data", None)
    if anim_data is None:
        return []

    try:
        from bpy_extras import anim_utils

        getter = getattr(anim_utils, "animdata_get_channelbag_for_assigned_slot", None)
        if callable(getter):
            channelbag = getter(anim_data)
            if channelbag is not None and hasattr(channelbag, "fcurves"):
                return list(channelbag.fcurves)
    except Exception:
        pass

    action = getattr(anim_data, "action", None)
    if action is not None and hasattr(action, "fcurves"):
        return list(action.fcurves)

    return []


def set_key_interp(
    obj: bpy.types.Object,
    frame: float,
    interp: str = "BEZIER",
    easing: str = "AUTO",
    data_path: str | None = None,
) -> int:
    """Safely set interpolation (and easing) on inserted keyframes at frame."""
    updated = 0
    for fcurve in get_fcurves(obj):
        if data_path is not None and fcurve.data_path != data_path:
            continue
        for kp in fcurve.keyframe_points:
            if abs(kp.co.x - float(frame)) <= 0.01:
                kp.interpolation = interp
                if easing and hasattr(kp, "easing"):
                    try:
                        kp.easing = easing
                    except Exception:
                        pass
                updated += 1
    return updated


def animate_camera_look_at(
    cam: bpy.types.Object,
    target_empty: bpy.types.Object,
    name: str = "CameraLookAt",
) -> bpy.types.Constraint:
    """Add a TRACK_TO (-Z, Y) constraint so camera motion stays cleanly aimed."""
    existing = cam.constraints.get(name)
    if existing is not None and existing.type == "TRACK_TO":
        existing.target = target_empty
        return existing

    constraint = cam.constraints.new(type="TRACK_TO")
    constraint.name = name
    constraint.target = target_empty
    constraint.track_axis = "TRACK_NEGATIVE_Z"
    constraint.up_axis = "UP_Y"
    return constraint
