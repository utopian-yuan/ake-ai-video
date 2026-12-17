"""在 Blender 中加载本地导演脚本并保存独立场景。"""
import json
import runpy
import sys
from pathlib import Path
import bpy

episode,folder,key,script=sys.argv[sys.argv.index('--')+1:]
ep,out=Path(episode),Path(folder)
job,plan=[json.loads((ep/f).read_text()) for f in ('制作单.json','画面.json')]
track=json.loads((out/'口型.json').read_text())
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(ep/'镜头')]
runpy.run_path(script)['build'](bpy.context.scene,job,plan,track['weights'])
scene=bpy.context.scene
if not scene.camera:
    raise ValueError('导演脚本需要设置 scene.camera')
scene['study_inputs']=key
scene['studio_character']=job['character']
scene.frame_start=1
scene.frame_end=job['shots'][-1][1]
scene.render.fps=30
scene.render.fps_base=1
scene.render.engine='CYCLES'
scene.cycles.seed=0
scene.cycles.use_animated_seed=False
scene.cycles.device='CPU'
scene.render.image_settings.file_format='PNG'
scene.render.resolution_percentage=100
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(out/'镜头工程.blend'),relative_remap=False)
