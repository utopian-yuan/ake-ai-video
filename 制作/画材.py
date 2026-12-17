"""Compile optional shot components into standard, self-contained seek pages."""
import base64
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
import numpy as np
from PIL import Image
from 取材边界 import exclude_company
from 镜表 import HERE, ROOT, fields, need, digest, local, text, read, signature

KIT = HERE/'画材'
OPTIONS = {'插画':'motion','表情':'motion','选区手稿':'whiteboard','收报机':'html'}
MASK = {'未选':0,'第一行':1,'第二行':2,'两行':3}


def pair_data(plan, key):
    row = plan.get('pairs',{}).get(key)
    need(isinstance(row,dict),'找不到两行原文，请填写 pairs')
    lines = row.get('lines')
    need(isinstance(lines,list) and len(lines)==2 and all(text(x) and len(x)<=20 and
         '\n' not in x and '\r' not in x for x in lines),'一对原文需要两条短句')
    answer = row.get('value')
    need(text(answer) and answer in lines[1] and answer not in lines[0],
         '第二行应含关键信息，第一行不应含同一信息')
    return dict(lines=lines,value=answer)


def capture(ep, plan, name, folder):
    exclude_company(plan,name,folder)
    pair = pair_data(plan,name)
    dest = local(ep,folder)
    need(dest.is_relative_to(ep/'素材'),'实录只放在本期素材目录内')
    payload = dict(dest=str(dest),lines=pair['lines'])
    subprocess.run(['node',HERE/'实录/录选区.cjs'],input=json.dumps(payload),text=True,check=True)


def uri(path):
    mime={'.png':'png','.jpg':'jpeg','.jpeg':'jpeg','.webp':'webp','.gif':'gif'}.get(path.suffix.lower())
    need(mime,'镜头底图支持 PNG、JPEG、WebP，表情可用 GIF')
    return 'data:image/'+mime+';base64,'+base64.b64encode(path.read_bytes()).decode()


def selections(plan, shot, key, obj):
    pair=pair_data(plan,key)
    turns=[]
    for act in shot['actions']:
        change=act['states'].get(obj)
        need(isinstance(change,list) and len(change)==2 and all(c in MASK for c in change),
             '给每个动作写选区状态，取未选、第一行、第二行或两行')
        need(not turns or MASK[change[0]]==turns[-1][1],'选区动作断接')
        turns.append([MASK[c] for c in change])
    return dict(pair,turns=turns)


def selected_pixels(path, ms, pts):
    """Only for our fixed Monaco fixture. Sample both text rows, in the selected clip itself."""
    raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',str(ms/1000),'-i',path,
        '-frames:v','1','-vf','scale=640:360','-pix_fmt','rgb24','-f','rawvideo','-'])
    need(len(raw)==640*360*3,'选区镜头取帧超出原件')
    raster=np.frombuffer(raw,dtype=np.uint8).reshape((360,640,3)).astype(np.int16)
    mask=0
    for i,point in enumerate(pts[1:]):
        x=int(pts[0]['x']/3)+2
        right=int(point['x']/3)-3
        y=int(point['y']/3)-26
        need(0<x<right<=640 and 0<y<355,'录屏采样位置无效')
        strip=raster[y:y+4,x:right]
        fill=((strip[...,1]-strip[...,0]>36)&(strip[...,2]-strip[...,0]>28)).mean()
        need(fill<.08 or fill>.90,'选区还在移动，请给前后状态各留一帧')
        if fill>.90:
            mask |= 1<<i
    return mask


