"""Measure focal changes in the delivered picture, then require a separate editorial review."""
import json, os, shutil, tempfile
from pathlib import Path
import numpy as np
from PIL import Image, ImageChops
from 对白 import dump
from 镜表 import HERE, ROOT, read, digest, signature, need, fields, actions
from 验片 import checks, cli

COVERS = ['封面-个人主页-3x4.png','封面-分享卡片-4x3.png']
ADDITIONS = ['字幕.srt','口播稿.txt']


def fingerprint(job,plan,cfg,take,prepared):
    tasks,audio = prepared
    return signature(job,plan,take,cfg.get('text'),cfg.get('qa_seconds'),audio,
                     [t['hash'] for t in tasks],
                     [digest(HERE/n) for n in ('字幕.swift','合成.py','验片.py','审看.py','镜表.py')])


def cover_stamp(ep,job,cfg,take):
    art = ROOT/cfg['cover']['art']
    return signature(job['poster'],job['section'],job['title'],cfg['cover'],
                     digest(HERE/'封面.cjs'),digest(ROOT/'制作/封面排版.html'),
                     [digest(art/(job['poster']+end)) for end in ('.png','-横.png')],
                     [digest((ep/take['output']).parent/name) for name in COVERS])


def assembly(ep,mode,take,stamp,cache,*,write=False):
    video = ep/take['output']
    out = ep/'检查'/(mode+'-总装.json')
    need(video.is_file(),'先 compose 生成预览')
    record = dict(inputs=stamp, cache=signature(cache), video=digest(video))
    if write:
        dump(out,record)
    else:
        need(read(out)==record, '总装落后或视频被替换，请重新 compose 并 verify')
    return signature(record)


