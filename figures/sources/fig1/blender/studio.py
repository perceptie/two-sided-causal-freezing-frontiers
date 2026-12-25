"""Independent studio, metric modelling tools and paired camera projection. Blender 5.2."""
import bpy, sys, math, json, argparse
from pathlib import Path
from math import pi, cos, sin, radians, sqrt, atan2
from mathutils import Vector, Matrix, Quaternion
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'assets'
S = .001  # All design inputs in mm, 1 Blender unit = 1 m
V = Vector
Z = V((0,0,1))
Y = V((0,1,0))
X = V((1,0,0))
def v(p): return V(p)*S
def tr(p): return Matrix.Translation(v(p))
def col(h):
    def srgb(i): return i/12.92 if i<=0.04045 else ((i+0.055)/1.055)**2.4
    return tuple(srgb(int(h[i:i+2],16)/255) for i in (0,2,4))+(1,)
def unit(p): return V(p).normalized()
def along(ax): return Z.rotation_difference(unit(ax)).to_matrix().to_4x4()
def origin(a,p): return tr(p) @ along(a)

scene=bpy.context.scene
def reset(title):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    global scene
    scene=bpy.context.scene
    scene.name=title
    scene.unit_settings.system='METRIC'
    scene.unit_settings.scale_length=1
    scene.unit_settings.length_unit='MILLIMETERS'

def mat(name,hex,metal,rough,grain=0.0,coat=0.0,occlusion=38):
    m=bpy.data.materials.new(name); 
    m.diffuse_color=col(hex); m.metallic=metal; m.roughness=rough
    if m.node_tree is None:m.use_nodes=True
    tree=m.node_tree; nd=tree.nodes; wire=tree.links.new
    p=nd.get('Principled BSDF')
    for k,t in [('Base Color',col(hex)),('Metallic',metal),('Roughness',rough),('Coat Weight',coat),('Coat Roughness',.37)]:p.inputs[k].default_value=t
    if grain:
        # Millimetre-scale grain in object space, no images, logos or relief markings.
        def node(ty,x,y):
            d=nd.new(ty); d.location=(x,y);return d
        t=node('ShaderNodeTexCoord',-1150,0)
        mult=node('ShaderNodeVectorMath',-930,0);mult.operation='MULTIPLY'
        mult.inputs[1].default_value=(12,12,165) if grain>0 else (75,75,75)
        noise=node('ShaderNodeTexNoise',-700,0); noise.inputs['Scale'].default_value=12.0
        noise.inputs['Detail'].default_value=2.4;noise.inputs['Roughness'].default_value=.49
        wire(t.outputs['Object'],mult.inputs[0]);wire(mult.outputs[0],noise.inputs['Vector'])
        mr=node('ShaderNodeMapRange',-460,25);mr.inputs[3].default_value=rough-.085;mr.inputs[4].default_value=rough+.085
        wire(noise.outputs['Fac'],mr.inputs[0]);wire(mr.outputs[0],p.inputs['Roughness'])
        bump=node('ShaderNodeBump',-455,-240);bump.inputs['Strength'].default_value=abs(grain);bump.inputs['Distance'].default_value=.000095
        wire(noise.outputs['Fac'],bump.inputs['Height']);wire(bump.outputs[0],p.inputs['Normal'])
    # Accentuate small occluded interfaces without a hard toon edge.
    if not occlusion:return m
    ao=nd.new("ShaderNodeAmbientOcclusion"); ao.location=(-865,-545)
    ao.inputs['Distance'].default_value=S*occlusion
    ao.samples=4
    ao.inputs["Color"].default_value=col(hex)
    wire(ao.outputs["Color"],p.inputs["Base Color"])
    return m

def section(name):
    global group
    group=bpy.data.collections.new(name)
    scene.collection.children.link(group)
def local(name,data,world,parent=None):
    o=bpy.data.objects.new(name,data)
    group.objects.link(o)
    if parent is not None:o.parent=parent
    o.matrix_basis=world
    return o
def mesh(name, verts, faces, finish, xform, parent=None, smooth=False):
    me=bpy.data.meshes.new(name)
    me.from_pydata(verts,[],faces); me.update()
    if finish:me.materials.append(finish)
    o=local(name,me,xform,parent)
    if smooth:me.polygons.foreach_set('use_smooth',np.ones(len(me.polygons),dtype=bool))
    return o
def bevel(o,r=1.2,n=4):
    if r>0:
        b=o.modifiers.new('Machined edge | %.2f mm'%r,'BEVEL')
        b.width=r*S; b.segments=n;b.limit_method='ANGLE';b.angle_limit=radians(24)
        b.harden_normals=True;b.use_clamp_overlap=True
        w=o.modifiers.new('Face normals','WEIGHTED_NORMAL')
        w.keep_sharp=True;w.weight=75;w.thresh=.003
    return o
