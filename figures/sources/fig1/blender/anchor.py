"""Featherweight physical markers for the three vertices in the warehouse proof.
All solid modelling is local to a symbol. The triangle lives entirely in TeX.
Units of the demonstration geometry are mm. They are not distances in the instance.
"""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from optics import *
from types import SimpleNamespace

SETS.update({
  'north':([((-.91,.73,1.13),.79,1.12,57,WHITE),((1.15,.50,.98),1.24,.97,16,COOL),((.12,-1.36,1.25),.91,.92,19,WHITE)],.48,.14),
  'low':([((1.21,.32,1.16),.56,.77,48,WHITE),((-.35,-1.39,.69),1.73,.95,11,COOL),((-1.06,.77,1.21),1.13,1.17,29,WHITE)],.5,.26),
  'soft':([((-.63,-1.44,1.40),1.1,.85,53,WHITE),((.9,-.4,1.21),1.37,1.19,18,COOL),((.22,1.31,.87),1.74,.65,22,WARM)],.52,.14),
})
VIEWS={
    'G':((0,63,'north'),(-19,42,'north')),
    'H':((-13,66,'north'),(-13,46,'north')),
    'K':((9,61,'low'),(10,47,'low')),
    'L':((0,70,'low'),(-18,53,'low')),
    'M':((-22,68,'soft'),(-22,47,'soft')),
    'N':((16,64,'north'),(16,48,'north')),
    'A':((0,73,'soft'),(-18,61,'soft')),
    'B':((23,61,'north'),(23,55,'north')),
    'C':((-14,65,'low'),(-14,57,'low')),
    'D':((0,57,'north'),(0,54,'north')),
    'E':((36,71,'soft'),(36,64,'soft')),
    'F':((10,72,'studio'),(10,68,'studio')),
}
def stock():
    a=SimpleNamespace()
    a.shell=mat('Porcelain | load table','F3F5F4',.11,.54,occlusion=29)
    a.bay=mat('Recess | blue alloy','7D929A',.34,.48,.045,occlusion=19)
    a.feet=mat('Pads | elastomer','39484E',.06,.64,occlusion=22)
    a.mass=mat('Crossmember | cold-drawn','9FAFB4',.33,.49,.07,occlusion=13)
    a.lip=mat('Rail | metal','CBD5D6',.35,.41,.08,occlusion=20)
    a.petrol=mat('S2 | marine','142D37',.12,.57,occlusion=16)
    a.copper=mat('S4 | ochre','985019',.195,.54,occlusion=16)
    a.calibration=mat('S1 | grey','596F79',.24,.47,occlusion=20)
    a.bronze=mat('S4 | brass','AE6226',.41,.44,occlusion=16)
    a.lens=mat('Optics | carbon','0E1C22',.08,.24,coat=.2,occlusion=6)
    a.well=mat('Bore | black','141A1D',.3,.46,occlusion=8)
    st.NICKEL=a.lip;st.BORE=a.well
    return a
def dock(name,a):
    """Two slotted receivers, machined aprons and removable central bed."""
    station=block('Station | '+name,(0,0,0));station['tag']=name;station['role']='station'
    coat={'S1':a.calibration,'S2':a.petrol,'S4':a.copper}[name]
    def b(n,p,d,f,r=7,c=0):
        return plate(n,p,d,f,r,c,station)
    b('Plinth | elastomer',(0,0,30),(1332,1200,60),a.feet,14,78)
    b('Base | casting',(0,0,81),(1430,1300,92),a.mass,17,81)
    b('Reveal',(0,0,119),(1383,1260,34),a.petrol,9,79)
    b('Facing | machined',(0,0,161),(1394,1266,78),a.shell,14,64)
    b('Recess | seating',(0,0,191),(947,933,66),a.bay,12,51)
    b('Receiver | top',(0,0,240),(879,880,62),a.shell,10,43)
    for s in [-1,1]:
        b('Guide | base',(s*572,0,217),(236,1151,114),a.lip,18,53)
        b('Guide | return',(s*578,0,289),(166,1136,66),coat,14,54)
        b('Guide | internal slot',(s*578,0,316),(86,788,17),a.feet if name=='S1' else a.mass,5,32)
        b('Guide | bearing',(s*578,0,330),(48,750,33),a.lip,6,20)
        b('Apron | relief',(0,557*s,212),(864,129,60),a.mass,8,12)
        b('Apron | slot',(0,557*s,241),(534,60,17),coat,4,11)
        for j in [-1,1]:
            hexbolt((s*578,j*472,323),38,Z,a.lip,station)
            for t in range(3):
                b('Return | rib',(j*(301+t*47),s*581,233),(25,77,43),a.shell,4,7)
            cyl('Retainer',(s*337,337*j,271),37,11,a.bay,3,Z,station)
            hexbolt((s*337,337*j,277),21,Z,a.lip,station)
    return {'axis':(0,0,271),'guide-A':(-578,0,346.5),'guide-B':(578,0,346.5),
        'entry':(0,-557,249.5),'exit':(0,557,249.5)}

