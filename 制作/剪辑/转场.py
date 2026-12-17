"""The director owns the cut. Both shot owners and the editor see the same decision."""
from 镜表 import fields, need

KINDS = {'cut': '直接切', 'carry': '跟住对象', 'occlude': '借物遮挡'}


def joins(plan, job=None):
    """One record per declared boundary, in edit order. Old plans retain handoff only."""
    director = plan.get('director', {})
    if 'transitions' not in director:
        return []
    specs = director['transitions']
    shots = plan['shots']
    ids = list(shots)
    need(isinstance(specs, dict), 'director.transitions 按出镜镜号填写')
    for k in specs:
        need(k in shots and k != ids[-1], k+' 不存在或已是末镜，不能再转场')
    times = {k:(a,b) for a,b,k,_ in job['shots']} if job else {}
    rows = []
    busy_until = 0
    for left,right in zip(ids, ids[1:]):
        a,b = shots[left],shots[right]
        tag = f'{left} → {right}'
        cross = a['scene'] != b['scene'] or a['type'] != b['type']
        if left not in specs:
            need(not cross, tag+' 换场或换镜种，请在 director.transitions.'+left+' 交代下一镜的落点，直接切也可以')
            continue
        spec = specs[left]
        need(isinstance(spec,dict), tag+' 转场应填对象')
        fields(spec,'to mode land',tag)
        need(spec['to']==right, tag+' 必须接相邻镜号，请核对重排后的 to')
        mode = spec['mode']
        need(mode in KINDS, tag+' 选 cut、carry 或 occlude')
        allowed = {'to','mode','land','sound'}
        title = KINDS[mode]
        if mode != 'cut':
            allowed.add('anchor')
            fields(spec,'anchor',tag)
            obj = spec['anchor']
            need(obj in director['objects'], tag+' 转场对象未登记 '+obj)
            title += ' · '+director['objects'][obj]
        details = []
        if mode == 'occlude':
            allowed.update(('motive','fallback','span'))
            fields(spec,'motive fallback',tag)
            details += ['动机　'+spec['motive'], '简化版　'+spec['fallback']]
            if job:
                span = spec.get('span')
                need(isinstance(span,list) and len(span)==2 and all(type(x)==int for x in span),
                     tag+' 定帧后填遮挡起止帧 span')
                lo,hi = span
                start,end = times[left]
                first,last = times[right]
                need(start<=lo<hi<=last and end+1==first and lo<=first and hi>=end,
                     tag+' 遮挡范围要在两镜内，覆盖切前末帧或切后首帧')
                need(lo>busy_until,tag+' 遮挡与上一个转场重叠')
                busy_until = hi
                details.insert(0,f'逐帧复核　{lo}–{hi} 帧')
        if 'sound' in spec:
            fields(spec,'sound',tag)
            details.append('声音　'+spec['sound'])
        need(not set(spec)-allowed,tag+' 检查多余的转场字段 '+', '.join(sorted(set(spec)-allowed)))
        row = dict(left=left,right=right,mode=mode,title=title,out=a['handoff'],land=spec['land'],
                   cues=[a['actions'][-1]['cue'],b['actions'][0]['cue']],details=details)
        if job:
            row['cut'] = [times[left][1],times[right][0]]
            if mode=='occlude':
                row['span'] = spec['span']
        rows.append(row)
    return rows


def exposures(take, rows):
    """Keep fast passes visible even in a draft that normally skips frames."""
    ranges = [f"{r['span'][0]}:{r['span'][1]}" for r in rows if 'span' in r]
    return dict(take,frames=','.join([take['frames'],*ranges])) if ranges else take


def for_viewer(plan, rows):
    """Enrich only the viewer's shot data. Never mutate the plan used for production."""
    if not rows:
        return plan
    shots = plan['shots'].copy()
    for row in rows:
        k = row['left']
        shots[k] = dict(shots[k],outgoing=row)
    return dict(plan,shots=shots)
