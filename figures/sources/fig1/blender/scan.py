"""Blender: open each transparent insert, test the ray footprint against the master alpha.
Usage: blender -b --factory-startup --disable-autoexec --python-exit-code 7 -P tools/scan.py -- audit.json
Tests all 100% opaque / clear reference pixels on a 3px grid. Antialiasing
is assessed separately at the edge; partially covered pixels are not binary.
"""
from pathlib import Path
import sys,json
sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from optics import *
from mathutils.bvhtree import BVHTree
from collections import Counter

def scan(f):
    frame=json.loads(f.with_suffix('.json').read_bytes())
    bpy.ops.wm.open_mainfile(filepath=str(f),load_ui=False,use_scripts=False)
    st.scene=sc=bpy.context.scene
    bpy.context.view_layer.update()
    camera=sc.camera
    assert camera.data.sensor_fit=='HORIZONTAL' and camera.data.type=='ORTHO'
    assert camera.data.shift_x==camera.data.shift_y==0
    w,h=frame['resolution']
    assert [sc.render.resolution_x,sc.render.resolution_y]==[w,h]
    device=metal()
    g=bpy.context.evaluated_depsgraph_get()
    heads=[];triangles=[];vertices=[]
    for ob in sc.objects:
        if ob.type=='EMPTY' or ob.type in ('LIGHT','CAMERA') or ob.hide_render:continue
        ev=ob.evaluated_get(g)
        mesh=ev.to_mesh()
        m=ev.matrix_world
        index=len(vertices)
        vertices.extend([m @ vtx.co for vtx in mesh.vertices])
        for poly in mesh.polygons:
            heads.append((ob.name,category(ob)[1]))
            triangles.append(tuple(index+i for i in poly.vertices))
        ev.to_mesh_clear()
    bvh=BVHTree.FromPolygons(vertices,triangles,epsilon=0.)
    layer=bpy.data.images.load(str(f.with_suffix('.png')))
    assert list(layer.size)==[w,h]
    raw=np.empty(4*w*h,np.float32)
    layer.pixels.foreach_get(raw)
    alpha=raw.reshape(h,w,4)[:,:,3]
    assert np.max(alpha[[0,-1],:])==0 and np.max(alpha[:,[0,-1]])==0
    c=camera.matrix_world
    step=camera.data.ortho_scale/w
    to=-(c.to_3x3()@Z)
    seen=Counter()
    source=next(iter(set(frame['targets'].values())))
    assert all(name==source for name in frame['targets'].values())
    n=hitcount=clear=solid=wrong=boundary=fringe=0
    for row in range(1,h,3):
        for col in range(1,w,3):
            n+=1
            origin=c @ V(((col+.5-w/2)*step,(row+.5-h/2)*step,0))
            hit=bvh.ray_cast(origin,to,camera.data.clip_end)[2]
            got=hit is not None
            if got:
                face,tag=heads[hit]
                assert tag==source,(face,tag,source)
                seen[face]+=1;hitcount+=1
            a=alpha[row,col]
            if 0.<a<1.:
                boundary+=1
                fringe+=int((a>=.5)!=got)
            elif bool(a)!=got:wrong+=1
            elif got:solid+=1
            else:clear+=1
    assert n==solid+clear+wrong+boundary
    assert hitcount>0 and wrong==0, (f.name,n,wrong)
    return dict(key=frame['key'],resolution=[w,h],rays=n,step_pixels=3,
                hit=hitcount,clear_ok=clear,opaque_ok=solid,interior_conflicts=wrong,
                edge_pixels=boundary,edge_half_coverage_vs_pixel_center=fringe,
                visible_parts=len(seen),target=source,device=device,anchors=check_alpha_asset(frame))

if __name__=='__main__':
    out=Path(sys.argv[sys.argv.index('--')+1])
    assert not out.exists()
    runs=[scan(path) for path in sorted((ROOT/'art').glob('*.blend'))]
    assert runs
    out.write_text(json.dumps(runs,indent=2)+'\n')
    print('PASS',[(r['key'],r['rays'],r['interior_conflicts'])for r in runs],flush=True)