def recording(ep, plan, shot, c, first):
    fields(c,'log pair object','选区实录')
    data=selections(plan,shot,c['pair'],c['object'])
    proof=read(local(ep,c['log']))
    exclude_company(proof)
    need(proof['lines']==data['lines'] and proof['sha256']==shot['sha256'],'实录选区、原文或文件不同步')
    seen=[entry['selection'].replace('\r','') for entry in proof['log']]
    for act,(a,b) in zip(shot['actions'],data['turns']):
        before,after=['\n'.join(s for i,s in enumerate(data['lines']) if mask&(1<<i)) for mask in (a,b)]
        need(any(x==before and y==after for x,y in zip(seen,seen[1:])), '选区切换未在录屏日志出现')
        if first is not None and 'keys' in act:
            src=local(ep,shot['src'])
            need(len(proof.get('pts',[]))==3,'选区录制缺两行定位点')
            for frame,expected in zip(act['keys'][::2],(a,b)):
                ms=shot['in_ms']+(frame-first)*1000/30
                need(selected_pixels(src,ms,proof['pts'])==expected,'实际选区与镜表不符，检查实录入点和动作帧')


def radio_frames(ep,data,write=False):
    # Key labels and half-glyphs are real geometry. Never paint answers over baked digits.
    pair={k:data[k] for k in ('lines','value')}
    need(re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',pair['value']),
         '收报机需要 24 小时制 HH:MM 时间，其他信息可选手稿')
    need(len(pair['lines'][0])<=7 and len(pair['lines'][1])<=13 and
         pair['lines'][1].count(pair['value'])==1,'键帽文字过长或时间不唯一')
    script=KIT/'收报机.py'
    code=signature(pair,digest(script),digest(HERE/'setkit.py'))[:16]
    folder=local(ep,'镜头/组件/翻页-'+code)
    need(folder.parent==ep/'镜头/组件','收报机缓存应在本期组件目录内')
    if not folder.exists():
        need(write,'收报机需要重拍，请运行 assets')
        folder.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder.parent) as stage:
            tmp=Path(stage)/'道具'
            tmp.mkdir()
            (tmp/'输入.json').write_text(json.dumps(pair,ensure_ascii=False))
            proc=subprocess.run(['blender','-b','--factory-startup','--python-exit-code','1',
                '-P',script,'--',tmp],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            need(not proc.returncode,'收报机重拍失败 '+proc.stdout[-450:])
            checks=[digest(tmp/f'收报机{i}.webp') for i in range(1,12)]
            (tmp/'校验.json').write_text(json.dumps(checks))
            os.replace(tmp,folder)
    need(read(folder/'输入.json')==pair and read(folder/'校验.json')==
         [digest(folder/f'收报机{i}.webp') for i in range(1,12)],'翻页原帧或选项已变动，请另存后重拍')
    return [uri(folder/f'收报机{i}.webp') for i in range(1,12)]


def page(ep, plan, shot, c, write=False):
    name=c['preset']
    data={}
    if name in ('插画','表情'):
        fields(c,'file source sha256 purpose',name)
        art=local(ep,c['file'])
        need(art.is_file() and digest(art)==c['sha256'], '图片已变化，重新核对来源和构图')
        data=dict(src=uri(art),marks=[],meme=False)
        with Image.open(art) as im:
            n=getattr(im,'n_frames',1)
            if n>1:
                need(name=='表情' and im.format=='GIF' and art.suffix.lower()=='.gif',
                     '有时序的图片只通过表情组件按 GIF 逐帧读取')
                durations=[]
                for i in range(n):
                    im.seek(i)
                    durations.append(im.info.get('duration') or 100)
                # The offline renderer is not a secure browser origin. Decode once into real
                # composited frames instead of relying on an autoplay GIF or WebCodecs.
                with tempfile.TemporaryDirectory() as temp:
                    subprocess.run(['ffmpeg','-v','error','-nostdin','-ignore_loop','1','-i',art,
                         '-vsync','0','-frames:v',str(n),Path(temp)/'%05d.png'],check=True)
                    data=dict(durations=durations,frames=[uri(Path(temp)/f'{i:05d}.png') for i in range(1,n+1)])
            else:
                im.verify()
        if name=='表情':
            fields(c,'id rights','表情依据')
            need(len(shot['actions'])==1 and not c.get('marks'),'表情只保留一次反应，勿叠加圈画')
        else:
            marks=c.get('marks',[])
            need(len(marks)==len(shot['actions']),'独立插画每个动作对应一个圈注，静态底图也可直接嵌在其他原理页中')
            for x,y,w,h in marks:
                need(all(type(n)==int for n in (x,y,w,h)) and x>=0 and y>=0 and
                     w>0 and h>0 and x+w<=1920 and y+h<=920,'圈画必须落在画面安全区')
            data['marks']=marks
        js=name
    else:
        fields(c,'pair object',name)
        data=selections(plan,shot,c['pair'],c['object'])
        js=name
        if name=='收报机':
            need(all((a,b) in [(1,3),(3,1),(3,2),(2,3)] for a,b in data['turns']),
                 '收报机没有这组实拍状态，不能补造翻页')
            data['radio']=radio_frames(ep,data,write)
        elif name=='选区手稿':
            need(len(data['turns'])==2 and all(t==[1,1] for t in data['turns']),
                 '选区手稿用于第一行已选、第二行未选，按两笔推导')
    # Only the local component code can execute. Never interpolate episode text into JS.
    payload=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    source=(KIT/(js+'.js')).read_text()
    shell=(KIT/'底页.html').read_text()
    return shell.replace('/* SCRIPT */',source).replace('/* CONFIG */',payload)


def components(ep,plan,*,write=False):
    """Verify all requested components before updating any exclusively owned page."""
    exclude_company(plan)
    job=read(ep/'制作单.json') if (ep/'制作单.json').is_file() else {}
    starts={k:first for first,_,k,_ in job.get('shots',[])}
    pages={}
    assigned=set()
    previous={}
    reactions=set()
    for k,s in plan['shots'].items():
        c=s.get('component')
        if c is not None:
            need(isinstance(c,dict) and plan.get('version')==3,k+' 组件需要 v3 镜表')
            if 'match' in c:
                need(c.get('preset') =='收报机' and c['match']!=c.get('object') and
                     c['match'] in previous and
                     previous[c['match']]==s['actions'][-1]['states'].get(c.get('object'),[None])[-1],
                     k+' 接收结果与原选区不一致')
        for act in s.get('actions',[]):
            for obj,(_,final) in act.get('states',{}).items():
                previous[obj]=final
        if c is None:
            continue
        preset=c.get('preset')
        if preset=='表情':
            fields(c,'sha256 id','表情')
            need(reactions.isdisjoint([c['id'],c['sha256']]) or text(c.get('callback')),
                 k+' 同一期重复使用表情，若为有意回扣请说明 callback')
            reactions.update([c['id'],c['sha256']])
        if preset=='选区实录':
            need(s['type']=='screen',k+' 编辑器实录应走 screen')
            recording(ep,plan,s,c,starts.get(k))
            continue
        need(preset in OPTIONS and s['type']==OPTIONS[preset],k+' 画材与镜种不匹配，示意不可作实录或原文')
        target=local(ep,s['src'])
        need(target.parent==ep/'镜头/组件' and target.suffix=='.html' and target not in assigned,
             k+' 组件各用独立的 镜头/组件/名称.html')
        assigned.add(target)
        content=page(ep,plan,s,c,write).encode()
        if target.exists():
            old=target.read_bytes()
            if old==content:
                continue
            need(old.startswith(b'<!-- AKE GENERATED -->'),k+' 保留手写源页，请改用新的组件文件名')
        need(write,k+' 组件过期，先运行 assets')
        pages[target]=content
    for target,data in pages.items():
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as work:
            tmp=Path(work)/'shot.html'
            tmp.write_bytes(data)
            os.replace(tmp,target)
    if write and assigned:
        print(f'画材已核对 {len(assigned)} 页，更新 {len(pages)} 页')
    return len(pages)
