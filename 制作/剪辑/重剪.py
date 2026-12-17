"""Re-cut on the studio source clock. The accepted text, bake, mix and releases stay read-only."""
import json,os,subprocess,shutil,tempfile
from pathlib import Path
from 镜表 import local,read,need,digest,signature,HERE,MEDIA,WEB,norm
from 对白 import dump
from 多路 import sound
from 合成 import gen
from 剪辑.场景混音 import print_mix

def inputs(ep,d,ed,job,take,tasks,cache,run,args,write,only=None):
    # Retain full-rate animation inside each requested range, plus both HTML seek probes.
    n=job['shots'][-1][1]
    spans=ed.get('handles_frames',[[1,n]])
    keep={n}
    for lo,hi in spans:
        need(1<=lo<=hi<=n,'素材选区超出源镜表')
        keep.update(range(lo,hi+1))
    paths={}
    for group,folder in [('actor','表演'),('art','画材')]:
        if args.part in ('actor','art') and args.part!=group:continue
        used=[]
        for t in tasks:
            if only is not None and t['key'] not in only:continue
            isactor=t['type']=='blender'
            # Keep the final source length available to the 自定义角色 shot validator.
            if isactor!=(group=='actor') and not (group=='actor' and t['last']==n and not isactor):continue
            select=set(t['frames']) & keep
            if not select:continue
            if t['type'] in WEB:select.update(t['marks'][:2])
            if t['type'] in MEDIA:select.update(t['frames'])
            frame_list=sorted(select)
            req=dict(t,frames=frame_list,hash=signature(t['hash'],frame_list))
            used.append(req)
        if used:
            base=d/('补拍帧' if ed.get('cache_name')=='补拍帧' else '素材帧')/folder
            base.parent.mkdir(exist_ok=True)
            setting=dict(take,path=str(base.relative_to(ep)))
            cache(ep,setting,used,'render' if write else 'review',args.gpu,run)
            for u in used:
                for f in u['frames']:paths[f]=(base/f'{f:04d}.png',u['key'],u['type'])
    return paths

def recut(ep,d,ed,job,cfg,take,tasks,scenes,cache,run,args):
    need(job['fps']==30 and take['size']==960 and take['step']==1,'本机试剪用 960 宽逐帧预览')
    for folder in ('检查','镜头','试剪','声音'):(d/folder).mkdir(exist_ok=True)
    if args.part in ('actor','art',None):
        inputs(ep,d,ed,job,take,tasks,cache,run,args,True)
        if args.part:return
    return edit(ep,d,ed,job,cfg,take,tasks,scenes,cache,run,args)

