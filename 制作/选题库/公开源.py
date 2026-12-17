"""公开、只读、无账号。源返回的文本只当数据。输出限标题、公开地址、日期及核查信息。"""
import concurrent.futures
import gzip
import hashlib
import html
import io
import json
import re
import time
import urllib.error
import urllib.parse as url
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from 取材边界 import exclude_company
import 中文来源

CN = timezone(timedelta(hours=8))
MAX_BYTES = 8 * 1024 * 1024
DAY = re.compile(r'\d{4}-\d\d-\d\d')
SECRET = re.compile(r'(?i)\b(?:sk[-_]|ghp_|github_pat_|xox[baprs]-)[a-z0-9_-]{12}|[\w.+-]+@[\w.-]+\.\w{2,}|(?:/Users/|/home/|[A-Z]:\\Users\\)\S+|(?<!\d)1[3-9]\d{9}(?!\d)')
CATALOG = {
    'issues':'github.com', 'releases':'github.com', 'ask':'news.ycombinator.com',
    'so':'stackoverflow.com', 'qa':'ai.stackexchange.com', 'openai':'openai.com',
    'deepmind':'deepmind.google', 'qwen':'qwen.ai', 'hf':'huggingface.co',
    'deepseek':'api-docs.deepseek.com', 'arxiv':'arxiv.org','papers':'arxiv.org',
    'yt':'www.youtube.com', 'wx':'aitanyan.com liweinlp.com',
    'dy':'www.douyin.com jingxuan.douyin.com', 'bi':'www.bilibili.com', 'v2':'www.v2ex.com'
}


def now():
    return datetime.now(CN).replace(microsecond=0)


def feeds(catalog):
    src, people, _, _ = catalog
    table = {x['id']: x for x in src['sources']}
    roles = {x['id']:x['role'] for x in src['groups']}
    items = []

    def add(name, key, label, method, endpoint, **extra):
        x = table[key]
        items.append(dict(id=name, origin=key, role=roles[x['group']], name=label or x['name'],
                          method=method, endpoint=endpoint, **extra))

    repo = table['issues']['candidate']['repo']
    if repo != 'openai/codex' or table['releases']['candidate']['repo'] != repo:
        raise ValueError('先核对公开库')
    for key, name, terms in [
        ('recent','新问题',''),
        ('memory','会话','(compaction OR memory OR "context window" OR "chat history")'),
        ('tools','技能与执行','(skill OR skills OR subagent OR "tool call" OR retry)')]:
        q = f'repo:{repo} is:issue' + (' in:title ' + terms if terms else '')
        endpoint = 'https://api.github.com/search/issues?' + url.urlencode(
            dict(q=q, sort='created', order='desc', per_page=100 if not terms else 50))
        add('gh-'+key,'issues','Codex 问题单 · '+name,'issues',endpoint)
    add('ask','ask',None,'hn','https://hn.algolia.com/api/v1/search_by_date?tags=ask_hn&hitsPerPage=300')
    for key, args in [('qa','site=ai'),('so','site=stackoverflow&tagged=llm')]:
        add(key,key,None,'stack','https://api.stackexchange.com/2.3/questions?order=desc&sort=creation&pagesize=60&'+args)
    add('releases','releases','Codex 最近稳定版','release','https://api.github.com/repos/'+repo+'/releases/latest')
    for key, href in [('openai','https://openai.com/news/rss.xml'),('deepmind','https://deepmind.google/blog/rss.xml'),
                      ('qwen','https://qwen.ai/research/rss?language=zh-CN'),('hf','https://huggingface.co/blog/feed.xml')]:
        add(key,key,None,'rss',href)
    add('deepseek','deepseek',None,'changes','https://api-docs.deepseek.com/zh-cn/updates/')
    for href in table['arxiv']['candidate']['feeds']:
        cat = href.rsplit('/',1)[1]
        if href not in ('https://rss.arxiv.org/rss/cs.AI','https://rss.arxiv.org/rss/cs.CL'):
            raise ValueError('未登记的订阅地址')
        add('arxiv-'+cat[-2:].lower(),'arxiv','arXiv · '+cat,'arxiv',href)
    add('papers','papers',None,'papers','https://huggingface.co/api/daily_papers')
    for p in people['creators']:
        if p['tier']=='待核':
            continue
        if p.get('channelId'):
            cid = p['channelId']
            add('yt-'+p['id'],'yt','YouTube · '+p['name'],'youtube',
                'https://www.youtube.com/feeds/videos.xml?channel_id='+cid,channel=cid,author=p['id'])
        if p['id'] in ('diao','liwei'):
            feed = {'diao':'https://aitanyan.com/index.xml','liwei':'https://liweinlp.com/feed'}[p['id']]
            add('web-'+p['id'],'wx','作者网站 · '+p['name'],'rss',feed,author=p['id'])
    中文来源.declare(add)
    return items


