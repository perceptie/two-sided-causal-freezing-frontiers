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
ink,blue,red,teal,grey,pale="#192F41","#195E8A","#A23D16","#09695E","#506172","#D4DFE6"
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

def box(d,x,y,w,h,text="",color=ink,bold=False,fill=None,size=8.5,align="ctr",name="Label"):
    assert x>=0 and y>=0 and x+w<=372 and y+h<=d.H
    text=re.sub(r"\b([sr])(\d+)\b",lambda m:"$"+m[1]+"_{"+m[2]+"}$",text)
    if name in ("Inference","Operation"):
        d.begin_group(name)
        anchor=d.rect(x,y,w,h,fill,None,0,rounded=False,name="Background")
        fill=None
    d.rect(x,y,w,h,fill,None,0,rounded=False,name=name,label=text,
           tstyle=dict(font="Arial",size=size,bold=bold,color=color,align=align))
    if name in ("Inference","Operation"):
        d.end_group((x,y,w,h))
        return anchor
def line(d,x,y,X,Y,c=grey,w=.6,arrow=False):
    d.connector([(x,y),(X,Y)],c,w,arrow_end=arrow,name="Link" if arrow else "Rule")
def heading(d,y,text,w=368,x=2):
    box(d,x,y,w,13,text,bold=True,align="l",size=9,name="Panel heading")
def scene(d):
    heading(d,0,"a   Station layout",178)
    heading(d,0,"b   Record at the cutoff",174,195)
    png=dest/"warehouse.png"
    clean_png(png)
    d.picture(1,15,183,134.2,str(png))
    d.shapes[-1]=re.sub(r"<a:ln .*?</a:ln>","<a:ln><a:noFill/></a:ln>",d.shapes[-1])
    for i,x,y,c in [(3,34,46,grey),(4,93,46,teal),(0,34,120,grey),(1,93,120,red),(2,151,120,blue)]:
        box(d,x-11,y-6,22,12,f"s{i}",white,True,c,name="Station")
    box(d,41,73,67,13,"5 travel units",blue,True,white,8.2)
    line(d,108,79.5,121,79.5,blue,.8)
    line(d,195,19,370,19,ink,.7)
    for x,w,txt in [(195,27,"Task"),(222,28,"Bay"),(250,54,"Service"),(304,66,"Reported")]:
        box(d,x,20,w,15,txt,bold=True,size=8.2)
    line(d,195,36,370,36)
    for k,(job,site,interval,status) in enumerate([(94,2,"0–10","No"),(13,1,"26–43","No"),(6,2,"56–66","Yes"),(20,4,"Pending","—")]):
        y=37+17*k
        for x,w,txt in [(195,27,str(job)),(222,28,"s"+str(site)),(250,54,interval),(304,66,status)]:
            box(d,x,y,w,16,txt,red if txt=="No" else ink,bold=txt=="No")
    line(d,195,106,370,106,ink,.7)
    box(d,195,110,174,33,"All four tasks require robot r7.\nAt time 66 the planner sees only\nthe record for task 6.",grey,align="l",size=8.3)
    heading(d,154,"c   Nine proposed edits")
    x=lambda t:18+15*(t-66)
    line(d,x(66),195,x(88),195,ink,.9)
    for t,name in [(66,"Cutoff"),(69,"Activate"),(82,"Validate"),(88,"Install")]:
        w=35 if t==66 else 42
        box(d,x(t)-w/2,168,w,12,name,size=8.3)
        box(d,x(t)-w/2,180,w,12,str(t),bold=True)
        line(d,x(t),192,x(t),199,ink,.9)
    box(d,x(66),201,44.6,19,"In transit",ink,False,"#E6EDF1",8.1)
    box(d,x(69),201,194.5,19,"New starts on r7 blocked",white,True,blue)
    box(d,x(82),201,90,19,"Guard all eight",white,True,teal)
    box(d,4,224,193,14,"5 protected edits and 4 optional edits",align="l",size=8.3)
    box(d,224,224,68,14,"Reject 13",red,True)
    box(d,294,224,76,14,"Install 8 of 9",teal,True,align="r")
def inference(d):
    starts=[2,94,197,294]; widths=[80,91,85,76]
    for x,w,h in zip(starts,widths,["Public evidence","Order test","Start bound","Decision"]):
        box(d,x,0,w,16,h,ink,True,size=8.5)
    line(d,2,17,370,17,ink,.7)
    for k,(a,b,c,e) in enumerate([
        ("Task 94 is ready.\nNo rival can take\nits resources at 0.","94 starts at 0.\nIt must precede 2\non r1 and r7.","Start floor for 2\n10 + √52\n≈ 17.21","Remove 94\nbefore scoring\nan edit."),
        ("Task 6 uses r7\nfrom 56 to 66.\n20 starts at 54\nor later.","20 cannot go first.\n54 + 7 + 5 > 56\n6 precedes 20.","Start floor for 20\n66 + 5 = 71\n71 > 69","Task 20 is\npending at\nactivation.")]):
        y=38+k*72
        heading(d,y-17,["a   Inferring an unreported start","b   Protecting a transfer"][k])
        for j,(x,w,txt) in enumerate(zip(starts,widths,[a,b,c,e])):
            node=box(d,x,y,w,48,txt,[ink,ink,blue,teal][j],False,["#EDF2F5","#EDF2F5","#DFEEF7","#DDEFEA"][j],8.15,name="Inference")
            if j:d.connector([(x-12,y+24),(x,y+24)],grey,.82,start=(previous,3),end=(node,1))
            previous=node
    heading(d,166,"c   Protecting the core through installation")
    steps=["Check all five\nprotected edits","Lease r7 after\ndispatch at 69","Accept 8 at 82.\nSwitch guards.","Install all 5\nplus 3 others"]
    for j,(x,w,txt) in enumerate(zip(starts,widths,steps)):
        node=box(d,x,184,w,30,txt,white,False,[blue,blue,teal,teal][j],8.3,name="Operation")
        if j:d.connector([(x-12,199),(x,199)],grey,.82,start=(previous,3),end=(node,1))
        previous=node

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
        subprocess.run(["soffice","-env:UserInstallation="+Path(tmp).as_uri(),"--headless","--convert-to","pdf","--outdir",str(folder),str(file)],check=True)
    fp=folder/(name+".pdf")
    with fitz.open(fp) as doc:
        assert len(doc)==1
        doc.set_metadata({})
        doc[0].get_pixmap(dpi=400).save(folder/(name+".png"))
        doc[0].get_pixmap(dpi=400,colorspace=fitz.csGRAY).save(folder/(name+"_gray.png"))
        blob=doc.tobytes(garbage=4,deflate=True)
    fp.write_bytes(blob)
if __name__=="__main__":
    build("fig1_dispatch",240,scene)
    build("fig2_inference",218,inference)
