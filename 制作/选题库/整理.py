"""标题索引与去重。只给资料贴可回查的标签，不进行选题评分。"""
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
import json
import re
import sqlite3
import unicodedata

import 编目
import 检索
import 中文来源
from 公开源 import normalized, batch, feeds, SECRET
from 取材边界 import exclude_company
from 采集 import HERE, HOME, ARCHIVE

DB=HOME/'参考.sqlite3'
FAILED={'失败','解析异常','跳过限流','空响应'}
TECH=re.compile(r'\b(?:ai|gpus?|tpus?|gpt\w*|claude|codex|llms?|agents?|chatgpt|gemini|deepseek|qwen|openai|rag|mcp|tokens?|skydive|[a-z]+-agent)\b|[Aa][Ii](?:助手|推荐|大模型|生成|语音)|人工智能|智能体|大模型',re.I)
IGNORE={
    'saved':r'\b(?:memory leak|gpu memory|memory bandwidth|memory access|memory usage|out of memory|memory safety|computer memory|server memory|slot-memories)\b|自己记忆力|我的记忆力|前世记忆|忘了[登续充付]',
    'predict':r'(?:json|base64|video|image|syndrome|neural signal) decoding',
    'summary':r'<summary>|\b(?:timeline|git|diff|pr) summar',
    'skill':r"\b(developer['’]s|social|motor|interview|coding|programming|human|cognitive|people|professional|robotic|locomotion|manipulation) skills\b|robot arm|base stations|skills learned in simulation",
    'verify':r'\b(?:developer|job|license|identity|employment|age|human|account) verification\b|verify a developer',
    'stop':r'approval retries|network retries',
}
FILTERS={k:re.compile(v,re.I) for k,v in IGNORE.items()}


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def path_for(key):
    if not re.fullmatch(r'\d{8}-\d{6}',key):
        raise ValueError('批次名应为 YYYYMMDD-HHMMSS')
    return ARCHIVE/key


def compiled(nodes):
    vocab=read(编目.config('标题词表.json'))
    if set(vocab)!={x['id'] for x in nodes}:
        raise ValueError('请先把标题词表编号与知识地图对齐')
    table=[]
    # 明确的复合词优先，不用泛词 AI、Agent、token 单独决定归类。
    first='compact position agree skill channel identity saved reward speech reference create guessing'.split()
    for key,terms in vocab.items():
        if not terms or not all(isinstance(t,str) and t.strip() for t in terms):
            raise ValueError('请检查标题词表')
        phrases=[]
        for term in sorted(terms,key=len,reverse=True):
            pat=re.escape(term).replace(r'\ ',r'[\s-]+')
            if term in ('生视频','生图'):
                pat='(?<!原)'+pat
            if term.isascii():
                pat=r'(?<![a-z0-9])'+pat+r'(?![a-z0-9])'
            phrases.append(pat)
        table.append((key,re.compile('|'.join(phrases),re.I)))
    return sorted(table,key=lambda pair:first.index(pair[0]) if pair[0] in first else len(first))


def classify(row,table):
    title=unicodedata.normalize('NFKC',row['title']).replace('‑','-')
    if 'ask' in row['via'] and not TECH.search(title):
        return []
    hits=[]
    for key,pattern in table:
        match=pattern.search(title)
        if not match:
            continue
        if key=='saved' and row.get('section')=='account' and match[0] in ('忘记','忘了'):
            continue
        if key in FILTERS and FILTERS[key].search(title):
            continue
        hits.append([key,match.group(0)])
    return hits[:3]