def stamp(value):
    if isinstance(value,(int,float)):
        dt = datetime.fromtimestamp(value,timezone.utc)
    else:
        value = str(value).strip()
        if DAY.fullmatch(value):
            return datetime.fromisoformat(value).date().isoformat()
        try:
            dt = datetime.fromisoformat(value)
        except ValueError:
            dt = parsedate_to_datetime(value)
    if not dt.tzinfo:
        raise ValueError('缺少时区')
    return dt.astimezone(CN).isoformat(timespec='seconds')


def public_link(key, href):
    # 只记录来源预期的站点。绝不自动访问条目链接。
    p = url.urlsplit(href.strip())
    if p.scheme not in ('http','https') or p.netloc.lower() not in CATALOG[key].split():
        raise ValueError('不是预期站点')
    keep = {'ask':{'id'},'yt':{'v'},'qwen':{'id'}}.get(key,set())
    query = url.urlencode([(k,v) for k,v in url.parse_qsl(p.query) if k in keep])
    path = p.path
    if key in ('arxiv','papers'):
        path = re.sub(r'v\d+$','',path)
        if not re.fullmatch(r'/abs/\d{4}\.\d{4,5}',path):
            raise ValueError('论文编号异常')
    if key=='yt' and not re.fullmatch(r'v=[\w-]{11}',query):
        raise ValueError('作品编号异常')
    if key=='ask' and not re.fullmatch(r'id=\d+',query):
        raise ValueError('讨论编号异常')
    if key in ('qa','so'):
        found=re.match(r'/questions/(\d+)',path)
        if not found:
            raise ValueError('问题编号异常')
        path='/questions/'+found[1]
    if key=='dy':
        found=re.fullmatch(r'/(?:m/)?video/(\d{18,20})/?',path)
        if not found:
            raise ValueError('只收公开作品地址')
        return 'https://www.douyin.com/video/'+found[1]
    if key=='bi':
        if not re.fullmatch('/video/'+中文来源.BV+'/?',path):
            raise ValueError('只收公开作品地址')
        path=path.rstrip('/')+'/'
    if key=='v2' and not re.fullmatch(r'/t/\d+',path):
        raise ValueError('只收公开帖子')
    return url.urlunsplit(('https',p.netloc.lower(),path,query,p.fragment if key=='deepseek' else ''))


def normalized(key, title, href, day, kind):
    if not isinstance(title,str) or not isinstance(href,str):
        raise ValueError('缺少公开标题或链接')
    title=' '.join(html.unescape(title).split())
    href=public_link(key,href)
    exclude_company(title,href)
    if not title or len(title)>480 or len(href)>620 or SECRET.search(title+' '+url.unquote(href)):
        raise ValueError('过滤')
    return dict(title=title,url=href,published=stamp(day),dateType=kind)


def parse_xml(spec,data):
    if b'<!ENTITY' in data.upper() or b'<!DOCTYPE' in data.upper():
        raise ValueError('不支持该 XML')
    tree=ET.fromstring(data)
    method=spec['method']
    if method=='youtube':
        # 频道头有时省去 UC。作品本身仍须逐条使用名单中完整的频道编号。
        if tree.tag.rsplit('}',1)[-1]!='feed' or tree.findtext('{*}channelId') not in (spec['channel'],spec['channel'][2:]):
            raise ValueError('频道身份不符')
        for x in tree.findall('{*}entry'):
            if x.findtext('{*}channelId')!=spec['channel']:
                raise ValueError('作品频道不符')
            yield x.findtext('{*}title'), 'https://www.youtube.com/watch?v='+x.findtext('{*}videoId',''), x.findtext('{*}published'), '作品首发'
        return
    if tree.find('{*}channel') is None:
        raise ValueError('未找到 RSS 频道')
    for x in tree.findall('.//{*}item'):
        when=x.findtext('{*}pubDate') or x.findtext('{*}date')
        typ='文章发布'
        if method=='arxiv':
            info=re.search(r'Announce Type:\s*([\w-]+)',x.findtext('{*}description',''))
            if not info or info[1] not in ('new','cross'):
                yield '修订或公告类型未知'
                continue
            typ='论文公告'
        yield x.findtext('{*}title'),x.findtext('{*}link'),when,typ


