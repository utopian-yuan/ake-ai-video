"""Select local Metal for this render process only."""
import bpy
p=bpy.context.preferences.addons['cycles'].preferences
p.compute_device_type='METAL'
p.refresh_devices()
if not any(d.type=='METAL' for d in p.devices):
    raise RuntimeError('没有可用 Metal 设备，去掉 --gpu 可用 CPU')
for d in p.devices:d.use=(d.type=='METAL')
sc=bpy.context.scene
sc.cycles.device='GPU'
if hasattr(sc.cycles,'denoising_use_gpu'):sc.cycles.denoising_use_gpu=True
print('Cycles Metal', [d.name for d in p.devices if d.use],flush=True)
