"""One authoring document for story, framing, handoffs and production briefs."""
import base64
import json
import re
from pathlib import Path

from 镜表 import HERE, MEDIA, TYPES, fields, local, need, text, signature, norm
from 剪辑.转场 import joins
from 剪辑 import 声音设计
import 观众
import 参考片 as refs

STYLES = {'D':'综合表达','A':'原理推演','C':'角色表演','B':'节奏与趣味'}
ROUTES = {'motion':'原理动画','whiteboard':'白板','html':'界面','screen':'实录','quote':'原文','blender':'三维表演'}


def skeleton(job, script):
    shots = {}
    for a,b,k,_ in job.get('shots',[]) or [(None,None,'01','')]:
        action = dict(beat='B1', cue='', move='', focus=[], states={})
        if a is not None:
            action['keys'] = [a,(a+b)//2,b]
        need(k not in shots, '镜号重复 '+k)
        shots[k] = dict(scene='S1',type='',why='',before='',after='',handoff='',test='',
                        src='',actions=[action])
    result=dict(version=3,script=script,audience='',question='',takeaway='',evidence='',
                opening=dict(A='',B='',choice='',reason=''),
                director=dict(line='',rhythm='',limits='',objects={},transitions={},sound={},
                              beats={'B1':dict(mode='',line='',entry='',exit='',feel='',expect='')},
                              scenes={'S1':dict(space='',framing='')}),shots=shots)
    if script=='原稿/采用稿.txt' and not job.get('experiment'):
        result['director']['viewer']=观众.outline()
    return result


def identifiers(rows, ctx):
    need(isinstance(rows,dict) and rows and all(isinstance(k,str) and re.fullmatch(r'[\w-]+',k)
         for k in rows), ctx+' 需要唯一的短 ID，使用文字、数字、下划线或连字符')


def unit_source(s):
    return '镜头/导演.py' if s['type']=='blender' else s['src']


def orders(plan):
    """One owner per editable source. Dependencies are production inputs, not cuts."""
    shots=plan['shots']
    sources={k:unit_source(s) for k,s in shots.items()}
    groups={}
    for k,s in shots.items():
        group=groups.setdefault(sources[k],dict(src=sources[k],shots=[],routes=[],requires=[]))
        group['shots'].append(k)
        if s['type'] not in group['routes']:
            group['routes'].append(s['type'])
        for dep in s.get('needs',[]):
            need(dep in shots and dep!=k,k+' 工单依赖的镜号有误')
            if sources[dep]!=sources[k] and sources[dep] not in group['requires']:
                group['requires'].append(sources[dep])
    done=set()
    waves=[]
    while len(done)<len(groups):
        wave=[g for src,g in groups.items() if src not in done and set(g['requires'])<=done]
        need(wave,'制作工单存在循环依赖，检查共用源和 needs')
        waves.append(wave)
        done.update(g['src'] for g in wave)
    return waves


def validate(plan, job=None):
    d=plan['director']
    fields(d,'line rhythm limits','导演方案')
    beats,scenes,objects=d['beats'],d['scenes'],d['objects']
    for rows,name in [(beats,'叙事节拍'),(scenes,'场景'),(objects,'视觉对象'),(plan['shots'],'镜头')]:
        identifiers(rows,name)
    need(all(text(v) for v in objects.values()),'说明每个对象用什么特征辨认')
    for name,b in beats.items():
        fields(b,'line entry exit feel expect',name)
        need(norm(b['line']) and b.get('mode') in STYLES,name+' 需要真实口播和本段主导策略 D/A/C/B')
    for name,sc in scenes.items():
        fields(sc,'space framing',name)
        if 'cast' in sc:
            fields(sc['cast'],'goal belief obstacle response trace',name+' 主角')
    beat_order,scene_order=[],[]
    last={}
    for k,s in plan['shots'].items():
        fields(s,'scene why before after handoff test',k)
        sc=s['scene']
        need(sc in scenes,k+' 找不到场景 '+sc)
        if not scene_order or scene_order[-1]!=sc:
            scene_order.append(sc)
        need(s.get('type') in TYPES,k+' 镜种无效')
        if 'acting' in s:
            need(s['type']=='blender' and s.get('actor') is True and s['acting'] in ('speak','react'),
                 k+' 表演镜需要 blender、actor 为 true，并选择 speak 或 react')
        if 'component' in s:
            from 画材 import OPTIONS,pair_data
            c=s['component']
            need(isinstance(c,dict),k+' 组件需要对象')
            fields(c,'preset',k)
            expected='screen' if c['preset']=='选区实录' else OPTIONS.get(c['preset'])
            need(expected==s['type'],k+' 画材与镜种不匹配')
            if c['preset'] not in ('插画','表情'):
                fields(c,'pair object',k)
                pair_data(plan,c['pair'])
            elif 'file' in c:
                fields(c,'source',k)
        if s['type']!='blender':
            fields(s,'src',k)
            path=Path(s['src'])
            need(not path.is_absolute() and '..' not in path.parts and str(path)==s['src'],k+' 用期内规范路径')
        need(not set(s).intersection(('keys','focus','cue','offset_ms','timing')),k+' 词点与焦点只在 actions 填写')
        need(isinstance(s.get('actions'),list) and s['actions'],k+' 缺少动作')
        need(isinstance(s.get('needs',[]),list),k+' needs 填镜号数组')
        need(isinstance(s.get('refs',{}),dict) and all(text(v) for v in s.get('refs',{}).values()),
             k+' refs 填参考编号和取舍')
        for i,a in enumerate(s['actions'],1):
            tag=f'{k} 动作 {i}'
            fields(a,'beat move cue',tag)
            bid=a['beat']
            need(bid in beats,tag+' 未知节拍 '+bid)
            if not beat_order or beat_order[-1]!=bid:
                beat_order.append(bid)
            need(norm(a['cue']) and (norm(a['cue']) in norm(beats[bid]['line']) or 'offset_ms' in a),
                 tag+' 触发词不在对应节拍里，请核对原稿或注明相邻词偏移')
            if beats[bid]['mode']=='C' or s.get('actor'):
                need('cast' in scenes[sc],sc+' 缺主角的动机、反应与后果')
            states=a.get('states')
            need(isinstance(states,dict) and states,tag+' 缺对象状态')
            for obj,pair in states.items():
                need(obj in objects,tag+' 未登记对象 '+obj)
                need(isinstance(pair,list) and len(pair)==2 and all(text(t) for t in pair),
                     tag+' 需要对象的前后状态 '+obj)
                need(obj not in last or last[obj]==pair[0],f'{tag} 对象 {obj} 断接，上次停在「{last.get(obj)}」')
                last[obj]=pair[1]
            if 'hold' in a:
                fields(a,'hold',tag)
    need(list(beats)==beat_order,'节拍缺失、回跳或顺序不符 '+str(beat_order))
    need(list(scenes)==scene_order,'场景缺失或顺序不符，回到原空间时给新场景编号')
    spoken=norm(''.join(b['line'] for b in beats.values()))
    if job:
        need(spoken==norm(''.join(c[2] for c in job['captions_ms'])),'节拍口播与制作单字幕不一致，保留定稿')
        need(list(plan['shots'])==[r[2] for r in job['shots']],'分镜和制作单镜号顺序不同')
    joins(plan,job)
    声音设计.project(plan,job)
    观众.validate(plan,job)
    orders(plan)
    return spoken


def original(ep,plan):
    if plan.get('script'):
        path=local(ep,plan['script'])
        need(path.is_file(),'采用稿不存在 '+plan['script'])
        expected=path.read_text(encoding='utf-8-sig')
        actual=''.join(b['line'] for b in plan['director']['beats'].values())
        need(''.join(expected.split())==''.join(actual.split()),'节拍与本期采用稿不一致，请核对标点、遗漏和改写')


def sketches(ep, a):
    if 'sketch' not in a:
        return []
    parts=a['sketch'] if isinstance(a['sketch'],list) else [a['sketch']]
    need(len(parts) in (1,3),'sketch 填一张构图或前、中、后三张')
    data=[]
    for name in parts:
        path=local(ep,name)
        mime={'.svg':'svg+xml','.png':'png','.jpg':'jpeg','.jpeg':'jpeg','.webp':'webp'}.get(path.suffix.lower())
        need(mime and path.is_file(),'核对走位图 '+name)
        data.append('data:image/'+mime+';base64,'+base64.b64encode(path.read_bytes()).decode())
    return data


def lookups(plan):
    rows={}
    if not any(s.get('query') or s.get('refs') for s in plan['shots'].values()):
        return rows
    films=refs.library()
    known={f['id']+'-'+r['id']: (r['name'], refs.jump(f['url'],r['span'][0]),r['risk'])
           for f in films.values() for r in f['lessons']}
    for k,s in plan['shots'].items():
        choices=s.get('refs',{})
        matches=refs.find(films,s['query'],2,choices) if s.get('query') else []
        rows[k]=[]
        for id in [*choices,*(r['ref'] for r in matches)]:
            need(id in known,k+' 参考库没有 '+id)
            name,url,risk=known[id]
            rows[k].append(dict(id=id,title=name,url=url,risk=risk,use=choices.get(id)))
    return rows


def package(ep,job,plan,timed=False,*,preview=None,occlusions=None):
    """Build read-only projections. A word board is valid before audio or assets exist."""
    from 镜表 import validate_topic, check_focus
    need(plan.get('version')==3,'旧镜表仍走 plan，分镜板使用 v3')
    validate_topic(plan)
    # A mime study has action cues in the script but no spoken or captioned lines.
    # Only the silent preview can use them. Keep timed production checks intact.
    mime=(preview is not None and job.get('experiment',{}).get('silent') is True
          and job['experiment'].get('pose')=='actor' and not job.get('captions_ms'))
    if mime:
        need(plan.get('script') and not job.get('sources') and not job.get('cuts_ms')
             and list(plan['shots'])==[r[2] for r in job['shots']]
             and all(s['type']=='blender' for s in plan['shots'].values()),
             '默戏分镜需要动作原稿和同序的表演镜头')
    spoken=validate(plan, job if timed and not mime else None)
    original(ep,plan)
    if not timed and not plan.get('script'):
        need(job.get('captions_ms') and spoken==norm(''.join(c[2] for c in job['captions_ms'])),
             '草排缺采用稿，或与制作单的口播不符')
    d=plan['director']
    links=lookups(plan)
    title=job.get('title') or ep.name
    tag='按帧试排 · 制作前须预检' if timed else '按词草排 · 尚未定帧'
    missing=sum(1 for s in plan['shots'].values() for a in s['actions'] if 'sketch' not in a)
    if preview is not None:
        dialogue=job.get('experiment',{}).get('dialogue') is True and not job['experiment'].get('silent')
        need(timed and (mime or job.get('experiment',{}).get('silent') or dialogue),'试镜抽帧仅用于定帧样片')
        tag='有声试镜 · 实际画面抽帧' if dialogue else '无声试镜 · 成品抽帧，未配音'
    elif missing:
        tag+=f' · {missing} 处仅有焦点框'
    key=signature(plan,job if timed else title)[:12]
    header=f'{title}　/　{tag}　/　{key}'
    opening=plan['opening']
    brief=['# '+header,'',d['line'],'',f"给谁看　{plan['audience']}",'',
           '开场的疑问　'+plan['question'],'','观众能判断　'+plan['takeaway'],'','依据　'+plan['evidence'],'',
           '节奏与声音　'+d['rhythm'],'','表达边界　'+d['limits'],'','## 两种开场','',
           'A　'+opening['A'],'','B　'+opening['B'],'',f"选择 {opening['choice']}　{opening['reason']}",'','## 贯穿的对象','']
    brief.extend(f"- {id}　{desc}" for id,desc in d['objects'].items())
    beats=['# '+header,'']
    for id,b in d['beats'].items():
        uses=[k for k,s in plan['shots'].items() if any(a['beat']==id for a in s['actions'])]
        beats.extend([f"## {id}　{STYLES[b['mode']]}　·　{' / '.join(uses)}",'','> '+b['line'],'',
            b['entry']+' → '+b['exit'],'','情绪　'+b['feel'],'','期待或回收　'+b['expect'],''])
    for id,sc in d['scenes'].items():
        brief.extend(['',f"## {id}　{sc['space']}",'',sc['framing']])
        if 'cast' in sc:
            c=sc['cast']
            brief.extend(['',f"主角想{c['goal']}。它以为{c['belief']}。{c['obstacle']}。{c['response']}。{c['trace']}。"])
    times={k:[a,b] for a,b,k,_ in job['shots']} if timed else {}
    units=orders(plan)
    cuts=joins(plan,job if timed else None)
    score=声音设计.project(plan,job if timed else None)
    hints=声音设计.descriptions(plan,score)
    incoming={c['right']:c for c in cuts}
    outgoing={c['left']:c for c in cuts}
    report=['# '+header,'','同一批可并行准备。共用文件只交一人维护，按镜号交回可编辑来源、实际词点与自检发现。']
    guide=观众.brief(plan)
    brief.extend(guide)
    report.extend(guide)
    for wave,groups in enumerate(units,1):
        report.extend(['',f'## 第 {wave} 批'])
        for g in groups:
            report.extend(['',f"### {g['src']}　·　{' / '.join(ROUTES[t] for t in g['routes'])}",'',
                '等候　'+('、'.join(g['requires']) or '可独立准备')])
            for k in g['shots']:
                s=plan['shots'][k]
                span=' — '.join(map(str,times[k]))+' 帧' if timed else '按词草排'
                report.extend(['',f"#### {k}　{span}　{d['scenes'][s['scene']]['space']}",'',
                    s['why'],'',s['before']+' → '+s['after'],''])
                if s['type']=='blender' and 'acting' in s:
                    mode={'speak':'出镜对白，核对字音与嘴型','react':'只做反应，保留闭口'}[s['acting']]
                    report.extend(['表演　自定义角色 · '+mode+'。核查眼神、轮廓、支点和道具前后状态。',''])
                for a in s['actions']:
                    check_focus(a,k)
                    frames=' / '.join(map(str,a['keys'])) if timed else '待配音'
                    state='、'.join(f"{o} {x} → {y}" for o,(x,y) in a['states'].items())
                    report.append(f"- {a['beat']} 「{a['cue']}」 {frames}　{a['move']}　焦点 {a['focus']}　{state}")
                if 'component' in s:
                    c=s['component']
                    report.extend(['','画材　'+c['preset']+'　'+c.get('purpose','')])
                    if 'pair' in c:
                        report.append('共用原文　'+' ／ '.join(plan['pairs'][c['pair']]['lines']))
                    if 'file' in c:
                        report.append('底图　'+c['file']+'　来源　'+c['source'])
                if s['type'] in MEDIA:
                    report.extend(['','排除公司项目，核查原件及结论范围　'+s.get('proves','取材后补')])
                for side,c in [('接入',incoming.get(k)),('交出',outgoing.get(k))]:
                    if not c:
                        continue
                    when=' → '.join(map(str,c['cut']))+' 帧' if timed else ' → '.join('「'+v+'」' for v in c['cues'])
                    report.extend(['',f"**{side}　{c['left']} → {c['right']}**　{when}　{c['title']}",'',
                                   c['out']+' → '+c['land']])
                    report.extend('- '+line for line in c['details'])
                if k not in outgoing:
                    report.extend(['','交接　'+s['handoff']])
                if k in hints:
                    report.extend(['','声音　'+hints[k]])
                report.extend(['','检查　'+s['test']])
                for item in links.get(k,[]):
                    if item['use']:
                        report.extend(['',f"[{item['id']}]({item['url']})　{item['use']}"])
    board=dict(title=title,tag=tag,version=key,styles=STYLES,routes=ROUTES,
               plan=plan,frames=times,references=links,waves=units,shotOrder=list(plan['shots']),transitions=cuts)
    if hints:board.update(sound=hints,soundScenes=score)
    # In an untimed board deliberately omit provisional frame numbers.
    if not timed:
        board['plan']=json.loads(json.dumps(plan))
        for t in board['plan']['director'].get('transitions',{}).values():
            t.pop('span',None)
        for s in board['plan']['shots'].values():
            for a in s['actions']:
                a.pop('keys',None)
    data={**board,'preview':preview is not None,'occlusions':occlusions or {},
          'art':preview if preview is not None else {k:[sketches(ep,a) for a in s['actions']] for k,s in plan['shots'].items()}}
    page=(HERE/'分镜板.html').read_text().replace('__BOARD__',json.dumps(data,ensure_ascii=False).replace('<',r'\u003c'))
    folder=local(ep,'分镜')
    folder.mkdir(exist_ok=True)
    for name,content in [('导演方案.md',brief),('叙事节拍.md',beats),('制作工单.md',report),
                         ('分镜.json',json.dumps(board,ensure_ascii=False,indent=2)),('分镜板.html',page)]:
        path=local(ep,'分镜/'+name)
        path.write_text(('\n'.join(content) if isinstance(content,list) else content)+'\n')
    print(f"{tag} · {len(d['beats'])} 节拍 · {len(plan['shots'])} 镜 · {sum(len(r['actions']) for r in plan['shots'].values())} 个动作 · {folder/'分镜板.html'}")
