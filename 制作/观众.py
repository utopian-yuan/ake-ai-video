"""把导览、原件和有意留给观众的时间落实到同一镜表。离线运行。"""
import re
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

from 对白 import dump
from 镜表 import fields, local, need, norm, read
from 取材边界 import exclude_company


def outline():
    return dict(format='', intro=dict(shot='', see='', gain=''), route=[], sources={},
                pauses={}, voices=[])


def enabled(plan):
    return 'viewer' in plan.get('director', {})


def validate(plan, job=None):
    """草排按词检查，定帧后再查镜长。旧工程和独立试镜不迁移。"""
    if not enabled(plan):
        return
    v=plan['director']['viewer']
    exclude_company(v)
    need(isinstance(v,dict) and v.get('format') in ('单题','多段'), '观众导览填 format 单题或多段')
    shots=plan['shots']
    keys=list(shots)
    intro=v['intro']
    need(isinstance(intro,dict),'intro 填开场承诺')
    fields(intro, 'shot see gain', '开头要让观众知道看什么、能带走什么')
    need(intro['shot'] in shots, '开场没有对应镜号')
    ids={k:i for i,k in enumerate(keys)}
    route=v['route']
    need(isinstance(route,list), '导览 route 填有序列表')
    times={k:(a,b) for a,b,k,_ in job['shots']} if job else {}
    if v['format']=='多段':
        fields(v,'map return','多段片先给总览，换章时标出当前位置')
        need(v['map'] in ids and len(route)>=2,'多段片需要总览镜号和至少两个内容路标')
        prev=ids[v['map']]
        need(ids[intro['shot']]<=prev,'先交代题目再展开总览，允许同镜')
        labels=set()
        for i,item in enumerate(route):
            need(isinstance(item,dict),'每项路标填镜号和观众能认出的短题')
            fields(item,'shot label','总览')
            k=item['shot']
            need(k in ids and ids[k]>=prev+(i>0) and item['label'].strip() not in labels,
                 '总览须按正片顺序，对应不同内容和实际镜号')
            labels.add(item['label'].strip())
            prev=ids[k]
        need(v['pauses'],'多段片请安排观众独立看、听或判断的时刻')
    else:
        need(not route,'有多条路线时请选择多段')
        if times and max(b for a,b in times.values())>180*30:
            fields(v,'continuous','长片若只讲一个连续问题，请说明如何让观众找回位置')
    sources=v['sources']
    need(isinstance(sources,dict),'sources 按镜号登记原件')
    if not sources:
        fields(v,'no_source','没有事件、作品或实操时，说明本期画面依据')
    for k,s in shots.items():
        if s['type'] in ('screen','quote') and not s.get('component'):
            need(k in sources,k+' 有实录或原文，缺来源用途和采用范围')
    for k,item in sources.items():
        need(k in shots, k+' 取材镜号不存在')
        need(isinstance(item,dict),k+' 原件须有目标与署名')
        fields(item,'kind target credit scope',k+' 原件与署名')
        kind=item['kind']
        s=shots[k]
        need(kind in ('现场','作品','操作','原文','照片','转述'),k+' 请选择现场、作品、操作、原文、照片或转述')
        if kind in ('照片','转述'):
            fields(item,'tried reason',k+' 改用原照或转述须写找过的原件及取舍')
        if kind=='转述':
            fields(item,'basis',k+' 转述只保留可回查的事实依据')
            need(s['type'] not in ('screen','quote'),k+' 转述不要混作已取得原件')
        else:
            expected='screen' if kind in ('现场','作品','操作') else 'quote'
            need(s['type']==expected and not s.get('component'),k+' 此处要让观众看原件，应使用 '+expected)
            fields(s,'source proves',k+' 原件')
            if expected=='screen':
                need(type(s.get('in_ms')) is int and s['in_ms']>=0,k+' 缺原片入点 in_ms')
    need(isinstance(v['pauses'],dict),'pauses 按镜号登记')
    for k,row in v['pauses'].items():
        need(k in shots,k+' 留白镜号不存在')
        need(isinstance(row,dict),k+' 请写明留白的目的')
        fields(row,'see hear',k+' 让观众看什么、听什么')
        ms=row.get('ms')
        need(type(ms) is int and ms>0,k+' 请填希望连续让出的人声时长 ms')
        if times:
            a,b=times[k]
            lo,hi=window(row,a,b)
            need(hi-lo>=ms,k+' 该画面停留时间不足，先为观众腾出时间')
    need(isinstance(v['voices'],list),'voices 填分角列表')
    for row in v['voices']:
        need(isinstance(row,dict),'请写明谁说哪一句')
        fields(row,'shot role line take','分角色对白')
        k=row['shot']
        need(k in shots and norm(row['line']), '角色台词需要镜号和可念的正文')
        need(shots[k].get('acting')!='speak',k+' 其他角色说话时主角只做反应')
        if job:
            need(row['take'] in job['sources'],k+' 缺角色音源 '+row['take'])


