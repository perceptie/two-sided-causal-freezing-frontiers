"""Rebuild the five quantitative exhibits at the journal text width."""
import csv
import json
import os
from pathlib import Path
from fractions import Fraction as F
import numpy as np
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import NullLocator
from matplotlib.colors import LinearSegmentedColormap
from PIL import Image

root = Path(__file__).resolve().parents[1]
data = Path(os.environ.get("FAPR_DATA_DIR", root.parent / "data"))
out = Path(os.environ.get("FAPR_FIG_DIR", root))
master = out / "masters"
master.mkdir(parents=True, exist_ok=True)
ink, blue, red, teal, grey, pale = "#192F41","#195E8A","#A23D16","#09695E","#506172","#D4DFE6"
mpl.rcParams.update({"font.family":"sans-serif","font.sans-serif":["Arial","Liberation Sans","DejaVu Sans"],
  "font.size":8.3,"mathtext.fontset":"stixsans","text.color":ink,"axes.labelcolor":ink,
  "xtick.color":ink,"ytick.color":ink,"axes.edgecolor":grey,"axes.linewidth":.55,
  "xtick.major.size":2.2,"ytick.major.size":2.2,"xtick.major.width":.55,"ytick.major.width":.55,
  "xtick.major.pad":3,"ytick.major.pad":3,"axes.spines.top":False,"axes.spines.right":False,
  "pdf.fonttype":42,"svg.fonttype":"none","svg.hashsalt":"frontiers","lines.linewidth":1.25,
  "legend.fontsize":8,"legend.frameon":False,"axes.labelpad":3,"savefig.facecolor":"white"})
def rows(file):
    with (data/(file+".csv")).open(newline="") as fd:
        return list(csv.DictReader(fd))
def record(file):
    return json.loads((data/(file+".json")).read_text())["counts"]
def page(height):
    return plt.figure(figsize=(372/72.27,height/72.27))
def label(fig,x,y,txt):
    fig.text(x,y,txt,fontsize=9,weight="bold",va="top")
def save(fig,name):
    fig.canvas.draw()
    box=fig.bbox
    for t in fig.findobj(mpl.text.Text):
        if t.get_visible() and t.get_text().strip():
            a=t.get_window_extent()
            if a.x0 < -1 or a.y0 < -1 or a.x1 > box.width+1 or a.y1 > box.height+1:
                print("Check bounds",name,t.get_text(),a.bounds)
    fig.savefig(out/(name+".pdf"),metadata={"CreationDate":None,"Creator":"Matplotlib"})
    fig.savefig(master/(name+".svg"),metadata={"Date":None})
    svg = master/(name+".svg")
    svg.write_text("\n".join(line.rstrip() for line in svg.read_text(encoding="utf-8").splitlines())+"\n", encoding="utf-8")
    fig.savefig(out/(name+".png"),dpi=400)
    Image.open(out/(name+".png")).convert("L").save(out/(name+"_gray.png"),dpi=(400,400))
    plt.close(fig)
def strip(a):
    a.spines["left"].set_visible(False)
    a.tick_params(axis="y",length=0)
def point(a,k,x,lo,hi,c,marker="o"):
    a.errorbar(x,k,xerr=[[x-lo],[hi-x]],fmt=marker,color=c,ms=4.1,mec="white",mew=.5,
               capsize=2,elinewidth=1.05,zorder=3)

