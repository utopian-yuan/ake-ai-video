#!/usr/bin/env python3
"""按导演问题拆片。只在本地读写，无登录、下载、发布或付费接口。"""
import argparse
import base64
import hashlib
import html
import json
import math
import re
import subprocess
import sys
import tempfile
import wave
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

HERE = Path(__file__).resolve().parent
LIB = HERE / '导演参考库'
ROOT = HERE.parent
TEMPLATE = LIB / '模板'
ROUTES = {'motion','screen','whiteboard','quote','blender','html'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def save(path, value, overwrite=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(value, str):
        value = json.dumps(value, indent=2, ensure_ascii=False) + '\n'
    with path.open('w' if overwrite else 'x', encoding='utf-8') as f:
        f.write(value)


def clock(t):
    m, s = divmod(int(t), 60)
    return f'{m:02d}:{s:02d}'


def seconds(s):
    parts = str(s).replace(',', '.').split(':')
    require(1 <= len(parts) <= 3 and all(re.fullmatch(r'\d+(?:\.\d+)?', v) for v in parts)
            and all(float(v)<60 for v in parts[1:]), f'时间无效 {s}')
    return sum(float(v) * (60**i) for i, v in enumerate(reversed(parts)))


def web_source(value):
    """Only generate deep links for known public players. Do not contact any host."""
    u = urlsplit(value)
    require(u.scheme == 'https' and u.username is None and u.password is None and not u.port, '仅收公开 HTTPS 页面')
    if u.hostname in ('youtube.com','www.youtube.com','m.youtube.com','youtu.be'):
        if u.hostname == 'youtu.be':
            vid = u.path[1:]
        elif u.path == '/watch':
            vid = parse_qs(u.query).get('v', [''])[0]
        else:
            vid = ''
        require(re.fullmatch(r'[\w-]{11}',vid, re.ASCII),'请给出 YouTube 正片链接')
        return 'https://www.youtube.com/watch?v=' + vid
    if u.hostname in ('www.bilibili.com','bilibili.com') and re.fullmatch('/video/(BV[a-zA-Z0-9]+|av[0-9]+)/?',u.path):
        page = parse_qs(u.query).get('p', [''])[0]
        return 'https://www.bilibili.com'+u.path.rstrip('/')+('?p='+page if page.isdigit() else '')
    if u.hostname in ('www.douyin.com','douyin.com') and re.fullmatch('/video/[0-9]+/?',u.path):
        return 'https://www.douyin.com'+u.path.rstrip('/')
    raise ValueError('使用 YouTube、B 站或抖音公开正片网址，分享短链请先在公开播放器确认长链接')


def jump(url, t):
    url = web_source(url)
    if 'youtube.com/' in url:
        return f'{url}&t={int(t)}s'
    if 'bilibili.com/' in url:
        return url + ('&' if '?' in url else '?') + 't=' + str(int(t))
    return url  # Douyin: display times as separate manual cues.


def fields(row, names, where):
    for k in names.split():
        require(isinstance(row.get(k), str) and row[k].strip(), f'{where} 缺 {k}')


def check(film):
    fields(film,'id author title url date scope sourceNote premise','片目')
    require(re.fullmatch(r'[\w-]+',film['id']), '片目编号只用文字、数字、下划线和短横')
    film['url'] = web_source(film['url'])
    duration = film['duration']
    require(0 < duration and math.isfinite(duration), '片长无效')
    chapters = film['chapters']
    require(chapters and chapters[0][0]==0, '首章起点应为 0')
    last = -1
    for sec, label, aim in chapters:
        require(last<sec<duration and label and aim,'章节时间或说明有误')
        last = sec
    seen = set()
    for row in film['lessons']:
        fields(row, 'id name group question speech read transfer risk', film['id'])
        ident = row['id']
        require(re.fullmatch(r'[\w-]+',ident) and ident not in seen, f'重复或不合规的片段号 {ident}')
        seen.add(ident)
        a,b = row['span']
        require(0<=a<b<=duration, f'片段越界 {ident}')
        require(len(row['points'])>=2, f'需要实际变化前后两个观察点 {ident}')
        last = -1
        for t, note in row['points']:
            require(last<t and a<=t<b and isinstance(note,str) and note.strip(), f'定位或画面记录有误 {ident}')
            last = t
        require(row['terms'] and all(isinstance(k,str) and len(clean(k))>=2 for k in row['terms']), f'缺检索词 {ident}')
    require(seen, '只有片名不能作为已拆解参考')
    if 'study' in film:
        fields(film,'featured focus speechLabel','图解片目')
        require(film['featured'] in seen, '图解指定的镜头不存在')
        section = next(r for r in film['lessons'] if r['id']==film['featured'])
        guide=film['study']
        fields(guide,'title compare','图解')
        require(len(guide['times'])==len(guide['labels'])==3 and
                guide['times']==sorted(set(guide['times'])) and
                set(guide['times'])<={t for t,_ in section['points']} and
                all(isinstance(v,str) and v.strip() for v in guide['labels']),
                '三个位置示意必须能逐处回到本组的观察记录')
    return film


def library(folder=LIB/'片目'):
    films, seen = {}, set()
    for path in sorted(folder.glob('*.json')):
        film = check(load(path))
        key = film['id']
        require(key not in films and film['url'] not in seen, f'重复收录 {path}')
        films[key] = film
        seen.add(film['url'])
    return films


def clean(s):
    return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',s).lower())


def find(films, query, limit=3, avoid=()):
    """Conservative retrieval. Require a literal task cue, expose why the match surfaced."""
    q = clean(query)
    out = []
    for film in films.values():
        for row in film['lessons']:
            ref = film['id']+'-'+row['id']
            if ref in avoid:
                continue
            words = {clean(k) for k in row['terms'] if clean(k) in q}
            words = sorted((w for w in words if not any(w!=v and w in v for v in words)),
                           key=lambda w:(-len(w),w))
            if not words:
                continue
            score = sum(2+min(len(w),5) for w in words) + 2*int(q==clean(row['question']))
            out.append(dict(ref=ref, name=row['name'], match=words, score=score, question=row['question'],
                            url=jump(film['url'],row['span'][0]), time=clock(row['span'][0]),
                            observed=row['points'], principle=row['read'], optional=row['transfer'], risk=row['risk']))
    return sorted(out, key=lambda r:(-r['score'],r['ref']))[:limit]


def subtitles(path):
    blocks = re.split(r'\n\s*\n', Path(path).read_text(encoding='utf-8-sig').strip())
    out = []
    for b in blocks:
        m = re.search(r'([\d:,.]+)\s*-->\s*([\d:,.]+)[^\n]*\n(.+)', b, re.S)
        require(m, 'SRT 无法解析 '+b[:48])
        a, z = map(seconds, m.groups()[:2])
        require(0<=a<z and (not out or a>=out[-1][0]), 'SRT 时间有误')
        out.append((a,z,m[3].strip().replace('\n',' ')))
    return out


def questions(path):
    path = Path(path)
    if path.suffix.lower()=='.srt':
        return [(clock(a), txt) for a,_,txt in subtitles(path)]
    if path.suffix.lower()=='.json':
        obj = load(path)
        shots = obj.get('shots')
        require(shots and isinstance(shots,(dict,list)), '需要含 shots 的制作单或镜表')
        if isinstance(shots,dict):
            def director_question(row):
                if row.get('query'):
                    return row['query']
                moves=[a.get('move','') for a in row.get('actions',[])]
                return ' '.join(s for s in [row.get('why'),row.get('cue'),row.get('before'),
                                              *moves,row.get('after'),row.get('handoff')] if s)
            return [(key,director_question(row)) for key,row in shots.items()]
        if isinstance(shots[0],dict):
            return [(r['id'],r['query']) for r in shots]
        return [(key+' · '+clock((lo-1)/obj['fps']),label) for lo,_,key,label in shots]
    return [(f'L{n}',s.strip()) for n,s in enumerate(path.read_text(encoding='utf-8-sig').splitlines(),1)
            if s.strip() and not s.strip().startswith('#')]


def brief(films, source, avoid=()):
    """Match a real transcript or a list of director questions. Never fills a production shot."""
    path = Path(source)
    lines = questions(path)
    result = ['# '+path.name+' · 参考候选', '', '原句供定位。词面命中只用于找片，采用前回看原片并决定是否需要这个动作。', '']
    used, missing = set(), []
    for pos, text in lines:
        rows = find(films,text,1,avoid)
        if not rows:
            missing.append((pos,text))
            continue
        r = rows[0]
        if r['ref'] in used:
            result.extend([f"- {pos}　{text}　同见 {r['ref']}，连续口播优先留在原镜。",''])
            continue
        used.add(r['ref'])
        result.extend([f"## {pos}　{text}",'',
            f"[{r['ref']} · {r['time']}　{r['name']}]({r['url']})　命中 {'、'.join(r['match'])}",
            '', r['question']+' '+r['principle'], '',
            '看哪里　'+' → '.join(f"{clock(t)} {s}" for t,s in (r['observed'][0],r['observed'][-1])),
            '', '主角可试　'+r['optional'], '', '取舍　'+r['risk'], ''])
    if missing:
        result += ['## 没有直接命中', '', '可留在原镜。若确有难点，用动作或观众疑问补查。']+[f'- {p}　{t}' for p,t in missing]
    return '\n'.join(result)+'\n'


def probe(video):
    """FFmpeg guesses scene boundaries only. Objects can change within a single shot."""
    streams = json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0',
        '-show_entries','stream=duration,width,height:format=duration','-of','json',str(video)]))
    require(streams['streams'], '没有画面轨')
    stream = streams['streams'][0]
    duration = float(stream.get('duration') or streams['format']['duration'])
    p = subprocess.run(['ffmpeg','-nostdin','-hide_banner','-i',str(video),'-an','-filter:v',
        "scale=240:-2,select='gt(scene,0.20)',showinfo",'-f','null','-'],
        capture_output=True, text=True, check=True)
    cuts = [float(x) for x in re.findall(r'pts_time:([0-9.]+)',p.stderr) if 0<float(x)<duration]
    return duration, cuts


