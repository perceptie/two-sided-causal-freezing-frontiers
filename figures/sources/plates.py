"""TeX compositing for small-format figures. Distances outside plots are printing points.
In Axes, coordinates of curves, marks, axes and ticks stay in data units up to PGFPlots.
Axes with a logarithmic scale use the explicit log of the records to keep TeX in range.
"""
from pathlib import Path
from contextlib import contextmanager
from math import isfinite
import json
def texwidth(points,scale=1):
    """Width in big points. TeX stores fractional scale factors at 16-bit resolution."""
    return points*round(scale*65536)/65536/1.00375
def num(x):
    if isinstance(x,str):return x
    assert isfinite(x)
    return f"{float(x):.8f}".rstrip("0").rstrip(".") or "0"
def coord(x,y):return '('+num(x)+','+num(y)+')'
def opt(*items):return ','.join(k for k in items if k)
def shift(dx,dy):
    return '' if dx==dy==0 else '[shift={('+num(dx)+'bp,'+num(-dy)+'bp)}]'
def textopt(anchor,font,color,extra):
    if color=='muted':color='ink'
    return opt('anchor='+anchor,('font=\\'+{'s':'subfont','h':'headfont','b':r'labfont\bfseries','bs':r'subfont\bfseries'}.get(font,font))if font else '','text='+color if color else '',extra)
def plotpt(p):
    return '(axis cs:'+num(p[0])+','+num(p[1])+')'
def trace(P):
    return '--'.join(coord(*p)for p in P)
def style(c,w,extra=''):
    return opt('draw='+c if c else 'draw=none','line width='+num(w)+'bp' if w else '',extra)
arrow='-{Stealth[length=3.6bp,width=3.1bp]}'
both='{Stealth[length=3.6bp,width=3bp]}-{Stealth[length=3.6bp,width=3bp]}'
dash='dash pattern=on 2.8bp off 2bp'
dot='dash pattern=on .65bp off 1.8bp'
halo='preaction={draw=white,line width=2.5bp,solid}'
def shape(p,r,m):
    if m=='o':return p+' circle[radius='+num(r)+'bp]'
    if m=='x':return p+f' ++(-{r}bp,-{r}bp) -- ++({2*r}bp,{2*r}bp) '+p+f' ++(-{r}bp,{r}bp) -- ++({2*r}bp,-{2*r}bp)'
    vertices={'s':[(-1,-1),(1,-1),(1,1),(-1,1)],'d':[(-1,0),(0,1),(1,0),(0,-1)],
              '^':[(-1,-.78),(0,1.08),(1,-.78)],'v':[(-1,.78),(0,-1.08),(1,.78)]}[m]
    steps=[vertices[0]]+[(x-u,y-v)for (x,y),(u,v) in zip(vertices[1:],vertices)]
    return p+' '+' -- '.join('++('+num(x*r)+'bp,'+num(y*r)+'bp)' for x,y in steps)+' -- cycle'
class Board:
    def __init__(self,h,w=406.475):
        self.lines=[r'\board{'+num(h)+'}'];self.h=h;self.w=w;self.marks=[];self.tables={}
    def put(self,t):self.lines.append(t)
    def write(self):
        Path('drawing.tex').write_text('\n'.join(self.lines+[r'\finishboard','']))
        Path('positions.json').write_text(json.dumps({'w':self.w,'h':self.h,'marks':self.marks,'axes':self.tables},indent=1,ensure_ascii=False)+'\n')
    def label(self,x,y,t,a='center',font='',c='ink',ex=''):
        self.put('\\node['+textopt(a,font,c,ex)+'] at '+coord(x,y)+' {'+str(t)+'};')
    def head(self,x,y,t,where='base west'):
        label,sep,title=t.partition(r'\enspace')
        assert sep and label in ('a','b','c')
        self.label(x,y,r'\textbf{'+label+'}'+sep+title,where,'h')
    def line(self,pts,c='ink',w=.55,ex=''):
        self.put(r'\path['+style(c,w,ex)+'] '+trace(pts)+';')
    def rule(self,x,y,u,v,c='ink',w=.55,ex=''):
        self.line([(x,y),(u,v)],c,w,ex)
    def box(self,x,y,u,v,fill,col='',lw=.5,ex=''):
        self.put(r'\path['+opt(style(col,lw),('fill='+fill if fill else ''),ex)+'] '+coord(x,y)+' rectangle '+coord(u,v)+';')
    def poly(self,pts,fill,c='ink',w=.55,ex=''):
        self.line(pts,c,w,opt('fill='+fill if fill else '',ex)) if tuple(pts[-1])==tuple(pts[0]) else self.put(r'\path['+opt(style(c,w),('fill='+fill if fill else ''),ex)+'] '+trace(pts)+'--cycle;')
    def mark(self,x,y,r=2,c='ink',m='o',fill=None,lw=.65,ex=''):
        bg=(fill if fill is not None else c) if m!='x' else 'none'
        self.put(r'\path['+opt(style(c,lw),'fill='+bg,ex)+'] '+shape(coord(x,y),r,m)+';')
        self.marks.append([float(x),float(y),r,m])
    @contextmanager
    def axes(self,name,x,y,w,h,xb,yb):
        """x and y are the upper left of the axes in bp. xb and yb are the lower and upper limits."""
        a=Axes(self,name,x,y,w,h,xb,yb)
        yield a
        a.finish()
    def image(self,x,y,w,f):
        self.put(r'\node[anchor=north west] at '+coord(x,y)+r' {\layimage{'+num(w)+'}{'+f+'}};')
    def brace(self,x,u,y,t,offset=-7,c='ink',f=''):
        self.rule(x,y,u,y,c,.46)
        for q in (x,u):self.rule(q,y-2,q,y+2,c,.54)
        self.label((x+u)/2,y+offset,t,'center',f,c)
