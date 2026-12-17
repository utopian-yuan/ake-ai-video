"""Compare renderings of a v3 cross-media insert between verified dialogue plates, offline."""
from pathlib import Path
import json,os,shutil,subprocess,tempfile
from 镜表 import ROOT,HERE,local,need,read,digest,signature,media,marks,check_focus,validate_topic
from 分镜 import validate,original
from 画材 import recording,uri
from 对白 import dump
from 取材边界 import exclude_company,check
from 多路 import frame_cache,stills
from 合成 import gen
from 验片 import checks
from 无声试排 import preview_board
from 剪辑.对照 import KIT,source,stream

def assets(ep):
    spec,plan=[read(ep/p) for p in ('剪辑.json','画面.json')]
    exclude_company(spec);check(ep,plan);original(ep,plan);validate_topic(plan)
    need(spec['study']=='cross' and spec['fps']==30,'需指定跨场对照及 30fps')
    origin=local(ROOT/'作品',spec['origin'])
    need(origin.parent==ROOT/'作品' and origin!=ep,'原片与本次试剪分目录')
    report=read(origin/'检查/剪辑实测.json')
    study,previous,job,bake,base,take,meta,angles=source(origin)
    need(spec['version']=='C' and take['size']==spec['size'],'由已验证的 C 版及原机位进入跨场试剪')
    need(digest(origin/'声音/混音.wav')==read(origin/'声音/落点.json')['mix_sha256'],'混音版本不符')
    need(digest(origin/'试剪/C-剪辑与拟音.mp4')==report['versions']['C']['movie'],'片源版本不符')
    paths={}
    for a,b,name,_ in previous['edits']:
        folder,index=base,meta
        if name!='原镜':
            token=report['angles'][name]
            folder=local(origin,'镜头/'+name+'-'+token[:12]);index=read(folder/'来源.json')
            need(index['source']==token,'补拍机位不同步')
        for f in range(a,b+1):
            p=folder/f'{f:04d}.png'
            need(digest(p)==index['png'][p.name],'表演帧有变动 '+p.name)
            paths[f]=p
    # The original plate cache inserts extra camera frames first, then the base sequence.
    order=[f for frames in angles.values() for f in frames]
    order+=sorted(set(paths)-set(order))
    need(signature([digest(paths[f]) for f in order])==report['inputs_sha256'],'机位顺序不符')
    captions=[]
    spans=spec['sound_spans'];prev=out=0
    for a,b,k in spans:
        need(a==prev+1 and k>out and a<=b,'原声不可重排或覆盖')
        prev=b;out=k+b-a
    need(prev==len(paths) and out==spec['shots'][-1][1],'原声首尾不完整')
    for lo,hi,text in job['captions_ms']:
        fit=[round((k-a)*1000/30) for a,b,k in spans if lo*30>=(a-1)*1000 and hi*30<=b*1000]
        need(len(fit)==1,'禁止切断台词 '+text)
        captions.append([lo+fit[0],hi+fit[0],text])
    job=dict(title=spec['title'],size=job['size'],fps=30,shots=spec['shots'],experiment=job['experiment'],
             character=job['character'],captions_ms=captions)
    validate(plan,job)
    prev=0;actor={};layers=[];rec=[]
    for start,end,k,title in job['shots']:
        s=plan['shots'][k]
        need(start==prev+1 and end>start,'镜头必须首尾相接 '+k)
        prev=end;last=start-1
        for a in s['actions']:
            check_focus(a,k)
            x,y,z=a['keys']
            need(last<x<y<z<=end,'动作越界 '+k)
            last=z
        if s['type']=='blender':
            need(s['acting'] in ('speak','react') and s['actor'],'主角需要表演标记')
            for f in range(start,end+1):
                q=f-start+s['plate']
                need(any(a<=q<=b and q-a+new==f for a,b,new in spans),'原声与表演不对齐')
                actor[f]=paths[q]
            continue
        if s['type']=='screen':
            recording(ep,plan,s,s['component'],start)
            rec.append(dict(first=start,last=end,key=k,src=str(local(ep,s['src'])),type='screen',size=1920,
                crop=media(ep,k,s,end-start+1),start=s['in_ms'],frames=list(range(start,end+1))))
        else:need(s['type'] in ('motion','whiteboard') and s['src']==spec['stage'],'检查过渡镜头源')
        layers.append((start,end,k))
    need(len(rec)==1,'每个对照段选取一段实录')
    return spec,plan,job,origin,actor,layers,rec[0]

