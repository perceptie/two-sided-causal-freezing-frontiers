"""Penalty experiment. Aligned categorical rows, distinct denominators. No interpolation to infinity."""
from plates import *
from statistics import mean
rec=json.loads(Path('data/penalty.json').read_text())
cost=(0,5,15,40,100,'inf')
def reduce(t):
    name,k,z=t
    assert len(z)==100 and all(0<=i<=j for *_,i,j,_v in z)
    return [sum(i[-3] for i in z),sum(i[-3]>0 for i in z),mean(i[-1] for i in z)]
vals=[list(map(reduce,rec[i:i+6]))for i in(0,6)]
w=texwidth(372);d=Board(211,w)
d.head(1,9,r'a\enspace Rejection counts')
d.head(249,9,r'b\enspace Mean makespan')
for x,c,m,t in [(36,'hint','s','Atomic'),(109,'ink','o','Layered')]:
    d.mark(x,24,2.37,c,m,'white' if m=='s'else c,.96 if m=='s'else .6)
    d.label(x+7,24,t,'west','',c)
d.label(w-1,24,'100 missions per setting','east','s','muted')
d.label(1,44,r'$\kappa$','base west','b')
d.label(71,44,'Transactions','base','b')
d.label(175.5,44,'Missions','base','b')
d.label(306,44,'Time units','base','b')
d.box(.7,162,w-.7,187,'light')
for i,v in enumerate(cost):d.label(18,64+22*i,r'$\infty$'if i==5 else str(v),'east')
d.rule(220,35,220,205,'rule',.45)
for j,(x,wide,lo,hi,xt)in enumerate(((32,77,0,70,[0,20,40,60]),(137,77,0,70,[0,20,40,60]),(250,114,660,775,[675,705,735,765]))):
    with d.axes(('transactions','missions','makespan')[j],x,53,wide,132,(lo,hi),(-.5,5.5))as a:
        a.frame(xt,[],grid='x',sides='b',hair='black!21')
        for i,v in enumerate(cost):
            y=5-i;p,q=(z[i][j]for z in vals)
            if p!=q:a.rule(p,y,q,y,'muted',.82,data=True)
            for k,(value,m,c)in enumerate(((p,'s','hint'),(q,'o','ink'))):
                r=3.04 if i==5 and k==0 else (1.78 if i==5 else 2.36)
                a.mark(value,y,r,c,m,'white'if not k else c,.94 if not k else .54)
            if i==5 and j<2:a.label(p,y,'0','west','s','ink',dx=6)
            elif j<2:
                a.label(p,y,str(p),'east','s','hint',dx=-5,ex='fill=white,inner xsep=.8bp')
                a.label(q,y,str(q),'west','s','ink',dx=5,ex='fill=white,inner xsep=.8bp')
            elif i in (0,2,4,5):
                for k,z in enumerate([p,q]):
                    dx= -7 if i==5 else (5 if k==0 else -5)
                    a.label(z,y,f'{z:.2f}','east'if dx<0 else'west','s','ink'if k else'hint',dx=dx,dy=(4.9 if k==0 else-4.9)if i==5 else 0,ex='fill='+('light'if i==5 else 'white')+',inner xsep=.8bp')
d.write()
