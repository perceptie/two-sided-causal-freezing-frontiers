"""Overlay. 1 distance unit = 28 bp. Only the local station anchors are PBR.
The reach field is mixed analytically over paper before painting. Each layer
specifies absolute opacity on white. No transparency group touches the other panels.
"""
FILES=['S1','S2','S4','unit']
def pt(x,y):
    return f'({x:.5f},{y:.5f})'

def generate(frames,wd):
    w1,w2=22,17.8
    def place(what,x,y,w):
        u,v=frames[what]['normalized']['axis']
        return r'\node[anchor=north west] at '+pt(x-w*u,y-w*v)+r'{\pdfximage width '+str(w)+'bp {'+what+r'.pdf}\pdfrefximage\pdflastximage};'+'\n'
    def cone(R,tone,alpha):
        return r'\path[draw=none,fill=%s!%.4f!white] (111,43)--(%.6f,43) arc[start angle=180,end angle=300,radius=%.6fbp]--cycle;'%(tone,alpha*100,111-R,R)+'\n'
    def arc(R,color,weight):
        return r'\draw[draw=%s,line width=%sbp] (%.6f,43) arc[start angle=180,end angle=300,radius=%.6fbp];'%(color,weight,111-R,R)+'\n'
    a=''.join(cone(r,'rule',.102+.34*((84-r)/84)**1.75) for r in range(84,0,-1))
    for radius in [28,56]:a+=arc(radius,'rule',.42)
    a+=arc(84,'muted,dash pattern=on 2.9bp off 1.95bp',.8)
    a+=r"""\draw[draw=muted,line width=.51bp] (111,43)--(27,43)--(27,155);
\draw[draw=muted,line width=.48bp] (13,43)--(13,155) (10.2,43)--(15.8,43) (10.2,155)--(15.8,155);
\node[font=\subfont,text=muted] at (5,99) {4};
"""
    a+=r"""\draw[draw=muted,line width=.48bp] (27,18.4)--(111,18.4) (27,15.9)--(27,20.9) (111,15.9)--(111,20.9);
\node[font=\subfont,text=ink,fill=white,inner xsep=2.6bp] at (69,18.4) {3};
\node[font=\subfont,text=ink] at (61.3,93.2) {5};
"""
    a+=r"""\draw[draw=ink,line width=1.52bp,preaction={draw=white,line width=2.68bp,solid}] (111,43)--(60.6,110.2);
\draw[draw=gold,line width=2.14bp] (60.6,110.2)--(27,155);
\path[draw=hint,line width=.9bp,fill=white] (60.6,110.2) circle[radius=2.3bp];
\node[anchor=west,font=\labfont\bfseries,text=ink] at (89.3,83.9) {$3$ by $69$};
\path[draw=muted,line width=.46bp] (62.9,110.1)--(83,107)--(89,107);
\node[anchor=west,font=\subfont,text=muted] at (92,107) {Reach limit};
\node[anchor=west,font=\labfont\bfseries,text=hint] at (57,135.8) {$2$ more};
\draw[draw=hint,line width=.54bp] (45,131)--(54,135);
"""
    for sid,(x,y),task in [(1,(27,43),13),(2,(111,43),6),(4,(27,155),20)]:
        co='hint' if sid==4 else 'ink'
        a+=place('S'+str(sid),x,y,w1)
        a+=r'\path[draw=%s,line width=.67bp,fill=%s] '%(co,co if sid!=1 else 'white')+pt(x,y)+r' ++(-2.09,-2.09) rectangle ++(4.18,4.18);'+'\n'
        a+=r'\node[font=\labfont\bfseries,text='+co+'] at '+pt(x,y-14.35 if sid!=4 else y+14.9)+r' {$S_{'+str(sid)+r'}$\enspace Task '+str(task)+'};\n'
    for rid,x in [(0,133),(7,150.3)]:
        a+=place('unit',x,42.1,w2)
        a+=r'\node[font=\labfont] at '+pt(x,54.3)+' {$r_'+str(rid)+'$};\n'
    a+=r"""\draw[draw=rule,line width=.5bp] (121,43)--(124.4,43);"""+"\n"
    (wd/'reach.tex').write_text(a,encoding='utf-8')
