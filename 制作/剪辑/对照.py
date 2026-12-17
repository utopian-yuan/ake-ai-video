"""Shot and sound comparisons on the exact 自定义角色 sample clock. No episode approval or network access."""
from pathlib import Path
import os,shutil,subprocess,tempfile,json
from 镜表 import ROOT,HERE,read,digest,signature,need,local
from 对白 import dump
from 表演.试拍 import inspect_frame,source_id,voiced_stamp
from 取材边界 import exclude_company
from 多路 import sound
KIT=HERE/'剪辑'
ANGLE=KIT/'补机位.py'

def source(ep):
    spec=read(ep/'剪辑.json')
    exclude_company(spec)
    src=local(ROOT/'作品',spec['source'])
    need(src.parent==ROOT/'作品' and src!=ep,'试剪与对照片分目录')
    job=read(src/'制作单.json')
    exclude_company(job)
    need(job.get('character') and job.get('experiment',{}).get('dialogue') is True,'先选 自定义角色 对白试镜')
    need(job['fps']==30,'对照片帧率须为 30')
    sound(src,job,'sample')
    meta=read(src/'检查/逐帧姿势.json')
    take=meta['take']
    base=local(src,take['path'])
    bake=src/'镜头/镜头工程.blend'
    token=voiced_stamp(src)
    need(meta['inputs']==token and meta['hash']==source_id(bake,token,take),'原试镜已变化，先重新核对源帧')
    n=job['shots'][-1][1]
    need(len(meta['png'])==n,'需要完整逐帧素材')
    start=1;angles={}
    for a,b,key,reason in spec['edits']:
        need(type(a)==type(b)==int and a==start and a<=b<=n and reason.strip(),'剪点需连续且写明切换原因')
        if key!='原镜':
            need(key in spec['angles'] and key.isalnum(),'缺少机位或名称含路径符号')
            angles.setdefault(key,[]).extend(range(a,b+1))
        start=b+1
    need(start==n+1,'剪点未覆盖全长')
    return src,spec,job,bake,base,take,meta,angles

def plates(ep,run,gpu=False):
    src,spec,job,bake,base,take,meta,angles=source(ep)
    paths={};proof={}
    for key,fs in angles.items():
        camera=spec['angles'][key]
        tag=signature(camera,digest(ANGLE),meta['hash'],gpu)
        out=ep/'镜头'/(key+'-'+tag[:12]);out.mkdir(parents=True,exist_ok=True)
        info=out/'来源.json'
        state=read(info) if info.exists() else dict(source=tag,png={})
        need(tag==state['source'],'机位来源变化')
        new=[]
        for f in fs:
            p=out/f'{f:04d}.png'
            if not p.exists():new.append(f)
            else:need(digest(p)==state['png'].get(p.name),'补拍帧被改动 '+p.name)
            paths[f]=p
        if new:
            with tempfile.TemporaryDirectory(dir=out) as folder:
                run('blender','-b',bake,'--python-exit-code','1','-P',ANGLE,
                    *(['-P',HERE/'表演/金属.py'] if gpu else []),'-o',Path(folder)/'####','-f',','.join(map(str,new)),
                    '--',ep/'剪辑.json',meta['inputs'],key,take['size'],take['samples'])
                need(spec==read(ep/'剪辑.json'),'补拍中途剪辑单变化')
                for f in new:
                    name=f'{f:04d}.png';p=Path(folder)/name
                    state['png'][name]=inspect_frame(p,bake,f,take)
                for f in new:(Path(folder)/paths[f].name).replace(paths[f])
                dump(info,state)
        proof[key]=tag
        print('补机位',key,len(fs),'帧，本次渲染',len(new),flush=True)
    for f in range(1,job['shots'][-1][1]+1):
        p=base/f'{f:04d}.png'
        need(meta['png'].get(p.name)==digest(p),'原片帧被改动 '+p.name)
        paths.setdefault(f,p)
    return paths,proof

NAMES=['A-原版','B-只改剪辑','C-剪辑与拟音']
def stream(movie,kind):
    return subprocess.check_output(['ffmpeg','-nostdin','-v','error','-i',str(movie),'-map',f'0:{kind}:0',
        '-c','copy','-f','hash','-hash','sha256','-'],text=True).strip().split('=')[-1]

def cuts(job,spec):
    # Rejoin consecutive plates photographed through the same lens, even across an old cut.
    def angle(frame,key):
        if key=='原镜':
            return next(k for a,b,k,_ in job['shots'] if a<=frame<=b)
        settings=spec['angles'][key]
        return angle(settings['match'],'原镜') if 'aim' not in settings else key
    spans=[]
    for start,last,key,why in spec['edits']:
        for f in range(start,last+1):
            lens=angle(f,key)
            if spans and spans[-1][3]==lens:spans[-1][1]=f
            else:spans.append([f,f,'E'+str(len(spans)+1),lens])
    return spans

