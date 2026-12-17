"""只解析公开网页、Atom 与已获准的公开搜索摘要。不读取账号、回复者或媒体文件。"""
from collections import Counter
from datetime import timedelta
from hashlib import sha256
import html
import json
import re
import time
import urllib.error
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

from 取材边界 import exclude_company


NODES={'qna':'问与答','openai':'OpenAI','claude':'Claude','codex':'Codex','gemini':'Gemini'}
AI=re.compile(r'(?<![a-z])(?:ai|gpt|llm|claude|openai|chatgpt|codex|gemini|opus|cursor|deepseek|qwen|kimi|grok|copilot|agents?|mcp|skills?|rag|tts|asr|vibe\s*coding|tokens?)(?![a-z])|人工智能|智能体|大模型|豆包|千问|通义|文心一言|大语言|多模态|提示词|自注意力|语音识别|方言转|幻觉|推理模型|上下文|生图|模型训练|机器学习|深度学习|神经网络|龙虾|智谱|元宝|哈基米',re.I)
ASK=re.compile(r'[?？]|怎么|怎样|为啥|为什么|哪[个里家款些种位]|啥情况|有[没人谁]|是否|如何|求[助教推荐解]|请[教问]|想问|是不是|能不能|可不可以|[吗么嘛呢啊][~！!。 ]*$')
PROBLEM=re.compile(r'失忆|记不住|健忘|没法|无法|连不上|看不到|找不到|不[会能对准稳行]|用不了|不见了|不动了|失败|异常|出错|报错|突然|卡[住顿死]|消失|没了|中断|丢失|变[慢差贵]|降智|太[慢贵快]|限[流额制]|用完|用光|不够|消耗|缩水|重置|跑偏|乱编|重复|崩[溃了]|听不懂|误[判报删]|有问题|多扣')
NOISE=re.compile(r'拼车|搭车|上车|合租|出[售租]|转[租让卖]|求购|收[一个张 ]|车位|求[码邀]|送[码号]|代[充付购]|求[个一]?渠道|接码|返利|邀请码|中转|求[个一]?号|抽[奖送]|[卖买]号|送额度|站长|[微威]信号|私聊|[Qq]群|加群|自荐|全\s*\d{3,}\s*集|全集免费|[0-9]{3,}\s*集[全精]|付费班|接单赚钱')
BV=r'BV[A-Za-z0-9]{10}'
WX_PAGE=r'https://aitanyan\.com/articles/[a-z0-9-]+/'
BYLINE=re.compile(r'[\w\u3400-\u9fff .·&\-（）()丨｜+！!]{1,40}')


def declare(add):
    for slug,label in NODES.items():
        add('v2-'+slug,'v2','V2EX · '+label,'v2','https://www.v2ex.com/feed/'+slug+'.xml',node=slug)
    add('bi-ai','bi','B 站 · 人工智能分区原作','bi-video','https://www.bilibili.com/c/ai/',cap=16)
    add('wx-video','wx','视频号作者 · AI调研员视频目录','wx-video','https://aitanyan.com/videos/',cap=12,author='diao')


def demand(title):
    if not re.search(r'[\u4e00-\u9fff]',title) or NOISE.search(title):
        return ''
    if ASK.search(title):
        return '中文疑问线索'
    return '中文困难线索' if PROBLEM.search(title) else ''


ACCOUNT=re.compile(r'封[号禁]|封的|[被解]封|代过|KYC|账号|帐号|账户|订阅|套餐|反代|验证身份|认证|IP\b|手机号|买|收[一张]|优惠|付费|支付|信用卡|绑卡|换区|地区|土区|区免费|Google Pay|Google Play|SheerID|Ultra.*降级|降级.*Ultra|登录|开通|重置卡|重置|怎么[开搞]|到账|赠金|额度|限速|限流|token|消耗|入手|入？|升级到|划算|价格|多少钱|小国家|[美港]区|用什么卡',re.I)
CONCRETE=re.compile(r'做|制作|实现|怎么用|为什么|记忆|哪个|哪[款家种]|失忆|对话|语音|指令|自动|工具|支持|使用|识别|口播|桌面|视[频觉]|音[频乐]|生成|查询|控制|操作|擅长|变慢|输入|输出|模型提供|扩展|应用|接入|变蠢|降智|编程|幻觉|出错|错误|编造|知识库|总结|[写改]作|文件|[所能]力|场景|上[下传]|模式|功能|画图|选[择项]|标签|编[程码]|遇到|界面|app|agent|skydive|skills?|MCP|CLI',re.I)


def section(title):
    # 供读者缩小范围。不能预设帖子里一定有人求助。
    if ACCOUNT.search(title) or re.search('升级.*ultra|必要开|住宅 IP|代过|代付|通过服务',title,re.I):
        return 'account'
    if (CONCRETE.search(title) and (ASK.search(title) or PROBLEM.search(title)) and
            not re.search('教你|解决了|[一1]招|教程|研究人员|比.*强很多|解决方案|真爽|太好用了|直接上手玩',title)):
        return 'use'
    return 'other'