def assemble(key,catalog):
    directory=path_for(key)
    snap=read(directory/'来源快照.json')
    original={f['id']:f for f in snap['feeds']}
    if not original or len(original)!=len(snap['feeds']):
        raise ValueError('批次为空或入口重复')
    config={f['id']:f for f in feeds(catalog)}
    until=datetime.fromisoformat(snap['until'])
    if until.strftime('%Y%m%d-%H%M%S')!=key:
        raise ValueError('快照与批次不符')
    patch=directory/'重试.json'
    if patch.exists():
        for other in read(patch):
            retry=read(path_for(other)/'来源快照.json')
            if retry['fromDay']>snap['fromDay'] or retry['until']<snap['until']:
                raise ValueError('补采不能缩短原时间窗')
            for f in retry['feeds']:
                old=original.get(f['id'])
                if not old or old['status'] not in FAILED or old['endpoint']!=f['endpoint']:
                    raise ValueError('只允许补采本轮异常入口')
                fresh=batch(config[f['id']],[(r['title'],r['url'],r['published'],r['dateType']) for r in f['rows']],snap['fromDay'],until)
                kept=fresh['rows']
                dropped=Counter(f['skipped'])+Counter(fresh['skipped'])
                status=f['status'] if f['status'] in FAILED else fresh['status']
                if not kept and status=='空响应' and f['read']:
                    status='时间窗内无记录'
                original[f['id']]={**f,'rows':kept,'status':status,'skipped':dict(dropped),'retry':other,
                                   'firstError':old.get('error',old['status'])}
    for fid,f in original.items():
        if fid not in config or any(f[k]!=config[fid][k] for k in ('origin','role','endpoint','method')):
            raise ValueError('来源与登记入口不一致')
    search=directory/'公开检索.json'
    if search.exists():
        for f in 检索.validate(read(search),snap):
            original[f['id']]=f
        check=directory/'B站原作核对.json'
        if check.exists():
            f=read(check)
            if (f['id'],f['origin'],f['method'],f['role'])!=('bi-check','bi','bi-video','A'):
                raise ValueError('核对来源不符')
            urls={r['url'] for g in original.values() if g['method']=='search' and g['origin']=='bi' for r in g['rows']}
            # 原作标题与时间优先。索引检索词改变时不把未采用的复核页加回来。
            for r in list(f['rows']):
                if r['url'] not in urls:
                    f['rows'].remove(r)
                    f['skipped']['不在当前检索范围']=f['skipped'].get('不在当前检索范围',0)+1
            original['bi-check']=f
    manual=directory/'公开补录.json'
    if manual.is_file():
        by=defaultdict(list)
        for r in read(manual):
            platform=r['platform']
            if platform not in ('bi','dy','wx','yt'):
                raise ValueError('补录仅限已登记的平台')
            by[platform].append((r['title'],r['url'],r['published'],'公开索引标注'))
        for p,rows in by.items():
            name={'bi':'B 站','dy':'抖音','wx':'作者网站','yt':'YouTube'}[p]
            spec=dict(id='manual-'+p,origin=p,name=name+' · 公开补录',role='A',method='manual')
            f=batch(spec,rows,snap['fromDay'],until)
            original[f['id']]=f
    comments=directory/'观众反馈.json'
    if comments.exists():
        snap['feedback']=read(comments)
        exclude_company(snap['feedback'])
    for day in snap.get('watch',[]):
        d=datetime.fromisoformat(day['day'])
        if not (snap['fromDay']<=day['day']<=snap['until'][:10] and day['url']==
                'https://www.youwant.cn/rank/blogger/1/'+d.strftime('%Y%m%d')+'/'+
                {'科技':'1','科学科普':'3'}[day['field']]+'.html' and
                all(中文来源.creator(n,SECRET)==n and n for n in day['names'])):
            raise ValueError('核对作者观察入口')
    snap['feeds']=list(original.values())
    return snap


def merge(snap,table):
    entries={}
    for f in snap['feeds']:
        if f['method'] in ('bi-video','wx-video') and (f['read'] or 'attempted' in f):
            if f['available']<f['attempted'] or f['attempted']!=f['read']+sum(f['detailsFailed'].values()):
                raise ValueError('视频核对条数对不上')
        if len(f['rows'])+sum(f['skipped'].values())!=f['read']:
            raise ValueError('来源计数对不上 '+f['id'])
        for r in f['rows']:
            clean=normalized(f['origin'],r['title'],r['url'],r['published'],r['dateType'])
            if (clean!=r or not snap['fromDay']<=r['published']<=snap['until'] or
                    f['method']=='wx-video' and not re.fullmatch(中文来源.WX_PAGE,r['url'])):
                raise ValueError('记录与日期或公开范围不符')
            href=r['url']
            if href not in entries:
                entries[href]=dict(**r,role=f['role'],uid=sha256(href.encode()).hexdigest()[:16],via=[],dates={})
            entry=entries[href]
            if f['method'] in ('bi-video','wx-video'):
                entry.update(r)
            if f['method'] in ('bi-video','wx-video','search'):
                if name:=f.get('credits',{}).get(href):
                    if name!=中文来源.creator(name,SECRET):
                        raise ValueError('作品署名需复查')
                    entry['creator']=name
                if href in f.get('hasReplies',[]):
                    entry['replyHint']=True
            if f['origin']=='v2':
                entry['section']=中文来源.section(r['title'])
            if f['id'] not in entry['via']:
                entry['via'].append(f['id'])
            entry['dates'][f['id']]=[r['published'],r['dateType']]
    for note in snap.get('feedback',[]):
        x=entries.get(note['url'])
        if not x or x['role']!='A' or 'feedback' in x or not x['url'].startswith('https://www.douyin.com/video/'):
            raise ValueError('评论须按当批可查的抖音单片聚合')
        if (set(note)!={'url','summary'} or not isinstance(note['summary'],str) or
                not 6<=len(note['summary'])<=150 or SECRET.search(note['summary']) or
                re.search('https?:|@|昵称|账号名|个人主页',note['summary'])):
            raise ValueError('只留简短的匿名问题意译')
        x['feedback']=note['summary']
    titles=Counter(x['title'].casefold() for x in entries.values())
    for x in entries.values():
        x['hits']=classify(x,table)
        x['openQuestion']=not x['hits'] and (x['role']=='B' and
              ('ask' not in x['via'] or bool(TECH.search(x['title']))) and
              (bool(re.search(r'[?？]|^(how |why |what |could )', x['title'],re.I))
               or bool(x.get('section') and 中文来源.ASK.search(x['title']))))
        x['sameTitle']=titles[x['title'].casefold()]>1
    return sorted(entries.values(),key=lambda x:x['published'],reverse=True)


