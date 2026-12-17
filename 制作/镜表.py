"""The episode owns the edit. Nothing in this module contacts a service."""
import hashlib, json, math, re, subprocess
from pathlib import Path
from PIL import Image
from 对白 import dump
from 取材边界 import exclude_company

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WEB = ('whiteboard', 'html', 'motion')
MEDIA = ('screen', 'quote')
TYPES = {*WEB, *MEDIA, 'blender'}
MODES = ('draft', 'final')


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(p):
    need(p.is_file(), '缺少 '+str(p))
    return json.loads(p.read_text())


def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for data in iter(lambda: f.read(1024*1024), b''):
            h.update(data)
    return h.hexdigest()


def signature(*items):
    return hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()


def text(x):
    return isinstance(x, str) and x.strip() and not x.strip().startswith(('待填', 'TODO'))


def fields(row, names, ctx):
    for name in names.split():
        need(text(row.get(name)), f'{ctx} 缺 {name}')


def local(ep, name):
    exclude_company(str(name))
    path = (ep/name).resolve()
    exclude_company(str(path))
    need(path.is_relative_to(ep) and not Path(name).is_absolute(), '素材应在本期内 '+name)
    return path


def norm(value):
    # The Chinese numeral zero (U+3007) in spoken years has its own syllable.
    return re.sub('[^〇一-鿿a-zA-Z0-9]', '', value).lower()


def actions(s):
    return s['actions'] if 'actions' in s else [s]


