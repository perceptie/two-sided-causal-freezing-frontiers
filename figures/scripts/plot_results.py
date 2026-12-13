"""Render quantitative figures from the archived tables. Coordinates are in points."""
import csv
import json
import os
from pathlib import Path
from fractions import Fraction as F
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import NullLocator
from matplotlib.lines import Line2D
from PIL import Image
import numpy as np

root=Path(__file__).resolve().parents[1]
data=Path(os.environ.get("FAPR_DATA_DIR",root.parent/"data"))
out=Path(os.environ.get("FAPR_FIG_DIR",root))
master=out/"masters"
master.mkdir(parents=True,exist_ok=True)
crossings=Path(__file__).resolve().with_name("radius_crossings.csv")
if not crossings.is_file(): crossings=root.parent/"supplementary"/crossings.name
ink,blue,red,teal,grey,pale="#162A43","#294C91","#AA421F","#006D67","#47596D","#D2DFEC"
mpl.rcParams.update({"font.family":"sans-serif","font.sans-serif":["Arial","Liberation Sans","DejaVu Sans"],
 "font.size":9,"mathtext.fontset":"stixsans","text.color":ink,"axes.labelcolor":ink,
 "xtick.color":ink,"ytick.color":ink,"axes.edgecolor":grey,"axes.linewidth":.63,
 "xtick.major.size":2.2,"ytick.major.size":2.2,"xtick.major.width":.62,"ytick.major.width":.62,
 "xtick.major.pad":3,"ytick.major.pad":3,"axes.spines.top":False,"axes.spines.right":False,
 "legend.frameon":False,"legend.fontsize":8.9,"legend.handlelength":1.65,"legend.handletextpad":.45,
 "legend.borderaxespad":.2,"legend.borderpad":.2,"legend.columnspacing":1.1,"legend.labelspacing":.4,
 "pdf.fonttype":42,"svg.fonttype":"none","svg.hashsalt":"two-sided","lines.linewidth":1.35,
 "axes.unicode_minus":True,"axes.labelpad":4.2,"grid.linewidth":.6,"grid.color":pale,
 "axes.axisbelow":True,"hatch.linewidth":.7})

def rows(name):
    with (data/(name+".csv")).open(newline="") as f:return list(csv.DictReader(f))
def counts(name):return json.loads((data/(name+".json")).read_text())["counts"]

class Page:
    def __init__(self,h):
        self.h=h
        self.fig=plt.figure(figsize=(372/72,h/72),dpi=144)
    def ax(self,x,y,w,h):
        return self.fig.add_axes((x/372,1-(y+h)/self.h,w/372,h/self.h))
    def text(self,x,y,s,c=ink,b=False,sz=9,ha="left",**kw):
        return self.fig.text(x/372,1-y/self.h,s,color=c,fontsize=sz,fontweight="bold" if b else "normal",
                             ha=ha,va="center",**kw)
    def title(self,x,y,s):self.text(x,y,s,b=True,sz=10.3)
    def rule(self,x,y,x2,c=pale):
        self.fig.add_artist(Line2D([x/372,x2/372],[1-y/self.h]*2,color=c,lw=.75))
    def save(self,name):
        fig=self.fig
        fig.canvas.draw()
        box=fig.bbox
        for t in fig.findobj(mpl.text.Text):
            if t.get_visible() and t.get_text().strip():
                v=t.get_window_extent()
                if v.x0<-1 or v.y0<-1 or v.x1>box.width+1 or v.y1>box.height+1:
                    print("Check bounds",name,t.get_text(),v.bounds)
        fig.savefig(out/(name+".pdf"),metadata={"CreationDate":None,"Creator":"Matplotlib"})
        svg=master/(name+".svg")
        fig.savefig(svg,metadata={"Date":None})
        svg.write_text("\n".join(line.rstrip() for line in svg.read_text().splitlines())+"\n")
        fig.savefig(out/(name+".png"),dpi=600)
        with Image.open(out/(name+".png")) as img:
            img.convert("L").save(out/(name+"_gray.png"),dpi=(600,600))
        plt.close(fig)
