"""独立试镜。只读本期素材，试拍缓存按输入版本分开。"""
from PIL import Image
from 对白 import dump
from 镜表 import digest,local,need,read,signature,check_focus,layout,check_sync
from 多路 import sound
from 表演.正片 import (SCENE,TRACK,CAMERA,identity,bake,articulation,binding,frame_cache,route)

def inspect_frame(path,baked,number,take):
    with Image.open(path) as image:
        need(image.size==(take['size'],take['size']*9//16),f'第 {number} 帧尺寸不符')
        image.verify()
    return digest(path)

def source_id(baked,key,take):
    return signature(digest(baked),key,take,digest(CAMERA))

def voiced_stamp(ep):
    job,p,clock=[read(ep/f) for f in ('制作单.json','画面.json','声音/时间线.json')]
    check_sync(job,p,clock)
    track=articulation(ep,job,p,clock)
    need(read(ep/TRACK)==track,'口型已变化，请重新试拍')
    key=identity(ep,job,p,track)
    need(binding(ep,key)==read(ep/'镜头/表演校验.json'),'排演已变化')
    return key

def study(ep,job,plan,cfg,gpu=False):
    from 片场 import run
    need(route(job,plan) and all(s['type']=='blender' for s in plan['shots'].values()),
         '独立表演试镜只用三维镜头')
    end=0
    for first,last,k,_ in job['shots']:
        need(first==end+1 and first<=last,'试拍镜头不连续')
        for act in plan['shots'][k]['actions']:
            check_focus(act,k)
            a,m,b=act['keys']
            need(end<a<m<b<=last,'试拍动作帧越界或重叠')
            end=b
        end=last
    opts=cfg['takes']['draft']
    size,samples=opts['size'],opts['samples']
    need(size in (384,640,960,1920) and type(samples)==int and samples>0,'请指定预演尺寸与采样值')
    bake(ep,run)
    proof=read(ep/'镜头/表演校验.json')
    key=proof['source']
    take=dict(path='试剪/表演帧-'+signature(key,size,samples)[:12],size=size,samples=samples,
              max_hold=1,frames=f'1:{end}',clean=True,output='试剪/有声试镜.mp4')
    ticks=list(range(1,end+1))
    item=dict(key='actor',type='blender',first=1,last=end,model=proof,frames=ticks,size=size,
              samples=samples,hash=signature(proof,take,digest(CAMERA),gpu))
    cache=frame_cache(ep,take,[item],'render',gpu,run)['actor']
    meta=dict(take=take,inputs=key,hash=source_id(ep/SCENE,key,take),png=cache['png'])
    dump(ep/'检查/逐帧姿势.json',meta)
    return take,ticks

def dialogue(ep,job,plan,cfg,gpu=False):
    from 分镜 import original
    from 合成 import gen
    from 无声试排 import preview_board
    from 验片 import checks
    need(not job['experiment'].get('silent'),'独立试镜请选择有声或无声')
    layout(job,plan)
    original(ep,plan)
    sound(ep,job,'sample')
    check_sync(job,plan,read(ep/'声音/时间线.json'))
    take,_=study(ep,job,plan,cfg,gpu)
    gen(ep,'draft',0,take=take)
    checks(ep,'有声试镜',take=take)
    preview_board(ep,job,plan,local(ep,take['output']))