def window(row,a,b):
    left=round((a-1)*1000/30)
    length=round(b*1000/30)-left
    bounds=row.get('window_ms',[0,length])
    need(isinstance(bounds,list) and len(bounds)==2 and all(type(x) is int for x in bounds)
         and 0<=bounds[0]<bounds[1]<=length,'window_ms 须为镜内相对毫秒区间')
    return left+bounds[0],left+bounds[1]


def before_voice(ep, plan, body, request=None, voice_id=None):
    """只检查用料和正文，不要求未付费的配音已有时间戳。"""
    from 取材边界 import check
    from 分镜 import original
    from 镜表 import media
    need(enabled(plan),'本期请先在正式镜表完成观众导览、取材与声音安排')
    need(plan.get('script')=='原稿/采用稿.txt','配音前请用作者采用稿建立正式镜表')
    exclude_company(plan)
    need(plan.get('shots') and plan.get('director',{}).get('beats'),'先把画面与采用稿对应')
    validate(plan)
    original(ep,plan)
    for r in plan['director']['viewer']['voices']:
        need(r['line'] in body, r['shot']+' 角色台词不在采用稿内')
        if request and r.get('voice_id') and r['line'] in request:
            need(voice_id==r['voice_id'],r['shot']+' 已指定其他说话人，请把这句独立送配，不要整稿合成')
    # Check registered originals only. Other components may still be in production.
    selected={k:plan['shots'][k] for k in plan['director']['viewer']['sources']}
    check(ep,dict(plan,shots=selected))
    for k,s in selected.items():
        if s['type'] in ('screen','quote'):
            media(ep,k,s,1)  # Full duration is checked after the voice edit.


def brief(plan):
    if not enabled(plan):
        return []
    v=plan['director']['viewer']
    intro=v['intro']
    out=['','## 观众先看到什么','',f"{intro['shot']}　{intro['see']}　→　{intro['gain']}"]
    if v['route']:
        out+=['',v['map']+'　全片导览　'+' → '.join(r['shot']+' '+r['label'] for r in v['route']),
              '', '回到总览　'+v['return']]
    for k,r in v['sources'].items():
        s=plan['shots'][k]
        source=r.get('basis') or s.get('source','')
        start=f"　原片从 {s['in_ms']} ms 起" if 'in_ms' in s else ''
        out+=['',f"- {k}　{r['kind']}　{r['target']}　{r['credit']}　{r['scope']}　{source}{start}"]
        if r.get('reason'):
            out.append('  '+r['tried']+'　'+r['reason'])
    for k,r in v['pauses'].items():
        out+=['',f"- {k}　旁白让出至少 {r['ms']} ms　看{r['see']}　听{r['hear']}"]
    for r in v['voices']:
        out+=['',f"- {r['shot']}　{r['role']}　「{r['line']}」　音源 {r['take']}"]
    prompts=candidates(b['line'] for b in plan['director']['beats'].values())
    if prompts:
        out+=['','再逐处核对是否需要原片、实录或让观众先猜。以下为文本提示，不作自动判定。']
        out+=['- '+line for line in prompts]
    return out+['']


def candidates(lines):
    return [p.strip() for line in lines for p in re.split(r'(?<=[。？！])|\n',line)
            if re.search(r'《[^》]+》|排队|现场|原片|那段片|视频里|画面里|你猜|猜一猜',p)]


def room(ep,plan):
    """Reusable local non-speech source. No edit is inserted automatically."""
    validate(plan)
    need(enabled(plan) and plan['director']['viewer']['pauses'],'先在观众导览里选好要留白的镜头')
    ms=max(r['ms'] for r in plan['director']['viewer']['pauses'].values())
    # Reuse the silent take for different cuts, just as other local takes.
    seconds=max(1,(ms+999)//1000)
    dest=local(ep,f'声音/原声/留白-{seconds}s')
    need(not dest.exists(),'该长度的留白音源已存在，请复用或核对原件')
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        staged=Path(tmp)/'take'
        staged.mkdir()
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','anullsrc=r=48000:cl=mono',
                        '-t',str(seconds),'-c:a','libmp3lame',staged/'旁白.mp3'],check=True)
        dump(staged/'纯台词时间戳.json',dict(duration_ms=seconds*1000,text='',characters=[],
             method='本机静音，用于剪辑留白，不含台词、口型或字幕'))
        staged.rename(dest)
    print('已生成本机空白音源，未自动剪入',dest)