def inputs(ep,spec,plan,rec):
    with tempfile.TemporaryDirectory(dir=ep/'检查') as folder:
        raw=Path(folder);stills(rec,raw)
        frames={};images=[]
        mapping={}
        for f in rec['frames']:
            p=raw/f'{f:04d}.png';h=digest(p)
            if h not in frames:
                frames[h]=len(images);images.append(uri(p))
            mapping[f]=frames[h]
    return dict(camera=uri(local(ep,spec['aperture'])),index=mapping,frames=images,head=rec['first'],tail=rec['last'],
                pairs=plan['pairs'],shots=plan['shots'],cuts=spec['shots'])

def build(ep,spec,info,label):
    need(label in ('A','B','C'),'未知对照版本')
    p=local(ep,spec['stage']);text=p.read_text()
    need(text.count('/*STAGE*/')==1,'源页需要一个 STAGE 数据插槽')
    if label=='C':
        cue=spec['overlap']
        k=cue['shot']
        j=next(i for i,r in enumerate(spec['shots']) if r[2]==k)
        a,b,_,_=spec['shots'][j]
        after=spec['shots'][j+1][2]
        count=cue['frames']
        need(0<count<=b-a+1 and info['shots'][after]['type']=='blender','用下一镜真实表演补足掠镜')
        first=info['shots'][after]['plate']
        origin=local(ROOT/'作品',spec['origin'])
        _,_,_,_,base,_,meta,_=source(origin)
        desk={}
        for i in range(count):
            q=base/f'{first-count+i:04d}.png'
            need(digest(q)==meta['png'][q.name],'掠镜底帧来源变化')
            desk[b-count+i+1]=uri(q)
        info=dict(info,desk=desk,frames=[],index={},camera=info['camera'])
        text=text.replace("B=data.mode==='B'","B=data.mode!=='A'").replace("alpha:false","alpha:true")
        text=text.replace('</script>',local(ep,cue['script']).read_text()+'\n</script>')
        # This insert starts on the empty notebook. No editor pixels are shown.
        info['frames']=[info['camera']]
        info['index']={info['tail']:0}
    html=text.replace('/*STAGE*/',json.dumps(dict(info,mode=label),ensure_ascii=False).replace('<','\\u003c'))
    target=ep/'检查'/('内嵌-'+label+'.html')
    target.write_text(html)
    return target

def preview(ep,frames,labels='AB'):
    spec,plan,job,origin,actor,layers,rec=assets(ep)
    info=inputs(ep,spec,plan,rec)
    for label in labels:
        src=build(ep,spec,info,label)
        out=ep/'检查'/('试排'+label);out.mkdir(exist_ok=True)
        need(all(f not in actor and 1<=f<=job['shots'][-1][1] for f in frames),'试排选择跨画材帧')
        task=dict(out=str(out),src=str(src),size=768,type='motion',marks=[frames[0],frames[-1],frames[-1]],
                  frames=frames,first=frames[0],last=frames[-1],actions=plan['shots'][rec['key']]['actions'])
        subprocess.run(['node',HERE/'画面.cjs'],input=json.dumps(task),text=True,check=True)

def layers_for(ep,spec,plan,info,actor,layers,label,run,verify):
    src=build(ep,spec,info,label);sha=digest(src)
    take=dict(path='试剪/桥接帧-'+label,size=spec['size'])
    todo=[]
    for a,b,k in layers:
        # Composite only in this labelled study. Preserve screen source and extraction independently.
        s=plan['shots'][k]
        task=dict(key=k,first=a,last=b,src=str(src),type='motion' if s['type']=='screen' else s['type'],
                  actions=s['actions'],frames=list(range(a,b+1)),marks=marks(s),size=spec['size'])
        task['hash']=signature(task,sha,digest(HERE/'画面.cjs'),digest(HERE/'package-lock.json'))
        todo.append(task)
    frame_cache(ep,take,todo,'verify' if verify else 'render',False,run)
    n=spec['shots'][-1][1]
    return [actor.get(i,ep/take['path']/f'{i:04d}.png') for i in range(1,n+1)]

def render_plates(ep,run,verify=False):
    spec,plan,job,origin,actor,layers,rec=assets(ep)
    info=inputs(ep,spec,plan,rec)
    versions=spec['variants']
    need(len(versions)==(3 if 'overlap' in spec else 2) and all(label.startswith(x+'-') and Path(label).name==label for x,label in zip('ABC',versions)),'检查 A、B 及可选的掠镜版')
    paths={label[0]:layers_for(ep,spec,plan,info,actor,layers,label[0],run,verify) for label in versions[:2]}
    if 'overlap' in spec:
        item=next(i for i in layers if i[2]==spec['overlap']['shot'])
        change=layers_for(ep,spec,plan,info,actor,[item],'C',run,verify)
        paths['C']=paths['B'].copy()
        paths['C'][item[0]-1:item[1]]=change[item[0]-1:item[1]]
    return spec,plan,job,origin,paths

