"""Editable scientific diagrams. Put CVPR-Figure/scripts on PYTHONPATH."""
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
import json, os, re, subprocess, tempfile
import pymupdf as fitz
from cvprfig import pptx

folder=Path(os.environ.get("FAPR_FIG_DIR",Path(__file__).resolve().parents[1]))
dest=folder/"masters"
data=Path(os.environ.get("FAPR_DATA_DIR",folder.parent/"data"))
case=json.loads((data/"study6_forensic_case.json").read_text())
txn=case["complete_episode"]["transactions"][0]
fx=txn["forensic"]
assert txn["bundle"]==66 and txn["effective_activation"]==69 and fx["chosen_locks"]==["r7"]
assert txn["selected_core"]==[20,42,75,84,86] and txn["actual_rejected"]==[13]
assert [txn["edited"],txn["accepted"],txn["core_accepted"]]==[9,8,5]
assert fx["start_upper"]["94"]==0 and fx["lower_bounds_2s"][20]==71
assert abs(fx["lower_bounds_2s"][2]-(10+52**.5))<1.e-7
assert [a["team"].count(7) for a in fx["public"]["tasks"] if a["id"] in txn["selected_core"]]==[1]*5
assert fx["public"]["station_coords"]==[[0,0],[3,0],[6,0],[0,4],[3,4]]
ink,blue,red,teal,grey,pale="#162A43","#294C91","#AA421F","#006D67","#47596D","#D2DFEC"
white="#FFFFFF"

def clean_png(path):
    # Retain the original pixel stream, excluding render metadata.
    blob=path.read_bytes()
    out=bytearray(blob[:8]);pos=8
    while pos<len(blob):
        length=int.from_bytes(blob[pos:pos+4],"big")+12
        if blob[pos+4:pos+8] not in (b"tEXt",b"iTXt",b"zTXt",b"eXIf"):
            out.extend(blob[pos:pos+length])
        pos+=length
    if blob!=out:path.write_bytes(out)

def label(d,x,y,w,h,text,c=ink,b=False,f=None,sz=9.4,align="ctr",name="Annotation"):
    assert -0.01<=x and -0.01<=y and x+w<=372.01 and y+h<=d.H+.01, (text,x,y,w,h)
    d.rect(x,y,w,h,f,None,0,rounded=False,name=name,label=text,
           tstyle=dict(font="Arial",size=sz,bold=b,color=c,align=align))

def area(d,x,y,w,h,c,name="Interval",border=None,dash=False):
    d.rect(x,y,w,h,c,border,.8 if border else 0,dash=dash,rounded=False,name=name)

def line(d,x,y,X,Y,c=grey,w=.7,dash=False,end=False):
    d.connector([(x,y),(X,Y)],c,w,dash=dash,arrow_end=end,name="Direction" if end else "Rule")

def circ(d,x,y,c=ink,r=2.5,fc=None,name="Event"):
    d.ellipse(x-r,y-r,2*r,2*r,fc or c,c,1,name=name)

def panel(d,x,y,w,text):
    label(d,x,y,w,13,text,b=True,align="l",sz=10.3,name="Panel heading")

def cross(d,x,y,r=3.2,c=red):
    for k in (-1,1):
        line(d,x-r,y-k*r,x+r,y+k*r,c,1.85)

def check(d,x,y):
    d.polyline([(x-5,y+.1),(x-1.4,y+3.5),(x+5,y-4.2)],teal,1.85,arrow_end=False,name="Accepted")

def hatch(d,x,y,w,h,c=grey,f="#EDF2F6",name="Lease"):
    d.begin_group(name)
    area(d,x,y,w,h,f,name)
    for i in range(0,int(w+h),5):
        u=max(0,i-h)
        v=min(w,i)
        if v>u+.5:
            line(d,x+u,y+i-u,x+v,y+i-v,c,.59)
    d.end_group((x,y,w,h))