def index(key,snap,items,path=DB):
    # 每轮都保留观测，按稳定 URL 计算首次出现与变化。离线重放同批不会把「首次」变为「旧」。
    if not items:
        raise ValueError('本轮没有有效结果，保留上次索引，请先检查快照')
    db=sqlite3.connect(path,timeout=15)
    try:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS runs(batch TEXT PRIMARY KEY,cutoff TEXT,report TEXT);
        CREATE TABLE IF NOT EXISTS history(batch TEXT,url TEXT,title TEXT,data TEXT,PRIMARY KEY(batch,url));
        CREATE INDEX IF NOT EXISTS links ON history(url,batch);
        """)
        with db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM history WHERE batch=?',(key,))
            for r in items:
                prev=db.execute('SELECT title FROM history WHERE url=? AND batch<? ORDER BY batch DESC LIMIT 1',
                                (r['url'],key)).fetchone()
                r['seen']='初见' if not prev else ('标题变化' if prev[0]!=r['title'] else '已见')
                stored={k:v for k,v in r.items() if k!='seen'}
                db.execute('INSERT INTO history VALUES(?,?,?,?)',(key,r['url'],r['title'],json.dumps(stored,ensure_ascii=False)))
            report={k:v for k,v in snap.items() if k!='feeds'}
            report['feeds']=[{**{k:v for k,v in f.items() if k!='rows'},'kept':len(f['rows'])} for f in snap['feeds']]
            db.execute('INSERT OR REPLACE INTO runs VALUES(?,?,?)',(key,snap['until'],json.dumps(report,ensure_ascii=False)))
            return report, db.execute('SELECT COUNT(DISTINCT url) FROM history').fetchone()[0]
    finally:
        db.close()


def summary(report,items):
    live=[s for s in report['feeds'] if s['method'] not in ('manual','search') and s['id']!='bi-check']
    ids={s['id'] for s in live}
    idx={s['id'] for s in report['feeds'] if s['method']=='search'}
    indexed=sum(bool(idx.intersection(x['via'])) and not ids.intersection(x['via']) for x in items)
    fetched=sum(s['kept'] for s in live)
    auto=sum(bool(ids.intersection(x['via'])) for x in items)
    return dict(endpoints=len(live),success=sum(s['status'] not in FAILED|{'部分失败'} for s in live),
                active=sum(s['kept']>0 for s in live),received=fetched,automatic=auto,
                repeated=fetched-auto,manual=len(items)-auto-indexed,unique=len(items),
                indexed=indexed,searches=len(idx),han=sum(bool(re.search('[一-鿿]',x['title'])) for x in items),
                feedback=sum('feedback' in x for x in items),
                sections=dict(Counter(x['section'] for x in items if 'section' in x)),
                mapped=sum(bool(r['hits']) for r in items),byRole=dict(Counter(x['role'] for x in items)),
                seen=dict(Counter(x['seen'] for x in items)))


def compile_batch(key,catalog,path=DB):
    snap=assemble(key,catalog)
    items=merge(snap,compiled(catalog[2]['nodes']))
    report,total=index(key,snap,items,path)
    return dict(key=key,report=report,items=items,total=total,summary=summary(report,items))
