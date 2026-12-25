"""One distribution per fixed fleet, another per entire mission. No shifted observations."""
from plates import *
from math import log10 as lg
W=texwidth(372);d=Board(274,W)
src=json.loads(Path('data/time.json').read_text())
fleet=[4,8,16,32,64,128,200]
methods=['marginal_greedy','pd_split_scalar','pd_split_cert','reduced_br','raw_cbc_primary','raw_cbc_lex','reduced_milp']
ticks=['Greedy','Scalar','PD-Split',r'B\&R','CBC-1','CBC-2','MILP']
obs={(k,n):(m/1000,p/1000)for k,n,count,m,p in src['frontier_us']}
d.head(.8,9,r'a\enspace One LEX frontier (ms)')
d.rule(180,6,193,6,'ink',.85);d.mark(186.5,6,1.87)
d.label(198,6,'Median','west','s')
d.rule(257,2,257,10,'ink',.7);d.rule(254,2,260,2,'ink',.9)
d.label(264,6,'95th percentile','west','s')
d.box(119,16,167,145,'light')
for j,(name,method)in enumerate(zip(ticks,methods)):
    x=29+48.2*j;wide=35.7
    c='hint'if j==2 else 'ink'
    d.label(x+wide/2,25,name,'base','bs',c)
    xy=[(lg(n),lg(obs[method,n][0]))for n in fleet]
    with d.axes(method,x,33,wide,94,(lg(4),lg(200)),(-1,2.54))as a:
        a.frame([(lg(4),''),(lg(200),'')],[(u,['0.1','1','10','100'][u+1] if j==0 else'')for u in (-1,0,1,2)],grid='y',sides='lb'if j==0 else'b',ticks=1.5,sep=3.4)
        a.label(lg(4),-1,'4','north west','s',dy=5,dx=-1.95)
        a.label(lg(200),-1,'200','north east','s',dy=5,dx=2.45)
        for (u,v),n in zip(xy,fleet):
            t=lg(obs[method,n][1])
            a.rule(u,v,u,t,c,.64,data=True)
            a.cap(u,t,1.62,c,.82,True)
        a.line(xy,c,.9)
        for u,v in xy:a.mark(u,v,1.7,c,'o',c,.45)
d.label(W/2,155,r'Fleet size (log scale)\qquad 4, 8, 16, 32, 64, 128, 200','center','s','muted')
d.rule(1,165,W-1,165,'rule',.47)
d.head(.8,180,r'b\enspace Planning per mission (s)')
d.label(W-1,180,'20 missions per fleet','base east','s','muted')
colors=['ink','gold','muted!54','wash!81!gold','white']
for j,(x,t) in enumerate(zip((50,109,179,226,295),('Rollout','Inference','Lease','Calendar','Other'))):
    d.box(x,192,x+10,198.25,colors[j],'black' if j==3 else 'ink'if j==4 else'',.72 if j==3 else .56)
    d.label(x+14,195.2,t,'west','s')
d.label(1,195.2,'Robots','west','s','muted')
with d.axes('mission',47,204,300,54,(0,12),(.5,3.5))as a:
    a.frame([0,2,4,6,8,10,12],[],grid='x')
    for i,(n,count,*v,total)in enumerate(src['mission_s']):
        y=3-i;l=0.
        for j,u in enumerate(v+[total-sum(v)]):
            assert u>0
            a.box(l,y-.303,l+u,y+.303,colors[j],'ink' if j==4 else '',.58)
            l+=u
        a.label(0,y,n,'east','',dx=-12)
        a.label(v[0]/2,y,'%.2f'%v[0],'center','s','white')
        a.label(l,y,'%.2f'%total,'west','b',dx=4,ex='inner xsep=.7bp,fill=white')
d.write()