def scene(d):
    events=[(a["kind"],a["task"],a["time"]) for a in fx["actual_prefix_events"] if 7 in a["team"]]
    spans=[(i,t,v) for (j,i,t),(k,q,v) in zip(events[::2],events[1::2]) if j=="start" and k=="finish" and q==i]
    assert spans==[(94,0,10),(26,17,21),(13,26,43),(52,43,51),(6,56,66)]
    assert [e["task"] for e in fx["observations"][0]["completed"]]==[0,6,48,54]
    assert [txn["selected_edits"][str(i)]["team"] for i in (13,20)]==[[1,5,11],[1,8,12]]
    panel(d,1,0,149,"a   Workstations")
    panel(d,164,0,207,"b   Service history of R7")
    png=dest/"warehouse.png"
    clean_png(png)
    d.picture(0,14,157,125.6,str(png))
    d.shapes[-1]=re.sub(r"<a:ln .*?</a:ln>","<a:ln><a:noFill/></a:ln>",d.shapes[-1])
    geom=json.loads((dest/"camera.json").read_text())
    def project(p):return 157*p[0],14+125.6*p[1]
    d.begin_group("Station identifiers and distance")
    for i,p in enumerate(geom["stations"]):
        x,y=project(p)
        x+=(-3,-3,18,-2,-7)[i];y+=(0,0,3,0,-1)[i]
        c=(grey,blue,blue,grey,teal)[i]
        label(d,x-8.4,y-5.8,16.8,11.6,"S"+str(i),white,True,c,9.7,name="Station")
    a,b=map(project,geom["span"])
    line(d,*a,*b,white,2.7)
    line(d,*a,*b,ink,1.1)
    for x,y in (a,b):
        line(d,x-2.8,y+1.9,x+2.8,y-1.9,ink,1.1)
    x,y=(a[0]+b[0])/2,(a[1]+b[1])/2
    d.ellipse(x-6,y-6,12,12,white,None,0,label="5",tstyle=dict(font="Arial",size=9.2,bold=True,color=ink),name="Distance")
    d.end_group((8,38,129,87))
    d.begin_group("Service and observed portion")
    a=205
    def X(t):return a+t*(158/66)
    for t in [0,26,43,56,66]:
        line(d,X(t),32,X(t),73,pale,1)
        label(d,X(t)-8.8,72,17.6,11,str(t),grey,sz=9)
    for i,y,txt in [(0,33,"Actual"),(1,56,"Report")]:
        label(d,164,y,38,13,txt,grey,align="l")
        line(d,X(0),y+6.5,X(66),y+6.5,pale,.85)
    for task,t,v in spans:
        x,w=X(t),X(v)-X(t)
        c=red if task==13 else (teal if task==6 else (blue if task==94 else "#8497AD"))
        label(d,x+w/2-9,18,18,12,str(task),c if c!="#8497AD" else grey,True)
        area(d,x,33,w,13,c,"Task "+str(task))
        if task==6:
            label(d,x,56,w,13,"6",white,True,teal,name="Observed interval")
        else:
            circ(d,x+w/2,62.5,grey,2.6,white,"Unreported completion")
    d.end_group((163,17,209,67))
    d.begin_group("Two proposed replacements")
    line(d,164,89,370,89,pale,.9)
    for x,task,station,target,c in [(166,13,1,5,red),(274,20,4,8,teal)]:
        label(d,x,94,50,12,"Task "+str(task),c,True,align="l")
        label(d,x+51,94,23,12,"S"+str(station),grey,True)
        label(d,x,111,19,14,"R7",ink,True,sz=10.3)
        line(d,x+21,118,x+42,118,ink,1,end=True)
        label(d,x+45,111,19,14,"R"+str(target),c,True,sz=10.3)
        if task==13:cross(d,x+81,118,3.9)
        else:check(d,x+81,118)
    line(d,264,94,264,127,pale,.9)
    d.end_group((163,89,208,39))
    panel(d,1,143,363,"c   Revision of nine assignments")
    d.begin_group("Protocol in event time")
    X=lambda t:22+(t-66)*14.9
    for i,(t,tag) in enumerate([(66,"Cutoff"),(69,"Activate"),(82,"Validate"),(88,"Install")]):
        x=X(t);w=44
        label(d,x-w/2,158,w,13,tag,grey,sz=9.2)
        line(d,x,172,x,196,ink,.75)
        label(d,x-10,196,20,13,str(t),ink,True)
    label(d,X(66),175,X(69)-X(66),17,"Delay",ink,False,"#E3EBF3",9.2)
    label(d,X(69),175,X(82)-X(69),17,"Lease on R7",white,True,blue,9.6)
    label(d,X(82),175,X(88)-X(82),17,"Handoff",white,True,teal,9.6)
    for t in [69,82]:circ(d,X(t),183.5,ink,2.7,white if t==69 else ink)
    d.end_group((0,158,372,52))

