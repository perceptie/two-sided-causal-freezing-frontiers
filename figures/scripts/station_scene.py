"""Original orthographic illustration. Run with Blender 5 in background mode."""
from pathlib import Path
import json
import math
import os
import bpy
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

out=Path(os.environ.get("FAPR_FIG_DIR",Path(__file__).resolve().parents[1]))/"masters"
out.mkdir(parents=True,exist_ok=True)
data=Path(os.environ.get("FAPR_DATA_DIR",out.parents[1]/"data"))
tx=json.loads((data/"study6_forensic_case.json").read_text())["complete_episode"]["transactions"][0]
sites=tx["forensic"]["public"]["station_coords"]
assert sites == [[0,0],[3,0],[6,0],[0,4],[3,4]]
bpy.ops.wm.read_factory_settings(use_empty=True)
s=bpy.context.scene
s.render.engine="CYCLES"
s.cycles.samples=int(os.environ.get("SCENE_SAMPLES","40"))
s.cycles.use_denoising=True
s.cycles.seed=84
s.cycles.max_bounces=5
s.render.resolution_x=2000
s.render.resolution_y=1600
s.render.resolution_percentage=int(os.environ.get("SCENE_PCT","100"))
s.render.image_settings.file_format="PNG"
s.render.image_settings.color_mode="RGBA"
s.render.film_transparent=True
s.view_settings.view_transform="AgX"
s.view_settings.look="AgX - Medium High Contrast"
s.world=bpy.data.worlds.new("Studio")
if s.world.node_tree is None:
    s.world.use_nodes=True
s.world.node_tree.nodes["Background"].inputs[0].default_value=(.84,.90,1,1)
s.world.node_tree.nodes["Background"].inputs[1].default_value=.7

def mat(name,color,metal=.025):
    m=bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes=True
    rgb=[(int(color[i:i+2],16)/255)**2.2 for i in (0,2,4)]
    shader=m.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value=(*rgb,1.)
    shader.inputs["Roughness"].default_value=.37
    shader.inputs["Metallic"].default_value=metal
    return m

paint=mat("Enamel","e5eff7")
shell=mat("Titanium","6f829b",.34)
blue=mat("Indigo","254994")
navy=mat("Rubber","162337")
steel=mat("Steel","b7c9d8",.42)
aqua=mat("Teal","007e79")
orange=mat("Carrier","ef7229")
yellow=mat("Safety beacon","ffa932")
pale=mat("Floor","cfdae5")
crate=mat("Carton","cf9661")
tape=mat("Label","ffe0a4")
mute=mat("Idle bay","8c9eb7")

def finish(name,m,bevel=0):
    a=bpy.context.object
    a.name=name
    a.data.materials.append(m)
    if bevel:
        q=a.modifiers.new("Edge","BEVEL")
        q.width=bevel
        q.segments=4
        q.harden_normals=True
        a.modifiers.new("Normals","WEIGHTED_NORMAL")
    return a

def box(name,x,y,z,w,d,h,m,b=.018):
    bpy.ops.mesh.primitive_cube_add(size=1,location=(x,y,z))
    a=bpy.context.object
    a.scale=(w,d,h)
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    return finish(name,m,min(w*.35,d*.35,h*.45,b))

def roll(name,x,y,z,r,h,m,axis=2):
    rot=[(0,math.pi/2,0),(math.pi/2,0,0),(0,0,0)][axis]
    bpy.ops.mesh.primitive_cylinder_add(vertices=32,location=(x,y,z),radius=r,depth=h,rotation=rot)
    return finish(name,m,min(r*.1,h*.2,.02))

def beam(p,q,width,m):
    v=Vector(q)-Vector(p)
    a=box("Arm",*((Vector(p)+Vector(q))*.5),width,width,v.length,m,.025)
    a.rotation_mode="QUATERNION"
    a.rotation_quaternion=v.to_track_quat("Z","Y")
    return a

def package(x,y,z,w=.44,h=.32):
    box("Box",x,y,z+h/2,w,w*.85,h,crate,.025)
    box("Tape",x,y,z+h+.002,w*.19,w*.85,.01,tape)
    box("Shipping label",x+.1,y-.065,z+h+.006,.09,.08,.01,paint)

