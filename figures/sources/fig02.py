"""The non-monotone installation example, not a measured mission (main, sec. 2)."""
from plates import *
w=texwidth(372)
d=Board(171,w)
locks=[set(),{'t'},{'r','q','s','t'}]
tasks={'X':('r','s',3,4),'Y':('q','t',20,None),'Z':('r','t',2,10)}
def run(lock):
    # Stop at validation. A veto and a busy resource are different causes.
    busy=set();veto=[];jobs=[]
    for j in ('Z','X','Y'):
        a,b,start,length=tasks[j]
        if start>6:continue
        if lock & {a,b}:veto.append((j,start));continue
        if not busy & {a,b}:
            assert start+length>6
            jobs.append((j,start,start+length));busy.update((a,b))
    return veto,jobs,'X' not in [v[0] for v in jobs]
assert [run(l)[2]for l in locks]==[True,False,True]
d.head(.9,9,r'a\enspace Resources')
d.head(104,9,r'b\enspace Service on robot $r$')
d.label(339,19,'Edited tasks','center','bs')
d.label(339,30,'pending at 6','center','bs')
d.label(18,31,'Robot','center','s','muted')
d.label(77,31,'Station','center','s','muted')
for y,n,c in [(56,'X','ink'),(116,'Y','ink')]:
    d.rule(18,y,77,y,c,1.25)
    d.label(47.5,y-8,'$'+n+'$','center','b',c)
d.rule(18,56,77,116,'hint',1.28)
d.label(38.5,92,'$Z$','center','b','hint')
for x,y,n in [(18,56,'r'),(18,116,'q'),(77,56,'s'),(77,116,'t')]:
    d.mark(x,y,8.4,'ink','o'if x==18 else's','white',.85)
    d.label(x,y-.4,'$'+n+'$')
d.rule(97,18,97,144,'rule',.52)
d.label(47,142,r'$Y$ released at 20','center','s','muted')
d.label(104,31,'Lease','west','s','muted')
with d.axes('service',161,41,153,99,(1,12),(0,3))as a:
    a.box(1,0,6,3,'light',data=False)
    a.frame([1,2,3,6,(7,''),12],[],grid='',sides='b')
    a.label(7,1.5,'7','south west','s','ink',dx=2,dy=-2.4,ex='fill=white,inner sep=.6bp')
    for u in (2,3,7,12):a.rule(u,.1,u,3,'black!18',.38)
    for i,l in enumerate(locks):
        y=2.5-i
        veto,jobs,ok=run(l)
        a.label(1,y,[r'$\varnothing$',r'$\{t\}$',r'$\{q,r,s,t\}$'][i],'west',dx=-56)
        a.rule(1,y,12,y,'rule',.42)
        for j,x,u in jobs:
            c='hint' if j=='Z'else'ink'
            a.box(x,y-.195,u,y+.195,c)
            a.label((8+u)/2-1.35 if j=='Z' else 4.5,y,'$'+j+'$','center','b','white')
        for j,x in veto:
            a.rule(x,y-.165,x,y+.165,'hint',1.85,data=True)
            a.label(x,y,'$'+j+'$','south','s','hint',dy=-8.45)
        a.label(12,y,r'$X,\,Y$'if ok else r'$Y$','center','b','ink'if ok else'hint',dx=25)
    for u,v in [(1,3),(6,3)]:
        a.rule(u,0,u,v,'muted',.67,dash)
        a.label(u,v,'Activate'if u==1 else'Validate','south','s','muted',dy=-6)
    a.rule(6,2.305,6,2.695,'white',.85,dash)
    a.rule(6,1.305,6,1.695,'white',.85,dash)
d.label(311,165.2,'Time','east','s')
d.rule(5,161.5,5,168,'hint',1.85)
d.label(12,165,'Start vetoed','west','s')
d.box(104,161.7,115,168,'light','rule',.44)
d.label(120,165,'Lease window','west','s')
d.write()