def radius():
    fig=page(176)
    label(fig,.012,.98,"a   Three-resource example")
    label(fig,.53,.98,"b   Finite positive radii")
    a=fig.add_axes([.104,.23,.36,.59])
    a.axhline(0,c=grey,lw=.65)
    a.axvline(1,c=grey,lw=.65,ls=":")
    a.plot([1,5],[-7,5],"--",color=red,label="Minimal sets only")
    a.plot([0,1,5],[-10,-7,1],color=blue,lw=1.6,label="Clipped gap")
    a.plot([10/3],[0],"o",mfc="white",mec=red,ms=4)
    a.plot([4.5],[0],"o",color=blue,ms=4)
    a.text(3.09,.65,"10/3",color=red,ha="right")
    a.text(4.58,-2.3,"9/2",color=blue,ha="center")
    a.text(1.16,-9.6,"First clip",color=grey)
    a.set(xlabel=r"Price perturbation $\epsilon$",ylabel=r"Gap $g_L(\epsilon)$",xlim=(0,5.15),ylim=(-10.5,5.7),
          xticks=list(range(6)),yticks=[-10,-5,0,5])
    a.legend(loc="upper left",bbox_to_anchor=(-.017,1.07),frameon=True,facecolor="white",edgecolor="none",framealpha=1,handlelength=1.35,handletextpad=.4)
    b=fig.add_axes([.616,.23,.365,.59])
    table=rows("stability_certificates")
    b.axvline(1,c=grey,lw=.7,ls=":")
    for flag,color,ls,title in [(True,grey,"--","Unit"),(False,blue,"-","By role")]:
        vs=[]
        for i in table:
            if (i["prices"]=="unit")!=flag or i["category"]!="positive_finite": continue
            floor=min(F(json.loads(i["weights"])[k]) for k in json.loads(i["witness"]))
            ratio=F(i["exact_root"])/floor
            assert (ratio>1)==(i["clip_crossing"]=="True")
            vs.append(float(ratio))
        vs.sort()
        b.step([.05]+vs+[9],np.r_[0,np.arange(1,len(vs)+1)/len(vs)*100,100],where="post",c=color,
               ls=ls,lw=1.25,label=f"{title} ({len(vs)})")
    b.set_xscale("log")
    b.set(xlim=(.05,8),ylim=(-2,104),yticks=[0,25,50,75,100],xlabel="Radius / first clip",
          ylabel="Cumulative share (%)")
    b.set_xticks([.1,.3,1,3,7],["0.1","0.3","1","3","7"])
    b.xaxis.set_minor_locator(NullLocator())
    b.legend(loc="lower right",bbox_to_anchor=(1.08,.02),handlelength=1.4,handletextpad=.4)
    save(fig,"fig3_price")

def coverage():
    exact,mid=record("semantics_exact"),record("semantics_mid")
    fig=page(165)
    label(fig,.012,.98,"a   Valid leases recovered")
    label(fig,.565,.98,"b   Aborts identified")
    den=exact["Exact"]["leases"]
    count=mid["audit"]["actual_aborts"]
    fig.text(.012,.825,f"{den:,} valid leases",color=grey)
    fig.text(.565,.825,f"{count} actual aborts",color=grey)
    a=fig.add_axes([.182,.22,.265,.54])
    a.set(xlim=(64,101),ylim=(-.55,5.55),xticks=[65,75,85,95],xlabel="Coverage (%)")
    a.grid(axis="x",color=pale,lw=.6)
    strip(a)
    for k,method in enumerate(["DAG","ST","JPS","JPS+root","WC_inf","WC_cap"]):
        n=exact[method]["leases"]
        c=blue if k>=4 else grey
        a.plot(100*n/den,5-k,"s" if k>=4 else "o",color=c,ms=4.6)
        a.text(103,5-k,f"{n:,}",va="center",color=c)
    a.set_yticks(range(6),["2S, cap","2S, no cap","JPS + root","JPS","ST","DAG"])
    b=fig.add_axes([.737,.24,.246,.39])
    mat=np.array([[mid[v]["doomed"] for v in row] for row in (["epoch_inf","epoch_cap"],["WC_inf","WC_cap"])])
    b.imshow(mat,cmap=LinearSegmentedColormap.from_list("starts",["#F2F6F9","#B9D9E8",blue]),vmin=0,vmax=mat.max(),aspect="auto")
    b.set_xticks([0,1],["No cap","Cap"])
    b.set_yticks([0,1],["Trigger only","Full history"])
    b.tick_params(length=0,pad=4);b.xaxis.tick_top()
    for sp in b.spines.values(): sp.set_visible(False)
    b.axvline(.5,c="white",lw=2);b.axhline(.5,c="white",lw=2)
    for (i,j),v in np.ndenumerate(mat):
        b.text(j,i,str(v),ha="center",va="center",color="white" if v>260 else ink,fontsize=10,weight="bold")
    save(fig,"fig4_evidence")