def marks(s):
    events=actions(s)
    return [events[0]['keys'][0],events[len(events)//2]['keys'][1],events[-1]['keys'][2]]


def init(ep, job, script=''):
    need(not (ep/'画面.json').exists(), '已存在画面.json，保留现有镜表')
    from 分镜 import skeleton
    if script:
        need(local(ep,script).is_file(),'指定期内纯口播文本')
    need(script or job.get('shots'),'无制作单时用 init --script 原稿/采用稿.txt')
    plan=skeleton(job,script)
    for d in ('声音','试剪','镜头','检查','素材'):
        (ep/d).mkdir(exist_ok=True)
    if not (ep/'后期.json').exists():
        post = dict(text=dict(keywords=[], notes_ms=[]), qa_seconds=[],
                    takes=dict(draft=dict(path='试剪/预演帧', output='试剪/动态分镜.mp4',
                                          size=960, samples=3, step=3),
                               final=dict(path='镜头/精剪帧', output='试剪/精剪/审片.mp4',
                                          size=1920, samples=10, step=1)),
                    cover=dict(style='archive', art='IP设计/封面',
                               wide_title=[job.get('title') or ep.name]))
        dump(ep/'后期.json', post)
    dump(ep/'画面.json',plan)
    print('已建 v3 镜表，填写导演方案与动作后运行 board，定帧后运行 plan。')


def validate_topic(plan):
    fields(plan, 'audience question takeaway evidence', '选题')
    op = plan['opening']
    fields(op, 'A B choice reason', '开头')
    need(op['A'].strip()!=op['B'].strip() and op['choice'] in ('A','B'), '比较两个不同开场后选择 A 或 B')

def check_focus(act, key):
    box=act.get('focus')
    need(isinstance(box,list) and len(box)==4 and all(type(x)==int for x in box), key+' 填 focus [x,y,宽,高]')
    x,y,w,h=box
    need(x>=0 and y>=0 and w>=12 and h>=12 and x+w<=1920 and y+h<=920, key+' 焦点越界或侵入字幕区')


def layout(job, plan):
    need(job['fps']==30 and job['size']==[1920,1080], '使用 1920×1080 / 30 fps')
    need(plan.get('version') in (2,3), '镜表版本错误')
    validate_topic(plan)
    shots = job['shots']
    ids = [k for a,b,k,label in shots]
    need(ids and len(ids)==len(set(ids)) and set(ids)==set(plan['shots']), '两张镜表镜号须相同且唯一')
    if plan['version']==3:
        from 分镜 import validate
        validate(plan,job)
    else:
        need(all('actions' not in s for s in plan['shots'].values()),'多动作请使用 v3 镜表')
    total = 0
    for a,b,key,label in shots:
        s = plan['shots'][key]
        need(isinstance(a,int) and isinstance(b,int) and a==total+1 and b>=a and text(label), key+' 镜头不连续或缺动作说明')
        total = b
        kind = s['type']
        need(kind in TYPES, key+' 选择 whiteboard/html/motion/screen/quote/blender')
        fields(s, 'why before after handoff', key)
        prev=a-1
        for i,act in enumerate(actions(s),1):
            tag=f'{key} 动作 {i}'
            fields(act,'cue',tag)
            pts=act.get('keys')
            need(isinstance(pts,list) and len(pts)==3 and all(type(x)==int for x in pts)
                 and prev<pts[0]<pts[1]<pts[2]<=b,tag+' 在镜内依次填前、中、后三帧，主焦点时段勿重叠')
            prev=pts[-1]
            check_focus(act,tag)
            if 'offset_ms' in act:
                need(type(act['offset_ms'])==int and text(act.get('timing')),tag+' 记录提前或延后原因 timing')
        if 'read' in s:
            fields(s,'read',key)
            need(kind in MEDIA, key+' 有意静读仅用于原始证据，图解请标出完整变化')
        else:
            need(s['before'].strip()!=s['after'].strip(), key+' 缺可看出的变化')
        if kind!='blender':
            fields(s,'src',key)
        if kind in MEDIA:
            fields(s,'source proves',key)
            need(re.fullmatch('[0-9a-f]{64}',s.get('sha256','')), key+' 缺已检查原件的 sha256')
            if kind=='quote':
                fields(s,'read',key)
            else:
                need(type(s.get('in_ms'))==int and s['in_ms']>=0, key+' 填实录入点 in_ms')
        if kind in WEB:
            need(s['src'].endswith('.html'), key+' 使用可编辑的本地单页')
    ms = sum(end-start for _,start,end in job['cuts_ms'])
    need(all(0<=start<end and src in job['sources'] for src,start,end in job['cuts_ms']), '检查录音剪点')
    need(math.ceil(ms*30/1000)==total, '镜表与配音总时长不符')
    prev = 0
    for a,b,line in job['captions_ms']:
        need(prev<=a<b<=ms and text(line), '字幕交叉、越界或内容空白')
        prev = b
    return total


def take_for(ep, job, plan, cfg, mode):
    take = cfg['takes'][mode].copy()
    base = local(ep,take['path'])
    video = local(ep,take['output'])
    need(base.parent in (ep/'镜头',ep/'试剪') and base.name not in ('字层','精剪'), '使用本期镜头或试剪下独立帧目录')
    need(video.suffix=='.mp4' and video.parent==(ep/'试剪' if mode=='draft' else ep/'试剪/精剪'), '预览与精剪必须分开写在试剪目录')
    need(cfg['takes']['draft']['path']!=cfg['takes']['final']['path'], '预览、精剪分开缓存')
    stride = take['step']
    need(type(stride)==int and 1<=stride<=(5 if mode=='draft' else 2), '预览步长 1–5，精剪三维步长 1–2')
    need(take['size'] in ((384,640,960) if mode=='draft' else (1920,)) and take['samples']>0, '尺寸或采样参数错误')
    prev=0
    for t,u,rect in cfg.get('text',{}).get('reading_ms',[]):
        need(prev<=t<u and any(a<=t<u<=b for a,b in job.get('editorial',{}).get('visual_only_ms',[])),
             '镜内静读只可标注在无对白时段，按时间顺序登记')
        cx,cy,width,point=rect
        need(0<width<=2*min(cx,1920-cx) and 48<=point<=2*min(cy,920-cy),
             '静读文字需在画内可读区，字号至少 48')
        lines=[(a,b) for a,b,_ in job['captions_ms'] if a<u and b>t]
        need(lines and all(t<=a<b<=u for a,b in lines),'镜内静读需要完整字幕行')
        prev=u
    expr = []
    for first,last,key,_ in job['shots']:
        s = plan['shots'][key]
        step = stride if mode=='draft' or s['type']=='blender' else 1
        expr.extend([f'{first}:{last}:{step}',str(last)])
        seq=actions(s)
        for i,act in enumerate(seq):
            expr.extend(map(str,act['keys']))
            x,y,w,h = act['focus']
            lo=first if i==0 else act['keys'][0]
            hi=seq[i+1]['keys'][0]-1 if i+1<len(seq) else last
            for t,u,note in cfg.get('text',{}).get('notes_ms',[]):
                if t<hi*1000/30 and u>(lo-1)*1000/30:
                    need(x+w<=225 or x>=1127 or y+h<=545 or y>=631, key+' 后期注解可能挡住焦点，请改为邻近物件的镜内标注')
    take.update(frames=','.join(expr),max_hold=stride)
    return take


def check_sync(job, plan, timeline):
    # Match the spoken word, not a free-form estimate of seconds.
    chars = [(c,l['start_ms'],l['end_ms']) for l in timeline['characters'] for c in norm(l['char'])]
    spoken = ''.join(c for c,_,_ in chars)
    need(timeline['frames']==job['shots'][-1][1], '时间线已变化，重新 voice')
    ptr=0
    for t,u,line in job['captions_ms']:
        end=ptr+len(norm(line))
        need(end>ptr and spoken[ptr:end]==norm(line), '字幕与原声不符 '+line)
        need(abs(chars[ptr][1]-t)<=300 and abs(chars[end-1][2]-u)<=450, '字幕出入点偏离原声 '+line)
        ptr=end
    need(ptr==len(chars), '字幕漏词')
    ranges={}
    begin=0
    for name,beat in plan.get('director',{}).get('beats',{}).items():
        end=begin+len(norm(beat['line']))
        ranges[name]=(begin,end)
        begin=end
    for k,s in plan['shots'].items():
        for i,act in enumerate(actions(s),1):
            cue=norm(act['cue'])
            ms=(act['keys'][1]-.5)*1000/30-act.get('offset_ms',0)
            start,stop=ranges.get(act.get('beat'),(0,len(spoken)))
            if 'offset_ms' in act and cue not in spoken[start:stop]:
                start,stop=0,len(spoken)
            found=re.compile('(?='+re.escape(cue)+')').finditer(spoken,start,stop)
            need(cue and any(chars[m.start()][1]-200<=ms<=chars[m.start()+len(cue)-1][2]+200
                             for m in found), f"{k} 动作 {i} 动作帧与口播「{act['cue']}」不符")


def media(ep, key, s, n):
    src = local(ep,s['src'])
    need(src.is_file(), key+' 缺原件 '+s['src'])
    need(digest(src)==s['sha256'], key+' 原件已变化，重新核对出处和结论')
    if s['type']=='screen':
        raw = subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_streams','-show_format','-of','json',src])
        info = json.loads(raw)
        v = info['streams'][0]
        need(float(v.get('duration',info['format'].get('duration',0)))*1000+1>=s['in_ms']+n*1000/30, key+' 实录长度不足，补录或重剪')
        W,H = v['width'],v['height']
    else:
        with Image.open(src) as pic:
            need(getattr(pic,'n_frames',1)==1, key+' 引用只用单帧图')
            W,H = pic.size
            pic.verify()
    x,y,w,h = s.get('crop',[0,0,W,H])
    need(all(type(v)==int for v in (x,y,w,h)) and x>=0 and y>=0 and w>0 and h>0 and x+w<=W and y+h<=H, key+' 裁切越界')
    return x,y,w,h
