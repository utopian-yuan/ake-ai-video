"""本地角色镜头的排演、发音、烘焙和逐帧检查。"""
from pathlib import Path
import re, tempfile
import numpy as np
from 对白 import dump,pcm
from 合成 import stamps
from 镜表 import HERE,ROOT,MEDIA,check_sync,digest,local,marks,media,need,norm,read,signature
from 多路 import sound, frame_cache as cache
from 表演.发音 import SHAPES,viseme
from 取材边界 import exclude_company
KIT=HERE/'表演'
CAMERA=KIT/'补拍.py'
BAKER=KIT/'正片烘焙.py'
VALIDATOR=KIT/'正片检查.py'
SCENE='镜头/镜头工程.blend'
TRACK='声音/口型.json'

def route(job,plan):
    shots=[(k,s) for k,s in plan['shots'].items() if s['type']=='blender']
    if not shots:return False
    need(plan['version']==3,'三维请用 v3 镜表')
    need(job.get('character'),'请为本期创建自己的角色或填写 character 为 placeholder，见角色/README.md')
    for k,s in shots:
        need(s.get('actor') is True and s.get('acting') in ('speak','react'),
             k+' 请明确 actor 为 true，acting 选 speak 或 react')
    return True

def full_rate(job,plan,take):
    # Silent reaction shots also need the actual blink and contact frames.
    spans=[f'{a}:{b}' for a,b,k,_ in job['shots'] if plan['shots'][k]['type']=='blender']
    return dict(take,frames=','.join([take['frames'],*spans]))

def ranges(job,plan,mode):
    return [(a,b) for a,b,k,_ in job['shots'] if plan['shots'][k].get('acting')==mode
            and plan['shots'][k]['type']=='blender']

def articulation(ep,job,plan,clock):
    """Use the edited clock. Onsets in dialogue shots select the words that need articulation."""
    spans=ranges(job,plan,'speak')
    n=clock['frames']
    live=np.zeros(n,dtype=bool)
    for a,b in spans:live[a-1:b]=True
    rows=[]
    if spans:
        lines=local(ep,'原稿/发音落点.txt').read_text()
        exclude_company(lines)
        for row in lines.splitlines():
            parts=row.split('#')[0].split()
            if not parts:continue
            need(len(parts)==5,'每行填字或词、拼音、起音、主元音、收音毫秒')
            text,syllable,*t=parts
            a,m,b=map(int,t)
            need(norm(text) and re.fullmatch('[a-z]+',syllable) and (not rows or rows[-1][-1]<=a)
                 and 0<=a<m<b<=clock['duration_ms'],'发音行次序或时间不对 '+text)
            rows.append((text,syllable,a,m,b))
        # A word crossing a cut belongs to every visible speaking portion.
        chars=[(c['char'],c['start_ms'],c['end_ms']) for c in clock['characters'] if norm(c['char'])]
        def onscreen(t,u):
            return any(t*30<b*1000 and u*30>(a-1)*1000 for a,b in spans)
        visible=[c for c in chars if onscreen(c[1],c[2])]
        selected=[r for r in rows if onscreen(r[-3],r[-1])]
        utterance=lambda items: norm(''.join(r[0] for r in items))
        need(selected and utterance(selected)==utterance(visible),'发音表与出镜说话的字不符，请按剪后时间校准')
        rows=selected
        times=[(t,u) for s,t,u in visible for _ in norm(s)]
        cursor=0
        for word,_,a,m,b in rows:
            last=cursor+len(norm(word))-1
            need(abs(times[cursor][0]-a)<=180 and abs(times[last][1]-b)<=180,
                 '发音落点偏离时间线 '+word+'，先核原声和剪点')
            cursor=last+1
    wav=pcm(ep/'声音/对白.wav')
    keys={};notes=[]
    def pose(ms,shape=None,amount=1.):
        v=np.zeros(len(SHAPES))
        if shape:v[SHAPES.index(shape)]=amount
        keys[round(ms)]=v
    pose(-100)
    pose(0)
    for i,(word,py,a,m,b) in enumerate(rows):
        vowel=viseme(py);close=py[0] in 'bpm'
        prev=rows[i-1][-1] if i else -100
        nxt=rows[i+1][2] if i+1<len(rows) else b+200
        part=wav[48*a:48*b]
        db=20*np.log10(1e-6+np.sqrt(np.mean(part**2)))
        strength=float(np.clip(.95+(db+18)*.017,.57,1.))
        if a-prev>=95:pose(max(0,a-70))
        if close:
            pose(a-18,'M');pose(a+min(33,(m-a)*.43),'M')
        elif py.startswith('f'):pose(a,'F',.96)
        elif py[0] in 'sxqjy':pose(a-6,'I',.66)
        elif py[0]=='w':pose(a-12,'U',.88)
        elif a-prev>70:pose(a-5,vowel,.33*strength)
        else:pose(a-3,vowel,.37*strength)
        first_open=a+1+(round(min(33,(m-a)*.43)) if close else 0)
        pose(max(first_open,m-12),vowel,strength)
        if b-m>=70:pose(b-37,'I' if py.endswith('i') and vowel=='A' else vowel,.78*strength)
        if nxt-b>=95:pose(b+15)
        notes.append(dict(char=word,pinyin=py,ms=[a,m,b],form=vowel,closure=close))
    pose(clock["duration_ms"])
    pose(n*1000/30+100)
    times=sorted(keys);track=[]
    for frame in range(n):
        value=np.zeros(len(SHAPES))
        if live[frame]:
            t=(frame+.5)*1000/30
            j=int(np.searchsorted(times,t,side='right'))
            a,b=times[j-1:j+1]
            u=(t-a)/(b-a);u=u*u*(3-2*u)
            value=keys[a]*(1-u)+keys[b]*u
        track.append(dict(zip(SHAPES,value.round(5).tolist())))
    for note in notes:
        if note['closure']:
            f=note['ms'][0]*30//1000
            if live[f]:track[f]={k:float(k=='M') for k in SHAPES}
    return dict(fps=30,source=digest(ep/'声音/对白.wav'),notes=notes,weights=track)