def quiet(path):
    """20 ms RMS below −40 dBFS on the dialogue stem. Intervals in milliseconds."""
    with wave.open(str(path),'rb') as f:
        need((f.getnchannels(),f.getsampwidth(),f.getframerate())==(1,2,48000),
             '检查需要剪后 48 kHz PCM16 单声道对白')
        data=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2')
    width=960
    spans=[]
    for start in range(0,len(data),width*500):
        block=data[start:start+width*500].astype(np.float32)
        pad=(-len(block))%width
        if pad:
            block=np.pad(block,(0,pad))
        levels=np.mean(block.reshape(-1,width)**2,axis=1)
        for idx in np.flatnonzero(levels < (32768*.01)**2):
            a=(start+int(idx)*width)//48
            b=min(a+20,len(data)//48)
            if spans and spans[-1][1]==a:
                spans[-1][1]=b
            elif b>a:
                spans.append([a,b])
    return spans,len(data)//48


def longest(spans,lo,hi):
    intervals=[(max(lo,a),min(hi,b)) for a,b in spans if a<hi and b>lo]
    return max(intervals,key=lambda r:r[1]-r[0],default=(lo,lo))


def check_audio(ep, plan, job, measured=None):
    if not enabled(plan):
        return []
    v=plan['director']['viewer']
    times={k:(a,b) for a,b,k,_ in job['shots']}
    clock=read(local(ep,'声音/时间线.json'))
    spans,n=measured or quiet(local(ep,'声音/对白.wav'))
    need(abs(clock['duration_ms']-n)<=1 and clock['frames']==job['shots'][-1][1],
         '对白与剪辑时钟不一致，请重新 voice')
    notes=[]
    for k,r in v['pauses'].items():
        lo,hi=window(r,*times[k])
        start,end=longest(spans,lo,hi)
        notes.append(f'{k}　{start/1000:.2f}–{end/1000:.2f} 秒　干声低声段 {end-start} ms　'+r['see'])
        need(end-start>=r['ms'],notes[-1]+f"。计划 {r['ms']} ms，复听此镜，调整剪点或重估所需时间")
        if any(a<end and b>start for a,b,_ in job['captions_ms']):
            notes.append(k+' 留白内仍有字幕，请复看是否抢读或先亮出答案')
    for row in v['voices']:
        k=row['shot']
        lo,hi=window({},*times[k])
        if row.get('voice_id'):
            takes=[t for t in clock['takes'] if t['take']==row['take']]
            need(takes and all(t.get('voice_id')==row['voice_id'] for t in takes),k+' 角色音色与计划不符')
        heard=''.join(c['char'] if c['take']==row['take'] else '|'
                      for c in clock['characters'] if lo<=c['start_ms']<hi)
        line=norm(row['line'])
        need(any(line in norm(part) for part in heard.split('|')),
             k+' 指定角色台词没有落在该镜的对应音源，请核对说话人和剪点')
    return notes


def audit(ep,plan,job):
    """Read-only diagnostic. A recut uses its own picture edit and real dry track."""
    exclude_company(job,plan)
    measured=quiet(local(ep,'声音/对白.wav'))
    spans,n=measured
    need(abs(job['shots'][-1][1]*1000/30-n)<34,'当前剪辑和对白时长不一致')
    long=[(a,b) for a,b in spans if b-a>=800]
    sections=[(a,b) for a,b in zip([0]+[b for a,b in long],[a for a,b in long]+[n]) if b>a]
    start,end=max(sections,key=lambda p:p[1]-p[0],default=(0,0))
    print(f'剪后对白 {n/1000:.2f} 秒　≥0.8 秒低声段 {len(long)} 处')
    print(f'最长未出现上述间隔　{start/1000:.2f}–{end/1000:.2f} 秒，约 {(end-start)/1000:.2f} 秒')
    print('按干声 20 ms 窗低于 −40 dBFS 定位复听，包含章头与首尾。不是语义或审片结论。')
    for left,right in zip(job['captions_ms'],job['captions_ms'][1:]):
        if any(w in left[2] for w in ('你猜','猜一猜','猜猜','你觉得')):
            a,b=longest(spans,max(left[0],left[1]-300),min(right[1],right[0]+300))
            print(f'留给观众猜？ {left[1]/1000:.3f} 秒「{left[2]}」→「{right[2]}」'
                  f'　字幕间隔 {right[0]-left[1]} ms，附近干声低声段 {b-a} ms')
    if enabled(plan):
        validate(plan,job)
        print(*brief(plan),*check_audio(ep,plan,job,measured),sep='\n')
    print('镜号　区间（秒）　最长低声段（秒）　画面')
    for a,b,k,title in job['shots']:
        lo,hi=window({},a,b)
        x,y=longest(spans,lo,hi)
        print(f'{k}　{lo/1000:.2f}–{hi/1000:.2f}　{(y-x)/1000:.2f}　{title}')