def focal(ep, take, s, frames):
    x,y,w,h = s['focus']
    a,m,b = s['keys']
    # Compare both the actual compressed preview and source pixels. Subtitle changes
    # and encoder noise elsewhere cannot make an unchanged subject pass.
    area = frames[[a-1,m-1,b-1], y//6:(y+h+5)//6, x//6:(x+w+5)//6].astype(np.int16)
    counts = [int((abs(area[i]-area[j])>=12).sum()) for i,j in ((0,1),(1,2),(0,2))]
    W = take['size']
    rect = tuple(round(v*W/1920) for v in (x,y,x+w,y+h))
    images = []
    for mark in s['keys']:
        with Image.open(ep/take['path']/f'{mark:04d}.png') as im:
            images.append(im.convert('RGB').crop(rect))
    changed = any(ImageChops.difference(images[0],im).getbbox() for im in images[1:])
    return changed, counts


def sheet(video, dst, marks):
    expr = '+'.join(f'eq(n\\,{f-1})' for f in marks)
    tile = f'select={expr},scale=448:252,tile=3x{len(marks)//3}:nb_frames={len(marks)}:padding=5:margin=5:color=0x123436'
    cli('ffmpeg','-v','error','-y','-i',video,'-vf',tile,'-frames:v','1','-q:v','2',dst)


def binding(ep,mode,take,compiled,cover):
    d = ep/'检查'
    names = ADDITIONS+COVERS if mode=='final' else []
    return signature(compiled,cover,digest(d/(mode+'-实测.json')),
                     [digest((ep/take['output']).parent/n) for n in names])


def viewer(ep,job,plan,take,mode,form,report):
    rows=[]
    for first,last,key,label in job['shots']:
        extra=[f'回看镜内跳变 {(n-1)/30:.2f} 秒' for n,_ in report['jumps_to_review'] if first<=n<=last]
        s=plan['shots'][key]
        beats=plan.get('director',{}).get('beats',{})
        if beats:
            for bid in dict.fromkeys(a['beat'] for a in actions(s)):
                extra.append(bid+'　'+beats[bid]['expect'])
        rows.append(dict(first=first,last=last,id=key,label=label,s=s,extra=extra))
    data=dict(form=form,rows=rows,movie='../'+take['output'],title=job['title'],mode=mode,
              tag='带声粗剪' if mode=='draft' else '精剪候选')
    safe=json.dumps(data,ensure_ascii=False).replace('<',r'\u003c')
    page=(HERE/'看样.html').read_text().replace('__REVIEW_DATA__',safe)
    dst=ep/'检查'/(mode+'-看样.html')
    dst.write_text(page)
    print('本地逐镜看样',dst)


def verify(ep,job,plan,take,mode,compiled,cover):
    d = ep/'检查'
    path = d/(mode+'-审看.json')
    report,frames = checks(ep,mode,take=take)
    blocked,marks,items = [],[],{}
    for stat in report['shots']:
        k = stat['shot']
        s = plan['shots'][k]
        flags=[]
        details=[]
        for idx,act in enumerate(actions(s),1):
            changed,counts=focal(ep,take,act,frames)
            part=len(marks)//12+1
            marks.extend(act['keys'])
            if 'read' not in s:
                if act.get('hold'):
                    flags.append(f"动作 {idx} 留白，核对原因　"+act['hold'])
                elif not changed:
                    blocked.append(f'{k} 动作 {idx} 焦点三帧完全相同，请检查动作或标记')
                elif max(counts)<4:
                    flags.append(f'动作 {idx} 小屏变化弱，核对主体尺寸、颜色或时机')
            details.append(dict(keys=act['keys'],cue=act['cue'],focus=act['focus'],
                                focus_pixels_changed=counts,sheet=part))
        if 'read' not in s and all(a.get('hold') for a in actions(s)):
            blocked.append(k+' 整镜缺动作，请复核静读或表演安排')
        if stat['max_hold_s']>=1.5:
            flags.append('回看停留 '+str(stat['hold'])+'，确认在读什么')
        if s['type'] in ('screen','quote'):
            flags.append('对照原件，核对可读性、出处、隐私和结论边界')
        if s['type']=='blender':
            flags.append('核对眼神、遮挡、接触及表情极值')
        stat.update(type=s['type'],flags=flags,actions=details,**details[0])
        items[k] = dict(seconds=[round((f-1)/30,3) for r in details for f in r['keys']],
                        cue='、'.join(r['cue'] for r in details),sheets=[r['sheet'] for r in details],
                        target=s['after'],handoff=s['handoff'],flags=flags,observation='')
    report['blocked']=blocked
    dump(d/(mode+'-实测.json'),report)
    for i in range(0,len(marks),12):
        sheet(ep/take['output'], d/f'{mode}-动作-{i//12+1}.jpg',marks[i:i+12])
    print(f"{mode} 解码 {len(frames)} 帧，{report['seconds']:.2f} 秒，{report['integrated_lufs']} LUFS，跳变待看 {report['jumps_to_review']}")
    need(not blocked, '；'.join(blocked))
    token = binding(ep,mode,take,compiled,cover)
    form = dict(version=token,video=report['sha256'],reviewer='',opening='',mute='',listen='',
                shots=items,decision='')
    if plan.get('version')==3:
        form['story']=''
    if mode=='final':
        form['covers']=''
    if path.exists():
        prev = read(path)
        if prev.get('version')==token:
            viewer(ep,job,plan,take,mode,prev,report)
            print('本版已生成审看记录，保留原填写内容')
            return
        history=d/'历史审看'
        history.mkdir(exist_ok=True)
        shutil.copy2(path,history/f'{mode}-{digest(path)[:16]}.json')
    dump(path,form)
    viewer(ep,job,plan,take,mode,form,report)
    print('已生成待审记录',path,'，请对照成片填写，机器检查不等于审看完成')


def reviewed(ep,job,mode,take,compiled,cover):
    d = ep/'检查'
    form = read(d/(mode+'-审看.json'))
    report = read(d/(mode+'-实测.json'))
    need(not report['blocked'] and form['video']==report['sha256']==digest(ep/take['output'])
         and form['version']==binding(ep,mode,take,compiled,cover), '审看版本已失效，重新验片与审看')
    need(form['decision']=='通过', mode+' 尚未通过制作自检，不能继续')
    fields(form,'reviewer opening mute listen'+(' covers' if mode=='final' else ''),mode+' 审看')
    if read(ep/'画面.json').get('version')==3:
        fields(form,'story',mode+' 核对期待、揭晓与初学者误读')
    observations=set()
    for _,_,k,_ in job['shots']:
        row = form['shots'].get(k,{})
        fields(row,'observation',k+' 审看')
        comment=row['observation'].strip()
        need(comment not in observations and comment not in ('好','通过','正常','OK','无'),k+' 请记录该镜实际观察')
        observations.add(comment)
    print(mode+' 制作自检记录与当前输出一致。用户验收与发布另行决定。')


def release(ep,take,token):
    source = ep/take['output']
    home = ep/'交付'
    home.mkdir(exist_ok=True)
    dest = home/token[:16]
    files = [source,*[source.parent/name for name in ADDITIONS+COVERS],
             ep/'检查/final-实测.json',ep/'检查/final-审看.json']
    if dest.exists():
        need(all(digest(dest/f.name)==digest(f) for f in files), '同版已交付但内容冲突，保留原目录')
        print('已有同版交付',dest)
        return
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        stage=Path(tmp)/'打包'
        stage.mkdir()
        for f in files:
            shutil.copy2(f,stage/f.name)
            need(digest(stage/f.name)==digest(f), '复制校验不一致 '+f.name)
        (stage/'校验值.sha256').write_text(''.join(f'{digest(f)}  {f.name}\n' for f in files))
        os.rename(stage,dest)
    print('本地交付',dest)
