"""重开临时工程验证时钟和相机，可调用本期自定义的逐帧检查。"""
import json
import math
from pathlib import Path
import runpy
import sys
import bpy

base,folder,key=sys.argv[sys.argv.index('--')+1:]
ep,out=Path(base),Path(folder)
scene=bpy.context.scene
job,plan=[json.loads((ep/name).read_text()) for name in ('制作单.json','画面.json')]
if (scene['study_inputs'],scene['studio_character'],scene.frame_start,scene.frame_end,
    scene.render.fps,scene.render.fps_base)!=(key,job['character'],1,job['shots'][-1][1],30,1.):
    raise ValueError('工程与制作单不一致')
extra=ep/'镜头/接触检查.py'
check=runpy.run_path(str(extra))['check'] if extra.is_file() else None
report=dict(source=key,tested=0,issues=[],contact_check=bool(check))
for first,last,shot,_ in job['shots']:
    if plan['shots'][shot]['type']!='blender':
        continue
    for f in range(first,last+1):
        scene.frame_set(f)
        cam=scene.camera
        if not cam or not all(math.isfinite(x) for row in cam.matrix_world for x in row):
            raise ValueError(f'第 {f} 帧相机异常')
        if check:
            check(scene,f)
        report['tested']+=1
(out/'表演实测.json').write_text(json.dumps(report,indent=2))