def v2(spec,raw):
    if b'<!ENTITY' in raw.upper() or b'<!DOCTYPE' in raw.upper():
        raise ValueError('不支持的订阅格式')
    tree=ET.fromstring(raw)
    if tree.tag.rsplit('}',1)[-1]!='feed' or not any(
            t.get('rel')=='self' and t.get('href')==spec['endpoint'] for t in tree.findall('{*}link')):
        raise ValueError('节点与订阅不符')
    for entry in tree.findall('{*}entry'):
        title=entry.findtext('{*}title','')
        if spec['node']=='qna' and not AI.search(title):
            yield '综合区未见 AI 词'
        elif not demand(title):
            yield '无明确中文求助词或疑似推广交易'
        else:
            href=next((t.get('href') for t in entry.findall('{*}link') if t.get('rel')=='alternate'),None)
            yield title,href,entry.findtext('{*}published'),'帖子首发'


def schema(s,kind):
    # 只读结构化数据，绝不执行页面脚本。仅接受与本页相符的主条目。
    for match in re.finditer(r'<script\b[^>]*\btype=["\x27]?application/ld\+json[^>]*>(.*?)</script>',s,re.I|re.S):
        try:
            obj=json.loads(match[1])
        except ValueError:
            continue
        if isinstance(obj,dict) and obj.get('@type')==kind:
            return obj
    raise ValueError('无作品结构化信息')


def locations(spec,raw):
    s=raw.decode()
    if spec['method']=='bi-video':
        if '人工智能' not in s:
            raise ValueError('未读到分区')
        links=['https://www.bilibili.com/video/'+code+'/' for code in
               re.findall(r'href="(?:https:)?//www\.bilibili\.com/video/('+BV+r')(?:[/?][^"]*)?"',s)]
    else:
        if '视频号' not in s or 'AI调研员' not in s:
            raise ValueError('未确认作者目录')
        items=schema(s,'CollectionPage')['mainEntity']['itemListElement']
        links=[x['url'] for x in items if re.fullmatch(WX_PAGE,x.get('url',''))]
    results=list(dict.fromkeys(links))[:spec['cap']]
    if not results:
        raise ValueError('目录未解析到作品')
    return results


def video(spec,href,raw):
    obj=schema(raw.decode(),'VideoObject')
    if spec['method']=='bi-video':
        if obj['url'].rstrip('/')!=href.rstrip('/'):
            raise ValueError('作品编号不符')
        name=obj.get('author',{}).get('name','')
        return (obj['name'],href,obj['datePublished'],'B 站作品发布'),name
    if not re.fullmatch(WX_PAGE,href) or not obj.get('contentUrl','').startswith(
            'https://aitanyan.com/img/videos/'+href.rstrip('/').rsplit('/',1)[-1]+'/'):
        raise ValueError('只有文章，未确认视频')
    return (obj['name'],href,obj['uploadDate'],'作者网站视频上传'),'AI调研员'


def creator(name,secret):
    if not isinstance(name,str) or not BYLINE.fullmatch(name) or secret.search(name):
        return ''
    try:
        exclude_company(name)
    except ValueError:
        return ''
    return name.strip()


def scan(spec,raw,get,secret):
    return scan_links(spec,locations(spec,raw),get,secret)


def scan_links(spec,targets,get,secret):
    rows,names=[],{}
    digests={}
    problems=Counter()
    for href in targets:
        time.sleep(1.4)
        try:
            exclude_company(href)
            data=get(href)
            digests[href]=sha256(data).hexdigest()
            row,name=video(spec,href,data)
            if NOISE.search(row[0]):
                rows.append('疑似推广交易')
                continue
            rows.append(row)
            if credit:=creator(name,secret):
                names[href]=credit
        except Exception as ex:
            code=ex.code if isinstance(ex,urllib.error.HTTPError) else None
            problems['HTTP '+str(code) if code else type(ex).__name__]+=1
            if code in (403,429) or sum(problems.values())>=3:
                break
    return rows,names,dict(available=len(targets),attempted=len(rows)+sum(problems.values()),
                          detailsFailed=dict(problems),detailHashes=digests)


def watch(until,days,get,secret,known):
    # 只有账号名称和榜单日期。作品、作者候选、短链、需求不能相互充数。
    by_name={x['name'] for x in known if x['tier']!='待核'}
    out=[]
    for delta in (2,3):
        if delta>=days:
            continue
        day=(until.date()-timedelta(days=delta))
        for column,field in [('1','科技'),('3','科学科普')]:
            if out:
                time.sleep(1.4)
            href='https://www.youwant.cn/rank/blogger/1/'+day.strftime('%Y%m%d')+'/'+column+'.html'
            d=dict(day=day.isoformat(),field=field,url=href,names=[])
            out.append(d)
            try:
                data=get(href)
                text=data.decode()
                if day.strftime('%Y年%m月%d日')+'-日榜-'+field not in text:
                    raise ValueError('榜单日或类别不一致')
                names=re.findall(r'<a class="js-login" href="/home/#/blogger/detail/[^"]+">\s*<p>([^<]+)</p>',text)
                if not names:
                    raise ValueError('空榜')
                d['read']=len(names)
                d['sha256']=sha256(data).hexdigest()
                for name in names:
                    name=creator(html.unescape(name),secret)
                    if name and (name in by_name or re.search('AI|AGI|智能|机器学习|机器人|量子位|算法|大模型|机器之心',name,re.I)):
                        d['names'].append(name)
            except Exception as ex:
                d['error']=type(ex).__name__
                if isinstance(ex,urllib.error.HTTPError) and ex.code in (403,429):
                    break
        if out[-1].get('error')=='HTTPError':
            break
    return out
