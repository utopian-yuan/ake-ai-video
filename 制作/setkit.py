"""Centimetre-scale practical props. World X goes right, Z up, cameras look along +Y."""
import bpy, math, random
from math import radians as rd, pi, sin, cos
from mathutils import Vector as V
def group(name):
    g=bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(g)
    return g
def obj(name,data,g,parent=None,at=(0,0,0),r=(0,0,0)):
    o=bpy.data.objects.new(name,data);g.objects.link(o)
    if parent:o.parent=parent
    o.location=at;o.rotation_euler=tuple(rd(a) for a in r)
    if not data:o.empty_display_size=.14
    return o
def pivot(parent,name,pos=(0,0,0),r=(0,0,0)):
    if isinstance(parent,bpy.types.Collection):return obj(name,None,parent,None,pos,r)
    return obj(name,None,parent.users_collection[0],parent,pos,r)
def rgb(code):
    return tuple(((c/255+.055)/1.055)**2.4 if c/255>.04045 else c/3294.6 for c in bytes.fromhex(code))+(1.,)
def mat(code,rough=.52,metal=0,light=0):
    if type(code)!=str:return code
    key=f'AH / {code} / {rough}-{metal}-{light}'
    m=bpy.data.materials.get(key)
    if m:return m
    m=bpy.data.materials.new(key);m.use_nodes=True
    m.diffuse_color=rgb(code);m.roughness=rough
    b=m.node_tree.nodes.get('Principled BSDF');b.inputs['Base Color'].default_value=rgb(code)
    b.inputs['Roughness'].default_value=rough;b.inputs['Metallic'].default_value=metal
    if light:
        b.inputs['Emission Color'].default_value=rgb(code);b.inputs['Emission Strength'].default_value=light
    return m
def mesh(parent,name,v,faces,ink,at=(0,0,0),r=(0,0,0),indices=None):
    data=bpy.data.meshes.new(name);data.from_pydata(v,[],faces);data.update()
    for x in (ink if type(ink)==list else [ink]):data.materials.append(mat(x))
    if indices:data.polygons.foreach_set('material_index',indices)
    return obj(name,data,parent.users_collection[0],parent,at,r)
def bevel(o,w=.03,res=3):
    if w:
        m=o.modifiers.new('磨圆','BEVEL');m.width=w;m.segments=res;m.harden_normals=True
    return o
def block(p,name,at,dims,ink,b=.025,r=(0,0,0)):
    a,y,h=[n/2 for n in dims]
    vs=[(i,j,k) for k in (-h,h) for j in (-y,y) for i in (-a,a)]
    return bevel(mesh(p,name,vs,[(0,2,3,1),(4,5,7,6),(0,1,5,4),(1,3,7,5),(3,2,6,7),(2,0,4,6)],ink,at,r),min(b,.94*min(a,y,h)))
def pipe(p,name,pts,radius,ink):
    cr=bpy.data.curves.new(name,'CURVE');cr.dimensions='3D';cr.bevel_depth=radius;cr.bevel_resolution=3;cr.resolution_u=12;cr.use_fill_caps=True
    spl=cr.splines.new('BEZIER');spl.bezier_points.add(len(pts)-1)
    for v,co in zip(spl.bezier_points,pts):
        v.co=co;v.handle_left_type='AUTO';v.handle_right_type='AUTO'
    cr.materials.append(mat(ink))
    return obj(name,cr,p.users_collection[0],p)
def paper(parent,name,width=1.45,height=1.96,curl=.15,color='F5E4BF',accent='AB7963',seed=1):
    # Printed lines and binding holes share the folded surface. No image planes.
    vs=[];fs=[];ids=[]
    def point(x,y,d):return (x*width,y*height, curl*(1.54*y*y+.52*x*y-.13*x*x+.18*y)+d)
    def rect(x0,x1,y0,y1,d,ink,nx=1,ny=1):
        k=len(vs)
        for i in range(ny+1):
            for j in range(nx+1):vs.append(point(x0+(x1-x0)*j/nx,y0+(y1-y0)*i/ny,d))
        for i in range(ny):
            for j in range(nx):
                q=k+i*(nx+1)+j
                fs.append((q,q+1,q+2+nx,q+1+nx));ids.append(ink)
    rect(-.5,.5,-.5,.5,0,0,4,10)
    rand=random.Random(seed)
    rect(-.406,-.05,.308,.385,.004,1,3)
    rect(-.404,.39,.245,.257,.005,1,3)
    for j in range(8):
        y=.15-.068*j
        rect(-.401,rand.uniform(.13,.425),y,y+.018,.004,2,3)
    rect(.23,.394,-.421,-.392,.004,1)
    o=mesh(parent,name,vs,fs,[color,accent,'A59C8A'],indices=ids)
    for f in o.data.polygons:f.use_smooth=True
    return o