def thumbnail(video, t, width=560):
    return subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',f'{t:.5f}','-i',str(video),
        '-map','0:v:0','-frames:v','1','-vf',f'scale={width}:-2','-q:v','3','-c:v','mjpeg','-f','image2pipe','-'])


def grid(duration, anchors=(), cuts=(), interval=10):
    """Coarse pass plus before/after each selected point. No fake observations."""
    require(math.isfinite(duration) and duration>0 and interval>=1,'片长或步长无效')
    pts = {}
    def mark(t, kind):
        if 0<=t<duration:
            pts.setdefault(round(t,3),[]).append(kind)
    for t in range(0, math.ceil(duration), interval):
        mark(t,'概览')
    mark(max(0,duration-.4),'尾帧附近')
    for t in anchors:
        require(0<=t<duration,f'指定词点超出视频 {t}')
        for dt,label in ((-1,'前'),(0,'当下'),(1,'后')):
            mark(t+dt, '重点'+label)
    for t in cuts:
        mark(t-.15,'候选切点前')
        mark(t+.15,'候选切点后')
    return sorted(pts.items())


def prepare(source, dest, duration=None, anchors=(), interval=10, srt=None):
    dest = Path(dest)
    require(not dest.exists(), '审看目录已存在，请另取名字，保留此前观察')
    remote = '://' in source
    if remote:
        src = web_source(source)
        require(duration is not None, '请从播放器读取片长，用 --duration 分:秒')
        cuts = []
    else:
        video = Path(source).resolve(strict=True)
        src = video.name
        duration,cuts = probe(video)
    cues = subtitles(srt) if srt else []
    times = grid(duration, anchors, cuts, interval)
    record = {'source':src,'duration':duration,'status':'待看片','cut_candidates':cuts,'points':[]}
    # Leave an incomplete scan in a temporary directory, never in the curated collection.
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as scratch:
        output = Path(scratch)/'审看'
        output.mkdir()
        items = []
        for i,(t, reasons) in enumerate(times):
            stamp = f'{t:.3f}s'
            if remote:
                file = jump(src,t)
                link = f'<a href="{html.escape(file)}" target="_blank" rel="noreferrer">回看 {clock(t)} ↗</a>'
            else:
                file = f'{i:04d}.jpg'
                data = thumbnail(video,t)
                require(data, '无法在指定时间解码 '+stamp+'，请核对片长或最后一帧的时间')
                (output/file).write_bytes(data)
                link = f'<a href="{file}"><img src="{file}" loading="lazy" alt="{stamp}"></a>'
            line = ' '.join(txt for a,b,txt in cues if a<=t<b)
            record['points'].append(dict(time=t, reasons=reasons, media=file, subtitle=line, observation=''))
            items.append(f'<article>{link}<b>{stamp}　{" · ".join(reasons)}</b>{html.escape(line)}</article>')
        note = '只生成链接，按网页读秒核对。抖音链接需手动定位。' if remote else '画面差异只能标出候选切点，记得另查同一镜头内的变化。'
        save(output/'待核.json',record)
        save(output/'看片.html','''<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>待看片</title><style>
        body{background:#f6f3ea;color:#143934;max-width:1300px;margin:auto;padding:4%;font:16px/1.7 sans-serif}
        main{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(min(285px,100%),1fr))}article{background:white;padding:14px}
        img{width:100%}b{display:block;font-size:13px;color:#6b5143}a{color:#176458}</style>'''
        +'<h1>待看片　'+html.escape(src)+'</h1><p>'+note+'</p><main>'+''.join(items)+'</main></html>')
        output.rename(dest)
    return record


