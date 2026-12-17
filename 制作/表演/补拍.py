"""Validate the Blender study before playback, including when all PNGs are cached."""
import sys
import bpy

source,end,width,samples=sys.argv[sys.argv.index('--')+1:]
sc=bpy.context.scene
if sc.get('study_inputs')!=source:
    raise ValueError('源文件变化。保留手调副本，按试拍说明重新烘焙 自定义角色 表演。')
if (sc.frame_start,sc.frame_end,sc.render.fps,sc.render.fps_base)!=(1,int(end),30,1.):
    raise ValueError('烘焙工程长度或帧率变化')
sc.render.resolution_x=int(width)
sc.render.resolution_y=int(width)*9//16
sc.render.resolution_percentage=100
sc.render.use_persistent_data=True
sc.cycles.samples=int(samples)