summary={(r["group"],r["method"]):r for r in rows("study_summary") if r["stratum"]=="all" and r["group"] in ("A","B")}
def mean(m):return float(summary["B",m]["makespan_mean"])
def comparisons():
    fig=page(267)
    label(fig,.012,.985,"a   Layered repair minus each reference")
    tab=[i for i in rows("primary_baseline_contrasts") if i["holm_primary_p"] and i["level"]=="seed_block" and i["metric"]=="makespan"]
    refs=["fapr_safe","old_edge","no_lease","fapr_risk","fapr_2s_safe","oracle_ref"]
    for idx,(g,x0,lim,ticks,title) in enumerate([("A",.218,(-26,16),[-20,-10,0,10],"Mild delays"),("B",.625,(-108,40),[-100,-50,0,30],"Persistent degradation")]):
        a=fig.add_axes([x0,.545,.35,.318])
        a.set(xlim=lim,ylim=(-.5,5.5),xticks=ticks)
        strip(a)
        a.set_title(title,size=8.5,pad=5)
        a.axvline(0,c=grey,lw=.7,ls="--");a.axhline(.5,c=pale,lw=.6)
        a.set_yticks(range(6),["Oracle-Ref","2S-Safe","FAPR-Risk","No-Lease","Old-Edge","Frozen Safe"] if not idx else [])
        for k,m in enumerate(refs):
            r,=[i for i in tab if i["group"]==g and i["reference"]==m]
            v,lo,hi=(float(r[z]) for z in ["mean_difference","ci95_low","ci95_high"])
            point(a,5-k,v,lo,hi,blue if k!=5 else grey,"o" if k!=5 else "D")
    fig.text(.592,.445,"Paired makespan difference (mission time units)",ha="center")
    label(fig,.012,.39,"b   Changing inference under persistent degradation")
    a=fig.add_axes([.611,.117,.366,.186])
    strip(a);a.set(xlim=(-15,4),ylim=(-.5,3.5),xticks=[-15,-10,-5,0],yticks=[])
    a.axvline(0,c=grey,ls="--",lw=.75)
    tab={(i["method"],i["reference"]):i for i in rows("paired_statistics") if i["group"]=="B" and i["stratum"]=="all" and i["level"]=="seed_block" and i["metric"]=="makespan"}
    for x,s in zip([.015,.155,.35,.464,.655],["Rollout","Policy","ST","2S","Difference (2S − ST)"]):
        fig.text(x,.317,s,weight="bold",size=8)
    for k,(st,tw) in enumerate(zip(["st_safe_fast_nopinned","st_layer_task_fast_nopinned","st_pinned_safe_fast","pinned_layered_task"],
                        ["fapr_2s_safe_nopinned","fapr_2s_layered_nopinned","fapr_2s_safe","fapr_2s_layered"])):
        reverse=(tw,st) not in tab
        r=tab[st,tw] if reverse else tab[tw,st]
        v,lo,hi=(float(r[z]) for z in ["mean_difference","ci95_low","ci95_high"])
        if reverse:v,lo,hi=-v,-hi,-lo
        assert abs(v-(mean(tw)-mean(st)))<1e-7
        for x,s in zip([.015,.155,.35,.464],["Restart" if k<2 else "Pinned","Layered" if k%2 else "Safe atomic",f"{mean(st):.2f}",f"{mean(tw):.2f}"]):
            fig.text(x,.117+.186*(3.5-k)/4,s,va="center",size=8.1)
        point(a,3-k,v,lo,hi,teal if k%2 else blue,"s" if k%2 else "o")
    save(fig,"fig5_effects")

def pricing():
    fig=page(225)
    xx=np.arange(6)
    for i,(var,title,limits,ticks,y) in enumerate([
            ("any_reject_sum","a   Transactions with a rejection per 100 missions",(-4,78),[0,20,40,60],.56),
            ("makespan_mean","b   Mean makespan",(655,782),[675,700,725,750,775],.16)]):
        a=fig.add_axes([.106,y,.87,.30 if not i else .267])
        label(fig,.012,.987 if not i else .51,title)
        a.set(ylim=limits,yticks=ticks,xlim=(-.3,5.35))
        a.set_xticks(xx,["0","5","15","40","100",r"$\infty$"])
        a.grid(axis="y",lw=.48,c=pale)
        a.axvline(4.54,ls=":",lw=.7,c=grey)
        a.set_axisbelow(True)
        for j,(mode,c,m,l) in enumerate([("atomic",red,"o","--"),("layered",blue,"s","-")]):
            v=[float(summary["B",f"fapr_2s_ev_{mode}[{k}]"][var]) for k in [0,5,15,40,100,"inf"]]
            a.plot(xx[:5],v[:5],color=c,ls=l,marker=m,ms=4,mfc=c if j else "white",label=mode.capitalize())
            a.plot(5,v[-1],marker=m,c=c,ms=6 if j==0 else 3.5,mfc=c if j else "white")
            if not i:
                for k,z in enumerate(v[:5]):
                    a.annotate(str(int(z)),(k,z),xytext=(0,5 if j else -10),textcoords="offset points",
                               ha="center",fontsize=8,c=c)
        if i:
            a.set_xlabel(r"Rejection penalty $\kappa$ (mission time units)")
            a.legend(loc="upper left",ncol=2,bbox_to_anchor=(0,1.07),frameon=True,facecolor="white",edgecolor="none",framealpha=1)
        else:
            a.tick_params(axis="x",labelbottom=False)
            a.text(4.96,46,"Zero\nrisk only",ha="center",va="center",size=8)
            a.text(5,7,"0, 0",ha="center",size=8)
    save(fig,"fig6_penalty")

