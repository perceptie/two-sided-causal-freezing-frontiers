"""The analytical breakpoint and two empirical exceedance curves."""
from plates import *
from fractions import Fraction as F
from collections import Counter
e=[list(map(F,row))for row in json.loads(Path('data/errors.json').read_text())]
assert len(e)==31 and sum(x>0 and y>0 for x,y in e)==14 and sum(x>0==y for x,y in e)==3
assert all(x>=y>=0 for x,y in e)
counts=[Counter(c for c in col if c>0)for col in zip(*e)]
assert tuple(max(row)for row in counts)==(F(19,20),F(19,35))
w=texwidth(372);d=Board(173,w)
d.head(.75,9,r'a\enspace Signed gap for $L=\{1,2\}$')
d.head(193,9,r'b\enspace Error in 31 crossings')
for x,y,v,c,ex in [(1,23,r'$\{3\}$ only','hint',dash),(85,23,r'Add $\{1,3\}$','ink',''),
                   (193,23,'Strong side only','hint',dash),(294,23,'Both sides','ink','')]:
    d.rule(x,y,x+13,y,c,1.24,ex)
    d.label(x+17,y,v,'west','s',c)
def restricted(e):return 3*e-10
def extended(e):return 2*e-9
def clipped(e):
    # Cost at the perturbation w=(max(1-e,0),max(10-e,0),1+e).
    return 1+e-max(1-e,0)-max(10-e,0)
assert all(clipped(F(i,20))==min(restricted(F(i,20)),extended(F(i,20))) for i in range(101))
assert clipped(2)==-5 and restricted(2)==-4
assert restricted(F(10,3))==extended(F(9,2))==0
d.label(5.5,88,'Cost gap','center','s',ex='rotate=90')
with d.axes('constructed',32,37,140,102,(0,5),(-10,5))as a:
    a.frame(range(6),[-10,-5,0,5],grid='')
    a.rule(0,-5,5,-5,'rule',.36)
    a.rule(1,-10,1,5,'rule',.54,dash)
    a.line([(1,clipped(1)),(5,restricted(5)),(5,clipped(5)),(1,clipped(1))],'',.5,'fill=wash',False)
    a.rule(0,0,5,0,'muted',.78)
    a.rule(1,restricted(1),5,restricted(5),'hint',1.2,dash,True)
    a.line([(x,clipped(x))for x in (0,1,5)],'ink',1.35)
    a.mark(1,-7,1.67,'ink')
    a.label(1,4.18,r'First clip ($\epsilon=1$)','north west','s','muted',dx=3.4)
    a.mark(10/3,0,2.4,'hint','o','white',1.12)
    a.label(10/3,0,'$10/3$','south east','b','hint',dx=-2.4,dy=-4.6)
    a.mark(4.5,0,2.15,'ink')
    a.label(4.5,0,'$9/2$','north','','ink',dx=2,dy=5.25)
    a.label(2.05,-1.95,r'$3\epsilon-10$','east','','hint')
    a.rule(2.13,-2.07,2.42,-2.74,'hint',.58)
    a.label(3,-7.52,r'$2\epsilon-9$','west','','ink')
    a.rule(3.27,-6.65,3.01,-3.1,'ink',.58)
d.label(102,166,r'Perturbation $\epsilon$')
with d.axes('crossings',211,37,153,102,(0,1),(0,20))as a:
    a.frame([0,.25,.5,.75,1],[0,5,10,15,20],grid='')
    for n in (5,10,15,20):a.rule(0,n,1,n,'black!15',.38)
    a.line([(float(max(counts[1])),1.06),(.54,3.05),(.53,5.23)],'ink',.51,'',False)
    for j,col in enumerate(counts):
        color='hint'if not j else'ink'
        n=sum(col.values());assert n==(17,14)[j];u=[(0,n)]
        a.label(.059,n,str(n),'south','bs',color,dy=-2.2,ex='fill=white,inner sep=.65bp')
        for t,m in sorted(col.items()):
            u.append((float(t),n));n-=m;u.append((float(t),n))
            assert n==sum(row[j]>t for row in e)
        assert n==0
        a.line(u,color,1.18 if not j else 1.38,'dash pattern=on 3.1bp off 1.6bp'if not j else'')
        a.mark(float(max(col)),0,3.5,'white','o','white',.3)
        a.mark(float(max(col)),0,2.25,color,'o','white'if not j else color,1.03)
        # Leaders identify the final step, not an observation or a new percentile.
        a.label(float(max(col)),3.6 if not j else 6.22,('$19/20$','$19/35$')[j],'east'if not j else'center','','hint'if not j else'ink',dx=-5 if not j else -2,ex='fill=white,inner sep=.5bp')
        if j==0:a.rule(float(max(col)),1.06,float(max(col)),3.6,color,.55)
    # The two staircases coincide at two exceedances; allow both strokes to be seen.
    a.rule(17/40,2,13/25,2,'wash',.93,'dash pattern=on 2.45bp off 2.1bp')
    a.rule(17/40,2,13/25,2,'hint',.54,'dash pattern=on 2.45bp off 2.1bp')
    a.label(.99,18.5,r'Cases above $u$','north east','s','muted')
d.label(287.5,166,r'Underestimate threshold $u$')
d.write()