def strip(a):
    a.spines["left"].set_visible(False)
    a.tick_params(axis="y",length=0)
def mark(a,k,v,lo,hi,c,m):
    a.hlines(k,lo,hi,color=c,lw=1.19)
    a.vlines([lo,hi],k-.113,k+.113,color=c,lw=.84)
    a.plot(v,k,m,ms=4.9,mfc=c,mec="white",mew=.52)

def clipping():
    p=Page(170)
    p.title(1,6.6,"a   Lease L = {1, 2}")
    p.title(194,6.6,"b   Radius underestimation")
    a=p.ax(35,25,140,110)
    a.axhline(0,c=grey,lw=.72)
    a.axvline(1,ymax=.744,c=grey,ls=":",lw=.86)
    a.plot([0,1,5],[-10,-7,1],c=blue,label="All strong sets",lw=1.7)
    a.plot([1,5],[-7,5],ls="--",c=red,label="Minimal only")
    a.plot(10/3,0,"o",mec=red,mfc="white",ms=4.6)
    a.plot(9/2,0,"o",mec=blue,mfc=blue,ms=4.6)
    a.text(3.08,.8,"10/3",ha="right",c=red)
    a.text(4.52,-2.25,"9/2",ha="center",c=blue)
    a.text(1.24,-9.6,"Clip",c=grey)
    a.set(xlim=(0,5.2),ylim=(-10.4,7.4),xticks=range(6),yticks=[-10,-5,0,5],
          xlabel="Perturbation ε",ylabel="Signed gap")
    a.legend(loc="upper left",bbox_to_anchor=(.01,1.066))
    with crossings.open(newline="") as f:rr=list(csv.DictReader(f))
    assert len(rr)==31
    b=p.ax(224,25,140,110)
    b.grid(axis="y")
    for col,tag,ls,c,k,peak in (("inner","Strong only","-",red,17,F(19,20)),
                                ("double","Both families","--",blue,14,F(19,35))):
        errs=[F(r["exact"])-F(r[col+"_min"]) for r in rr]
        assert min(errs)==0 and max(errs)==peak
        xs=sorted(set(errs)) + [F(1)]
        ys=[sum(v>t for v in errs) for t in xs]
        assert ys[0]==k
        b.step(list(map(float,xs)),ys,where="post",color=c,ls=ls,lw=1.55,label=tag)
        b.plot([0],[k],marker="o" if col=="inner" else "s",ms=4,mfc=c,mec=c,clip_on=False)
    b.set(xlim=(0,1),ylim=(-.4,18.9),yticks=[0,5,10,14,17],xlabel="Error threshold",
          ylabel="Errors above threshold")
    b.set_xticks([0,.25,.5,.75,1],["0","0.25","0.5","0.75","1"])
    b.legend(loc="upper right",bbox_to_anchor=(1.028,1.058))
    p.save("fig4_clipping")

