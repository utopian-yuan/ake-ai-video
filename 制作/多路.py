"""Route each shot to its own renderer. Reuse existing bake, voice and editing tools."""
import os, subprocess, tempfile
from pathlib import Path
from PIL import Image, ImageOps
from 合成 import stamps
from 对白 import dump, produce
from 混音 import render as mix
from 镜表 import (HERE, ROOT, WEB, MEDIA, need, digest, signature, local, read, marks,
                check_sync, media)


def sound_stamp(ep, job, stage):
    base = ep/'声音'
    if stage=='mix':
        paths = [HERE/'混音.py', base/'对白.wav', base/'混音.wav', base/'拟音.wav']
        if (base/'声效.json').exists():
            paths.append(base/'声效.json')
        return signature([digest(p) for p in paths])
    sources = [HERE/'对白.py']
    for folder in job['sources'].values():
        d = ROOT/job['voice_root']/folder
        align = d/'纯台词时间戳.json'
        sources.extend([d/'旁白.mp3', align if align.is_file() else d/'逐字符时间戳.json'])
    sources.extend(base/n for n in ['时间线.json','对白.wav','字幕.srt','口播稿.txt'])
    return signature(job['cuts_ms'],job['captions_ms'],job['sources'],[digest(p) for p in sources])


def sound(ep, job, stage):
    stamps_file = ep/'声音/来源校验.json'
    if stage=='voice':
        produce(ep)
        dump(stamps_file,dict(voice=sound_stamp(ep,job,'voice')))
        return
    need(stamps_file.is_file(), '请先运行 voice 建立本期声轨')
    state = read(stamps_file)
    need(state['voice']==sound_stamp(ep,job,'voice'), '原声、剪点、字幕或时间线变动，重新 voice 和 mix')
    if stage=='mix':
        mix(ep)
        state['mix'] = sound_stamp(ep,job,'mix')
        dump(stamps_file,state)
        return
    if stage!='bake':
        need('mix' in state and state['mix']==sound_stamp(ep,job,'mix'), '请运行 mix，重新生成或更新混音')
    return state


def prepare(ep, job, plan, take, stage):
    audio = sound(ep,job,stage)
    check_sync(job,plan,read(ep/'声音/时间线.json'))
    ticks = stamps(take['frames'])
    tasks = []
    for a,b,k,_ in job['shots']:
        s = plan['shots'][k]
        kind = s['type']
        req = dict(key=k, type=kind, first=a, last=b, marks=marks(s), size=take['size'],
                   frames=[f for f in ticks if a<=f<=b])
        if 'actions' in s:
            req['actions']=s['actions']
        if kind=='blender':
            raise ValueError(k+' 请在制作单设置 character，参考角色/README.md')
        else:
            src = local(ep,s['src'])
            need(src.is_file(), k+' 缺素材 '+s['src'])
            req['src'] = str(src)
            if kind in MEDIA:
                req.update(crop=media(ep,k,s,b-a+1), sha=s['sha256'], start=s.get('in_ms',0))
            else:
                req.update(sha=digest(src), browser=[digest(HERE/'画面.cjs'),digest(HERE/'package-lock.json')])
        req['hash'] = signature(req,digest(HERE/'多路.py'))
        tasks.append(req)
    return tasks,audio


def stills(task, out):
    x,y,w,h = task['crop']
    frames = task['frames']
    width = task['size']
    height = width*9//16
    if task['type']=='quote':
        with Image.open(task['src']) as image:
            canvas = ImageOps.pad(image.convert('RGB').crop((x,y,x+w,y+h)),(width,height),
                                  color='#113437',method=Image.Resampling.LANCZOS)
            first = out/f'{frames[0]:04d}.png'
            canvas.save(first)
            for f in frames[1:]:
                os.link(first,out/f'{f:04d}.png')
        return
    total = task['last']-task['first']+1
    vf = (f'fps=30,crop={w}:{h}:{x}:{y}:exact=1,scale={width}:{height}:'
          f'force_original_aspect_ratio=decrease:flags=lanczos,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:0x113437,setsar=1')
    subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-ss',str(task['start']/1000),
                    '-i',task['src'],'-map','0:v:0','-an','-vf',vf,'-frames:v',str(total),
                    '-start_number',str(task['first']),str(out/'%04d.png')],check=True)
    need((out/f"{task['last']:04d}.png").is_file(), task['key']+' 实录解码后长度不足')


def shoot(ep, t, out, gpu, run):
    import json
    if t['type'] in MEDIA:
        stills(t,out)
    elif t['type'] in WEB:
        result = subprocess.run(['node',HERE/'画面.cjs'],text=True,input=json.dumps(dict(t,out=str(out))))
        need(result.returncode==0,t['key']+' 页面渲染未通过')
    else:
        run(t,out)
    hashes = {}
    for f in t['frames']:
        name = f'{f:04d}.png'
        with Image.open(out/name) as im:
            need(im.size==(t['size'],t['size']*9//16), t['key']+' 帧尺寸有误')
            im.verify()
        hashes[name] = digest(out/name)
    return dict(hash=t['hash'], png=hashes)


def frame_cache(ep, take, tasks, stage, gpu, run):
    folder = local(ep,take['path'])
    meta = folder/'inputs.json'
    if meta.exists():
        index = read(meta)
        need(index.get('version')==2,'旧帧目录不可覆盖，请另设 takes.path')
    else:
        need(not folder.exists() or not any(folder.iterdir()),'请使用未占用的镜头帧目录')
        index = dict(version=2,shots={})
    index['size']=take['size']
    pending = []
    for t in tasks:
        key = t['key']
        old = index['shots'].get(key,{})
        files = old.get('png',{})
        names = {f'{f:04d}.png' for f in t['frames']}
        valid = old.get('hash')==t['hash'] and set(files)==names and all(
            (folder/n).is_file() and digest(folder/n)==files[n] for n in sorted(names))
        print(f"{key} · {t['type']} · {len(names)} 帧 · {'已核对' if valid else '须重拍'}",flush=True)
        if valid:
            continue
        pending.append(key)
        if stage!='render':
            continue
        folder.mkdir(parents=True,exist_ok=True)
        # Commit one complete shot at a time. A failed job never marks a partial shot ready.
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            record = shoot(ep,t,Path(tmp),gpu,run)
            for n in names:
                os.replace(Path(tmp)/n,folder/n)
            index['shots'][key]=record
            draft=folder/'inputs.partial'
            dump(draft,index)
            os.replace(draft,meta)
    if stage not in ('render','status'):
        need(not pending, '镜头缺失、损坏或输入已变，重新 render '+','.join(pending))
    return {t['key']:index['shots'].get(t['key']) for t in tasks}
