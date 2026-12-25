"""Print mask for RGBA Cycles assets. No flattening or substitution for type.
A PDF clipping path follows the half-coverage contour of the Cycles alpha.
The RGB image inside it is the original straight colour, at 1:1 resolution.
The unprinted exterior is fully transparent. No soft mask or page blend group.
This avoids recompositing the unrelated panels in transparency-aware viewers.
"""
from pathlib import Path
import zlib
def shapes(a):
    import numpy as np
    # Index each interpolated edge crossing by the two adjacent pixel centres.
    inside=a>=128
    assert not any(z.any() for z in (inside[0],inside[-1],inside[:,0],inside[:,-1]))
    h,w=a.shape
    vertices={}
    segs={}
    def mark(x,y,side):
        # side is -1 on a left-to-right edge, +1 on a top-to-bottom edge.
        ei=2*(y*w+x)+int(side>0)
        x1=x+(side<0);y1=y+(side>0)
        f=(127.5-float(a[y,x]))/(float(a[y1,x1])-float(a[y,x]))
        vertices[ei]=(x+.5+(side<0)*f,h-.5-y-(side>0)*f)
        return ei
    def join(i,j):
        segs.setdefault(i,[]).append(j)
        segs.setdefault(j,[]).append(i)
    cells=(inside[1:,1:]!=inside[:-1,:-1])|(inside[:-1,1:]!=inside[:-1,:-1])|(inside[1:,:-1]!=inside[:-1,:-1])
    for y,x in zip(*np.where(cells)):
        x,y=int(x),int(y)
        lt,rt,rb,lb=inside[y,x],inside[y,x+1],inside[y+1,x+1],inside[y+1,x]
        edges=[]
        if lt!=rt:edges.append(mark(x,y,-1))
        if rt!=rb:edges.append(mark(x+1,y,1))
        if lb!=rb:edges.append(mark(x,y+1,-1))
        if lt!=lb:edges.append(mark(x,y,1))
        if len(edges)==4:
            # Two disconnected corners. Continue around each occupied point.
            if lt:edges=edges[1:]+edges[:1]
            join(edges[2],edges[3])
        else:assert len(edges)==2
        join(edges[0],edges[1])
    assert all(len(v)==2 for v in segs.values())
    rings=[]
    for i in sorted(vertices):
        if i not in segs:continue
        start=i;last=None;pts=[]
        while True:
            pts.append(vertices[i])
            L,R=segs.pop(i)
            last,i=i,(L if L!=last else R)
            if i==start:break
        assert len(pts)>2
        rings.append(pts)
    assert not segs
    return rings
def write_cutout(png,pdf):
    from PIL import Image
    import numpy as np
    img=Image.open(png)
    assert img.mode=='RGBA'
    w,h=img.size
    alpha=np.asarray(img.getchannel('A'))
    rings=shapes(alpha)
    assert rings
    paths=[]
    for pts in rings:
        path=['%.3f %.3f m'%pts[0]]
        path.extend('%.3f %.3f l'%p for p in pts[1:])
        path.append('h')
        paths.append('\n'.join(path))
    # The even-odd rule preserves openings inside the hardware geometry.
    ops=('q\n'+'\n'.join(paths)+f'\nW* n\n{w} 0 0 {h} 0 0 cm /Im0 Do\nQ\n').encode()
    def stream(b,attrs=''):
        data=zlib.compress(b,9)
        return (f'<< {attrs} /Filter /FlateDecode /Length {len(data)} >>\nstream\n').encode()+data+b'\nendstream'
    box=f'0 0 {w} {h}'
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        f'<< /Type /Page /Parent 2 0 R /MediaBox [{box}] /Contents 4 0 R /Resources << /XObject << /Im0 5 0 R >> >> >>'.encode(),
        stream(ops),
        stream(img.convert('RGB').tobytes(),f'/Type /XObject /Subtype /Image /Width {w} /Height {h} /BitsPerComponent 8 /ColorSpace /DeviceRGB /Interpolate false')]
    result=bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets=[0]
    for i,content in enumerate(objects,1):
        offsets.append(len(result))
        result.extend(f'{i} 0 obj\n'.encode()+content+b'\nendobj\n')
    xr=len(result)
    result.extend(b'xref\n0 6\n0000000000 65535 f \n')
    for of in offsets[1:]:result.extend(f'{of:010d} 00000 n \n'.encode())
    result.extend(f'trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n{xr}\n%%EOF\n'.encode())
    Path(pdf).write_bytes(result)
    return {'rings':len(rings),'crossings':sum(map(len,rings)), 'RGBA':[w,h], 'bounds':list(img.getchannel('A').getbbox())}
if __name__=='__main__':
    import sys
    for arg in sys.argv[1:]:
        file=Path(arg)
        print(file.stem,write_cutout(file,file.with_suffix('.pdf')))