def coverage():
    ex=counts("semantics_exact")
    original=json.loads((data/"semantics_mid.json").read_text())
    replay=json.loads(crossings.with_name("boundary_checks.json").read_text())["mid"]
    assert original["view_sha256"]==replay["view_sha256"]
    mid=replay["counts"]
    den=ex["Exact"]["leases"]
    assert den==4459 and mid["audit"]["actual_aborts"]==554
    p=Page(237)
    p.title(1,7,"a   Trace certificates")
    for x,t in [(1,"Method"),(78,"Share of valid pairs"),(285,"Certified"),(370,"Gap cases")]:
        p.text(x,26,t,b=True,ha="right" if x>180 else "left")
    p.rule(1,34,371)
    a=p.ax(78,37,148,89)
    a.axis("off")
    a.set(xlim=(0,1),ylim=(-.5,5.5))
    for k,(method,title) in enumerate(zip(("DAG","ST","JPS","JPS+root","WC_inf","WC_cap"),
                                          ("DAG","ST","ST + JPS","+ first scan","2S, no cap","2S, cap"))):
        rec=ex[method];v=rec["leases"]
        y=37+89*(k+.5)/6
        c=blue if k>=4 else grey
        p.text(1,y,title,c,k>=4)
        a.barh(5-k,1,color=pale,height=.63)
        a.barh(5-k,v/den,color=c,height=.63)
        p.text(285,y,f"{v:,}",c,k>=4,ha="right")
        p.text(370,y,str(rec["gap"]),c,k>=4,ha="right")
    p.rule(1,129,371)
    for x,t in [(1,"Denominator"),(78,"100%"),(285,f"{den:,}"),(370,"1,024")]:
        p.text(x,138,t,b=True,ha="right" if x>180 else "left")
    p.title(1,161,"b   Mid-execution snapshots")
    for i,(fc,ec,tag) in enumerate((("white",grey,"Short"),(blue,blue,"Full history"))):
        x=243+53*i
        p.fig.add_artist(Line2D([x/372],[1-161/p.h],marker="o",ms=4.8,mec=ec,mfc=fc))
        p.text(x+7,161,tag)
    for j,(name,col,x,span,lims) in enumerate((("Sum of minimum lease sizes","min_locks",64,138,(1650,2100)),
                                              ("Aborts detected","doomed",228,141,(-50,420)))):
        a=p.ax(x,189,span,44)
        a.set(xlim=lims,ylim=(-.5,1.5))
        a.axis("off")
        p.text(x+span/2,181,name,b=True,ha="center")
        for k,mode in enumerate(["inf","cap"]):
            s,e=[mid[t+"_"+mode][col] for t in ("epoch","WC")]
            if j==0:p.text(1,200+22*k,"No cap" if not k else "Cap",grey)
            a.plot([s,e],[1-k]*2,lw=1.4,c="#859AAF")
            for v,other,c,fill in [(s,e,grey,"white"),(e,s,blue,blue)]:
                a.plot(v,1-k,"o",ms=5.1,mfc=fill,mec=c,mew=1.1)
                a.annotate(f"{v:,}",(v,1-k),xytext=(-6 if v<other else 6,0),textcoords="offset points",
                           va="center",ha="right" if v<other else "left",color=c)
    p.save("fig5_certificates")

summary={(r["group"],r["method"]):r for r in rows("study_summary") if r["stratum"]=="all" and r["group"] in ("A","B")}
def mean(m):return float(summary["B",m]["makespan_mean"])
def triple(r):return tuple(float(r[z]) for z in ("mean_difference","ci95_low","ci95_high"))
def signed(x):return f"{x:+.2f}".replace("-","−")