class Axes:
    def __init__(self,d,name,x,y,w,h,xb,yb):
        assert name not in d.tables and xb[1]>xb[0] and yb[1]>yb[0]
        self.d=d;self.name=name;self.xb=xb;self.yb=yb
        self.X=lambda a:x+w*(a-xb[0])/(xb[1]-xb[0])
        self.Y=lambda b:y+h-h*(b-yb[0])/(yb[1]-yb[0])
        self.lines=[];self.coords=[]
        self.d.tables[name]=dict(rect_bp=[x,y,w,h],x=xb,y=yb,points=self.coords)
        opts=dict(width=num(w)+'bp',height=num(h)+'bp',at='{('+num(x)+'bp,-'+num(y+h)+'bp)}',
                  xmin=num(xb[0]),xmax=num(xb[1]),ymin=num(yb[0]),ymax=num(yb[1]))
        d.put('% '+name+'\n'+r'\begin{axis}[hide axis,scale only axis,anchor=south west,clip=false,disabledatascaling=false,enlargelimits=false,'+
              ','.join(k+'='+v for k,v in opts.items())+']')
    def put(self,t):self.lines.append(t)
    def finish(self):
        self.d.put(r'\pgfplotsextra{'+'\n'+'\n'.join(self.lines)+'\n}\n'+r'\end{axis}')
    def line(self,P,c='ink',w=.6,ex='',data=True):
        self.put(r'\path['+style(c,w,ex)+'] '+'--'.join(map(plotpt,P))+';')
        if data:self.coords.append(['line',P])
    def rule(self,x,y,u,v,c='ink',w=.6,ex='',data=False):
        self.line([(x,y),(u,v)],c,w,ex,data)
    def box(self,x,y,u,v,fill,col='',lw=.5,ex='',data=True):
        self.put(r'\path['+opt(style(col,lw),'fill='+fill if fill else '',ex)+'] '+plotpt((x,y))+' rectangle '+plotpt((u,v))+';')
        if data:self.coords.append(['rect',[(x,y),(u,v)]])
    def mark(self,x,y,r=2,c='ink',m='o',fill=None,lw=.65,ex=''):
        bg=(fill if fill is not None else c) if m!='x' else 'none'
        self.put(r'\path['+opt(style(c,lw),'fill='+bg,ex)+'] '+shape(plotpt((x,y)),r,m)+';')
        self.coords.append(['mark',[(x,y)]])
        self.d.marks.append([self.X(x),self.Y(y),r,m])
    def label(self,x,y,t,a='center',font='',c='ink',dx=0,dy=0,ex=''):
        self.put('\\node['+textopt(a,font,c,ex)+'] at ('+shift(dx,dy)+'axis cs:'+num(x)+','+num(y)+') {'+str(t)+'};')
    def cap(self,x,y,length=2,c='ink',w=.52,horizontal=False):
        u=length if horizontal else 0;v=length-u
        self.put(r'\path['+style(c,w)+'] '+plotpt((x,y))+' ++('+num(-u)+'bp,'+num(-v)+'bp)--++('+num(2*u)+'bp,'+num(2*v)+'bp);')
        self.coords.append(['cap',[(x,y)]])
        self.d.tables[self.name].setdefault('cap_offsets_bp',[]).append([u,v])
    def frame(self,xt=(),yt=(),grid='y',sides='lb',axiscol='ink',hair='black!19',ticks=2.2,sep=3.2,top=False):
        x,X=self.xb;y,Y=self.yb
        for side,A,B in [('l',(x,y),(x,Y)),('r',(X,y),(X,Y)),('b',(x,y),(X,y)),('t',(x,Y),(X,Y))]:
            if side in sides:self.line([A,B],axiscol,.54,data=False)
        for entries,isx in [(xt,True),(yt,False)]:
            for item in entries:
                q,s=item if isinstance(item,(tuple,list)) else (item,'$'+num(item)+'$')
                if isx:
                    if 'x'in grid and (q!=x or 'l'not in sides)and(q!=X or'r'not in sides):self.rule(q,y,q,Y,hair,.35)
                    if ticks:self.put(r'\draw['+axiscol+',line width=.47bp] '+plotpt((q,Y if top else y))+'--++(0bp,'+num(ticks if top else -ticks)+'bp);')
                    if s!='':self.label(q,Y if top else y,s,'south' if top else 'north','s',axiscol,dy=-(sep+ticks)if top else sep+ticks)
                else:
                    if 'y'in grid and (q!=y or 'b'not in sides)and(q!=Y or't'not in sides):self.rule(x,q,X,q,hair,.35)
                    if ticks:self.put(r'\draw['+axiscol+',line width=.47bp] '+plotpt((x,q))+'--++('+num(-ticks)+'bp,0bp);')
                    if s!='':self.label(x,q,s,'east','s',axiscol,dx=-sep-ticks)

