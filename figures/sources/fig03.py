"""Two inference steps at a common speed, plotted on separate local clocks."""
from plates import *
from math import dist
w=texwidth(372);d=Board(206,w)
read=lambda n:json.loads(Path('data/'+n+'.json').read_text())
case=read('case');raw=dict((i,q)for i,*q in read('floor'))
loc=case['stations']
start=raw[94][-1];until=start+raw[94][1]
f=raw[2][2];g=until+dist(loc[2],loc[3]);assert g==raw[2][3]
_,s,t=next(row for row in case['report_R0']if row[0]==6)
t_finish=t
v=case['times'][1]
z=raw[20][2];u=z+raw[20][1];b=t+dist(loc[2],loc[4])
assert u+dist(loc[2],loc[4])==66>s and b==raw[20][3]==71
d.head(.8,9,r'a\enspace Initial scan')
d.head(.8,101,r'b\enspace Pair test')
for x,mk,txt in [(119,False,'Online ST floor'),(202,True,'Revised floor')]:
    d.mark(x,6,2.35,'hint','o','hint' if mk else 'white',1.0)
    d.label(x+7,6,txt,'west','s')
d.label(w-1,9,'Mission time','base east','s')
labels=[]
def side(text,y,c='ink'):
    labels.append((y,text,c))
def bar(a,x,u,y,t,c='ink'):
    a.box(x,y-.27,u,y+.27,c)
    a.label((x+u)/2,y,t,'center','','white')
def travel(a,x,u,y,t):
    a.rule(x,y,u,y,'muted',.77,data=True)
    a.rule(u-.5,y,u,y,'muted',.85,arrow)
    a.label((x+u)/2,y,t,'south','s','muted',dx=-10 if x==t_finish else 0,dy=-1.95,ex='fill=white')
def revise(a,x,u,y):
    a.rule(x,y,u,y,'hint',1.25,data=True)
    for q in (x,u):a.mark(q,y,2.42,'hint','o','white'if q==x else'hint',1)
    a.label((x+u)/2,y,r'$+17$' if x!=f else r'$10+\sqrt{52}$','north','','hint',dy=3.7)
with d.axes('scan',96,30,258,51,(0,18),(0,2))as a:
    a.frame([0,7,10,(g,r'$17.21$')],[],grid='x',sides='t',top=True)
    side(r'Forced service',42.75);side(r'Start of task 2',68.25,'hint')
    bar(a,0,until,1.5,r'Task 94 at $S_2$')
    travel(a,until,g,1.5,r'$\sqrt{52}$ to $S_3$')
    revise(a,f,g,.5)
d.rule(1,87,w-1,87,'rule',.45)
d.label(w-1,101,r'Activation at $69$','base east','s','hint')
with d.axes('pair',96,124,258,76,(54,72),(0,3))as a:
    a.frame([54,56,61,66,(69,r'\textcolor{hint}{69}'),71],[],grid='',sides='t',top=True)
    for q in (54,56,61,66,69,71):a.rule(q,.49,q,3,'hint'if q==69 else'black!22',.57 if q==69 else .38,dash if q==69 else'')
    side(r'20 before 6',a.Y(2.5));side(r'6 before 20',a.Y(1.5));side(r'Start of task 20',a.Y(.5),'hint')
    bar(a,z,u,2.5,r'Task 20 at $S_4$','muted')
    travel(a,u,t,2.5,r'$5$ to $S_2$')
    a.rule(t,2.23,t,2.77,'hint',1.65,data=True)
    a.label(t,2.5,'$66>56$','west','','hint',dx=5,ex='fill=white,inner ysep=1bp')
    bar(a,s,t,1.5,r'Task 6 reported at $S_2$')
    travel(a,t,b,1.5,r'$5$ to $S_4$')
    revise(a,z,b,.5)
    a.label(z,.5,'Online ST','north west','s','muted',dy=6)
    a.label(b,.5,'Full pair','north east','s','hint',dy=6)
for y,text,c in labels:d.label(1,y,text,'west','',c)
d.write()
