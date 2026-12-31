import bpy, json, os, sys

report_path = sys.argv[-1]
with open(report_path, 'r', encoding='utf-8') as f:
    items = json.load(f)

verified = []
for item in items:
    glb = item.get('glbRel')
    if not item.get('ok') or not glb or not os.path.exists(glb):
        verified.append({**item, 'blender_ok': False, 'blender_error': item.get('error', 'missing glb')})
        continue
    size_mb = os.path.getsize(glb) / (1024 * 1024)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        bpy.ops.import_scene.gltf(filepath=os.path.abspath(glb))
        meshes = [o for o in bpy.data.objects if o.type == 'MESH']
        verts = sum(len(o.data.vertices) for o in meshes)
        imgs = len(bpy.data.images)
        acts = len(bpy.data.actions)
        ok = len(meshes) > 0 and size_mb < 90.0
        verified.append({
            **item,
            'size_mb': round(size_mb, 3),
            'blender_ok': ok,
            'blender_meshes': len(meshes),
            'blender_verts': verts,
            'blender_images': imgs,
            'blender_actions': acts,
            'blender_error': '' if ok else f'meshes={len(meshes)} size_mb={size_mb:.2f}'
        })
    except Exception as e:
        verified.append({**item, 'size_mb': round(size_mb, 3), 'blender_ok': False, 'blender_error': str(e)})

with open('glb_verify_report.json', 'w', encoding='utf-8') as f:
    json.dump(verified, f, indent=2)
print(json.dumps(verified, indent=2))