def tug(name,a):
    """Differential-drive carriage. Its footprint is schematic, never used as a data point."""
    parent=block('Vehicle | '+name,(0,0,0))
    parent['tag']=name;parent['role']='carrier'
    def b(n,p,d,f,r=7,c=0):return plate(n,p,d,f,r,c,parent)
    b('Skid',(0,0,100),(874,689,128),a.feet,18,160)
    b('Undertray',(0,0,141),(980,773,101),a.mass,16,188)
    for s in (-1,1):
        cyl('Wheel | tyre',(0,331*s,109),109,104,a.feet,12,Y*s,parent)
        cyl('Wheel | rim',(0,377*s,109),82,22,a.lip,4,Y*s,parent)
        cyl('Wheel | boss',(0,387*s,109),35,16,a.feet,3,Y*s,parent)
        for t in (-1,1):
            cyl('Follower | barrel',(316*s,230*t,83),83,89,a.feet,9,Y*t,parent)
    b('Edge | scanner',(0,0,214),(1012,798,110),a.lens,16,175)
    b('Cover | shell',(0,0,304),(1004,797,104),a.shell,29,167)
    for s in (-1,1):
        b('Side | rail',(0,374*s,255),(523,73,148),a.petrol,12,27)
        b('Reflector',(0,410*s,257),(320,11,23),a.mass,3,5)
        b('Nose | guard',(409*s,0,352),(103,360,36),a.calibration,8,39)
        for t in (-1,1):
            cyl('Socket',(479*s,167*t,217),41,54,a.lip,4,X*s,parent)
            cyl('Lens',(505*s,167*t,217),29,12,a.lens,3,X*s,parent)
            hexbolt((s*322,t*246,357),23,Z,a.mass,parent)
    cyl('Lift | retainer',(0,0,366),334,43,a.petrol,11,Z,parent)
    cyl('Lift | platen',(0,0,415),274,69,a.mass,15,Z,parent)
    ring('Lift | wear ring',(0,0,456),222,156,36,a.petrol,5,Z,parent)
    cyl('Lift | cap',(0,0,459),139,33,a.shell,8,Z,parent)
    return {'axis':(0,0,475.5),'lift':(200,0,474),'nose':(409,0,370),'stern':(-409,0,370)}

def belt_unit(name,a):
    """Two full drive bogies, coupling sockets and longitudinal top strips.
    The light centre is deliberately quiet so the measured locations lead.
    """
    parent=block('Vehicle | '+name,(0,0,0))
    parent['tag']=name;parent['role']='carrier'
    def b(n,p,d,f,r=7,c=0):return plate(n,p,d,f,r,c,parent)
    b('Base | casting',(0,0,136),(1021,583,193),a.feet,19,130)
    b('Chamfer | apron',(0,0,174),(1140,645,133),a.mass,21,100)
    b('Scanner channel',(0,0,245),(1125,652,61),a.lens,9,95)
    b('Fascia | capping',(0,0,290),(1120,666,71),a.shell,17,86)
    for s in (-1,1):
        b('Bogie | sponson',(0,s*328,188),(924,139,212),a.bay,31,39)
        for t in [-1,1]:
            cyl('Load tyre',(s*304,t*368,146),146,136,a.feet,15,Y*t,parent)
            cyl('Load rim',(s*304,t*424,146),86,34,a.lip,5,Y*t,parent)
            cyl('Axle | hub',(s*304,t*436,146),43,28,a.bay,5,Y*t,parent)
            cyl('Pivot screw',(s*304,t*450,146),20,9,a.lip,2,Y*t,parent)
            b('Bogie | fender',(s*304,t*349,293),(334,121,123),a.petrol,18,45)
            b('Dock | wear face',(s*492,t*241,272),(103,159,148),a.shell,18,28)
            cyl('Range optic',(s*565,t*174,212),42,33,a.lens,6,X*s,parent)
            cyl('Glass',(s*581,t*174,212),25,11,a.bay,4,X*s,parent)
        b('Edge bar',(s*558,0,171),(64,468,114),a.petrol,11,14)
        b('Inlay',(s*591,0,169),(13,284,38),a.lip,2,5)
        b('Lift | seating',(0,s*214,321),(888,165,89),a.lip,14,42)
        b('Lift | rail',(0,s*227,378),(820,126,73),a.petrol,12,38)
        for j in [-1,1]:hexbolt((j*326,s*227,414),29,Z,a.lip,parent)
        b('Lift | bar',(0,s*226,417),(453,63,30),a.mass,5,27)
        b('Cowl',(s*439,0,343),(139,276,118),a.bay,27,39)
        b('Cover',(s*451,0,379),(96,248,55),a.shell,11,33)
    b('Cradle | light well',(0,0,317),(673,261,85),a.bay,9,25)
    b('Cradle | bed',(0,0,352),(599,225,66),a.shell,13,32)
    for i in range(-2,3):
        b('Tongue',(i*96,0,382),(38,137,17),a.bay,4,5)
    return {'axis':(0,0,390.5),'guide':(0,-226,432),'nose':(451,0,406.5),'stern':(-451,0,406.5)}


def build(key,code,w,samples,out,save,skip):
    vehicle=key=='unit'
    yaw,pitch,light=VIEWS[code][int(vehicle)]
    reset('Reachability   /   '+key)
    section('01   Equipment')
    a=stock()
    coords=(tug(key,a) if code in 'ABCDEF' else belt_unit(key,a)) if vehicle else dock(key,a)
    expose(key,(0,0,241 if vehicle else 170),(1410 if code in 'ABCDEF' else 1550) if vehicle else 2030,yaw,pitch,light,(w,w),samples,True)
    frame=common(key,coords,view=code,lighting=light,targets={n:key for n in coords})
    frame['rays']=check_alpha_asset(frame)
    save_render(out,key,frame,save,skip)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--views',nargs='+',choices=list(VIEWS),default=['L'])
    p.add_argument('--parts',nargs='+',default=['S1','S2','S4','unit'],choices=['S1','S2','S4','unit'])
    p.add_argument('--width',type=int,default=1080)
    p.add_argument('--samples',type=int,default=224)
    p.add_argument('--save',action='store_true');p.add_argument('--skip-render',action='store_true')
    op=p.parse_args(sys.argv[sys.argv.index('--')+1:])
    for code in op.views:
        for key in op.parts:
            build(key,code,op.width,op.samples,op.out if len(op.views)==1 else op.out/code,op.save,op.skip_render)

