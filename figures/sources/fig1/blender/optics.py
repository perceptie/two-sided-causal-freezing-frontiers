"""Studio presets, affine camera projections and non-destructive line of sight tests."""
import studio as st
from studio import *

WARM=(1.0,.972,.936)
COOL=(.89,.942,1.)
WHITE=(1,1,1)
SETS={
    'east':([((.57,.86,1.03),.76,.78,68,WHITE),((.35,-1.43,.84),1.57,.81,8,COOL),((-1.04,.02,1.05),1.22,.56,20,WHITE)],.55,.38),
    'rake':([((-1.15,.38,.93),.60,.93,81,WHITE),((1.01,.69,.93),1.67,.88,22,COOL),((-.36,-1.58,1.56),1.5,.58,14,WARM)],.54,.40),
    'cloud':([((-.65,.72,1.1),1.06,1.17,71,WARM),((.15,-1.36,.69),1.62,.86,12,COOL),((1.41,.74,1.40),1.45,.54,30,WHITE)],.56,.43),

    'canvas':([((-.83,-.85,1.47),1.4,1.5,65,WARM),((1.05,-.38,.66),1.4,1.1,20,COOL),((.31,1.44,1.32),1.61,.57,44,WHITE)],.61,.50),
    'studio':([((-.76,-1.01,1.31),.97,1.23,55,WARM),((1.14,-.25,.67),1.17,1.07,17,COOL),((.28,1.26,.94),1.43,.68,29,WHITE)],.56,.32),
    'summer':([((.63,-.84,1.31),1.15,1.15,57,WHITE),((-1.32,-.3,1.04),1.25,1.18,19,COOL),((-.2,.88,1.27),2.33,.64,32,WARM)],.53,.41),
    'south':([((-.64,-1.25,.86),.6,.81,64,WARM),((.78,-.8,.63),1,.84,16,COOL),((1.35,1.17,1.2),1.29,.37,31,WHITE)],.53,.46),
    'paper':([((-1.25,-.95,1.55),.82,.86,92,WARM),((1.17,-.5,1.14),1.1,1.18,18,COOL),((.62,1.32,1.49),1.78,.50,45,WHITE)],.57,.60),
}

def expose(k,centre,span,yaw,pitch,lighting,res,ns,alpha=False,back=0):
    section('90   Photographic rig')
    lights,power,ev=SETS[lighting]
    setup_studio(centre,span if not back else back,lights,power)
    cam=camera('Orthographic | '+k,centre,span,yaw,pitch)
    cam.data.clip_end=max(600,5*span*S)
    render_setup(*res,ns,ev,9419)
    sc=st.scene
    if alpha:
        sc.render.image_settings.color_mode='RGBA'
        sc.render.film_transparent=True
    bpy.context.view_layer.update()

def beams():
    """Cast rays starting at object points, towards the actual evaluated camera."""
    from mathutils.bvhtree import BVHTree
    sc=st.scene; bpy.context.view_layer.update()
    g=bpy.context.evaluated_depsgraph_get()
    toward=sc.camera.matrix_world.to_3x3()@Z
    def from_camera(p,skip=0.,mm=150):
        dist=max(mm,2000)
        ok,spot,n,i,obj,world=sc.ray_cast(g,v(p)+toward*(dist*S),-toward,distance=(dist+skip)*S)
        return (obj,(spot-v(p)).dot(toward)/S) if ok else (None,None)
    def up(p,travel=5000):
        ok,spot,n,i,obj,world=sc.ray_cast(g,v(p),toward,distance=travel*S)
        return (obj,(spot-v(p)).length/S) if ok else (None,None)
    return from_camera,up

def category(obj):
    while obj and 'role' not in obj:obj=obj.parent
    if obj:return obj.get('role'),obj.get('tag')
    return None,None

def check_alpha_asset(frame):
    sc=st.scene
    assert sc.render.film_transparent and sc.render.image_settings.color_mode=='RGBA'
    cast,_=beams()
    # These are physical reference points. Reject any different instance occluding them.
    findings={}
    for n,p in frame['coordinates_mm'].items():
        tag=frame['targets'][n]
        ob,dist=cast(p,skip=900,mm=5000)
        which=category(ob)
        assert which[1]==tag,(n,which)
        findings[n]=[which[1],ob.name,round(dist,2)]
    return findings

def common(k,xyz,**add):
    return read_frame(k,xyz,add)