def paired():
    p=Page(259)
    p.title(1,7,"a   Makespan difference, 2S-Layered minus reference")
    allr=[r for r in rows("primary_baseline_contrasts") if r["holm_primary_p"] and r["level"]=="seed_block" and r["metric"]=="makespan"]
    refs=["fapr_safe","old_edge","no_lease","fapr_risk","fapr_2s_safe","oracle_ref"]
    for i,(g,x,lim,ticks,title) in enumerate([("A",73,(-26,16),[-20,-10,0,10],"A   Local delays"),
                                             ("B",232,(-108,40),[-100,-50,0,30],"B   Persistent degradation")]):
        a=p.ax(x,36,132,92)
        a.set(xlim=lim,ylim=(-.5,5.5),xticks=ticks,yticks=[])
        strip(a)
        a.axvline(0,c=grey,lw=.83,ls="--")
        a.axhline(.5,c=pale,lw=.83)
        p.text(x+66,25,title,b=True,ha="center")
        for k,m in enumerate(refs):
            r,=[r for r in allr if r["group"]==g and r["reference"]==m]
            v,lo,hi=triple(r)
            if i==0:
                p.text(1,36+92*(k+.5)/6,["Frozen Safe","Old-Edge","No-Lease","FAPR-Risk","2S-Safe","Oracle-Ref"][k])
            mark(a,5-k,v,lo,hi,blue if k!=5 else grey,"o" if k!=5 else "D")
    p.title(1,160,"b   Inference in B, 2S minus online ST")
    for x,tag in [(1,"Rollout"),(44,"Policy"),(105,"ST"),(143,"2S"),(210,"Difference"),(324,"Mean [95% CI]")]:
        p.text(x,178,tag,b=True,ha="left" if x<90 else "center")
    p.rule(1,186,371)
    a=p.ax(167,189,95,54)
    strip(a)
    a.set(xlim=(-15,4),ylim=(-.5,3.5),xticks=[-15,-10,-5,0],yticks=[])
    a.axvline(0,c=grey,ls="--",lw=.82)
    tab={(r["method"],r["reference"]):r for r in rows("paired_statistics") if r["group"]=="B" and r["stratum"]=="all" and r["level"]=="seed_block" and r["metric"]=="makespan"}
    for k,(st,tw) in enumerate(zip(["st_safe_fast_nopinned","st_layer_task_fast_nopinned","st_pinned_safe_fast","pinned_layered_task"],
                        ["fapr_2s_safe_nopinned","fapr_2s_layered_nopinned","fapr_2s_safe","fapr_2s_layered"])):
        reverse=(tw,st) not in tab
        v,lo,hi=triple(tab[st,tw] if reverse else tab[tw,st])
        if reverse:v,lo,hi=-v,-hi,-lo
        assert abs(v-(mean(tw)-mean(st)))<1e-7
        y=189+(k+.5)*54/4
        col=teal if k%2 else blue
        p.text(1,y,"Restart" if k<2 else "Pinned")
        p.text(44,y,"Layered" if k%2 else "Atomic",col)
        for x,num in [(105,mean(st)),(143,mean(tw))]:
            p.text(x,y,f"{num:.2f}",ha="center")
        mark(a,3-k,v,lo,hi,col,"s" if k%2 else "o")
        p.text(370,y,f"{signed(v)} [{signed(lo)}, {signed(hi)}]",col,ha="right")
    p.save("fig6_paired")

def penalty():
    p=Page(218)
    for i,(key,title,limits,ticks,y) in enumerate([
            ("any_reject_sum","a   Transactions with rejections per 100 missions",(-4,85),[0,20,40,60,80],32),
            ("makespan_mean","b   Mean makespan",(662,735),[675,700,725],122)]):
        a=p.ax(30,y,251,62)
        p.title(1,7 if i==0 else 109,title)
        a.set(ylim=limits,yticks=ticks,xlim=(-.24,4.24))
        if i:a.set_xticks(range(5),["0","5","15","40","100"])
        else:a.set_xticks([])
        a.grid(axis="y")
        for j,(mode,c,m,l) in enumerate([("atomic",red,"o","--"),("layered",blue,"s","-")]):
            v=[float(summary["B",f"fapr_2s_ev_{mode}[{k}]"][key]) for k in [0,5,15,40,100,"inf"]]
            a.plot(np.arange(5),v[:5],color=c,ls=l,marker=m,ms=4.7,mfc=c if j else "white",label="Calibrated 2S-"+mode.capitalize())
            if i==0:
                for k in ([2,4] if j else [0,1]):
                    a.annotate(str(int(v[k])),(k,v[k]),xytext=(0,5 if j else -10),textcoords="offset points",
                               ha="center",fontsize=8.9,c=c)
            py=y+21+20*j
            p.text(297,py,mode.capitalize(),c,sz=9.0)
            p.text(367,py,f"{v[-1]:.2f}" if i else str(int(v[-1])),c,ha="right")
        if i==0:
            a.legend(loc="lower center",bbox_to_anchor=(.5,1.004),ncol=2,borderaxespad=0)
        p.fig.add_artist(Line2D([290/372]*2,[1-y/p.h,1-(y+62)/p.h],c=grey,ls=":",lw=.8))
    p.text(332,22,"κ = ∞",b=True,sz=9.8,ha="center")
    for yi in (32,94,122,184):
        p.rule(296,yi,368)
    p.text(197,211,"Rejection penalty κ",ha="center")
    p.save("fig7_penalty")

