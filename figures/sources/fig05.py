"""Count omissions at two distinct levels; the second, independent replay uses its own denominators."""
from plates import *
data=json.loads(Path('data/history.json').read_text())
cert=data['certificates'][:-1];tot=data['certificates'][-1][1]
assert (tot,data['snapshots'],data['aborts'])==(4459,1024,554)
W=texwidth(372);d=Board(244,W)
d.head(.7,9,r'a\enspace Missing certificates')
cols=[(83,113),(239,104)]
titles=[r'Pairs out of 4,459',r'Instances out of 1,024']
for x,t in zip([83,239],titles):d.label(x,25,t,'base west','b')
d.label(.8,25,'Test','base west','s','muted')
d.box(.9,72.45,W-1,85.6,'light')
labels=['DAG','Full pair (ST)','Pair + JPS','+ initial scan','2S, no cap','2S, cap']
for i,t in enumerate(labels):
    d.label(.8,37+i*14,t,'west','b'if i==3 else'','hint'if i==3 else'ink')
for j,(x,width)in enumerate(cols):
    with d.axes(('pairs','instances')[j],x,30,width,84,(0,(1500,700)[j]),(0,6))as a:
        a.frame([0,500,(1000,'1,000'),(1500,'1,500')] if j==0 else [0,200,400,600],[],grid='x',hair='black!23')
        for i,(k,n,g)in enumerate(cert):
            value=(tot-n,g)[j];y=5.5-i;c='hint'if i==3 else'ink'
            a.box(0,y-.22,value,y+.22,c if j==0 else'wash' if i==3 else 'white',c,.82)
            a.label(value,y,f'{value:,}','west','s',c,dx=4,ex='fill='+('light'if i==3 else'white')+',inner xsep=1bp')
d.rule(.8,134,W-1,134,'rule',.5)
d.head(.7,148,r'b\enspace History replay')
for x,t,c in [(213,'Short','white'),(287,'Full','ink')]:
    d.mark(x,145,2.45,'ink','o',c,1)
    d.label(x+7,145,t,'west')
d.rule(251,145,274,145,'ink',.83,arrow)
for x,t in [(50,'Minimum lease sizes'),(214,'Failures detected')]:
    d.label(x,164,t,'base west','b')
d.label(50,176,'Sum across 1,024 mid-mission snapshots','base west','s','muted')
d.label(214,176,'Count out of 554 failures (512 missions)','base west','s','muted')
for j,(x,R)in enumerate([(51,(1700,2050)),(215,(0,350))]):
    with d.axes(('locks','doomed')[j],x,179,133,50,R,(0,2))as a:
        scale=[(t,f'{t:,}') for t in (1700,1850,2000)] if j==0 else [0,150,300]
        a.frame(scale,[],grid='',sides='b',sep=2.1)
        for i in range(2):
            start,end=[r[j+1]for r in data['replay'][2*i:2*i+2]]
            y=1.68-i
            assert (end>start)==bool(j)
            a.rule(R[0],y,R[1],y,'rule',.43)
            a.rule(start,y,end,y,'ink',1.07,data=True)
            a.rule(start,y,end+(17 if j==0 else-17),y,'ink',.82,arrow)
            for v,bg in ((start,'white'),(end,'ink')):
                a.mark(v,y,2.45,'ink','o',bg,1)
                a.label(v,y,f'{v:,}','north','b'if v==end else's','ink',dy=5.0)
for i,t in enumerate(('No cap','Cap')):d.label(.9,187+25*i,t,'west')
d.write()
