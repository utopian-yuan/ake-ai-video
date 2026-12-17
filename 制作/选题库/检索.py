"""从公开索引取得的元数据单列。只允许名单中的固定站点、公开作品编号及带时区的日期。"""
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re

from 取材边界 import exclude_company
import 中文来源 as cn
from 公开源 import batch, public_link, now, SECRET, public_get

HERE=Path(__file__).resolve().parent
SITES={'bi':'www.bilibili.com','dy':'www.douyin.com'}
NOISE=re.compile(r'代[绑开]|特惠|白嫖|接单|赚[钱米]|卖课|引流|获客|客户开始问|推的店|引用你|自媒体时代|AI特效|特效视频|卡点变装|[百千]集|录播|合集|全套课|抢先看|AI娘|[Bb]站[强首]推|保姆级.*[小时]|[gG][eE][oO]优化')
MARKERS=re.compile(r'记忆|对话|上下文|技能|工具调用|操作电脑|语音|方言|幻觉|长文本|AI|大模型|失忆|变笨|额度|原理|GPT|豆包|Codex|Skydive|RAG|Agent|生图|模型|语义|指令|换脸|一致性|DeepSeek|Gemini|千问|OpenAI|Qwen|多模态|提示词|[Mm]ini[Mm]ax|Token|误操作|智能体|幻觉',re.I)


def plan(snap):
    import 编目
    begin=date.fromisoformat(snap['fromDay'])
    end=date.fromisoformat(snap['until'][:10])
    days=(end-begin).days+1
    out=[]
    for ident,p,label,terms in json.loads(编目.config('公开检索.json').read_text()):
        if not re.fullmatch('[a-z][a-z0-9-]+',ident) or p not in SITES or any(v['id']==ident for v in out):
            raise ValueError('检查公开检索配置')
        months=[end.strftime('%Y-%m')]
        if '{月}' in terms:
            months=sorted({(begin+timedelta(days=i)).strftime('%Y-%m') for i in range(days)},reverse=True)
        for i,month in enumerate(months):
            content=terms.replace('{月}',month).replace('{起}',(begin-timedelta(days=1)).isoformat())
            out.append(dict(id=ident+('-'+month if i else ''),platform=p,label=label,days=days,
                            q='site:'+SITES[p]+'/video/ '+content))
    # 明确的创作者检索与同题发现分开。签名只认精确的作者标记，同名关键词不作署名。
    for p in 编目.load()[1]['creators']:
        if p['tier']=='待核' or not any(w['platform']=='dy' for w in p['works']):
            continue
        name=p['name']
        for i,month in enumerate(sorted({(begin+timedelta(days=d)).strftime('%Y-%m') for d in range(days)},reverse=True)):
            out.append(dict(id='d'+p['id']+('-'+month if i else ''),platform='dy',label='核对署名 · '+name,
                            days=days,creator=name,q=f'site:www.douyin.com/video/ "{name}" "发布时间：{month}" AI'))
    exclude_company(out)
    return out


def import_groups(snap,groups):
    jobs=plan(snap)
    if not isinstance(groups,list) or [x['id'] for x in groups]!=[x['id'] for x in jobs]:
        raise ValueError('检索结果需与当前的检索任务一一对应')
    feeds=[]
    for j,g in zip(jobs,groups):
        p=j['platform']
        spec=dict(id='search-'+j['id'],name=('抖音' if p=='dy' else 'B 站')+' · '+j['label'],
                  method='search',origin=p,role='A',query=j['q'])
        if not 0<=len(g['rows'])<=g['read']<=60:
            raise ValueError('结果计数不符')
        rows=['非单片或标题、日期不完整']*(g['read']-len(g['rows']))
        for r in g['rows']:
            t=r['title']
            if not re.fullmatch(r'20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d\+08:00',r['published']):
                raise ValueError('作品时间不全')
            if cn.NOISE.search(t) or NOISE.search(t) or '前世记忆' in t or not MARKERS.search(t):
                rows.append('推广、合集或无主题词')
            else:
                rows.append((t,r['url'],r['published'],'公开索引作品时间'))
        f=batch(spec,rows,snap['fromDay'],datetime.fromisoformat(snap['until']))
        if j.get('creator'):
            name=cn.creator(j['creator'],SECRET)
            if not name:
                raise ValueError('创作者名称不符')
            f['credits']={x['url']:name for x in f['rows']}
        if p=='dy':
            f['hasReplies']=[x['url'] for x in f['rows'] if x['url'] in g.get('hasReplies',[])]
        if g.get('error') and not g['rows']:
            f.update(status='检索无匹配' if j.get('creator') else '索引缺失',error='没有可核的署名、单片或时间')
        feeds.append(f)
    return dict(checked=now().isoformat(),until=snap['until'],feeds=feeds)


def validate(group,snap):
    if group['until']!=snap['until']:
        raise ValueError('索引批次不符')
    seen=set()
    for f in group['feeds']:
        p=f['origin']
        if not (p in SITES and f['method']=='search' and f['role']=='A' and
                f['query'].startswith('site:'+SITES[p]+'/video/ ') and re.fullmatch('search-[a-z0-9-]+',f['id'])
                and f['id'] not in seen and set(f)<=set('id name method origin role query status read skipped rows error credits hasReplies'.split())):
            raise ValueError('检索入口不符')
        if f.get('credits') and (p!='dy' or any('"'+n+'"' not in f['query'] for n in f['credits'].values())):
            raise ValueError('创作者检索与署名不符')
        if not (set(f.get('hasReplies',[]))|set(f.get('credits',{})))<={r['url'] for r in f['rows']}:
            raise ValueError('作品标记缺少来源')
        seen.add(f['id'])
        yield dict(f,checked=group['checked'])


def verify_bi(group,snap):
    # 每组轮流抽取原作品页。仅访问去掉参数的 B 站作品 URL，不访问网页内返回的任意地址。
    from itertools import zip_longest
    parts=[[r['url'] for r in s['rows']] for s in group['feeds'] if s['origin']=='bi']
    urls=list(dict.fromkeys(href for rank in zip_longest(*parts) for href in rank if href))
    targets=[public_link('bi',x) for x in urls[:16]]
    if not targets:
        raise ValueError('没有可复核的 B 站作品')
    spec=dict(id='bi-check',origin='bi',method='bi-video',role='A',name='B 站 · 检索后核对原作',cap=len(targets))
    rows,names,details=cn.scan_links(spec,targets,public_get,SECRET)
    f=batch(spec,rows,snap['fromDay'],datetime.fromisoformat(snap['until']))
    f.update(details,checked=now().isoformat())
    f['credits']={x['url']:names[x['url']] for x in f['rows'] if x['url'] in names}
    return f
