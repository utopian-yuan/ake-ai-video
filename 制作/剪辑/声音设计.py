"""Project a director's scene groups onto the existing action clock. No audio dependency for board."""
from 镜表 import need, text

# Each phrase is a gesture, never a loop. Relative frames, length in ms, peak dB, pan, MIDI.
PHRASES = {
    '俏皮': {'提示': [('木琴',0,205,-25,0,67), ('木琴',5,156,-26,.1,71)]},
    '回响': {'停顿': [('电钢琴',0,1050,-28,0,60), ('玻璃',8,920,-29,-.1,67)]},
}
# Material contact. Duration in ms, peak dB, resonance in Hz.
FOLEY = {'按下':(137,-18,346),'抬键':(103,-24,519),'铅笔':(388,-23,1742),
         '圈线':(527,-24,1310),'快写':(510,-24,1570),'纸角':(98,-24,678),
         '翻页':(460,-22,893),'揭起':(312,-24,774),'入袋':(397,-23,556),
         '折纸':(366,-22,792),'擦镜':(437,-25,862),'封口':(121,-22,534),
         '邮戳':(230,-20,245),'脚步':(130,-24,315),'木鱼':(119,-24,615),
         '瓷杯':(293,-26,1333),'轻风':(796,-31,316)}
POINTS = ('起','词','落')


def active(plan):
    return 'sound' in plan.get('director',{})


def anchor(mark,default,ids,plan,times,tag):
    k=mark.get('shot',default)
    i=mark.get('action',1)
    p=mark.get('point','词')
    off=mark.get('offset',0)
    need(k in ids and type(i) is int and 1<=i<=len(plan['shots'][k]['actions']),tag+' 镜号或动作序号越界')
    need(p in POINTS and type(off) is int,tag+' 用起、词、落和整数帧偏移')
    act=plan['shots'][k]['actions'][i-1]
    info=dict(shot=k,action=i,point=p,offset=off,cue=act['cue'])
    if times:
        keys=act.get('keys')
        need(isinstance(keys,list) and len(keys)==3 and all(type(v) is int for v in keys),tag+' 缺定帧动作')
        info['frame']=keys[POINTS.index(p)]+off
        need(times[ids[0]][0]<=info['frame']<=times[ids[-1]][1],tag+' 声音超出场景')
    return info


def project(plan,job=None):
    """One entry per continuous sound scene, keyed by first shot. Omitted shots stay dry."""
    if not active(plan):return []
    groups=plan['director']['sound']
    shots=list(plan['shots'])
    need(plan.get('version')==3 and isinstance(groups,dict) and set(groups)<=set(shots),
         'director.sound 用 v3 起始镜号分组')
    times={k:(a,b) for a,b,k,_ in job['shots']} if job else {}
    result=[];covered=set()
    for first in shots:
        if first not in groups:continue
        g=groups[first];tag=first+' 声音'
        need(isinstance(g,dict) and set(g)<={'style','to','why','events'} and text(g.get('why')),tag+' 填 style、why，可加 to、events')
        last=g.get('to',first);style=g.get('style')
        need(last in shots and shots.index(last)>=shots.index(first),tag+' 结束镜号有误')
        ids=shots[shots.index(first):shots.index(last)+1]
        need(covered.isdisjoint(ids),tag+' 场景重叠')
        covered.update(ids)
        need(style in ('俏皮','回响','现场','留白'),tag+' 选择俏皮、回响、现场或留白')
        events=g.get('events',[])
        need(isinstance(events,list) and (style!='留白' or not events),tag+' 留白只保留对白，其他事件用列表')
        row=dict(shots=ids,style=style,why=g['why'],events=[])
        if times:row.update(first=times[first][0],last=times[last][1])
        for e in events:
            point={'shot','action','point','offset'}
            need(isinstance(e,dict) and set(e)<=point|{'play','db','pan','stop'} and text(e.get('play')),tag+' 检查声音事件字段')
            name=e['play'];db=e.get('db',0);pan=e.get('pan',0)
            notes=PHRASES.get(style,{}).get(name)
            need(notes or name in FOLEY,tag+' 该场景不支持 '+name)
            need(type(db) in (float,int) and -36<=db<=9 and type(pan) in (float,int) and -1<=pan<=1,tag+' db 或 pan 越界')
            a=anchor(e,first,ids,plan,times,tag)
            a.update(play=name,db=db,pan=pan,bus='配乐' if notes else '拟音')
            if 'stop' in e:
                end=e['stop']
                need(isinstance(end,dict) and end and set(end)<=point,tag+' stop 需要动作落点')
                a['stop']=anchor(end,a['shot'],ids,plan,times,tag)
            if times:
                a['until']=a['stop']['frame'] if 'stop' in a else row['last']+1
                need(a['frame']+(notes[-1][1] if notes else 0)<a['until'],tag+' 收声太早，需留出起音，或选更短的声音')
            row['events'].append(a)
        need(style not in PHRASES or any(e['bus']=='配乐' for e in row['events']),tag+' 选定配乐后需指定乐句落点')
        result.append(row)
    return result


def descriptions(plan,rows):
    if not active(plan):return {}
    def position(e):
        if 'frame' in e:return str(e['frame'])+' 帧'
        return f"{e['shot']}「{e['cue']}」{e['point']}"+(f"{e['offset']:+d} 帧" if e['offset'] else '')
    output={k:'留白 · 只留对白' for k in plan['shots']}
    for row in rows:
        ids=row['shots']
        for k in ids:
            output[k]=row['style']+' · '+row['why']+('（承接 '+ids[0]+'）' if k!=ids[0] else '')
        for e in row['events']:
            msg='　'+e['play']+' @ '+position(e)
            if 'stop' in e:msg+='，'+position(e['stop'])+' 收'
            output[e['shot']]+=msg
    return output


def for_viewer(plan,rows):
    info=descriptions(plan,rows)
    if not info:return plan
    return dict(plan,shots={k:dict(s,soundInfo=info[k]) for k,s in plan['shots'].items()})
