"""Short silent studies with existing seek renderer, media decoding and type layers.
No artificial speech alignments, no review or release state, no production cache.
"""
import os
import subprocess
import tempfile
from pathlib import Path
from 分镜 import validate, original, package, sketches
from 合成 import layers
from 多路 import frame_cache
from 镜表 import (WEB, MEDIA, HERE, need, fields, digest, signature, local, media,
                check_focus, validate_topic, marks)


def sample(ep, job, plan, cfg):
    need(job.get('experiment',{}).get('silent') is True and not job.get('sources')
         and not job.get('cuts_ms'), 'sample 仅用于声明无声的独立试验')
    need(job['size']==[1920,1080] and job['fps']==30 and plan['version']==3, '无声试排规格错误')
    validate_topic(plan)
    use_components=any('component' in s for s in plan['shots'].values())
    validate(plan,job if use_components else None)
    original(ep,plan)
    need([r[2] for r in job['shots']]==list(plan['shots']), '试排镜号或顺序不符')
    if 'pose' in job['experiment']:
        from 表演.试拍 import study
        take,exposures=study(ep,job,plan,cfg)
        return encode(ep,job,plan,take,len(exposures),None,True,exposures)
    if use_components:
        from 画材 import components
        components(ep,plan,write=True)
    take=dict(path='试剪/无声帧',size=1920)
    todo=[]
    end=0
    for first,last,k,_ in job['shots']:
        s=plan['shots'][k]
        typ=s['type']
        need(typ in WEB+MEDIA and first==end+1 and last>=first,k+' 需使用连续的网页、实录或原文镜头')
        prev=end
        for a in s['actions']:
            lo,mid,hi=a['keys']
            need(prev<lo<mid<hi<=last,k+' 试排动作帧越界或重叠')
            check_focus(a,k)
            prev=hi
        src=local(ep,s['src'])
        # The board can use stills from the sample. They are not renderer input.
        actions=[{n:v for n,v in a.items() if n!='sketch'} for a in s['actions']]
        task=dict(key=k,type=typ,first=first,last=last,marks=marks(s),size=1920,
                  frames=list(range(first,last+1)),actions=actions,src=str(src),sha=digest(src))
        if typ in MEDIA:
            fields(s,'source proves',k)
            task.update(crop=media(ep,k,s,last-first+1),start=s.get('in_ms',0))
        task['hash']=signature(task,[digest(HERE/n) for n in ('画面.cjs','多路.py','package-lock.json')])
        todo.append(task)
        end=last
    before=0
    for a,b,t in job['captions_ms']:
        need(before<=a<b<=end*1000/30 and t.strip(),'试排字幕交叉、为空或超过片尾')
        before=b
    frame_cache(ep,take,todo,'render',False,None)
    overlay=layers(ep,dict(job,text=cfg['text']),end)
    return encode(ep,job,plan,take,end,overlay,use_components)


def encode(ep,job,plan,take,end,overlay,review_frames,exposures=None):
    """One silent encoder for layered artwork and uncaptioned 3D acting studies."""
    target=local(ep,'试剪/无声试镜.mp4')
    with tempfile.TemporaryDirectory(dir=target.parent) as stage:
        tmp=Path(stage)
        plates=ep/take['path']
        if exposures is not None:
            held=tmp/'exposures'
            held.mkdir()
            for i,f in enumerate(exposures,1):
                os.link(plates/f'{f:04d}.png',held/f'{i:04d}.png')
            plates=held
        sources=[plates]
        chain='[0:v]'
        if overlay is not None:
            for i,p in enumerate(overlay,1):
                os.link(p,tmp/f'{i:04d}.png')
            sources.append(tmp)
            chain+='[1:v]overlay=format=rgb:shortest=1,'
        cmd=['ffmpeg','-v','error','-nostdin']
        for base in sources:
            cmd+=['-framerate','30','-start_number','1','-i',base/'%04d.png']
        subprocess.run(cmd+['-filter_complex',chain+'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]',
            '-map','[v]','-frames:v',str(end),'-map_metadata','-1','-an','-sn','-dn',
            '-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-c:v','libx264',
            '-crf','15','-preset','fast','-movflags','+faststart',tmp/'study.mp4'],check=True)
        os.replace(tmp/'study.mp4',target)
    if review_frames:
        preview_board(ep,job,plan,target)
        sample_report(ep,job,plan,target,take)
    print('无声试排',end,'帧。输出到试剪目录，不生成验收记录。')


def preview_board(ep,job,plan,target):
    """Project the finished study onto its board. Never replace the input sketches."""
    from 剪辑.转场 import joins
    marks={f for s in plan['shots'].values() for a in s['actions'] for f in a['keys']}
    passes={}
    for c in joins(plan,job):
        if 'span' in c:
            lo,hi=c['span']
            passes[c['left']]=sorted({lo,(lo+hi)//2,hi})
            marks.update(passes[c['left']])
    selected=sorted(marks)
    expr='+'.join(f'eq(n\\,{f-1})' for f in selected)
    with tempfile.TemporaryDirectory(dir=ep/'试剪') as work:
        subprocess.run(['ffmpeg','-v','error','-nostdin','-i',target,
            '-vf','select='+expr+',scale=640:360','-vsync','0','-q:v','3',Path(work)/'%04d.jpg'],check=True)
        images={f:str((Path(work)/f'{i:04d}.jpg').relative_to(ep)) for i,f in enumerate(selected,1)}
        art={k:[sketches(ep,dict(sketch=[images[f] for f in a['keys']])) for a in s['actions']]
             for k,s in plan['shots'].items()}
        occlusions={k:[dict(frame=f,url=sketches(ep,dict(sketch=images[f]))[0]) for f in frames]
                    for k,frames in passes.items()}
        package(ep,job,plan,timed=True,preview=art,occlusions=occlusions)


def sample_report(ep,job,plan,target,take):
    """Diagnostic observations only; no editorial decision or production review signature."""
    from 审看 import focal
    from 验片 import series
    from 对白 import dump
    frames=series(target,30)
    total=job['shots'][-1][1]
    need(len(frames)==total,'试镜解码帧数与时间线不符')
    mean=frames.mean(axis=(1,2))
    need(mean.min()>=6 and mean.max()<=249,'试镜含全黑或全白帧')
    kind='有声试镜' if job.get('experiment',{}).get('dialogue') is True else '无声试镜'
    report=dict(study=kind+'，以下是技术数据',sha256=digest(target),frames=total,
                cuts=[],actions=[])
    for start,end,k,_ in job['shots']:
        if start>1:
            report['cuts'].append([start-1,start,min(start+1,end)])
        for a in plan['shots'][k]['actions']:
            changed,delta=focal(ep,take,a,frames)
            report['actions'].append(dict(shot=k,cue=a['cue'],keys=a['keys'],changed=changed,pixels=delta))
    out=local(ep,'检查')
    out.mkdir(exist_ok=True)
    dump(out/(kind+'实测.json'),report)
    print('已解码',total,'帧，动作前中后无像素变化的焦点',
          [x['cue'] for x in report['actions'] if not x['changed']])