def timing():
    fig=page(267)
    ss=rows("solver_benchmark")
    scales=sorted({int(i["scale"]) for i in ss})
    label(fig,.012,.99,"a   Fixed frontier, median time (ms)")
    mode=[("pd_split_cert","PD-Split, certified"),("raw_cbc_lex","CBC, two stages"),("raw_cbc_primary","CBC, primary"),("reduced_milp","Reduced MILP"),("reduced_br","Exact B&R"),("pd_split_scalar","PD-Split, scalar"),("marginal_greedy","Greedy")]
    for j,ids in enumerate([[0,1,2,3],[0,4,5,6]]):
        a=fig.add_axes([.091+.487*j,.574,.388,.293])
        for k,index in enumerate(ids):
            key,name=mode[index]
            val={int(r["scale"]):float(r["median_us"])*.001 for r in ss if r["objective"]=="lex" and r["solver"]==key}
            a.plot(scales,[val[n] for n in scales],color=[blue,grey,red,teal][k],ls=["-","--",":","-."][k],
                   lw=[1.4,1,1,1][k],marker="os^D"[k],ms=3.4,mfc="white" if k else blue,mew=.7,label=name)
        a.set(xscale="log",yscale="log",xlim=(3.4,225),ylim=(.095,140))
        a.set_xticks([4,8,16,32,64,200],["4","8","16","32","64","200"])
        a.set_yticks([.1,1,10,100],["0.1","1","10","100"])
        a.yaxis.set_minor_locator(NullLocator());a.xaxis.set_minor_locator(NullLocator())
        a.grid(axis="y",lw=.5,c=pale);a.set_axisbelow(True)
        a.legend(loc="upper left",bbox_to_anchor=(-.15,-.18),ncol=2,handlelength=1.4,columnspacing=.65,handletextpad=.32,fontsize=7.6,borderaxespad=.2)
    label(fig,.012,.401,"b   Cumulative planning time per mission, mean (s)")
    a=fig.add_axes([.091,.092,.865,.18])
    tab=sorted((r for r in rows("large_scale_breakdown") if r["method"]=="fapr_2s_layered" and r["stratum"]=="all"),key=lambda r:int(r["scale"]))
    total=np.array([float(r["total_s_mean"]) for r in tab])
    left=np.zeros(3)
    for var,c,name,hatch in [("rollout",blue,"Rollout",""),("closure","#97C7D9","Closure","///"),("frontier","#DD926A","Lease solve",""),("calendar",grey,"Calendar",""),("other",pale,"Other","")]:
        v=total-left if var=="other" else np.array([float(r[var+"_s_mean"]) for r in tab])
        a.barh([2,1,0],v,height=.68,left=left,color=c,hatch=hatch,edgecolor="white",lw=.3,label=name)
        if var=="rollout":
            for k,x in enumerate(v):a.text(x/2,2-k,f"{x:.2f}",color="white",va="center",ha="center",fontsize=8)
        left+=v
    for k,x in enumerate(total):a.text(x+.10,2-k,f"{x:.2f}",va="center",fontsize=8)
    a.set_yticks([2,1,0],[r["scale"] for r in tab]);a.set(xlim=(0,12.6),xticks=range(0,13,2))
    strip(a);a.legend(loc="upper center",bbox_to_anchor=(.49,1.47),ncol=5,fontsize=7.9,columnspacing=.8,handletextpad=.35,handlelength=1.4)
    save(fig,"fig7_timing")

if __name__=="__main__":
    radius()
    coverage()
    comparisons()
    pricing()
    timing()
