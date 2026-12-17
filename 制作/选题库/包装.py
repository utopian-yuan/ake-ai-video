"""把已审提案变成可交换的封面、无声开头和看片页。包装草排不接触作品目录。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import os
import subprocess
import re

from PIL import Image
from 审题 import safe_dir,read_local,need,words,validate
from 镜表 import ROOT,HERE,digest,signature,check_focus
from 取材边界 import exclude_company

COVERS=['封面-个人主页-3x4.png','封面-分享卡片-4x3.png']
MOVIE='开头.mp4'
SOURCE=HERE/'选题库'
TYPE=ROOT/'制作/封面排版.html'


def dump(p,obj):
    p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def child(parent,name,create=False):
    need(isinstance(name,str) and re.fullmatch(r'[\w-][\w.-]*',name),'请使用目录内的简单文件名')
    exclude_company(name)
    f=parent/name
    need(not f.is_symlink(),'不沿链接取材或写入')
    if create:
        f.mkdir(exist_ok=True)
    return f


def source(unit,topic):
    path=child(unit,'模板.html')
    source=path.read_text(encoding='utf-8')
    need(source.count('%%ROUTE%%')==1,'样片要指定 A 或 B 开场')
    if '数据' in topic:
        filename=topic['数据']
        child(unit.parent.parent,filename)
        need(filename.endswith('.json') and source.count('%%DATA%%')==1,'模板需绑定实测数据')
        raw=read_local(unit.parent.parent,filename)
        source=source.replace('%%DATA%%',json.dumps(raw,ensure_ascii=False).replace('<',r'\u003c'))
    exclude_company(source)
    return source


def specs(proposal,topic,actions,variant):
    words(topic,'栏目 底图 样式 模式 素材性质 对象 约定 边界 下文 理由')
    need(topic.get('建议') in ('A','B',None),'编辑建议须为 A、B 或 null')
    need(topic['样式'] in ('sand','archive','photo') and topic['模式'] in ['A','B','C','D'],'检查封面版式和导演模式')
    opening={'A':topic['A']['开头'],'B':topic['B']['开头'],'reason':topic['理由']}
    need(opening['A'].strip()!=opening['B'].strip(),'请比较两种不同的开头')
    # 试排中的 choice 只标当前拍摄的分支，编辑意见另存。
    opening['choice']=variant
    v=topic[variant]
    words(v,'发布标题 封面 第一眼 开头 看到 误读')
    need(isinstance(v['横排'],list) and all(isinstance(s,str) and s.strip() for s in v['横排'])
         and ''.join(v['横排'])==v['封面'],'两种比例须保留相同的封面短题')
    rows=actions[variant]
    need(isinstance(rows,list) and type(v['兑现']) is int and 1<=v['兑现']<=len(rows),'兑现须指向有效的动作序号')
    acts,beats,caps=[],{},[]
    prev=0
    state=v['第一眼']
    for i,r in enumerate(rows,1):
        need(isinstance(r,list) and len(r)==7,'每行填三帧、字幕、动作、焦点和新状态')
        a,m,b,line,move,focus,end=r
        need(all(type(f) is int for f in (a,m,b)) and a==prev+1 and a<m<b,'动作应从第 1 帧连续展开')
        need(all(isinstance(x,str) and x.strip() for x in (line,move,end)),'字幕、动作、结果不能为空')
        bid='B'+str(i)
        beat=dict(mode=topic['模式'],line=line,entry=state,exit=end,feel=move,expect=topic['约定'])
        beats[bid]=beat
        act=dict(beat=bid,move=move,cue=line,keys=[a,m,b],focus=focus,states={'anchor':[state,end]})
        check_focus(act,bid)
        acts.append(act)
        caps.append([round(prev*1000/30),int(b*1000/30),line])
        prev,state=b,end
    job=dict(title=v['封面'],section=topic['栏目'],poster=topic['底图'],size=[1920,1080],fps=30,
             experiment={'silent':True},shots=[[1,prev,'01',topic['对象']]],captions_ms=caps)
    art=topic['底图']
    need(re.fullmatch(r'[\w-]+',art),'底图名称不合规')
    scene={'space':topic['素材性质'],'framing':v['第一眼']}
    if topic['模式']=='C':
        scene['cast']=topic['表演']
    detail={'scene':'S1','type':'motion','src':'镜头/开场.html','why':v['开头'],'before':v['第一眼'],
            'after':state,'handoff':topic['下文'],'test':v['误读'],'actions':acts}
    director=dict(line=topic['对象'],rhythm=v['开头'],limits=topic['边界'],objects={'anchor':topic['对象']},
                  scenes={'S1':scene},beats=beats,transitions={},sound={})
    plan=dict(version=3,script='',audience=proposal['受众'],question=topic['约定'],takeaway=proposal['收获'],
              evidence=proposal['已知'],opening=opening,director=director,shots={'01':detail})
    return job,plan


def video_check(path,frames):
    raw=subprocess.check_output(['ffprobe','-v','error','-show_entries',
        'stream=codec_type,width,height,avg_frame_rate,nb_frames','-of','json',path])
    streams=json.loads(raw)['streams']
    need(len(streams)==1 and streams[0].get('codec_type')=='video','预演仅允许无声视频')
    row=streams[0]
    need((row['width'],row['height'],row['avg_frame_rate'],int(row['nb_frames']))==(1920,1080,'30/1',frames),
         '分辨率、帧率或样片总帧数与动作不符')


def make_files(folder,job,plan,cfg,src,kind):
    # 用现有片场的独立试排入口。只保留可复建输入和输出，临时逐帧缓存随工作目录释放。
    with TemporaryDirectory(dir=folder) as scratch:
        ep=Path(scratch)
        dump(ep/'制作单.json',job)
        dump(ep/'后期.json',cfg)
        if kind=='视频':
            from 片场 import multitrack
            (ep/'镜头').mkdir()
            (ep/'试剪').mkdir()
            (ep/'镜头/开场.html').write_text(src,encoding='utf-8')
            dump(ep/'画面.json',plan)
            multitrack(ep,job,SimpleNamespace(stage='sample',take='draft'))
            result=ep/'试剪/无声试镜.mp4'
            video_check(result,job['shots'][-1][1])
            os.replace(result,child(folder,MOVIE))
        else:
            subprocess.run(['node',HERE/'封面.cjs',ep,'缩图'],check=True,cwd=ROOT)
            for f in COVERS:
                os.replace(ep/'缩图'/f,child(folder,f))


def versioned(folder,kind,files,stamp,build,generate):
    receipt=child(folder,kind+'校验.json')
    def readback():
        return {n:digest(child(folder,n)) for n in files if child(folder,n).is_file()}
    old=read_local(folder,receipt.name) if receipt.exists() else {}
    current=readback()
    if old==dict(inputs=stamp,files=current) and len(current)==len(files):return
    need(build,'请更新 '+folder.parent.name+' '+folder.name+' '+kind+('，用 --render' if kind=='视频' else '，用 --covers'))
    generate()
    dump(receipt,dict(inputs=stamp,files=readback()))


def branch(folder,job,plan,cfg,src,args):
    art=ROOT/cfg['cover']['art']
    if args.render or not args.covers:
        stamp=signature(src,job['captions_ms'],job['shots'],cfg['text'],
              [digest(HERE/n) for n in ['无声试排.py','画面.cjs','字幕.swift','合成.py','多路.py']])
        versioned(folder,'视频',[MOVIE],stamp,args.render,
                  lambda:make_files(folder,job,plan,cfg,src,'视频'))
        video_check(folder/MOVIE,job['shots'][-1][1])
    if args.covers or not args.render:
        suffixes=[] if job['poster']=='placeholder' else ['.png','-横.png']
        for suffix in suffixes:child(art,job['poster']+suffix)
        stamp=signature(job['title'],job['section'],job['poster'],cfg['cover'],digest(TYPE),digest(HERE/'封面.cjs'),
                [digest(art/(job['poster']+s)) for s in suffixes])
        versioned(folder,'封面',COVERS,stamp,args.covers,
                  lambda:make_files(folder,job,plan,cfg,src,'封面'))
        for name,size in zip(COVERS,[(1080,1440),(1440,1080)]):
            with Image.open(folder/name) as image:
                need(image.format=='PNG' and image.size==size,'检查独立双封面尺寸')
                image.verify()


def outputs(base,data):
    handoff={}
    for key,d in data.items():
        t=d['topic']
        decision=t['建议']
        p=d['source']
        entry=dict(状态='编辑建议，未立项',依据等级=t['素材性质'],核实边界=t['边界'],下文=t['下文'],
                   audience=p['受众'],question=t['约定'],takeaway=p['收获'],evidence=p['已知'],
                   opening=dict(A=t['A']['开头'],B=t['B']['开头'],choice=decision,reason=t['理由']))
        entry['候选']={}
        for v in ('A','B'):
            part=t[v]
            actions=d['actions'][v]
            folder=base/key/v
            row=actions[part['兑现']-1]
            entry['候选'][v]=dict(发布标题=part['发布标题'],制作单=dict(title=part['封面'],section=t['栏目'],poster=t['底图']),
               cover=dict(style=t['样式'],art=str((base/'底图').relative_to(ROOT)),wide_title=part['横排']),
               第一眼=part['第一眼'],核对帧=row[1],观察=part['看到'],可能的误读=part['误读'],
               位置=f'{key}/{v}/',校验={name:digest(folder/name) for name in (MOVIE,*COVERS)})
        handoff[key]=entry
    view={k:{field:d[field] for field in ('topic','actions','question','decision')} for k,d in data.items()}
    body=(SOURCE/'试映模板.html').read_text(encoding='utf-8')
    need(body.count('%%INPUT%%')==1,'请检查试映模板')
    body=body.replace('%%INPUT%%',json.dumps(view,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c'))
    return {'试映.html':body,'导演交接.json':json.dumps(handoff,ensure_ascii=False,indent=2)+'\n'}


def publish_local(base,data,check):
    for name,payload in outputs(base,data).items():
        path=child(base,name)
        if check:
            need(path.exists() and path.read_text(encoding='utf-8')==payload,name+' 已过期，请重建')
        else:
            temp=child(base,name+'.tmp')
            temp.write_text(payload,encoding='utf-8')
            os.replace(temp,path)
    print('已核对' if check else '已生成',base/'试映.html','·',len(data),'题，仅试排')


def run(args):
    root=safe_dir(args.round)
    base=child(root,'包装')
    need(base.is_dir(),'先在提案中建立包装目录')
    conf=read_local(base,'包装.json')
    need(isinstance(conf,dict) and conf,'请选择要试排的题目')
    proposals={p['id']:p for p in validate(root)[2]['提案']}
    partial=args.covers or args.render
    need(not (args.check and partial) and (not args.only or partial),'只读检查与重建媒体分开运行')
    need(set(args.only or [])<=set(conf)<=set(proposals),'包装题号未列入审议')
    data={}
    for key,t in conf.items():
        if args.only and key not in args.only:continue
        unit=child(base,key)
        need(unit.is_dir(),'未找到试排输入 '+key)
        actions=read_local(unit,'动作.json')
        template=source(unit,t)
        p=proposals[key]
        info=dict(topic=t,actions=actions,question=p['问题'],decision=p['决定'],source=p)
        data[key]=info
        for v in ('A','B'):
            job,plan=specs(p,t,actions,v)
            src=template.replace('%%ROUTE%%',v)
            folder=child(unit,v,create=partial)
            need(folder.is_dir(),'请先试排 A 与 B')
            art=str(child(base,'底图').relative_to(ROOT))
            cfg=dict(text=dict(keywords=[],notes_ms=[]),cover=dict(style=t['样式'],art=art,wide_title=t[v]['横排']))
            print(key,v,job['title'],flush=True)
            branch(folder,job,plan,cfg,src,args)
        need(t['A']['发布标题']!=t['B']['发布标题'] or t['A']['封面']!=t['B']['封面'] or
             actions['A']!=actions['B'],'两版没有可比较的差异')
    if partial:
        print('本轮媒体已核对。用 pack 轮次名 更新整轮看样与交接。')
        return
    publish_local(base,data,args.check)
