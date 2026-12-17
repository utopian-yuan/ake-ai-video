"""没有模型时在空场中放一个带方向标志的方块。仅供核对位置与时间。"""
import bpy
from mathutils import Vector

def build(scene, job, plan, weights):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.world=bpy.data.worlds.new('Studio')
    scene.world.color=(.63,.71,.84)
    def block(name,xyz,scale,color):
        bpy.ops.mesh.primitive_cube_add(location=xyz)
        part=bpy.context.object
        part.name=name
        part.scale=scale
        bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
        edge=part.modifiers.new('Round','BEVEL')
        edge.width=min(.08,min(scale)*.5)
        edge.segments=4
        mat=bpy.data.materials.new(name)
        mat.diffuse_color=(*color,1.)
        mat.use_nodes=True
        shader=next(n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
        shader.inputs['Base Color'].default_value=(*color,1.)
        part.data.materials.append(mat)
        return part
    block('Plane',(0,0,-.1),(30,30,.1),(.85,.86,.91))
    actor=block('Placeholder',(0,0,.8),(.8,.8,.8),(.09,.16,.74))
    mark=block('Direction',(0,-.81,.12),(.43,.03,.08),(.98,.78,.16))
    mark.parent=actor
    bpy.ops.object.light_add(type='AREA', location=(-3,-4,7))
    key=bpy.context.object
    key.data.energy=790
    key.data.shape='DISK'
    key.data.size=5
    bpy.ops.object.camera_add(location=(2,-9,3.4))
    cam=scene.camera=bpy.context.object
    cam.rotation_euler=(Vector((0,0,.72))-cam.location).to_track_quat('-Z','Y').to_euler()
    for first,last,key,_ in job['shots']:
        shot=plan['shots'][key]
        if shot['type']!='blender':
            continue
        for act in shot['actions']:
            a,m,b=act['keys']
            for f,x in [(a,-.7),(m,0.),(b,.7)]:
                actor.location.x=x
                actor.keyframe_insert('location',frame=f)