def assets(ep,job):
    name=job['character']
    if name=='placeholder':
        return None,KIT/'占位.py'
    need(re.fullmatch(r'角色/[\w-]+/[\w-]+',name),'角色路径请用 角色/名称/版本')
    model=local(ROOT,name+'/角色.blend')
    script=local(ep,'镜头/导演.py')
    need(model.parent==ROOT/name and model.is_file() and script.is_file(),
         '缺本地模型或导演脚本，请先创建角色与动作，见角色/README.md')
    return model,script


def identity(ep,job,plan,track):
    model,script=assets(ep,job)
    files=[script,HERE/'setkit.py',KIT/'发音.py',BAKER,VALIDATOR,Path(__file__)]
    if model:files.append(model)
    if not job.get('experiment',{}).get('silent'):
        files.append(ep/'声音/时间线.json')
        if ranges(job,plan,'speak'):files.append(ep/'原稿/发音落点.txt')
    if (ep/'镜头/接触检查.py').is_file():files.append(local(ep,'镜头/接触检查.py'))
    for name in job.get('acting_inputs',[]):files.append(local(ep,name))
    return signature(job,plan,track,[digest(p) for p in files])

def binding(ep,key):
    report=read(ep/'检查/表演实测.json')
    need(report['source']==key and report['tested'] and not report['issues'],'自定义角色 动作需要重新 bake')
    return dict(source=key,bake=digest(ep/SCENE),track=digest(ep/TRACK),proof=digest(ep/'检查/表演实测.json'))

def bake(ep,run):
    job,plan=[read(ep/p) for p in ('制作单.json','画面.json')]
    need(route(job,plan),'请指定三维镜头')
    model,script=assets(ep,job)
    if job.get('experiment',{}).get('silent'):
        need(not ranges(job,plan,'speak'),'无声试镜使用 react')
        value=dict(fps=30,notes=[],weights=[dict.fromkeys(SHAPES,0.)]*job['shots'][-1][1])
    else:
        value=articulation(ep,job,plan,read(ep/'声音/时间线.json'))
    key=identity(ep,job,plan,value)
    for folder in ('检查','镜头'):(ep/folder).mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ep/'镜头') as tmp:
        staging=Path(tmp)
        dump(staging/'口型.json',value)
        run('blender','-b','--factory-startup','--disable-autoexec',*([model] if model else []),
            '--python-exit-code','1','-P',BAKER,'--',ep,staging,key,script)
        run('blender','-b','--disable-autoexec',staging/'镜头工程.blend','--python-exit-code','1','-P',VALIDATOR,'--',ep,staging,key)
        need(identity(ep,read(ep/'制作单.json'),read(ep/'画面.json'),value)==key,'排演中途输入发生变化')
        old=ep/SCENE
        if old.is_file():
            import shutil
            copy=ep/'镜头'/('留存-'+digest(old)[:16]+'.blend')
            if not copy.exists():shutil.copy2(old,copy)
        for src,dst in [('口型.json',TRACK),('镜头工程.blend',SCENE),('表演实测.json','检查/表演实测.json')]:
            (staging/src).replace(ep/dst)
    dump(ep/'镜头/表演校验.json',binding(ep,key))

def prepare(ep,job,plan,take,stage):
    """Same task format and shot cache as 多路. Preserve prior jobs' file-bound hashes."""
    audio=sound(ep,job,stage)
    clock=read(ep/'声音/时间线.json')
    check_sync(job,plan,clock)
    track=articulation(ep,job,plan,clock)
    key=identity(ep,job,plan,track)
    if stage=='bake':return [],audio
    need((ep/SCENE).is_file() and (ep/TRACK).is_file(),'先运行 bake')
    need(read(ep/TRACK)==track and read(ep/'镜头/表演校验.json')==binding(ep,key),'表演源或口型变动，重新 bake')
    proof=binding(ep,key)
    ticks=stamps(take['frames'])
    tasks=[]
    for a,b,k,_ in job['shots']:
        s=plan['shots'][k];kind=s['type']
        task=dict(key=k,type=kind,first=a,last=b,marks=marks(s),size=take['size'],
                  frames=[f for f in ticks if a<=f<=b],actions=s['actions'])
        if kind=='blender':
            need(len(task['frames'])==b-a+1,k+' 需要逐帧拍摄')
            task.update(model=proof,samples=take['samples'],camera=digest(CAMERA))
        else:
            src=local(ep,s['src'])
            need(src.is_file(),k+' 缺素材')
            task.update(src=str(src),sha=digest(src))
            if kind in MEDIA:task.update(crop=media(ep,k,s,b-a+1),start=s.get('in_ms',0))
            else:task.update(browser=[digest(HERE/'画面.cjs'),digest(HERE/'package-lock.json')])
        task['hash']=signature(task,digest(HERE/'多路.py'),digest(Path(__file__)))
        tasks.append(task)
    return tasks,audio

def frame_cache(ep,take,tasks,stage,gpu,run):
    def shoot(task,out):
        frames=','.join(map(str,task['frames']))
        run('blender','-b','--disable-autoexec',ep/SCENE,'--python-exit-code','1','-P',CAMERA,
            *(['-P',KIT/'金属.py'] if gpu else []),'-o',Path(out)/'####','-f',frames,
            '--',task['model']['source'],tasks[-1]['last'],task['size'],task['samples'])
    return cache(ep,take,tasks,stage,gpu,shoot)
