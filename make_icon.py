"""Draw the Windows application badge from its vector paths."""
from PIL import Image, ImageDraw
from pathlib import Path
img=Image.new('RGBA',(800,800))
pen=ImageDraw.Draw(img)
pen.rounded_rectangle((0,0,799,799),radius=225,fill='#11634e')
def curve(a,b,c):
    def q(x,y,z,t): return (1-t)**2*x+2*(1-t)*t*y+t*t*z
    return [tuple(20*q(a[i],b[i],c[i],k/60) for i in (0,1)) for k in range(61)]
pen.polygon(curve((11,26),(6,9),(31,8))+curve((31,8),(32,29),(16,30)),fill='#b9ef9a')
def check(a,b,color):
    pen.line((a,b),fill=color,width=72)
    for x,y in [a,b]:pen.ellipse((x-36,y-36,x+36,y+36),fill=color)
check((190,400),(320,520),'#11634e')
check((320,520),(540,280),'#11634e')
check((180,390),(300,500),'#ffffff')
img.save(Path(__file__).with_name('moss.ico'),sizes=[(s,s) for s in [16,20,24,32,40,48,64,96,128,256]])