def compare(ep,run,gpu=False):
    from 剪辑.拟音 import design
    from 验片 import checks
    from 合成 import gen
    src,spec,job,bake,base,take,meta,angles=source(ep)
    original=src/'试剪/有声试镜.mp4'
    source_hash=read(src/'检查/有声试镜-实测.json')['sha256']
    need(digest(original)==source_hash,'原片与实测不同')
    paths,proof=plates(ep,run,gpu)
    new=cuts(job,spec)
    sound_spec=ep/'声音/声音设计.json'
    source_key=signature(spec,source_hash,proof,digest(sound_spec),digest(KIT/'拟音.py'))
    marks=spec.get('regions',[])
    need(all(1<=a<b<=len(paths) and title for a,b,title in marks),'对照区间错误')
    out=ep/'试剪';out.mkdir(exist_ok=True)
    qa=ep/'检查';qa.mkdir(exist_ok=True)
    results={}
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp)
        temp=tmp/'试剪'
        links=temp/'表演帧'
        links.mkdir(parents=True)
        speech=tmp/'声音';speech.mkdir()
        checks_dir=tmp/'检查';checks_dir.mkdir()
        for f,p in paths.items():os.link(p,links/p.name)
        n=len(paths)
        dump(links/'inputs.json',dict(size=take['size']))
        dump(tmp/'后期.json',dict(qa_seconds=[(f-1)/job['fps'] for f in spec.get('check_frames',[])]))
        shutil.copyfile(src/'声音/时间线.json',speech/'时间线.json')
        shutil.copyfile(src/'声音/混音.wav',speech/'混音.wav')
        for i,key in enumerate(NAMES):
            label=key[0]
            dump(tmp/'制作单.json',dict(job,shots=job['shots'] if i==0 else new))
            video=temp/(key+'.mp4')
            version=dict(path='试剪/表演帧',output=str(video.relative_to(tmp)),frames=f'1:{n}',size=take['size'],max_hold=1,clean=True)
            if i==0:shutil.copyfile(original,video)
            elif i==1:gen(tmp,'draft',0,take=version)
            else:
                design(src,sound_spec,speech,job['fps'])
                subprocess.run(['ffmpeg','-v','error','-nostdin','-y','-i',str(temp/(NAMES[1]+'.mp4')),
                    '-i',str(speech/'混音.wav'),'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac',
                    '-b:a','192k','-ar','48000','-t',str(n/job['fps']),'-movflags','+faststart',str(video)],check=True)
            report,_=checks(tmp,'有声试镜',take=version)
            results[label]=dict(movie=report['sha256'],video=stream(video,'v'),audio=stream(video,'a'),
                                lufs=report['integrated_lufs'],true_peak=report['true_peak_db'])
            print(key,results[label]['lufs'],'LUFS',results[label]['true_peak'],'dBTP',flush=True)
            for p in checks_dir.glob('有声试镜-*'):p.rename(checks_dir/p.name.replace('有声试镜-',label+'-'))
        a,b,c=results.values()
        need(a['audio']==b['audio']!=c['audio'] and a['video']!=b['video']==c['video'],'未能隔离画面与声音变量')
        need(abs(a['lufs']-c['lufs'])<=.5 and c['true_peak']<=-1,'对比响度偏差过大或峰值余量不足')
        need(source_key==signature(read(ep/'剪辑.json'),digest(original),proof,digest(sound_spec),digest(KIT/'拟音.py')),'制作中途输入发生变化')
        data=dict(variants=NAMES,regions=marks,fps=job['fps'],frames=n)
        page=(KIT/'对照.html').read_text().replace('/*DATA*/',json.dumps(data,ensure_ascii=False).replace('<','\\u003c'))
        dump(checks_dir/'剪辑实测.json',dict(source=spec['source'],signature=source_key,shots=new,
             inputs_sha256=signature([digest(p) for p in paths.values()]),angles=proof,
             frames={k:len(v) for k,v in angles.items()},versions=results,identical_audio='A B',identical_video='B C'))
        (temp/'对照.html').write_text(page)
        for p in checks_dir.iterdir():p.replace(qa/p.name)
        for name in ('落点.json','环境.wav','拟音.wav','混音.wav'):(speech/name).replace(ep/'声音'/name)
        for p in temp.iterdir():
            if p.is_file():p.replace(out/p.name)
    print('后期对照',out/'对照.html','不登记审看与交付')