def anomaly(d):
    X=lambda t:77+44*(t-1)
    label(d,0,0,43,13,"Lease",b=True,sz=9.5)
    label(d,308,0,63,13,"Install X, Y",b=True,sz=9.5)
    for i in range(1,7):
        x=X(i)
        line(d,x,16,x,148,grey if i in (1,6) else pale,.85,dash=i not in (1,6))
        label(d,x-15,0,30,13,{1:"a = 1",6:"b = 6"}.get(i,str(i)),grey,sz=9.2)
    for k,lease in enumerate(["None","{t}","Full"]):
        y=21+k*45
        d.begin_group("Lease "+str(k))
        label(d,0,y,43,31,lease,ink,True,sz=10.1)
        for n,resource in enumerate(["r","t"]):
            label(d,46,y+n*16,26,15,resource,b=True,sz=10)
            area(d,X(1),y+n*16,X(6)-X(1),15,"#EFF3F7","Unoccupied")
            if k==2 or (n==1 and k==1):
                hatch(d,X(1),y+n*16,220,15)
            for t in range(2,6):
                line(d,X(t),y+n*16,X(t),y+n*16+15,"#B3C1D0",.55,dash=True)
        if k==0:
            label(d,X(2),y,179,31,"Z",white,True,grey,10,name="Concurrent service")
        if k==1:
            label(d,X(3),y,135,15,"X",white,True,blue,10,name="Service")
            cross(d,340,y+15.5,4.3)
        else:
            check(d,340,y+15.5)
        if k<2:
            line(d,X(6),y-3,X(6),y+(34 if k==0 else 18),white,1.2,True)
            for j in (0,4):
                e=X(6)+j
                yy=y+(15.5 if k==0 else 7.5)
                line(d,e-5,yy-4.3,e,yy,white,1.3)
                line(d,e,yy,e-5,yy+4.3,white,1.3)
        d.end_group((0,y-4,371,39))
    for y in (59,104):
        line(d,0,y,371,y,pale,.65)
    hatch(d,77,154,17,10)
    label(d,98,152,45,13,"Leased",grey,align="l")
    area(d,148,154,17,10,"#EFF3F7",border="#B3C1D0")
    label(d,169,152,39,13,"Free",grey,align="l")
    area(d,209,154,17,10,grey)
    label(d,230,152,65,13,"In service",grey,align="l")