def project(ep,d,ed,job,cfg,scenes):
    """Decisions in ms, on the master clock. Project sound and picture once, to the same edit."""
    from 镜表 import ROOT
    base=d/'声音/原声参照'
    base.mkdir(exist_ok=True)
    for k,name in job['sources'].items():
        src=ROOT/job['voice_root']/name
        folder=local(base,name)
        folder.mkdir(exist_ok=True,parents=True)
        audio=src/'旁白.mp3'
        ref=folder/audio.name
        if not ref.exists():shutil.copyfile(audio,ref)
        need(digest(ref)==digest(audio),'参照声源变化')
        align=read(src/'纯台词时间戳.json')
        for key,t,char,updated in ed.get('recheck',[]):
            if k!=key:continue
            i=next(j for j,row in enumerate(align['characters']) if row['char']==char and row['start_ms']==t)
            row=align['characters'][i]
            need(i>0 and align['characters'][i-1]['start_ms']<updated<row['end_ms'],'重听字头越界')
            align['characters'][i-1]['end_ms']=row['start_ms']=updated
            align.setdefault('edit_corrections',[]).append([char,t,updated])
        dump(folder/'纯台词时间戳.json',align)
    source_cuts=[]
    t=0
    for k,a,b in job['cuts_ms']:
        source_cuts.append((k,t,t+b-a,a))
        t+=b-a
    total=t
    silent,lo,hi=ed['silence']
    need(hi>lo,'留白区间错误')
    allcaps=job['captions_ms']
    caps=[];cuts=[];chapter=[];score=[];sections=[];visual=[];ticks=[]
    shotmap={f:(k,ed.get('rename',{}).get(k,name)) for a,b,k,name in job['shots'] for f in range(a,b+1)}
    overlay={}
    for j,(f,g,k,ms,reason) in enumerate(ed.get('inserts',[])):
        for i in range(f,g+1):
            need(i not in overlay and i in shotmap,'原作插入区间重叠或越界')
            overlay[i]=(j,k,reason)
    fix={f:h for a,b,h in ed.get('joins',[]) for f in range(a,b+1)}
    n_ch=sum('chapter' in x for x in ed['sequence'])
    t=0
    def blank(n):
        while n>0:
            dur=min(n,hi-lo);cuts.append([silent,lo,lo+dur]);n-=dur
    def boundary(ms):return (ms*30+500)//1000
    for j,s in enumerate(ed['sequence']):
        ident=f'{j+1:02d}'
        segment='source_ms' in s
        if segment:
            x,y=s['source_ms'];duration=y-x
            need(0<=x<y<=total,'声轨剪点越界 '+ident)
            for k,a,b,u in source_cuts:
                aa=max(a,x);bb=min(b,y)
                if aa<bb:cuts.append([k,u+aa-a,u+bb-a])
            i1,i2=s['lines']
            for i in range(i1,i2+1):
                a,b,line=ed.get('partial',{}).get(str(i),allcaps[i-1])
                need(x<=a<y and norm(line) in norm(allcaps[i-1][2]),f'字幕 {i} 不符')
                caps.append([a+t-x,min(b,y)+t-x,line])
            for a,b,rect in cfg.get('text',{}).get('reading_ms',[]):
                if x<=a and b<=y:visual.append([a+t-x,b+t-x,rect])
        else:
            duration=s['ms']
            if s.get('align_tail'):duration+=(-(t+duration))%100
            blank(duration)
        start=boundary(t)+1;end=boundary(t+duration)
        need(end>=start,'片段不足一帧')
        if 'extend_film' in s:
            need(not segment and 'chapter' not in s and ticks and
                 ticks[-1][0]=='film' and ticks[-1][1]==s['extend_film'] and
                 s.get('picture')==ticks[-1][-1] and not s.get('advance'),
                 '只能原速续放紧邻的同一引片 '+ident)
        sections.append(dict(order=j+1,start_ms=t,end_ms=t+duration,first=start,last=end,decision=s))
        if 'chapter' in s:
            chapter.append(dict(number=len(chapter)+1,title=s['chapter'],total=n_ch,first=start,last=end,start_ms=t))
        for f in range(start,end+1):
            if 'chapter' in s:
                ticks.append(['chapter',len(chapter),s['chapter'],f])
                continue
            orig=(1+((2*f-1)*1000+60*(x-t))//2000 if segment else s['picture']+(f-start if s.get('advance') else 0))
            orig=fix.get(orig,orig)
            if (segment or 'extend_film' in s) and orig in overlay:
                i,k,name=overlay[orig]
                ticks.append(['film',i,name,orig])
            else:
                k,name=shotmap[orig]
                ticks.append(['original',k,name,orig])
        # Every cut regenerates the original stem gestures relative to the same source clock.
        if segment:
            for r in scenes:
                a=max(start,r['first']+boundary(t-x));b=min(end,r['last']+boundary(t-x))
                if a>b:continue
                ev=[]
                for e in r['events']:
                    frame=e['frame']+boundary(t-x)
                    if a<=frame<=b:ev.append(dict(e,frame=frame,until=min(b+1,e['until']+boundary(t-x))))
                score.append(dict(shots=[ident+'.'+r['shots'][0]],first=a,last=b,style=r['style'],events=ev))
        else:
            events=[]
            if 'sound' in s:
                events.append(dict(shot=ident,action=1,point='起',offset=0,frame=start+s.get('offset',5),until=end+1,
                                   play=s['sound'],bus='拟音',pan=0,db=-3,cue=s.get('chapter',s.get('why'))))
            score.append(dict(shots=[ident],first=start,last=end,style='现场',events=events))
        t+=duration
    need(t*30==len(ticks)*1000 and sum(b-a for _,a,b in cuts)==t,'片尾需对齐整帧')
    need(all(x not in ''.join(row[2] for row in caps) for x in ed.get('mute_words',[])),'残留待删对白')
    shots=[];groups=[]
    def crop_at(f):
        return next((box for start,end,box in ed.get('framing',[]) if start<=f<=end),None)
    for f,(kind,k,title,orig) in enumerate(ticks,1):
        jump=ed.get('transitions',{}).get(str(f))
        if jump:
            need(kind=='original' and groups and k==groups[-1]['key'] and
                 (orig>ticks[f-2][-1]+1 or crop_at(f)!=crop_at(f-1)),'跳剪或景别记录偏离取景 '+str(f))
            title=jump
        if jump or not groups or (kind,k)!=(groups[-1]['kind'],groups[-1]['key']):
            name=f'{len(groups)+1:02d}'
            groups.append(dict(kind=kind,key=k,first=f,last=f,title=title))
            shots.append([f,f,name,title])
        else:groups[-1]['last']=shots[-1][1]=f
    job2=dict(title=ed.get('title',job['title']),fps=30,size=job['size'],id=job['id']+'-recut',
              voice_root=str(base.relative_to(ROOT)),sources=job['sources'],cuts_ms=cuts,captions_ms=caps,shots=shots)
    take=dict(size=960,path='镜头/画面',output='试剪/试看.mp4',frames=f'1:{len(ticks)}',max_hold=1)
    cfg2=dict(text=dict(keywords=cfg['text']['keywords'],notes_ms=[],reading_ms=visual),takes={'draft':take})
    return dict(job=job2,cfg=cfg2,chapters=chapter,score=score,sections=sections,shots=groups,ticks=ticks,total=t)

def record(d,ed,p):
    dump(d/'制作单.json',p['job'])
    dump(d/'后期.json',p['cfg'])
    dump(d/'检查/决定表.json',{k:v for k,v in p.items() if k not in ('job','cfg','ticks')})
    dump(d/'检查/逐帧对应.json',p['ticks'])
    marks=[(0,ed['opening'])]+[(r['start_ms'],str(r['number']).zfill(2)+'  '+r['title']) for r in p['chapters']]
    ffmeta=[';FFMETADATA1'];desc=[]
    for i,(t,title) in enumerate(marks):
        end=(marks[i+1][0] if i<len(marks)-1 else p['total'])
        desc.append(f'{t//60000:02d}:{t//1000%60:02d}.{t%1000:03d}    {title}')
        ffmeta.extend(['[CHAPTER]','TIMEBASE=1/1000',f'START={t}',f'END={end}','title='+title])
    (d/'章节.txt').write_text('\n'.join(desc)+'\n')
    (d/'检查/章节.ffmeta').write_text('\n'.join(ffmeta)+'\n')
    print('片长',p['total'],'毫秒',len(p['ticks']),'帧',len(p['job']['captions_ms']),'条字幕',flush=True)

def edit(ep,d,ed,job,cfg,take,tasks,scenes,cache,run,args):
    p=project(ep,d,ed,job,cfg,scenes)
    if args.part in ('voice',None):
        record(d,ed,p)
        sound(d,p['job'],'voice')
        r=print_mix(d/'声音/对白.wav',d/'声音',p['score'],len(p['ticks']))
        dump(d/'检查/声音版本.json',dict(plan=signature(p['job'],p['score']),mix=digest(d/'声音/混音.wav')))
        print(r['peak_dbfs'])
        if args.part:return
    need(read(d/'制作单.json')==p['job'] and read(d/'后期.json')==p['cfg'],'试剪决定有变化，先重建试版声轨')
    sound(d,p['job'],'bake')
    need(read(d/'检查/声音版本.json')==dict(plan=signature(p['job'],p['score']),mix=digest(d/'声音/混音.wav')),'重新生成试版分轨')
    return picture(ep,d,ed,job,cfg,take,tasks,scenes,cache,run,args,p)


def picture(ep,d,ed,job,cfg,take,tasks,scenes,cache,run,args,p):
    part=args.part
    if part in (None,'clips','chapters'):
        extras(ep,d,ed,p,part,True)
        if part:return
    only=None
    if part=='sample':
        only={k for kind,k,_,_ in p['ticks'][ed.get('sample_from',1)-1:ed['sample_until']] if kind=='original'}
    paths=inputs(ep,d,ed,job,take,tasks,cache,run,args,False,only)
    extra=ed.get('pickup_frames')
    required={i for kind,k,_,i in p['ticks'] if kind=='original' and (only is None or k in only)}
    if extra and not required<=paths.keys():
        # Independent cache for new handles after a trim, leaving the source pass intact.
        supplemental=inputs(ep,d,dict(ed,handles_frames=extra,cache_name='补拍帧'),job,take,tasks,cache,run,args,part!='verify')
        paths.update({i:v for i,v in supplemental.items() if i not in paths})
    need(required<=paths.keys(),'删剪超出已拍素材，请补拍帧 '+str(sorted(required-paths.keys())[:30]))
    additions=extras(ep,d,ed,p,None,False)
    return assemble(d,ed,p,paths,additions,part,tasks)

def extras(ep,d,ed,p,part,write):
    """Original film cuts retain their aspect ratio and credits. No third-party sound."""
    from 多路 import shoot
    paths={};checked=set()
    font=Path('/System/Library/Fonts/STHeiti Medium.ttc')
    for shot in p['shots']:
        ch=shot['kind']=='chapter'
        if not ch and shot['kind']!='film':continue
        if part=='clips' and ch or part=='chapters' and not ch:continue
        k=shot['key'];first=shot['first'];last=shot['last']
        group=('章头' if ch else '引片')+f'{k:02d}'
        folder=d/'素材帧'/group
        folder.mkdir(exist_ok=True,parents=True)
        numbers=list(range(first,last+1))
        if ch:
            src=local(d,ed['chapter_art']);a=p['chapters'][k-1]
            keys=[first,first+10,last]
            spec=dict(type='motion',marks=keys,frames=numbers,first=first,last=last,size=960,
                      src=str(src),key=group,actions=[dict(a,keys=keys)])
            version=signature(spec,digest(src),digest(HERE/'画面.cjs'),digest(HERE/'package-lock.json'))
        else:
            _,_,name,in_ms,title=ed['inserts'][k];original=ed['media'][name]
            side=ed.get('credit_side',{}).get(str(k),'left')
            need(side in ('left','right'),'署名位置只能在左上或右上')
            src=local(ep,original['src'])
            if src not in checked:
                need(digest(src)==original['sha256'],'引片原件变化 '+name)
                checked.add(src)
            version=signature(shot,original,in_ms,digest(font),'原速署名 v1')
            if side!='left':version=signature(version,side)
        meta=folder/'inputs.json'
        old=read(meta) if meta.exists() else {}
        filenames=[f'{i:04d}.png' for i in numbers]
        ok=old.get('hash')==version and all((folder/f).is_file() and old['png'].get(f)==digest(folder/f) for f in filenames)
        if not ok:
            need(write,'需先生成 '+group)
            print(group,shot['title'],first,last,flush=True)
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                stage=Path(tmp)
                if ch:
                    receipt=shoot(ep,dict(spec,hash=version),stage,False,None)
                else:
                    (stage/'credit.txt').write_text(original['credit'])
                    w=original.get('width',960)
                    need(800<=w<=960 and w%16==0,'原片等比取景尺寸有误')
                    tx,rule=('48','36') if side=='left' else ('w-tw-48','920')
                    vf=(f'fps=30,scale={w}:{w*9//16}:flags=lanczos,format=rgb24,pad=960:540:(ow-iw)/2:0:0x0c2024,setsar=1,'
                        f'drawtext=fontfile={font}:textfile=credit.txt:expansion=none:'
                        f'fontsize=23:fontcolor=0xfff5de:x={tx}:y=25:box=1:boxcolor=0x071d25@0.85:boxborderw=10,'
                        f'drawbox=x={rule}:y=15:w=4:h=42:color=0xffbb64:t=fill')
                    subprocess.run(['ffmpeg','-v','error','-nostdin','-xerror','-ss',f'{in_ms/1000:.3f}','-i',str(src),
                        '-map','0:v:0','-an','-vf',vf,'-frames:v',str(len(numbers)),'-threads','3','-start_number',str(first),'%04d.png'],
                        check=True,cwd=stage)
                    receipt=dict(hash=version,png={f:digest(stage/f) for f in filenames},credit=original,source_in_ms=in_ms,credit_side=side)
                for file in filenames:os.replace(stage/file,folder/file)
                dump(meta,receipt)
        paths.update({i:folder/f'{i:04d}.png' for i in numbers})
    return paths

def conform(d,ed,p,paths,adds,limit=0):
    """The edit never filters across a camera cut, trim, freeze or separately credited film."""
    dest=d/'镜头'/('联测' if limit else '画面')
    dest.mkdir(exist_ok=True)
    first=ed.get('sample_from',1) if limit else 1
    active=p['ticks'][first-1:limit or None]
    specs=[]
    for f,(kind,k,title,i) in enumerate(active,first):
        if kind=='original':
            file,shot,medium=paths[i]
            need(shot==k,'源镜号不符')
            box=next((r for a,b,r in ed.get('framing',[]) if a<=f<=b),None)
            native=(medium=='blender')
        else:
            file=adds[f];box=None;native=False
        fn=(file,native,box,k,i)
        if specs and specs[-1][-1][1:4]==fn[1:4] and specs[-1][-1][-1]+1==i:
            specs[-1].append(fn)
        else:specs.append([fn])
    record={};start=first
    for group in specs:
        file,stabilize,box,k,i=group[0]
        tail=start+len(group)-1
        filters=[]
        if stabilize and ed.get('dampen') and len(group)>2:
            p0=ed['dampen'];w=p0['window']
            a=float(p0['a']);b=float(p0['b'])
            need(w%2 and 5<=w<=31 and 0<a<=.1 and 0<b<=.25,'稳定滤镜配置越界')
            filters.extend(['format=gbrp','atadenoise=s='+str(w)+''.join(f':{c}a={a}:{c}b={b}' for c in range(3)),'format=rgb24'])
        if box:
            x,y,w,h=box
            need(0<=x<x+w<=960 and 0<=y<y+h<=540 and w*9==h*16,'取景范围错误')
            filters.extend([f'crop={w}:{h}:{x}:{y}:exact=1','scale=960:540:flags=lanczos'])
        print('剪入',start,tail,k,' '.join(filters),flush=True)
        if not filters:
            for j,(src,*_) in enumerate(group,start):
                target=dest/f'{j:04d}.png'
                if target.exists() and target.samefile(src):continue
                if target.exists():target.unlink()
                os.link(src,target)
        else:
            with tempfile.TemporaryDirectory(dir=dest) as td:
                td=Path(td)
                for j,(src,*_) in enumerate(group,start):os.link(src,td/f'in{j:04d}.png')
                subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-framerate','30','-start_number',str(start),
                        '-i',str(td/'in%04d.png'),'-frames:v',str(len(group)),'-vf',','.join(filters),
                        '-threads','4','-compression_level','2','-start_number',str(start),str(td/'%04d.png')],check=True)
                for f in range(start,tail+1):os.replace(td/f'{f:04d}.png',dest/f'{f:04d}.png')
        start=tail+1
    for f in range(first,first+len(active)):
        file=dest/f'{f:04d}.png'
        record[file.name]=digest(file)
    dump(dest/'inputs.json',dict(hash=signature(active,ed),size=960,png=record))
    return dest

