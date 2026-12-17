"""在选题库内留存第一轮构思、复核编辑决定并生成可离线阅读的提案。"""
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from pathlib import Path
import json
import re

import 编目
from 取材边界 import exclude_company
from 公开源 import SECRET

BASE=编目.HERE/'提案'
VIEWS={'科学家','好奇宝宝','实验家','陌生观察者','发明家','跨学科','自主联想'}
STATES={'优先验证','保留','换问法','暂缓','放下'}
KINDS={'自主构思','个人经历','旧题延展','用户来题','参考触发','知识地图'}


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def safe_dir(key):
    need(re.fullmatch(r'[0-9A-Za-z一-鿿][0-9A-Za-z一-鿿_-]{0,63}',key),'请使用简短的提案目录名')
    exclude_company(key)
    root=BASE/key
    need(root.is_dir() and not BASE.is_symlink() and not root.is_symlink(),'请先在选题库/提案下建立本轮目录')
    return root


def read_local(root,name):
    file=root/name
    need(not file.is_symlink() and file.is_file(),'缺少本轮的 '+name)
    raw=file.read_text(encoding='utf-8')
    obj=json.loads(raw)
    exclude_company(obj)
    need(not SECRET.search(json.dumps(obj,ensure_ascii=False)),'请去掉可能的敏感信息')
    return obj


def words(row,keys):
    need(isinstance(row,dict),'请核对记录类型')
    for k in keys.split():
        need(isinstance(row.get(k),str) and row[k].strip(),'缺少 '+k)


def rows_by_id(items):
    need(isinstance(items,list),'需要列表')
    out={}
    for x in items:
        words(x,'id')
        key=x['id']
        need(re.fullmatch(r'[a-z][a-z0-9-]*',key) and key not in out,'编号重复或格式不符')
        out[key]=x
    return out


def source(root):
    data=read_local(root,'构思.json')
    words(data,'范围 独立性')
    need(set(data)=={'范围','独立性','想法'},'初稿只记范围、独立性和想法')
    ids=rows_by_id(data['想法'])
    for row in ids.values():
        words(row,'view question idea')
        need(row['view'] in VIEWS and set(row)=={'view','id','question','idea'},'检查视角或初稿字段')
        need('://' not in row['question']+row['idea'],'初稿中的外部来源请放到审议阶段登记')
    packed=json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    return data,sha256(packed).hexdigest()


def seal(key):
    root=safe_dir(key)
    draft,digest=source(root)
    receipt=root/'初稿记录.json'
    need(not (root/'审议.json').exists(),'已开始审议，不能补写独立构思时间')
    with receipt.open('x',encoding='utf-8') as out:
        stamp=datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')
        json.dump(dict(time=stamp,sha256=digest),out,ensure_ascii=False,indent=2)
        out.write('\n')
    print('已记录',len(draft['想法']),'条构思，未读取收件箱和同行材料。')


def link(ref,root,batches):
    words(ref,'名称')
    if set(ref)=={'名称','文件'}:
        name=ref['文件']
        need(isinstance(name,str) and re.fullmatch(r'[\w-]+\.(json|html|txt|md|png|csv|tsv|webp|jpg)',name),
             '本地依据限同目录的资料文件')
        p=root/name
        need(not p.is_symlink() and p.is_file(),'找不到本轮资料 '+name)
        return name
    if set(ref)=={'名称','链接'}:
        url=ref['链接']
    else:
        need(set(ref)=={'名称','批次','编号'},'资料需填写文件、链接或批次与编号')
        words(ref,'批次 编号')
        number=ref['批次']
        if number not in batches:
            need(re.fullmatch(r'\d{8}-\d{6}',number),'来源批次名不符')
            path=编目.local('制作/选题库/参考/批次/'+number+'/条目.jsonl')
            with path.open(encoding='utf-8') as entries:
                batches[number]={r['uid']:r['url'] for r in map(json.loads,entries)}
        url=batches[number].get(ref['编号'])
        need(url and sha256(url.encode()).hexdigest()[:16]==ref['编号'],'找不到对应的批次条目')
    exclude_company(url)
    need(isinstance(url,str) and not SECRET.search(url) and not re.search(r'[\s\\]',url),'来源链接有误')
    编目.url(url)
    return url


FIELDS='id 问题 起点 决定 受众 直觉 画面 收获 主角 新意 已知 边界 下一步 取舍'


