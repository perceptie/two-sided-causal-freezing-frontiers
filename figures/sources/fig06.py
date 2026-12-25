"""Discrete seed signs and percentile intervals for pairs. Labels give upper endpoints near zero."""
from plates import *
import statistics as stats
src=json.loads(Path('data/paired.json').read_text())
w=texwidth(372);d=Board(340,w)
d.head(.8,9,r'a\enspace 2S-Layered minus reference')
d.label(w-1,9,r'Paired makespan differences (mission time)','base east','s','muted')
def ci(a,x,k,y,c,mark='o',open_=False):
    m,lo,hi=x['interval'];assert lo<=m<=hi
    a.rule(lo,y,hi,y,c,1.15,data=True)
    for u in (lo,hi):a.cap(u,y,2.49,c,.82)
    a.mark(m,y,2.24,c,mark,'white'if open_ else c,1 if open_ else .55)
    return m,lo,hi
names=['Frozen Safe','Old-Edge','No-Lease','FAPR-Risk','2S-Safe','Oracle-Ref']
for g,(k,lab,range_,ticks)in enumerate([('A','Local delays',(-26,14),[-20,-10,0,10]),('B','Persistent degradation',(-110,58),[-100,-50,0,50])]):
    yo=13+99*g
    d.label(.8,yo+10,k+r'\enspace '+lab,'base west','b')
    d.mark(125,yo+7.2,1.97,'ink','v','ink',.75)
    d.label(130,yo+7.2,'Win','west','s')
    d.mark(153,yo+7.2,1.97,'hint','^','white',.8)
    d.label(158,yo+7.2,'Loss','west','s')
    d.label(198,yo+10,'Mean and 95\\% interval','base west','s','muted')
    d.label(w-2,yo+10,r'95\% upper','base east','s','muted')
    d.label(61,yo+24,'Seed blocks','base west','s','muted')
    d.label(131,yo+24,'Wins','base','s','muted')
    data=src['references'][g*6:g*6+6]
    with d.axes(k,154,yo+29,166,69,range_,(.5,6.5))as a:
        a.frame(ticks,[],grid='x',sides='t',top=True,sep=2)
        a.rule(0,.5,0,6.5,'muted',.78)
        for i,row in enumerate(data):
            y=6-i;c='ink' if i!=5 else'hint'
            if i==5:a.rule(range_[0],1.5,range_[1],1.5,'rule',.44)
            m,lo,hi=ci(a,row,k,y,c,'s'if i==5 else'o')
            a.label(range_[1],y,'$%+.2f$'%hi,'east','s',c,dx=w-323)
    for i,row in enumerate(data):
        y=yo+34.75+11.5*i;c='ink'if i!=5 else'hint'
        d.label(1,y,names[i],'west','s',c)
        ordered=row['paired']
        z=[stats.mean(a[3]-a[4]for a in ordered[j:j+10])for j in range(0,100,10)]
        assert len(z)==10 and all(t!=0 for t in z)
        for j,v in enumerate(z):
            d.mark(63.5+j*5.72,y,1.79,'ink' if v<0 else'hint','v'if v<0 else'^',None if v<0 else'white',.78)
        d.label(131,y,str(sum(v<0 for v in z)),'center','b')
d.rule(1,216,w-1,216,'rule',.57)
d.head(.8,230,r'b\enspace 2S minus online ST in B')
d.label(w-1,230,r'Matched rollout and acceptance','base east','s','muted')
d.label(.8,245,'Rollout','base west','s','muted')
d.label(51,245,'Policy','base west','s','muted')
d.label(w-2,245,r'Mean [95\% interval]','base east','s','muted')
with d.axes('matched',107,250,149,61,(-15,2),(.5,4.5))as a:
    a.frame([-15,-10,-5,0],[],grid='',sides='t',top=True,sep=2)
    for x in (-15,-10,-5):a.rule(x,.5,x,4.5,'black!19',.35)
    # Keep a clear window in the zero line around the last row. The cap is drawn at its exact value.
    for u,v in ((.5,.73),(1.27,4.5)):a.rule(0,u,0,v,'muted',.72)
    a.rule(-15,2.5,2,2.5,'rule',.45)
    for i,row in enumerate(src['matched']):
        col='ink' if i%2 else'hint'
        y=4-i
        m,l,h=ci(a,row,'matched',y,col,'o'if i%2 else's',not i%2)
        a.label(2,y,'$%+.2f\\;[%+.2f,%+.2f]$'%(m,l,h),'east','s',col,dx=w-258)
for i in range(4):
    y=250+15.25*(i+.5)
    if i%2==0:d.label(1,y+7.625,('Restart','Pinned')[i//2],'west')
    d.label(51,y,['Safe atomic','Layered'][i%2],'west','','ink' if i%2 else'hint')
d.rule(.8,280.5,103,280.5,'rule',.45)
d.rule(1,314,w-1,314,'rule',.45)
d.label(1,327,r'Pinned / Layered upper endpoint','west','s')
lo,hi=src['matched'][-1]['interval'][1:]
assert lo<-.05<0<hi<.05
with d.axes('upper_detail',151,319,80,6,(-.05,.05),(0,1))as a:
    a.frame([(-.05,'$-0.05$'),0,(.05,'$+0.05$')],[],grid='',sides='b',sep=1.4,ticks=2)
    a.rule(0,0,0,1,'muted',.69)
    a.rule(-.05,.58,hi,.58,'ink',1.2,data=True)
    a.cap(hi,.58,2.6,'ink',1)
d.label(253,327,f'Zoom near zero ($+{hi:.2f}$)','west','s')
d.write()