def assemble(d,ed,p,paths,adds,part,tasks):
    take=p['cfg']['takes']['draft'].copy()
    if part!='verify':
        record(d,ed,p)
        limit=ed['sample_until'] if part=='sample' else 0
        dest=conform(d,ed,p,paths,adds,limit)
        if part=='picture':return
        take['path']=str(dest.relative_to(d))
        gen(d,'draft',limit,take=take,first=ed.get('sample_from',1) if limit else 1)
        if limit:return
        # Preserve both the native studio render and a chaptered copy of the very same streams.
        native=d/take['output'];label=ed['label']
        final=d/(ed['title']+'-'+label+'.mp4')
        need(final.parent==d and native!=final,'文件名错误')
        with tempfile.TemporaryDirectory(dir=d/'试剪') as tmp:
            tmp=Path(tmp)/'chapters.mp4'
            subprocess.run(['ffmpeg','-v','error','-xerror','-nostdin','-i',str(native),'-i',str(d/'检查/章节.ffmeta'),
                '-map','0:v:0','-map','0:a:0','-map_metadata','0','-map_chapters','1','-c','copy','-movflags','+faststart',str(tmp)],check=True)
            if final.exists() and digest(final)!=digest(tmp):
                backup=d/'检查'/('试剪前版-'+digest(final)[:12]+'.mp4')
                if not backup.exists():os.link(final,backup)
            os.replace(tmp,final)
        dump(d/'检查/试剪版本.json',dict(movie=final.name,sha256=digest(final),native=digest(native),
              inputs=signature(ed,p,[t['hash'] for t in tasks],digest(d/ed['chapter_art']),digest(d/'声音/混音.wav'),digest(HERE/'合成.py'),digest(HERE/'字幕.swift'))))
    return verify_cut(d,ed,p,tasks)