def timing():
    p=Page(283)
    raw=rows("solver_benchmark")
    n=sorted({int(r["scale"]) for r in raw})
    p.title(1,7,"a   Median solve time per frontier (ms)")
    mode=[("pd_split_cert","PD-Split","o","-",blue),("raw_cbc_lex","CBC, two","v","--",red),
          ("raw_cbc_primary","CBC, one","^","-.",grey),("reduced_milp","MILP","s","--",red),
          ("reduced_br","B&R","D","-.",grey),("pd_split_scalar","Scalar","o",":",teal),
          ("marginal_greedy","Greedy","P",":",teal)]
    for j,ids in enumerate(((0,3,4,6),(0,1,2,5))):
        a=p.ax(25+185*j,24,153,88)
        for i in ids:
            key,name,m,l,c=mode[i]
            val={int(r["scale"]):float(r["median_us"])*.001 for r in raw if r["objective"]=="lex" and r["solver"]==key}
            a.plot(n,[val[t] for t in n],color=c,ls=l,lw=1.4 if not i else 1.12,marker=m,ms=6.3 if i==5 else 4.2,
                   mfc="none" if i==5 else ("white" if i else blue),mew=.8,label=name,zorder=2 if i else 3)
        a.set(xscale="log",yscale="log",xlim=(3.5,225),ylim=(.09,142))
        a.set_xticks(n,["" if k>=128 else str(k) for k in n])
        for x,dx in ((128,-3.25),(200,2.6)):
            a.annotate(str(x),(x,.09),xytext=(dx,-5.2),ha="center",va="top",
                       textcoords="offset points",fontsize=9.0)
        a.set_yticks([.1,1,10,100],["0.1","1","10","100"])
        a.yaxis.set_minor_locator(NullLocator());a.xaxis.set_minor_locator(NullLocator())
        a.grid(axis="y")
        a.legend(loc="upper center",bbox_to_anchor=(.49,-.333),ncol=2,handlelength=1.8,columnspacing=1.2)
    p.text(194,134,"Robots",ha="center")
    p.title(1,181,"b   Mean planning time per mission (s)")
    a=p.ax(27,209,337,57)
    tab=sorted((r for r in rows("large_scale_breakdown") if r["method"]=="fapr_2s_layered" and r["stratum"]=="all"),key=lambda r:int(r["scale"]))
    total=np.array([float(r["total_s_mean"]) for r in tab])
    left=np.zeros(3)
    for var,c,tag,hatch in [("rollout",blue,"Rollout",""),("closure",teal,"Closure","////"),("frontier","#C6643D","Lease",""),
                            ("calendar",grey,"Calendar","\\\\\\\\"),("other",pale,"Other","")]:
        v=total-left if var=="other" else np.array([float(r[var+"_s_mean"]) for r in tab])
        a.barh([2,1,0],v,height=.706,left=left,color=c,hatch=hatch,edgecolor="white",lw=.36,label=tag)
        if var=="rollout":
            for k,x in enumerate(v):a.text(x/2,2-k,f"{x:.2f}",color="white",va="center",ha="center")
        left+=v
    for k,x in enumerate(total):a.text(x+.12,2-k,f"{x:.2f}",va="center")
    a.set_yticks([2,1,0],[r["scale"] for r in tab]);a.set(xlim=(0,12.6),xticks=range(0,13,2))
    strip(a)
    a.legend(loc="lower center",bbox_to_anchor=(.49,.99),ncol=5,columnspacing=1.0,handlelength=1.46)
    p.save("fig8_runtime")

if __name__=="__main__":
    clipping()
    coverage()
    paired()
    penalty()
    timing()