def inference(d):
    l,u=fx["lower_bounds_st"],fx["lower_bounds_2s"]
    assert l[2]==7 and l[20]==54 and u[94]==0
    assert fx["public"]["tasks"][20]["d_min"]==7
    panel(d,1,0,370,"a   Inferred start of 94")
    panel(d,1,91,370,"b   Reported finish of 6")
    X=lambda t:94+14.4*t
    d.begin_group("Initial dispatch and transfer to task 2")
    for i,t in enumerate([0,7,10,10+52**.5]):
        x=X(t)
        label(d,x-16,17,32,12,["0","7","10","17.21"][i],grey,sz=9.2)
        line(d,x,31,x,77,pale,.85)
    label(d,0,32,85,14,"Task 94",blue,True,align="l")
    label(d,0,60,85,14,"Bound for 2",ink,True,align="l")
    label(d,X(0),32,X(10)-X(0),15,"Service ≥ 10",white,True,blue)
    s=52**.5
    label(d,X(10),32,X(10+s)-X(10),15,"Travel ≥ √52",teal,True,"#DCF0ED")
    line(d,X(0),67,X(18.3),67,pale,.95)
    line(d,X(7)+5,67,X(10+s)-6,67,ink,1.2,end=True)
    circ(d,X(7),67,grey,3,white)
    circ(d,X(10+s),67,teal,3)
    line(d,X(10+s),47,X(10+s),63,teal,1.1)
    for t in [0,10,10+s]:
        line(d,X(t),30,X(t),49,teal if t>10 else blue,1)
    d.end_group((0,17,363,64))
    line(d,0,83,371,83,pale,.9)
    d.begin_group("Test and remove the reverse order")
    X=lambda t:94+(t-54)*14.4
    for t in (54,56,61,66,69,71):
        x=X(t)
        label(d,x-15,108,30,12,"a = 69" if t==69 else str(t),red if t==69 else grey,b=t==69,sz=9.2)
        line(d,x,122,x,194,red if t==69 else pale,.95,dash=(t==69))
    label(d,0,124,80,15,"20 before 6",red,True,align="l")
    label(d,X(54),124,X(61)-X(54),15,"20  (≥ 7)",red,True,"#F9EAE3")
    label(d,X(61),124,X(66)-X(61),15,"Travel ≥ 5",red,True,"#F9EAE3")
    area(d,X(54),124,X(66)-X(54),15,None,"Inconsistent order",red,True)
    line(d,X(61),124,X(61),139,red,.85,True)
    cross(d,X(66)+7,131.5,3.6)
    label(d,0,151,83,15,"6 before 20",blue,True,align="l")
    label(d,X(56),151,X(66)-X(56),15,"6  (reported)",white,True,blue)
    label(d,X(66),151,X(71)-X(66),15,"Travel ≥ 5",teal,True,"#DCF0ED")
    for t in (56,66,71):
        line(d,X(t),149,X(t),168,blue if t<71 else teal,1)
    label(d,0,178,84,14,"Bound for 20",ink,True,align="l")
    line(d,X(54),185,X(72.5),185,pale,.95)
    line(d,X(54)+5,185,X(71)-6,185,ink,1.2,end=True)
    circ(d,X(54),185,grey,3,white)
    circ(d,X(71),185,teal,3)
    line(d,X(71),166,X(71),182,teal,1.1)
    d.end_group((0,107,366,88))

def build(name,height,draw):
    # Use the native Office writer at the typeset width. Custom coordinates
    # keep station locations and the three clock intervals to scale.
    spec=SimpleNamespace(render=lambda:None,_viewbox=(372,height),items=[],routes=[],spec={},pptx_heads="native")
    class Diagram(pptx.Deck):
        def __init__(self,fig):
            super().__init__(fig)
            draw(self)
    file=dest/(name+".pptx")
    with patch.object(pptx,"Deck",Diagram):
        print(pptx._write(spec,str(file)))
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["soffice","-env:UserInstallation="+Path(tmp).as_uri(),"--headless","--convert-to",'pdf:impress_pdf_Export:{"UseLosslessCompression":{"type":"boolean","value":"true"},"ReduceImageResolution":{"type":"boolean","value":"false"}}',"--outdir",str(folder),str(file)],check=True)
    fp=folder/(name+".pdf")
    with fitz.open(fp) as doc:
        assert len(doc)==1
        doc.set_metadata({})
        doc[0].get_pixmap(dpi=600).save(folder/(name+".png"))
        doc[0].get_pixmap(dpi=600,colorspace=fitz.csGRAY).save(folder/(name+"_gray.png"))
        blob=doc.tobytes(garbage=4,deflate=True)
    fp.write_bytes(blob)
if __name__=="__main__":
    build("fig1_revision",211,scene)
    build("fig2_leases",167,anomaly)
    build("fig3_bounds",197,inference)