def compare(ep,run):
    from 剪辑.过场声 import mix
    spec,plan,job,origin,plates=render_plates(ep,run)
    out=ep/'试剪';audit=ep/'检查'
    mix(ep,spec,origin)
    n=job['shots'][-1][1]
    data=dict(variants=spec['variants'],regions=spec['regions'],fps=30,frames=n,title=spec['title'],hints=spec['hints'])
    need(all(1<=a<b<=n and name.strip() for a,b,name in data['regions']),'区间越界')
    need(len(data['hints'])==len(data['variants']),'请给每版写观察点')
    results={}
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp)
        project=tmp/'试剪';qa=tmp/'检查';audio=tmp/'声音'
        for d in [project,qa,audio]:d.mkdir()
        dump(tmp/'制作单.json',job)
        dump(tmp/'后期.json',dict(qa_seconds=[(m-1)/30 for s in plan['shots'].values() for a in s['actions'] for m in a['keys']]))
        dump(audio/'时间线.json',dict(frames=n))
        shutil.copyfile(ep/'声音/混音.wav',audio/'混音.wav')
        for name in spec['variants']:
            label=name[0]
            folder=project/label;folder.mkdir()
            for i,p in enumerate(plates[label],1):os.link(p,folder/f'{i:04d}.png')
            dump(folder/'inputs.json',dict(size=spec['size']))
            video=project/(name+'.mp4')
            version=dict(path='试剪/'+label,output=str(video.relative_to(tmp)),frames=f'1:{n}',size=spec['size'],max_hold=1,clean=True)
            gen(tmp,'draft',0,take=version)
            report,_=checks(tmp,'有声试镜',take=version)
            results[label]=dict(movie=report['sha256'],video=stream(video,'v'),audio=stream(video,'a'),
                                lufs=report['integrated_lufs'],true_peak=report['true_peak_db'])
            print(name,results[label]['lufs'],'LUFS',results[label]['true_peak'],'dBTP',flush=True)
            for p in qa.glob('有声试镜-*'):p.rename(qa/p.name.replace('有声试镜-',label+'-'))
        need(len(set(r['audio'] for r in results.values()))==1 and len(set(r['video'] for r in results.values()))==len(results),'需要同声轨，不同过场')
        need(results['B']['true_peak']<=-1,'输出声音余量不足')
        need(spec==read(ep/'剪辑.json') and plan==read(ep/'画面.json'),'制作中途改动了剪辑或分镜')
        need(read(ep/'声音/落点.json')['mix']==digest(audio/'混音.wav'),'合成期间混音有变化')
        page=(KIT/'对照.html').read_text().replace('/*DATA*/',json.dumps(data,ensure_ascii=False).replace('<','\\u003c'))
        (project/'对照.html').write_text(page)
        same=[i for i,(x,y) in enumerate(zip(plates['A'],plates['B']),1) if x==y]
        aux={}
        if 'overlap' in spec:
            cue=spec['overlap']
            a,b,_,_=next(x for x in job['shots'] if x[2]==cue['shot'])
            different=[f for f,(x,y) in enumerate(zip(plates['B'],plates['C']),1) if x!=y and digest(x)!=digest(y)]
            need(different and min(different)>=a and max(different)<=b,'B C 差异溢出对照镜头')
            aux=dict(changed_input_frames=different,script=digest(local(ep,cue['script'])))
        preview_board(ep,job,plan,project/(spec['variants'][-1]+'.mp4'))
        dump(qa/'剪辑实测.json',dict(versions=results,frames=n,description='有声过场对照，无发布状态',identical_audio=True,
             shared_actor_frames=len(same),overlap=aux,cuts=spec['shots'],voice_spans=spec['sound_spans'],source=spec['origin'],
             native_material=[s['sha256'] for s in plan['shots'].values() if s['type']=='screen'],
             inputs=signature(spec,plan,*[digest(local(ep,spec[k])) for k in ['aperture','stage','audio']])))
        for p in qa.iterdir():p.replace(audit/p.name)
        for p in project.iterdir():
            if p.is_file():p.replace(out/p.name)
    print('有声过场对照',out/'对照.html')