def workcell(x,y,tint,k):
    box("Base",x,y,.046,2.08,1.85,.09,tint,.041)
    box("Surface",x,y,.092,1.94,1.71,.025,paint)
    for side in (-1,1):
        box("Stop",x+side*.74,y-.45,.165,.105,.7,.13,tint)
    box("Bench",x+.26,y+.48,.39,1.2,.7,.57,tint,.06)
    box("Rail",x+.26,y+.48,.7,1.29,.78,.09,navy)
    for n in range(11):
        roll("Conveyor",x-.31+n*.115,y+.48,.767,.046,.70,steel,1)
    for i in range(2 if k in (0,3) else 1):
        package(x+.47-i*.53,y+.48,.815,.405,.28+.06*(k%2))
    roll("Base",x-.64,y+.44,.3,.3,.39,navy)
    roll("Turret",x-.64,y+.44,.58,.251,.19,tint)
    pivot=(x-.64,y+.44,.74)
    elbow=(x-.78,y+.60,1.36)
    wrist=(x-.19,y+.06,1.52)
    end=(x-.19,y+.06,1.19)
    for p,q,w,c in [(pivot,elbow,.25,tint),(elbow,wrist,.21,tint),(wrist,end,.12,navy)]:
        beam(p,q,w,c)
    for p in (pivot,elbow,wrist):
        roll("Joint",*p,.135,.285,navy,1)
        roll("Bearing",p[0],p[1]-.154,p[2],.087,.045,paint,1)
    for dx in [-.08,.08]:
        box("Gripper",end[0]+dx,end[1],end[2]-.07,.045,.14,.16,navy)
    if k==2:
        # The vehicle marks the end of the reported visit, not a simulated trajectory.
        x+=.02
        y-=.39
        for side in (-1,1):
            for dy in (-.19,.19):
                roll("Wheel",x+.50*side,y+dy,.26,.144,.13,navy,0)
        box("Chassis",x,y,.286,1.07,.79,.29,navy,.085)
        box("Carrier",x,y,.468,1.18,.90,.29,orange,.115)
        box("Tray",x,y,.65,.99,.75,.11,paint,.052)
        roll("Sensor",x+.27,y-.12,.77,.115,.16,navy)
        roll("Lidar",x+.27,y-.12,.85,.104,.044,yellow)
        for dx in (-.37,.37):
            box("Light",x+dx,y-.444,.485,.14,.028,.08,paint)

def rack(x,y):
    for dx in (-1.02,1.02):
        for dy in (-.36,.36):
            box("Post",x+dx,y+dy,.805,.072,.072,1.61,shell)
    for i in range(3):
        z=.12+i*.60
        box("Shelf",x,y,z,2.09,.78,.08,steel)
        box("Lip",x,y-.41,z,.07+2,.065,.096,blue)
        for j in range(3):
            if (j==1 and i==2) or (i==0 and j==2):
                continue
            package(x+(j-1)*.64,y,z+.04,.55,.32+.10*((j+i)%2))

box("Plinth",3,2,-.18,9.18,7.08,.28,shell,.10)
box("Floor",3,2,-.045,9.12,7.02,.105,pale,.052)
for y in [1.29,2.68]:
    box("Aisle",3,y,.013,8.94,.078,.009,paint)
for x in [1.49,4.49]:
    box("Aisle",x,2,.013,.078,6.91,.009,paint)
for k,(x,y) in enumerate(sites):
    workcell(x,y,[mute,blue,blue,mute,aqua][k],k)
rack(6,4.31)
for j in range(3):
    x=5.44+.57*j
    box("Pallet",x,3.38,.065,.51,.64,.121,steel)
    package(x,3.38,.13,.447,.28+.17*(j%2))

def point_at(obj,where):
    obj.rotation_euler=(Vector(where)-obj.location).to_track_quat("-Z","Y").to_euler()
for pos,energy,sz in [((-3,-4,12),1510,6),((8,-1,9),750,5),((4,9,10),950,4)]:
    bpy.ops.object.light_add(type="AREA",location=pos)
    o=bpy.context.object
    o.data.energy=energy
    o.data.shape="DISK"
    o.data.size=sz
    point_at(o,(3,2,0))
bpy.ops.object.camera_add(location=(9,-15,21))
cam=s.camera=bpy.context.object
cam.data.type="ORTHO"
cam.data.ortho_scale=11.46
point_at(cam,(3,2,.34))
bpy.context.view_layer.update()
def project(x,y,z):
    v=world_to_camera_view(s,cam,Vector((x,y,z)))
    return [round(v.x,6),round(1-v.y,6)]
coords={"stations":[project(x,y-.53,.18) for x,y in sites],
        "span":[project(5.65,.84,.75),project(3.41,3.31,.16)]}
(out/"camera.json").write_text(json.dumps(coords,indent=2)+"\n")
s.render.filepath="//warehouse.png"
if os.environ.get("WRITE_BLEND"):
    bpy.ops.wm.save_as_mainfile(filepath=str(out/"warehouse.blend"),compress=True)
s.render.filepath=str(out/"warehouse.png")
bpy.ops.render.render(write_still=True)