def contour(name,pts,z,thick,m,r=0,parent=None,ax=(0,0,1),at=(0,0,0)):
    # closed CCW xy section, centred in z
    a=list(pts)
    if sum(x*v-y*u for (x,y),(u,v) in zip(a,a[1:]+a[:1]))<0:a.reverse()
    n=len(a)
    verts=[v((x,y,h)) for h in (-thick/2,thick/2) for x,y in a]
    faces=[tuple(range(n-1,-1,-1)),tuple(range(n,2*n))]+[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
    return bevel(mesh(name,verts,faces,m,origin(ax,at)@tr((0,0,z)),parent),r)
def plate(name,p,dim,m,r=1.6,corner=0,parent=None,ax=(0,0,1)):
    a,b,h=dim; a/=2;b/=2
    points=[]
    for i,(x,y) in enumerate(((a,b),(-a,b),(-a,-b),(a,-b))):
        if not corner: points.append((x,y));continue
        for j in range(13):
            t=pi*(i+j/12)/2
            points.append((math.copysign(a-corner,x)+corner*cos(t),math.copysign(b-corner,y)+corner*sin(t)))
    return contour(name,points,0,h,m,r,parent,ax,p)


def turned(name,pt,profile,m,r=.28,ax=(0,0,1),parent=None,n=80,ring=False,extra=None):
    """Revolved (axial offset,radius) sections. First segment points upwards on outside."""
    ve=[];fa=[];sm=[];inds=[]
    for z,rad in profile:
        ve.extend((S*rad*cos(2*pi*i/n),S*rad*sin(2*pi*i/n),S*z) for i in range(n))
    for j in range(len(profile)-(0 if ring else 1)):
        k=(j+1)%len(profile)
        for i in range(n):
            a=j*n+i;b=j*n+(i+1)%n;c=k*n+(i+1)%n;d=k*n+i
            fa.append((a,b,c,d))
            sm.append(n>=32 and abs(profile[j][0]-profile[k][0])>.001)
            inds.append(1 if extra and j in extra[1] else 0)
    if not ring:
        fa.append(tuple(range(n-1,-1,-1)));fa.append(tuple(range(len(ve)-n,len(ve))))
        sm.extend([False,False]);inds.extend([0,0])
    o=mesh(name,ve,fa,m,origin(ax,pt),parent)
    o.data.polygons.foreach_set('use_smooth',np.array(sm,dtype=bool))
    if extra:
        o.data.materials.append(extra[0])
        o.data.polygons.foreach_set('material_index',np.array(inds,dtype=np.int32))
    return bevel(o,r,3)
def cyl(n,p,R,h,m,r=.35,ax=(0,0,1),parent=None,seg=80):
    return turned(n,p,[(-h/2,R),(h/2,R)],m,r,ax,parent,seg)
def ring(n,p,R,i,h,m,r=.38,ax=(0,0,1),parent=None,seg=88):
    return turned(n,p,[(-h/2,R),(h/2,R),(h/2,i),(-h/2,i)],m,r,ax,parent,seg,True)
def hexbolt(pt,sz,ax=Z,m=None,parent=None):
    # Socket-head cap screw, with actual inset six-sided recess.
    n=36;r=sz;h=r*.66;R=r*.488
    q=[(0,r*.98),(h*.83,r*.98),(h,r*.87),(h,R),(h*.31,R)]
    ve=[];fa=[]
    for j,(z,rad) in enumerate(q):
        for i in range(n):
            a=2*pi*i/n;rd=rad if j<3 else rad*cos(pi/6)/cos(pi/6-a%(pi/3))
            ve.append(v((rd*cos(a),rd*sin(a),z)))
    for j in range(len(q)-1):
        for i in range(n):
            a=j*n+i;b=j*n+(i+1)%n
            fa.append((a,b,b+n,a+n))
    fa.extend([tuple(range(n-1,-1,-1)),tuple(range(len(ve)-n,len(ve)))])
    o=mesh('Socket screw | %.1f'%sz,ve,fa,m or NICKEL,origin(ax,pt),parent)
    o.data.materials.append(BORE)
    for i,t in enumerate(o.data.polygons):
        t.use_smooth=i<2*n
        if 3*n<=i<4*n or i==4*n+1:t.material_index=1
    return o
def polar(c,r,count,start=0):
    for j in range(count):
        t=radians(start)+j*2*pi/count
        yield (c[0]+r*cos(t),c[1]+r*sin(t),c[2])
def subtract(o,tools):
    """Boolean machine multiple nonintersecting cutters in a single evaluated pass."""
    vtx=[];faces=[];T=o.matrix_basis.inverted()
    for cutter in tools:
        mat=T@cutter.matrix_basis
        b=len(vtx)
        vtx.extend(mat@p.co for p in cutter.data.vertices)
        faces.extend([b+k for k in f.vertices] for f in cutter.data.polygons)
        d=cutter.data;bpy.data.objects.remove(cutter,do_unlink=True);bpy.data.meshes.remove(d)
    x=mesh('bore cutters',vtx,faces,None,o.matrix_basis)
    u=o.modifiers.new('Machining','BOOLEAN');u.operation='DIFFERENCE';u.object=x;u.solver='MANIFOLD'
    g=bpy.context.evaluated_depsgraph_get()
    out=bpy.data.meshes.new_from_object(o.evaluated_get(g))
    assert len(out.vertices)>0,o.name
    d=o.data;o.data=out;o.modifiers.remove(u);bpy.data.meshes.remove(d)
    d=x.data;bpy.data.objects.remove(x,do_unlink=True);bpy.data.meshes.remove(d)
    if not out.materials:raise ValueError('Lost finish')
    return o
def cable(name,pts,diam,m,parent=None):
    c=bpy.data.curves.new(name,'CURVE')
    c.dimensions='3D';c.resolution_u=26;c.bevel_depth=diam*S*.5;c.bevel_resolution=5;c.use_fill_caps=True
    line=c.splines.new('BEZIER');line.bezier_points.add(len(pts)-1)
    for t,p in zip(line.bezier_points,pts):
        t.co=v(p);t.handle_left_type=t.handle_right_type='AUTO'
    c.materials.append(m)
    return local(name,c,Matrix.Identity(4),parent)

def point(o,at):
    o.rotation_euler=(v(at)-o.location).to_track_quat('-Z','Y').to_euler()
def light(name,loc,target,width,height,energy,tint):
    lamp=bpy.data.lights.new(name,'AREA');lamp.energy=energy;lamp.shape='RECTANGLE'
    lamp.size=width*S;lamp.size_y=height*S;lamp.color=tint
    ob=local(name,lamp,tr(loc));point(ob,target);return ob
def render_setup(w,h,samples,exposure=.24,seed=7331):
    scene.render.engine='CYCLES'
    p=bpy.context.preferences.addons['cycles'].preferences
    p.compute_device_type='METAL';p.refresh_devices()
    for dev in p.devices:dev.use=dev.type=='METAL'
    assert any(d.use and d.type=='METAL' for d in p.devices), 'No Metal selected'
    print('DEVICES',[(d.name,d.type,d.use) for d in p.devices])
    c=scene.cycles;c.device='GPU';c.samples=samples;c.seed=seed
    c.use_denoising=True;c.denoiser='OPENIMAGEDENOISE'
    c.use_adaptive_sampling=True;c.adaptive_threshold=.034 if samples<=36 else .006
    c.adaptive_min_samples=5 if samples<=36 else 32
    c.max_bounces=6;c.diffuse_bounces=3;c.glossy_bounces=3
    c.transparent_max_bounces=16
    c.sample_clamp_indirect=3.5
    c.use_animated_seed=False
    r=scene.render
    r.resolution_x=w;r.resolution_y=h;r.resolution_percentage=100
    r.image_settings.file_format='PNG';r.image_settings.color_mode='RGB';r.image_settings.color_depth='8'
    r.image_settings.compression=32;r.film_transparent=False
    r.use_stamp=False;r.dither_intensity=.31
    scene.view_settings.view_transform='AgX'
    scene.view_settings.look='AgX - Medium High Contrast'
    scene.view_settings.exposure=exposure

def axes(ex,ey,ez):
    return Matrix((ex,ey,ez)).transposed().to_4x4()

def block(name,location,rot=None,parent=None):
    e=local(name,None,tr(location)@(rot if rot is not None else Matrix.Identity(4)),parent)
    e.empty_display_size=.026
    return e

def arcbox(name,p,dim,finish,r,corner,ax,parent=None):
    return plate(name,p,dim,finish,r,corner,parent,ax)

def rod(name,a,b,r,m,edge=.4,parent=None,n=48):
    a,b=V(a),V(b)
    return cyl(name,(a+b)/2,r,(b-a).length,m,edge,b-a,parent,n)

def setup_studio(centre,unit_mm,entries,world_power=.38):
    # Each rectangular source is placed relative to (centre, unit_mm).
    # Scale its power by the square of the length.
    for label,(loc,w,h,E,tint) in zip(('01 | Key','02 | Fill','03 | Rim'),entries,strict=True):
        light(label,V(centre)+V(loc)*unit_mm,centre,w*unit_mm,h*unit_mm,E*(unit_mm*S)**2,tint)
    world=bpy.data.worlds.new('White cyclorama | no image environment')
    scene.world=world
    if world.node_tree is None: world.use_nodes=True
    wt=world.node_tree
    bg=wt.nodes['Background'];bg.inputs['Color'].default_value=(.955,.976,1,1)
    bg.inputs['Strength'].default_value=world_power
    ray=wt.nodes.new('ShaderNodeLightPath')
    mix=wt.nodes.new('ShaderNodeMixShader');pure=wt.nodes.new('ShaderNodeBackground')
    pure.inputs[0].default_value=(1,1,1,1);pure.inputs[1].default_value=48
    ray.location=(-80,330);pure.location=(0,-215);mix.location=(403,0)
    wt.links.new(ray.outputs['Is Camera Ray'],mix.inputs[0])
    wt.links.new(bg.outputs[0],mix.inputs[1]);wt.links.new(pure.outputs[0],mix.inputs[2])
    out=next(n for n in wt.nodes if n.type=='OUTPUT_WORLD');out.location=(634,32)
    wt.links.new(mix.outputs[0],out.inputs[0])

def camera(name,target,width,yaw,tilt,lens=0):
    t,a=radians(yaw),radians(tilt)
    d=V((sin(t)*cos(a),-cos(t)*cos(a),sin(a)))
    cam=bpy.data.cameras.new(name)
    cam.clip_start=.02;cam.clip_end=500;cam.sensor_fit='HORIZONTAL'
    if lens:
        cam.type='PERSP';cam.lens=lens;dist=width*lens/cam.sensor_width
    else:
        cam.type='ORTHO';cam.ortho_scale=width*S;dist=width*3
    o=local(name,cam,tr(V(target)+d*dist));point(o,target);scene.camera=o
    o['field_mm']=width; o['azimuth']=yaw; o['elevation']=tilt
    return o

def metal():
    pref=bpy.context.preferences.addons['cycles'].preferences
    pref.compute_device_type='METAL'; pref.refresh_devices()
    for d in pref.devices:d.use=d.type=='METAL'
    sc=bpy.context.scene
    if not any(d.use and d.type=='METAL' for d in pref.devices):raise RuntimeError('Metal GPU required')
    assert sc.render.engine=='CYCLES' and not sc.render.use_stamp
    sc.cycles.device='GPU'
    return [d.name for d in pref.devices if d.use]

def read_frame(k,coords,extra):
    import bpy_extras.object_utils as bu
    sc=bpy.context.scene
    cam=sc.camera; dev=metal();bpy.context.view_layer.update()
    rd=sc.render
    uv={}
    for name,pt in coords.items():
        x,y,z=bu.world_to_camera_view(sc,cam,v(pt));uv[name]=[x,1-y]
    return {**extra,'key':k,'engine':rd.engine,'device':sc.cycles.device,'metal':dev,'version':bpy.app.version_string,
            'resolution':[rd.resolution_x,rd.resolution_y],'field_mm':cam['field_mm'],
            'yaw_deg':cam['azimuth'],'elevation_deg':cam['elevation'],'samples':sc.cycles.samples,
            'seed':sc.cycles.seed,'coordinates_mm':{n:list(p) for n,p in coords.items()},
            'normalized':uv,'cam_world':[list(r) for r in cam.matrix_world]}

def save_render(where,key,frame,save=False,norender=False):
    dest=Path(where).resolve()
    dest.mkdir(parents=True,exist_ok=True)
    sc=bpy.context.scene
    f=dest/(key+'.blend')
    if save and f.exists():raise FileExistsError(f)
    (dest/(key+'.json')).write_text(json.dumps(frame,indent=2)+'\n')
    if save:
        bpy.context.preferences.filepaths.save_version=0
        for screen in bpy.data.screens:
            for area in screen.areas:
                if area.type=='VIEW_3D':
                    r=area.spaces.active
                    r.region_3d.view_perspective='CAMERA'
                    r.region_3d.view_camera_zoom=10
                    r.overlay.show_overlays=False
                    r.shading.color_type='MATERIAL'
        sc.render.filepath='//preview-'+key+'.png'
        bpy.ops.wm.save_as_mainfile(filepath=str(f),compress=True)
    if not norender:
        sc.render.filepath=str(dest/(key+'.png'))
        bpy.ops.render.render(write_still=True)

def finish_studio():
    for o in tuple(group.objects):bpy.data.objects.remove(o,do_unlink=True)
    bpy.data.collections.remove(group)
    w=scene.world
    if w:bpy.data.worlds.remove(w)
    for store in (bpy.data.cameras,bpy.data.lights):
        for d in tuple(store):
            if d.users==0:store.remove(d)