def encoded(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')


def datauri(mime, data):
    return 'data:'+mime+';base64,'+base64.b64encode(data).decode('ascii')


def study_art(film):
    if not film.get('study'):
        return []
    guide=film['study']
    return [dict(time=t, label=label, data=datauri('image/svg+xml',
            (LIB/'图解'/f"{film['id']}-{i}.svg").read_bytes()))
            for i,(t,label) in enumerate(zip(guide['times'],guide['labels']))]


def catalog(films):
    """Offline, searchable cut notes. Link only to reviewed samples and existing film pages."""
    entries=[]
    for f in films.values():
        entries.append(dict(id=f['id'], title=f['title'], author=f['author'],
            duration=f['duration'], url=f['url'], focus=f.get('focus',''),
            study=f.get('study'), featured=f.get('featured'), art=study_art(f),
            times={t:jump(f['url'],t) for r in f['lessons'] for t,_ in r['points']},
            groupCount=len(f['lessons']), points=len({t for r in f['lessons'] for t,_ in r['points']}),
            lessons=[dict(r, url=jump(f['url'], r['span'][0])) for r in f['lessons']]))
    return (TEMPLATE/'总览.html').read_text(encoding='utf-8').replace('__LIBRARY__',encoded(entries))


def build(film, example=None):
    """Publish a read-only local study. No production or review state changes."""
    proposal = None
    if example:
        proposal = load(example)
        require(proposal['film']==film['id'], '示例引用了另一条片目')
        ep = (ROOT/'作品'/proposal['episode']).resolve()
        require(ep.is_relative_to(ROOT/'作品'),'例片超出作品目录')
        job, timeline = load(ep/'制作单.json'), load(ep/'声音/时间线.json')
        video = ep/proposal['movie']
        require(video.resolve().is_relative_to(ep),'例片应在工程内')
        digest = hashlib.sha256()
        with video.open('rb') as stream:
            for block in iter(lambda:stream.read(1024*1024), b''):
                digest.update(block)
        require(digest.hexdigest()==proposal['sha256'],'例片版本不符，先重新看镜头')
        require(job['character'].endswith('/'+proposal['version']), '角色版本不符')
        require(timeline['duration_ms']==proposal['duration_ms'] and len(job['shots'])==len(proposal['shots']), '例片时间线不符')
        if proposal.get('preview'):
            ids=[r['id'] for r in proposal['shots']]
            pv=proposal['preview']
            require(ids.index(pv['first'])<=ids.index(pv['last']), '试听起止镜号不符')
        for ii in proposal.get('illustrations',[]):
            require(ii['time'] in {t for row in film['lessons'] if row['id']==proposal['illustratedRef'] for t,_ in row['points']}, '简图没有原片定位')
            art = (Path(example).parent/ii['file']).resolve()
            require(art.parent==Path(example).resolve().parent and art.suffix=='.svg','示意图须为同目录 SVG')
            ii['data']=datauri('image/svg+xml',art.read_bytes())
        proposal['captions'] = job['captions_ms']
        with wave.open(str(ep/'声音/对白.wav'),'rb') as voice:
            require(abs(voice.getnframes()/voice.getframerate()*1000-timeline['duration_ms'])<1, '原对白长度变化')
        proposal['voice'] = datauri('audio/wav',(ep/'声音/对白.wav').read_bytes())
        refs={r['id'] for r in film['lessons']}
        for (lo,hi,key,label),row in zip(job['shots'],proposal['shots']):
            require(row['id']==key and set(row['refs'])<=refs, f'{key} 引用或镜号错误')
            fields(row,'why before middle after handoff cue existing test query',key)
            require(row['type'] in ROUTES and len(row['keys'])==3 and lo<=min(row['keys']) and
                    max(row['keys'])<=hi and row['keys']==sorted(set(row['keys'])),key+' 关键帧错误')
            x,y,w,h = row['focus']
            require(min(x,y)>=0 and min(w,h)>0 and x+w<=1920 and y+h<=920,key+' 焦点超出画幅')
            row['from'] = (lo-1)/job['fps']
            row['to'] = hi/job['fps']
            row['times'] = [(n-1)/job['fps'] for n in row['keys']]
            frames = [thumbnail(video,t,640) for t in row['times']]
            require(all(v.startswith(bytes.fromhex('ffd8')) and v.endswith(bytes.fromhex('ffd9')) for v in frames),key+' 缩图不完整')
            row['frames'] = [datauri('image/jpeg',v) for v in frames]
            row['candidates'] = [m['ref'] for m in find({film['id']:film},row['query'])]
            row['plans'] = [datauri('image/svg+xml',(Path(example).parent/f'{key}-{j}.svg').read_bytes()) for j in range(3)]
            chars=timeline['characters']
            require(any(a['start_ms']==row['word_ms'] and
                        ''.join(v['char'] for v in chars[i:i+len(row['cue'])])==row['cue']
                        for i,a in enumerate(chars)), key+' 原声触发字缺失')
            require(row['from']<=row['word_ms']/1000<row['to'],key+' 词点在镜头之外')
    page = (TEMPLATE/'研片.html').read_text()
    links = {str(t):jump(film['url'],t) for t in {p[0] for r in film['lessons'] for p in r['points']} |
             {c[0] for c in film['chapters']}|{r['span'][0] for r in film['lessons']}}
    return page.replace('__STUDY__',encoded(dict(film=film,links=links,example=proposal,art=study_art(film))))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    cmd = p.add_subparsers(dest='action',required=True)
    a = cmd.add_parser('prepare',help='公开片生成定位链接，本地视频生成联系表及候选切点')
    a.add_argument('source')
    a.add_argument('--out',required=True,type=Path)
    a.add_argument('--duration',type=seconds)
    a.add_argument('--at',nargs='+',type=seconds,default=[])
    a.add_argument('--every',type=int,default=10)
    a.add_argument('--srt',type=Path)
    cmd.add_parser('check',help='核对观察点、字段和重复来源')
    cmd.add_parser('index',help='更新跨片检索页，不覆盖单片拆解及试排')
    for action in ['find','brief']:
        a=cmd.add_parser(action,help='按导演问题检索' if action=='find' else '按口播或导演问题单列候选')
        a.add_argument('input')
        a.add_argument('--avoid',nargs='+',default=[],help='暂不参考近期用过的编号')
        if action=='find':
            a.add_argument('--limit',type=int,default=3)
    a=cmd.add_parser('build',help='生成可离线阅读的片目页')
    a.add_argument('id')
    a.add_argument('--example',type=Path)
    a.add_argument('--out',type=Path)
    args = p.parse_args()
    if args.action=='prepare':
        r=prepare(args.source,args.out,args.duration,args.at,args.every,args.srt)
        print('候选切点',len(r['cut_candidates']),'定位',len(r['points']),args.out/'看片.html')
        return
    films=library()
    if args.action=='check':
        for film in films.values():
            study_art(film)
            print(film['id'],len(film['chapters']),'章',len(film['lessons']),'组',len({t for r in film['lessons'] for t,_ in r['points']}),'个观察点')
    elif args.action=='index':
        save(LIB/'阅片室.html',catalog(films),overwrite=True)
        print(LIB/'阅片室.html')
    elif args.action=='find':
        require(args.limit>0,'返回数量必须大于 0')
        print(json.dumps(find(films,args.input,args.limit,args.avoid),indent=2,ensure_ascii=False))
    elif args.action=='brief':
        print(brief(films,args.input,args.avoid))
    elif args.action=='build':
        require(args.id in films,'找不到片目 '+args.id)
        target = args.out or LIB/(args.id+'.html')
        require(target.suffix=='.html','输出仅支持 HTML')
        save(target,build(films[args.id],args.example),overwrite=args.out is None)
        print(target)


if __name__=='__main__':
    try:
        main()
    except (KeyError,ValueError,OSError,subprocess.CalledProcessError) as e:
        sys.exit(f'未完成 · {e}')
