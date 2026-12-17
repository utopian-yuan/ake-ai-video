"""Rebuild the approved flip mechanism with episode-specific keycaps and four digits.
Out of tree original and reference poses remain untouched.
"""
import json
import bpy, math, sys
from pathlib import Path
from mathutils import Vector as V
from math import pi,cos,sin,radians
out=Path(sys.argv[sys.argv.index('--')+1]).resolve()
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
params=json.loads((out/'输入.json').read_text())
figures=params['value'].replace(':','')
from setkit import pivot,group,mat,block,pipe,rgb,mesh,bevel
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.render.engine='CYCLES'
scene.cycles.samples=16
scene.cycles.max_bounces=5
scene.cycles.use_denoising=True
scene.cycles.seed=23
scene.render.resolution_x=1920;scene.render.resolution_y=1080
scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG'
scene.render.image_settings.color_mode='RGB'
scene.view_settings.view_transform='AgX'
scene.view_settings.look='AgX - Medium High Contrast'
scene.view_settings.exposure=.19
scene.world=bpy.data.worlds.new("北向天光");scene.world.use_nodes=True
scene.world.node_tree.nodes['Background'].inputs[0].default_value=(.88,.95,1,1)
scene.world.node_tree.nodes['Background'].inputs[1].default_value=.39
g=group('翻页道具');root=pivot(g,'可操作的收报机')
def enamel(name,c,rough=.31,scale=82,w=.12):
    m=mat(c,rough);m.name=name
    t=m.node_tree;n=t.nodes.get('Principled BSDF')
    a=t.nodes.new('ShaderNodeTexCoord');noise=t.nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value=scale
    t.links.new(a.outputs['Object'],noise.inputs[0])
    bump=t.nodes.new('ShaderNodeBump');bump.inputs['Strength'].default_value=w;bump.inputs['Distance'].default_value=.006
    t.links.new(noise.outputs[0],bump.inputs['Height']);t.links.new(bump.outputs[0],n.inputs['Normal'])
    n.inputs['Coat Weight'].default_value=.12
    return m
shell=enamel('暖瓷 ABS','FFF1CE',.37)
azure=enamel('鸭蛋青','1BA8AA',.26)
blue=enamel('靛蓝按键','154884')
coral=enamel('橘色胶木','F44613',.29)
tan=mat('CAAD7D',.42)
brass=mat('EDB464',.26,.66)
chrome=mat('C6DAE0',.21,.9)
wh=mat('FFFFEF',.33,0,.32);ink=mat('112744',.47)
micro=mat('293D52',.36)
def solid(name,at,sz,m,edge=.05,p=root):
    ob=block(p,name,at,sz,m,edge)
    if edge:ob.modifiers[0].segments=8
    return ob
def plate(name,at,w,d,h,r,m,edge=.025,p=root):
    # XY face with continuous rounded corners, separate small rim.
    contour=[(sx*(w/2-r)+r*cos((i+j/12)*pi/2),sy*(d/2-r)+r*sin((i+j/12)*pi/2)) for i,(sx,sy) in enumerate([(1,1),(-1,1),(-1,-1),(1,-1)]) for j in range(13)]
    n=len(contour);vs=[(a,b,z) for z in [-h/2,h/2] for a,b in contour]
    fs=[tuple(range(n-1,-1,-1)),tuple(range(n,2*n))]+[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
    o=mesh(p,name,vs,fs,m,at)
    bevel(o,edge,5)
    return o
def cyl(name,at,r,depth,m,ed=.01,p=root,ang=(0,0,0),v=64):
    bpy.ops.mesh.primitive_cylinder_add(vertices=v,radius=r,depth=depth)
    o=bpy.context.object;o.name=name;o.data.materials.append(mat(m));o.parent=p;o.location=at;o.rotation_euler=tuple(radians(a) for a in ang)
    if ed:bevel(o,ed,5)
    return o
def ball(name,at,r,m,p=root):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48,ring_count=24,radius=r)
    o=bpy.context.object;o.name=name;o.data.materials.append(mat(m));o.parent=p;o.location=at
    for f in o.data.polygons:f.use_smooth=True
    return o
def font(name):return bpy.data.fonts.load('/System/Library/Fonts/'+name)
ch=font('STHeiti Medium.ttc');digits=font('Supplemental/DIN Alternate Bold.ttf')
def label(text,x,y,z,size,m=ink,p=root,fnt=ch,w=None):
    data=bpy.data.curves.new(text,'FONT');data.body=text;data.font=fnt
    data.align_x='CENTER';data.align_y='CENTER';data.size=1;data.resolution_u=12
    data.extrude=.0018;data.materials.append(m)
    ob=bpy.data.objects.new(text,data);g.objects.link(ob);ob.parent=p
    bpy.context.view_layer.update()
    b=[V(c) for c in ob.bound_box];mid=sum(b,V())/8
    size=size/(b[6].y-b[0].y)
    xs=size if not w else w/(b[6].x-b[0].x)
    ob.scale=(xs,size,1)
    ob.location=(x-mid.x*xs,y-mid.y*size,z)
    return ob
