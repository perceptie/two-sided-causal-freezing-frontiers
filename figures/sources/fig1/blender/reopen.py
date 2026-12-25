"""Check an existing .blend with its saved affine projection. No preferences saved.
Blender -b scene.blend -P reopen.py -- existing.json audit.json [preview.png]
"""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from optics import *
args = sys.argv[sys.argv.index('--')+1:]
source,report = map(Path,args[:2])
frame = json.loads(source.read_bytes())
sc = bpy.context.scene
st.scene = sc
assert bpy.app.version[:2] == (5,2)
assert sc.render.engine == 'CYCLES' and sc.camera.data.type=='ORTHO'
assert not sc.render.use_stamp and not bpy.data.libraries
assert all(o.type not in {'FONT','GREASEPENCIL'} for o in sc.objects)
assert not [d for d in bpy.data.images if d.source in {'FILE','SEQUENCE','MOVIE'} and d.users]
assert not [o for o in sc.objects if o.type=='LIGHT' and o.hide_render]
lights = [o for o in sc.objects if o.type=='LIGHT']
assert len(lights)==3 and all(o.data.type=='AREA' for o in lights)
fresh = common(frame['key'],frame['coordinates_mm'])
for k in ('resolution','seed','samples','yaw_deg','elevation_deg','field_mm','engine','device'):
    assert fresh[k]==frame[k], (k,fresh[k],frame[k])
delta = max(abs(t-u) for k,uv in fresh['normalized'].items() for t,u in zip(uv,frame['normalized'][k]))
assert delta < 2.e-6, delta
result = dict(key=frame['key'],version=bpy.app.version_string,render_device=fresh['metal'],
    engine=fresh['engine'],alpha=sc.render.film_transparent,objects=len(sc.objects),
    bevel_modifiers=sum(m.type=='BEVEL' for o in sc.objects for m in o.modifiers),
    visible_meshes=sum(o.type=='MESH' and not o.hide_render for o in sc.objects),
    light_area_m2=[round(o.data.size*o.data.size_y,4) for o in lights],
    text_objects=0,external_images=0,external_libraries=0,projection_delta_max=delta)
if 'targets' in frame:
    result['rays'] = check_alpha_asset(frame)
    for k,h in frame['rays'].items():
        hit=result['rays'][k]
        assert hit[:2]==h[:2] and abs(hit[2]-h[2])<=.05, (hit,h)
else:
    from hub_rays import inspect_frame
    from envelope import continuous
    result['continuous']=continuous(frame)
    result['rays']=inspect_frame(frame)
    assert result['rays']['ray_origins']==frame['rays']['ray_origins']
    assert result['rays']['mesh_count']==frame['rays']['mesh_count']
report.parent.mkdir(parents=True,exist_ok=True)
report.write_text(json.dumps(result,indent=2)+'\n')
if 'continuous' in result:
    assert not result['continuous']['obstructions'], result['continuous']['obstructions']
if len(args)==3:
    sc.render.filepath = str(Path(args[2]).resolve())
    bpy.ops.render.render(write_still=True)
print('CHECKED',frame['key'],result['visible_meshes'],fresh['metal'],delta,flush=True)
