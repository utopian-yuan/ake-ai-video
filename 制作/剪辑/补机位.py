"""Render an extra angle from already baked poses. Camera is local to this process."""
import sys,json,math,bpy
from pathlib import Path
from mathutils import Vector as V
spec,token,name,size,samples=sys.argv[sys.argv.index('--')+1:]
sc=bpy.context.scene
assert sc.get('study_inputs')==token and sc.render.fps==30
data=json.loads(Path(spec).read_text())
camera=data['angles'][name]
sc.frame_set(camera.get('match',1))
original=sc.camera
cam=original.copy()
cam.data=original.data.copy()
cam.animation_data_clear()
cam.data.animation_data_clear()
sc.collection.objects.link(cam)
cam.matrix_world=original.matrix_world.copy()
sc.camera=cam
if 'aim' in camera:
    target=V(camera['aim'])
    yaw,pitch=map(math.radians,(camera['yaw'],camera['elevation']))
    direction=V((math.sin(yaw)*math.cos(pitch),-math.cos(yaw)*math.cos(pitch),math.sin(pitch)))
    cam.data.lens=camera['lens']
    distance=camera['span']*cam.data.lens/cam.data.sensor_width
    cam.location=target+distance*direction
    cam.rotation_euler=(target-cam.location).to_track_quat('-Z','Y').to_euler()
    cam.data.dof.focus_object=None
    cam.data.dof.focus_distance=distance-camera.get('forward',0)
    cam.data.dof.aperture_fstop=camera['fstop']
sc.render.resolution_x=int(size);sc.render.resolution_y=int(size)*9//16
sc.render.resolution_percentage=100
sc.render.use_persistent_data=True
sc.cycles.samples=int(samples)
sc.cycles.device='CPU'
print('ANGLE',name,tuple(cam.location),cam.data.lens,cam.data.dof.focus_distance)