def validate(root):
    draft,digest=source(root)
    receipt=read_local(root,'初稿记录.json')
    need(receipt.get('sha256')==digest,'初稿已改变。请还原构思或另开一轮，改进放进审议。')
    datetime.fromisoformat(receipt['time'])
    data=read_local(root,'审议.json')
    need(set(data)=={'推荐','总评','提案','余稿'},'审议需有推荐、总评、提案和余稿')
    words(data,'总评')
    seeds=rows_by_id(draft['想法'])
    proposals=rows_by_id(data['提案'])
    remains=rows_by_id(data['余稿'])
    used=set()
    choices=[]
    batches={}
    for k,p in proposals.items():
        words(p,FIELDS)
        need(set(p)==set(FIELDS.split())|{'初稿','资料'},'提案字段不匹配，请核对留档说明')
        need(p['起点'] in KINDS and p['决定'] in STATES,'检查起点或决定')
        ids=p['初稿']
        need(isinstance(ids,list) and all(isinstance(i,str) and i in seeds for i in ids)
             and len(set(ids))==len(ids),'请核对关联的初稿')
        used.update(ids)
        need(ids or p['起点']!='自主构思','自主构思必须指向初稿')
        refs=p['资料']
        need(isinstance(refs,list) and all(isinstance(r,dict) for r in refs),'资料应为列表')
        need(p['起点']!='参考触发' or refs,'参考触发需指出来源')
        for ref in refs:
            ref['href']=link(ref,root,batches)
        if p['决定']=='优先验证':
            choices.append(k)
    need(choices==([] if data['推荐'] is None else [data['推荐']]),'推荐应匹配唯一的优先验证题，也可填 null 且不选')
    need(used.isdisjoint(remains) and used|remains.keys()==seeds.keys(),'请说明每份初稿的去向')
    for r in remains.values():
        words(r,'原因')
    return draft,receipt,data


def review(key,check=False):
    from html import escape
    from tempfile import NamedTemporaryFile

    root=safe_dir(key)
    draft,receipt,data=validate(root)
    actors=rows_by_id(draft['想法'])
    def tag(text):
        return '<span>'+escape(text)+'</span>'
    def item(label,text):
        return '<dt>'+label+'</dt><dd>'+escape(text)+'</dd>'
    def fold(head,content):
        return '<details><summary>'+head+'</summary>'+content+'</details>'
    def section(p):
        header=tag(p['决定'])+tag(p['起点'])
        title='<h2>'+escape(p['问题'])+'</h2>'
        body='<dl>'+''.join(item(k,p[k]) for k in ('直觉','画面','收获','下一步'))+'</dl>'
        reason='<dl>'+''.join(item(k,p[k]) for k in ('受众','主角','新意','已知','边界'))+'</dl>'
        if p['初稿']:
            reason+='<p class="small">合并初稿　'+' ＋ '.join(escape(actors[i]['view'])+' · '+escape(actors[i]['question']) for i in p['初稿'])+'</p>'
        def anchor(r):
            extra=' target="_blank" rel="noopener noreferrer"' if r['href'].startswith('https:') else ''
            return '<a href="'+escape(r['href'])+'"'+extra+'>'+escape(r['名称'])+'</a>'
        links='<nav>'+''.join(map(anchor,p['资料']))+'</nav>' if p['资料'] else ''
        priority=p['id']==data['推荐']
        detail=fold('主编判断与证据边界',reason)
        if priority:
            detail=detail.replace('<details>','<details open>',1)
        return ('<article id="'+p['id']+'"><div class="tags">'+header+'</div>'+title+
                '<p class="why">'+escape(p['取舍'])+'</p>'+links+body+detail+'</article>')
    ranked=sorted(data['提案'],key=lambda p:p['id']!=data['推荐'])
    notes={r['id']:r['原因'] for r in data['余稿']}
    def seed(s):
        reason='<p>暂不展开　'+escape(notes[s['id']])+'</p>' if s['id'] in notes else ''
        return '<li>'+tag(s['view'])+'<strong>'+escape(s['question'])+'</strong><p>'+escape(s['idea'])+'</p>'+reason+'</li>'
    initial='<ol>'+''.join(map(seed,draft['想法']))+'</ol>'
    page=(编目.HERE/'提案模板.html').read_text(encoding='utf-8')
    bits=dict(date=escape(receipt['time'][:10]),scope=escape(draft['范围']),context=escape(draft['独立性']),
              summary=escape(data['总评']),items=''.join(map(section,ranked)),drafts=initial,
              count=str(len(actors)),total=str(len(ranked)))
    page=re.sub(r'%%([a-z]+)%%',lambda m:bits[m[1]],page)
    out=root/'选题会.html'
    need(not out.is_symlink(),'选题会页面不能是链接')
    if check:
        need(out.is_file() and out.read_text(encoding='utf-8')==page,'页面缺失或已过期，先运行 review 更新')
    else:
        with NamedTemporaryFile(dir=root,mode='w',encoding='utf-8',delete=False) as f:
            f.write(page)
        Path(f.name).replace(out)
    print('已核对' if check else '已生成',out)
    print(len(actors),'条初稿 ·',len(ranked),'份提案 ·',data['推荐'] or '本轮没有主推','· 未立项')