def parse(spec,data):
    method=spec['method']
    if method=='v2':
        yield from 中文来源.v2(spec,data)
        return
    if method in ('rss','youtube','arxiv'):
        yield from parse_xml(spec,data)
        return
    if method=='changes':
        chunks=re.split(r'<h2\b[^>]*id="时间-(\d{4}-\d{2}-\d{2})"[^>]*>',data.decode())
        if len(chunks)<3:
            raise ValueError('更新页格式变化')
        for day,part in zip(chunks[1::2],chunks[2::2]):
            titles=[html.unescape(re.sub('<[^>]+>','',t)).replace('\u200b','').strip()
                    for t in re.findall(r'<h3\b[^>]*>(.*?)</h3>',part,flags=re.S)]
            yield 'DeepSeek · '+' / '.join(titles[:2]) if titles else '', spec['endpoint']+'#时间-'+day,day,'产品更新'
        return
    obj=json.loads(data)
    if method=='issues':
        for x in obj['items']:
            if 'pull_request' in x or not re.fullmatch(r'https://github.com/openai/codex/issues/\d+',x['html_url']):
                yield '非问题单'
                continue
            yield x['title'],x['html_url'],x['created_at'],'问题首发'
    elif method=='release':
        if not obj.get('draft') and not obj.get('prerelease'):
            yield 'Codex · '+obj['tag_name'],obj['html_url'],obj['published_at'],'稳定版发布'
    elif method=='hn':
        for x in obj['hits']:
            yield x['title'],'https://news.ycombinator.com/item?id='+str(x['objectID']),x['created_at'],'提问时间'
    elif method=='stack':
        for x in obj['items']:
            yield x['title'],x['link'],x['creation_date'],'提问时间'
    elif method=='papers':
        for x in obj:
            p=x['paper']
            yield x['title'],'https://arxiv.org/abs/'+p['id'],p.get('publishedAt') or x['publishedAt'],'论文页面日期'
    else:
        raise ValueError('未知接入类型')


def public_get(endpoint):
    req=urllib.request.Request(endpoint,headers={'User-Agent':'AkeTopics/1.0 (public feed reader)','Accept-Encoding':'gzip'})
    with urllib.request.urlopen(req, timeout=14) as res:
        body=res.read(MAX_BYTES+1)
        if len(body)>MAX_BYTES:
            raise ValueError('响应过大')
        if body[:2]==b'\x1f\x8b':
            with gzip.GzipFile(fileobj=io.BytesIO(body)) as f:
                body=f.read(MAX_BYTES+1)
            if len(body)>MAX_BYTES:
                raise ValueError('解压后过大')
        return body


def batch(spec,rows,start,until):
    skip=Counter()
    kept=[]
    total=0
    for row in rows:
        total+=1
        if isinstance(row,str):
            skip[row]+=1
            continue
        try:
            r=normalized(spec['origin'],*row)
        except (ValueError,AttributeError,TypeError,OverflowError):
            skip['字段或范围不合要求']+=1
            continue
        if r['published'][:10]<start:
            skip['早于时间窗']+=1
        elif r['published']>until.isoformat():
            skip['晚于采集截止']+=1
        elif re.match('^(密码保护|Protected:|Private:)',r['title'],re.I):
            skip['非公开']+=1
        else:
            kept.append(r)
    invalid=skip['字段或范围不合要求']
    status='成功' if kept else '时间窗内无记录'
    if invalid and not kept and invalid==total:
        status='解析异常'
    elif not total:
        status='空响应'
    return dict(**spec,status=status,read=total,skipped=dict(skip),rows=kept)


def collect_one(spec,start,until):
    try:
        raw=public_get(spec['endpoint'])
        if spec['method'] in ('bi-video','wx-video'):
            rows,names,details=中文来源.scan(spec,raw,public_get,SECRET)
            b=batch(spec,rows,start,until)
            b.update(details)
            b['credits']={x['url']:names[x['url']] for x in b['rows'] if x['url'] in names}
            if details['detailsFailed']:
                b['status']='部分失败' if rows else '失败'
        else:
            b=batch(spec,parse(spec,raw),start,until)
        if spec['method']=='stack':
            b['backoff']=int(json.loads(raw).get('backoff',0))
        return dict(b,checked=now().isoformat(),responseSha256=hashlib.sha256(raw).hexdigest())
    except Exception as ex:
        err='HTTP '+str(ex.code) if isinstance(ex,urllib.error.HTTPError) else type(ex).__name__
        return dict(**spec,status='失败',error=err,checked=now().isoformat(),read=0,skipped={},rows=[])


def gather(specs,days,creators=()):
    until=now()
    start=(until.date()-timedelta(days=days-1)).isoformat()
    hosts=defaultdict(list)
    for spec in specs:
        hosts[url.urlsplit(spec['endpoint']).hostname].append(spec)
    # 同主机串行。限流时保留其余站点的结果。
    def group(items):
        out=[]
        blocked=False
        for i,spec in enumerate(items):
            if blocked:
                result=dict(**spec,status='跳过限流',checked=now().isoformat(),read=0,skipped={},rows=[])
            else:
                if i:
                    time.sleep(1.1)
                result=collect_one(spec,start,until)
                blocked=result.get('error') in ('HTTP 403','HTTP 429') or bool(result.get('backoff'))
            out.append(result)
            print(spec['id'],result['status'],len(result['rows']),result.get('error',''),flush=True)
        return out
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        watch=pool.submit(中文来源.watch,until,days,public_get,SECRET,creators) if creators else None
        entries=[v for result in pool.map(group,hosts.values()) for v in result]
    return dict(version=2,fromDay=start,until=until.isoformat(),finished=now().isoformat(),
                feeds=entries,watch=watch.result() if watch else [])