def front(name,x,z,y):return pivot(root,name,(x,y,z),(90,0,0))
solid('浅杏色棚景',(0,0,-.31),(150,150,.6),enamel('杏色背景','F8B877',.69,26,.05),0)
for x in [-4,4]:cyl('矮脚',(x,.8,.17),.46,.36,ink,.1)
solid('天青后壳',(0,1.16,2.30),(10.54,2.85,4.32),azure,.56)
solid('前面壳',(0,.5,2.30),(10.6,2.43,4.37),shell,.57)
for i in range(9):
    plate('出声孔',(1.78+.235*i,.42,4.492),.108,1.04,.015,.053,micro,.005)
face=front('活页时钟',-1.09,2.916,-.712)
plate('时钟压边',(0,0,.019),7.4,2.63,.147,.37,tan,.046,face)
plate('时钟内圈',(0,0,.061),7.3,2.54,.147,.32,micro,.042,face)
plate('罩底',(0,0,.134),7.04,2.31,.05,.21,'091C2E',.018,face)
for i,x in enumerate([-2.552,-1.001,1.001,2.552]):
    plate('翻页',(x,0,.203),1.508,2.137,.091,.131,ink,.023,face)
    solid('分割丝',(x,0,.273),(1.505,.053,.015),'081325',.004,face)
    for side in [-.69,.69]:
        cyl('黄铜枢轴',(x+side,0,.264),.053,.104,brass,.009,face,(0,90,0),24)
for y in [-.39,.39]:cyl('冒号',(0,y,.206),.108,.065,wh,.02,face)
def active(ob,ls):
    for k in range(1,13):
        state=1 if k==1 else 2 if k<=10 else k-8
        ob.hide_render=state not in ls
        ob.hide_viewport=state not in ls
        ob.keyframe_insert('hide_render',frame=k);ob.keyframe_insert('hide_viewport',frame=k)
for i,x in enumerate([-2.552,-1.001,1.001,2.552]):
    ob=solid('暂缺时间',(x,0,.292),(.786,.178,.019),wh,.008,face);active(ob,[1,4])
    ob=label(figures[i],x,0,.253,1.72,wh,face,digits,.923)
    active(ob,[2,3])
    # Reveal the top of the new digit first. Its lower half is printed on the rotating leaf.
    divider=pivot(face,'翻页铰链',(x,0,.319))
    flap=plate('活动上页',(0,.535,0),1.475,1.038,.043,.064,ink,.014,divider)
    old=solid('横杠上缘',(0,.056,.025),(.78,.068,.006),wh,.002,divider)
    mask=plate('旧的下页',(x,-.542,.279),1.48,1.044,.034,.064,ink,.012,face)
    low=solid('横杠下缘',(x,-.059,.301),(.78,.068,.008),wh,.002,face)
    piece=label(figures[i],0,0,.024,1.72,wh,divider,digits,.923)
    dep=bpy.context.evaluated_depsgraph_get()
    import bmesh
    me=bpy.data.meshes.new_from_object(piece.evaluated_get(dep))
    me.transform(piece.matrix_local)
    bm=bmesh.new();bm.from_mesh(me)
    bmesh.ops.bisect_plane(bm,geom=list(bm.verts)+list(bm.edges)+list(bm.faces),plane_co=(0,-.024,0),plane_no=(0,1,0),clear_outer=True)
    bm.to_mesh(me);bm.free();bpy.data.objects.remove(piece,do_unlink=True)
    piece=bpy.data.objects.new('反面数字',me);g.objects.link(piece);piece.parent=divider;piece.rotation_euler.x=pi
    for k in range(1,13):
        progress=max(0,min(1,(k-2-i*.54)/6.2))
        divider.rotation_euler.x=pi*progress
        divider.keyframe_insert('rotation_euler',frame=k)
        for o in (flap,old,mask,low,piece):
            o.hide_render=o.hide_viewport=not 2<=k<10
            o.keyframe_insert('hide_render',frame=k);o.keyframe_insert('hide_viewport',frame=k)
knob=front('右侧刻度',3.864,2.916,-.72)
cyl('调谐座',(0,0,.03),.88,.17,tan,.044,knob)
cyl('橘色调谐轮',(0,0,.225),.749,.55,coral,.095,knob)
for i in range(51):
    t=2*pi*i/51;cyl('轮缘',(.73*cos(t),.73*sin(t),.233),.032,.328,coral,.009,knob,v=10)