def retime(d,ed,p):
    """Derive a screening sheet only for actions visible in this cut, including chapter and film joins."""
    origin=read(d.parent.parent/'画面.json')['shots']
    ticks=p['ticks']
    job=p['job']
    plan=dict(version=3,shots={})
    for j,(start,end,ident,title) in enumerate(job['shots']):
        g=p['shots'][j];k=g['key'];typ=g['kind']
        before=job['shots'][j-1][3] if j else '开场'
        nxt=job['shots'][j+1] if j+1<len(job['shots']) else None
        after=nxt[3] if nxt else '片尾'
        acts=[]
        r=dict(before=before,handoff=after,after=title,actions=acts)
        main=[start,(start+end)//2,end]
        if typ=='original':
            s=origin[k];r['type']=s['type']
            r['test']=ed.get('shot_notes',{}).get(k,'检查删接处的动作和字音，确认无画外接话。')
            r['why']=f'保留源镜 {k} 的相应区间'
            if s['type'] in MEDIA:
                r.update({key:s[key] for key in ('read','source','proves') if key in s})
            for m,act in enumerate(s['actions']):
                lo,mid,hi=act['keys']
                shown=[f for f in range(start,end+1) if lo<=ticks[f-1][-1]<=hi]
                if len(shown)<4:continue
                cue,move=ed.get('direction',{}).get(f'{k}.{m+1}',[act['cue'],act['move']])
                middle=min(shown[1:-1],key=lambda f:abs(ticks[f-1][-1]-mid)) if ticks[shown[0]-1][-1]<=mid<=ticks[shown[-1]-1][-1] else shown[len(shown)//2]
                box=next((z for a,b,z in ed.get('framing',[]) if a<=middle<=b),None)
                focus=act['focus'] if not box else [100,65,1720,855]
                line=[ln for a,b,ln in job['captions_ms'] if b*30>(shown[0]-1)*1000 and a*30<shown[-1]*1000]
                if norm(cue) not in norm(''.join(line)):cue=line[0] if line else title
                acts.append(dict(cue=cue,beat=k,move=move,keys=[shown[0],middle,shown[-1]],focus=focus))
            if not acts:acts.append(dict(cue=title,keys=main,beat=k,move=title,focus=[80,85,1760,825]))
            for act in acts:
                adjust=ed.get('cut_focus',{}).get(str(act['keys'][0]))
                if adjust:
                    act['move']=adjust['move']
                    if 'box' in adjust:
                        x,y,w,h=adjust['box']
                        need(0<=x<x+w<=1920 and 0<=y<y+h<=1080,'焦点超出画幅')
                        act['focus']=adjust['box']
            r['after']=acts[-1]['move']
        elif typ=='chapter':
            r.update(type='motion',why='停下前一段讲述，给出章号和本章问题。',test='缩图读题，确认停顿与下一句之间没有叠字。')
            acts.append(dict(beat='章 '+str(k),cue=title,move='章名、物件和进度星点一开始就在，笔迹写完收住。',keys=[start,start+12,end],focus=[114,605,1110,150]))
        else:
            _,_,name,ms,where=ed['inserts'][k]
            src=ed['media'][name]
            r.update(type='screen',why=title,source=src['url'],proves=src['credit'],test='署名和原字可见，切点与发音一致。')
            acts.append(dict(beat=name,cue=where,move=f'原速，取材文件从 {ms/1000:.3f} 秒起，保留 {end-start+1} 帧。',keys=main,focus=[110,143,1710,760]))
        r['soundInfo']='章间停顿，只留拟音。' if typ=='chapter' else '沿用已选原声，按试剪时钟核对分轨。'
        if nxt:r['outgoing']=dict(left=ident,right=nxt[2],cut=[end,end+1],title=title+' → '+after,
                                    out=title,land=after,details=[f'试剪切点 {end/30:.3f} 秒'])
        plan['shots'][ident]=r
    need(not any(s in json.dumps(plan,ensure_ascii=False) for s in ed.get('mute_words',[])),'试剪镜表残留画外称呼')
    return plan

def verify_cut(d,ed,p,tasks):
    from 审看 import verify
    proof=read(d/'检查/试剪版本.json')
    final=local(d,proof['movie'])
    expected=signature(ed,p,[t['hash'] for t in tasks],digest(d/ed['chapter_art']),digest(d/'声音/混音.wav'),digest(HERE/'合成.py'),digest(HERE/'字幕.swift'))
    need(proof['inputs']==expected and digest(final)==proof['sha256'],'试版或输入变化，重新合成')
    take=dict(p['cfg']['takes']['draft'],output=final.name)
    data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_chapters','-of','json',str(final)]))['chapters']
    chapters=[(0,ed['opening'])]+[(r['start_ms'],str(r['number']).zfill(2)+'  '+r['title']) for r in p['chapters']]
    need(len(data)==len(chapters),'写入章节数不符')
    for row,(t,title) in zip(data,chapters):
        need(abs(float(row['start_time'])*1000-t)<=1.01 and row['tags']['title']==title,'章节落点或名称不符 '+title)
    dump(d/'检查/章节实测.json',data)
    plan=retime(d,ed,p)
    dump(d/'试剪镜表.json',plan)
    verify(d,p['job'],plan,take,'draft',proof,None)
    shutil.copyfile(d/'声音/字幕.srt',d/'字幕.srt')
    sheet=[]
    for a,b,s in p['job']['captions_ms']:
        reading=any(lo<=a<hi for lo,hi,_ in p['cfg']['text']['reading_ms'])
        sheet.append(('〔屏显〕' if reading else '')+s)
    (d/'试剪台词.txt').write_text('\n'.join(sheet)+'\n')
    print('本机删剪试版已输出，未写入正式交付。',final)

    navigation(d,ed,p,final)

def navigation(d,ed,p,final):
    sections=[[0,ed.get('opening_display',ed['opening'])]]+[[r['start_ms'],r['title']] for r in p['chapters']]
    anchors={}
    for shot in p['shots']:
        if shot['kind']=='film':
            name=ed['inserts'][shot['key']][2]
            anchors.setdefault(name,round((shot['first']-1)*1000/30))
    links=[[title,anchors[name]] for name,title in ed.get('shortcuts',{}).items()]
    poster='检查/播放器静帧.png'
    still=d/'镜头/画面'/f"{ed.get('poster_frame',1):04d}.png"
    shutil.copyfile(still,d/poster)
    data=dict(sections=sections,excerpts=links,title=p['job']['title'],movie=final.name,total=p['total'],poster=poster)
    data['comparisons']=[f.name for f in sorted(d.glob('*稳定性对照.mp4')) if f.is_file() and not f.is_symlink()]
    page=(HERE/'剪辑/分章看样.html').read_text().replace('__STUDIO_CHAPTERS__',json.dumps(data,ensure_ascii=False).replace('<',r'\u003c'))
    (d/'分章试看.html').write_text(page)