cyl('轴心',(0,0,.501),.581,.028,coral,.012,knob)
pipe(knob,'标线',[(.27,.29,.516),(.464,.502,.516)],.041,wh)
for j in range(19):
    t=radians(-39+j*14.3)
    pipe(knob,'刻度',[(q*cos(t),q*sin(t),.016) for q in [.945,1.041]],.016,micro)
for i in [-1,0,1]:cyl('波段',(i*.33,-1.13,.03),.081,.051,azure if i==0 else brass,.022,knob)
mast=pivot(root,'天线',(-3.72,1.47,4.419),(0,-80,0))
cyl('天线底座',(-3.72,1.47,4.466),.37,.21,chrome,.05)
ball('转轴',(-3.72,1.47,4.562),.26,chrome)
cyl('管',(0,0,.82),.088,1.61,chrome,.018,mast)
cyl('节',(0,0,1.54),.11,.18,brass,.025,mast)
cyl('杆',(0,0,1.987),.061,.89,chrome,.011,mast)
ball('天线珠',(0,0,2.48),.205,coral,mast)
pipe(root,'电源线',[(-4,.97,.64),(-6,.6,.22),(-6.61,-.5,.14),(-7.92,-.4,.14),(-9.7,2.5,.14)],.108,azure)
# Removable keyboard with true press and release, not two drawn checkboxes.
solid('钢琴底座',(0,-1.908,.308),(10.21,2.48,.585),azure,.235)
deck=pivot(root,'操作台',(0,-1.98,.766),(19,0,0))
plate('围框',(0,0,-.09),10.21,2.374,.41,.358,shell,.132,deck)
plate('按键槽',(0,0,.113),9.86,2.077,.083,.29,'193249',.041,deck)
for i,(x,key) in enumerate(zip((-2.61,2.234),params['lines'])):
    w=[4.45,5.046][i]
    for down in [False,True]:
        fam=[2,3] if i else [1,2]
        if not down:fam=list({1,2,3,4}-set(fam))
        keyset=pivot(deck,key+(' 选中' if down else ' 弹起'),(x,0,.205 if down else .364))
        col=[blue,coral][i] if down else shell
        plate('键帽',(0,0,-.051),w,1.902,.408,.25,col,.113,keyset)
        dotx=-w/2+.352
        cyl('信号灯',(dotx,.02,.143),.136,.036,ink,.013,keyset)
        cyl('点亮',(dotx,.02,.163),.092,.033,mat('FFEB8B',.25,0,2.7) if down else '54606C',.011,keyset)
        label(key,.26,.004,.16,.67,(wh if not i else ink) if down else ink,keyset,ch,4.08 if i else 3.19)
        if i and down:
            for k,h in [(2,.34),(3,.18),(4,.205)]:
                keyset.location.z=h;keyset.keyframe_insert('location',frame=k)
        for child in keyset.children:active(child,fam)
# Soft window light.
def light(name,xyz,power,tone,size,target):
    d=bpy.data.lights.new(name,'AREA');d.energy=power;d.shape='DISK';d.size=size;d.color=tone
    ob=bpy.data.objects.new(name,d);g.objects.link(ob);ob.location=xyz
    ob.rotation_euler=(V(target)-ob.location).to_track_quat('-Z','Y').to_euler()
light('窗光',(-5.8,-5.3,10.6),1180,(1,.91,.77),5,(0,0,1))
light('柔光',(5,-4.7,7),315,(.7,.9,1),5.7,(0,0,2))
light('轮廓反光',(2.4,6,6.8),960,(1,.77,.57),4,(0,0,1))
cam=bpy.data.cameras.new('固定机位')
camera=bpy.data.objects.new('收报机全貌',cam);g.objects.link(camera)
target=V((-.26,-.24,2.27))
camera.location=target+V((2.1,-23,10.28))
camera.rotation_euler=(target-camera.location).to_track_quat('-Z','Y').to_euler()
cam.type='ORTHO';cam.ortho_scale=14.825;scene.camera=camera
scene.frame_start=1;scene.frame_end=12
scene.render.resolution_percentage=100
for k,t in [(1,'仅信号'),(2,'按下时间'),(10,'信号和时间'),(11,'仅时间'),(12,'未发送')]:scene.timeline_markers.new(t,frame=k)
scene.frame_set(10)
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(out/'收报机.blend'))
scene.render.image_settings.file_format='WEBP'
scene.render.image_settings.quality=95
for f in range(1,12):
    scene.frame_set(f)
    scene.render.filepath=str(out/f'收报机{f}.webp')
    bpy.ops.render.render(write_still=True)
