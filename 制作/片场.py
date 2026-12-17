"""本地视频片场。入口不发起付费配音或发布。"""
import subprocess,json,hashlib,argparse
from pathlib import Path
from 取材边界 import check, exclude_company
HERE=Path(__file__).resolve().parent;ROOT=HERE.parent
def run(*cmd):
    print('▶',*map(str,cmd),flush=True)
    subprocess.run(list(map(str,cmd)),cwd=ROOT,check=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def multitrack(ep,job,a):
    from 镜表 import read, init, layout, need, take_for, signature
    from 多路 import sound, prepare, frame_cache
    from 合成 import gen
    from 审看 import (fingerprint,assembly,cover_stamp,verify,reviewed,release)
    from 剪辑.转场 import joins, exposures, for_viewer
    from 剪辑 import 声音设计
    from 对白 import dump
    import 观众
    stage,mode = a.stage,a.take
    if mode=='final':
        need(job.get('character')!='placeholder' and job.get('poster')!='placeholder',
             '占位只用于试排，请按 AGENTS.md 创建正式角色或改用无角色镜头，并准备正式封面')
    if stage=='audience':
        from 镜表 import local
        dest=local(ep,a.dest) if a.dest else ep
        need(not a.dest or dest.parent==ep/'试剪','观众复听请指定本期试剪下的单个版本')
        # An independent edit has its own times and cannot inherit the original shot IDs.
        plan=read(local(dest,'画面.json')) if (dest/'画面.json').is_file() else {}
        return 观众.audit(dest,plan,read(local(dest,'制作单.json')))
    if stage=='edit' and job:
        from 镜表 import local
        need(mode=='draft' and a.dest,'正式工程的删剪对照请指定 --dest 试剪/试版名称')
        study=local(ep,a.dest)
        need(study.parent==ep/'试剪' and study.name!='精剪' and (study/'剪辑.json').is_file(),
             '删剪试版需在试剪下独立建目录，保留原制作单和精剪')
        edl=read(study/'剪辑.json')
        exclude_company(edl)
        need(edl.get('study')=='recut','需填写 recut 试剪单')
    elif stage=='edit':
        need(mode=='draft' and not job and (ep/'剪辑.json').is_file(),'后期对照需另建试剪目录，填剪辑.json，不使用正式制作单')
        study=read(ep/'剪辑.json').get('study')
        if study=='sound':
            from 剪辑.试听 import compare
            return compare(ep)
        if study=='cross':
            from 剪辑.衔接 import compare
            return compare(ep,run)
        from 剪辑.对照 import compare
        return compare(ep,run,a.gpu)
    if stage=='init':
        from 稿件 import production
        production(ep, a.script)
        return init(ep,job,a.script)
    need((ep/'画面.json').is_file(),'本期缺画面.json，先在制作单旁执行 init')
    plan=read(ep/'画面.json')
    trial=ep.parent.name=='试剪' and ep.parent.parent.parent==ROOT/'作品'
    if (ep/'编剧/送审.json').is_file() and read(ep/'编剧/送审.json').get('viewer') and not job.get('experiment'):
        need(观众.enabled(plan),'新版采用稿缺 director.viewer，请补回观众导览')
    if stage not in ('capture','assets','board','status','sample'):
        from 稿件 import production
        production(ep, plan.get('script'), for_voice=stage=='voice' and not job.get('experiment'))
    if stage=='capture':
        from 画材 import capture
        need(a.pair,'capture 需要 --pair 指定两行演示文本')
        return capture(ep,plan,a.pair,a.dest or '素材')
    if stage=='room':
        exclude_company(plan)
        return 观众.room(ep,plan)
    if stage=='board':
        from 分镜 import package
        check(ep,plan,sketches_only=True)
        if job.get('character') and not job.get('experiment'):
            from 表演.正片 import route
            route(job,plan)
        return package(ep,job,plan)
    if stage=='assets':
        from 画材 import components
        from 分镜 import validate, original
        validate(plan)
        original(ep,plan)
        check(ep,plan)
        return components(ep,plan,write=True)
    need(job.get('shots'),'定帧生产需要制作单.json，未定帧时使用 board')
    if stage in ('voice','mix'):
        exclude_company(plan)
        if 观众.enabled(plan):
            观众.validate(plan,job)
        if stage=='mix' and 声音设计.active(plan):
            from 分镜 import original
            from 剪辑.场景混音 import mix
            layout(job,plan)
            original(ep,plan)
            mix(ep,job,plan)
            if plan['director'].get('source_audio'):
                from 剪辑.原片声 import overlay
                overlay(ep,job,plan)
            return
        sound(ep,job,stage)
        if stage=='mix':
            # Restore a legacy project without carrying its previous score signature.
            p=ep/'声音/来源校验.json'
            state=read(p)
            if state.pop('score',None) is not None:dump(p,state)
        return
    cfg=read(ep/'后期.json')
    exclude_company(cfg)
    if stage=='status':
        exclude_company(plan)
    else:
        check(ep,plan)
    if stage=='sample':
        from 无声试排 import sample
        need(mode=='draft', '试排不制作精剪')
        if job.get('experiment',{}).get('dialogue') is True:
            from 表演.试拍 import dialogue
            if 声音设计.active(plan):
                from 剪辑.场景混音 import verify as check_mix
                check_mix(ep,声音设计.project(plan,job))
            elif (ep/'声音/来源校验.json').is_file():
                need('score' not in read(ep/'声音/来源校验.json'),'已移除场景声方案，请重新 mix')
            return dialogue(ep,job,plan,cfg,gpu=a.gpu)
        return sample(ep,job,plan,cfg)
    need(not set(job).intersection(cfg),'后期配置不能覆盖制作单')
    total = layout(job,plan)
    cuts = joins(plan,job)
    from 表演.正片 import route, full_rate
    acting=route(job,plan) if not (stage=='plan' and job.get('experiment')) else False
    if acting:
        from 表演.正片 import prepare,bake,frame_cache
    if plan['version']==3:
        from 分镜 import original, package
        original(ep,plan)
    if any('component' in s for s in plan['shots'].values()):
        from 画材 import components
        components(ep,plan,write=stage in ('plan','preflight','render'))
    native=trial and cfg.get('preview_hd') is True
    if native:
        need(job.get('experiment',{}).get('dialogue') is True and mode=='draft',
             '原尺寸预览只用于独立有声试剪')
    def settings(m):
        take=take_for(ep,job,plan,cfg,m)
        if (native or (cfg.get('native_frames') is True and not any(
                s['type']=='blender' for s in plan['shots'].values()))) and m=='draft':
            need(take['step']==1,'原尺寸有声试剪需逐帧渲染')
            take['size']=job['size'][0]
        return exposures(full_rate(job,plan,take) if acting else take,cuts)
    take = settings(mode)
    if stage=='plan':
        settings('draft');settings('final')
        if plan['version']==3:
            package(ep,job,plan,timed=True)
        print('镜表结构通过',len(job['shots']),'镜',total,'帧。preflight 另查真实素材和时间。')
        return
    need(stage not in ('release','cover') or mode=='final','交付或单出封面请指定 --take final')
    if stage=='bake' and not any(s['type']=='blender' for s in plan['shots'].values()):
        print('本期没有三维镜头，跳过 bake')
        return
    prepared = prepare(ep,job,plan,take,stage)
    scenes=声音设计.project(plan,job)
    if stage!='bake':
        if 声音设计.active(plan):
            from 剪辑.场景混音 import verify as check_mix
            check_mix(ep,scenes)
            if plan['director'].get('source_audio') or 'source_audio' in prepared[1]:
                from 剪辑.原片声 import verify as verify_source_audio
                verify_source_audio(ep,job,plan,prepared[1])
        else:
            need('score' not in prepared[1],'已移除场景声方案，请重新 mix')
    if plan['version']==3:
        brief=read(ep/'分镜/分镜.json')
        need(brief['plan']==plan and brief['version']==signature(plan,job)[:12],
             '导演分镜与制作单不同步，重新 plan')
    if stage=='bake':
        return bake(ep,run)
    if stage=='preflight':
        for note in 观众.check_audio(ep,plan,job):print(note)
        print('口播、时间线和素材预检通过。页面布局与动画在 render 检查。')
        return
    if stage=='edit':
        from 剪辑.重剪 import recut
        return recut(ep,study,edl,job,cfg,take,prepared[0],scenes,frame_cache,run,a)
    if 观众.enabled(plan) and stage!='status':
        观众.check_audio(ep,plan,job)
    if mode=='final' and stage!='status':
        draft=settings('draft')
        old=prepare(ep,job,plan,draft,'review')
        cache=frame_cache(ep,draft,old[0],'review',False,run)
        proof=assembly(ep,'draft',draft,fingerprint(job,plan,cfg,draft,old),cache)
        reviewed(ep,job,'draft',draft,proof,None)
    if stage=='render' and cfg.get('native_frames') and not acting:
        from 复用镜头 import warm
        warm(ep,cfg,mode,take,prepared[0],a.gpu,run)
    cache=frame_cache(ep,take,prepared[0],stage,a.gpu,run)
    if stage in ('render','status'):
        return
    stamp=fingerprint(job,plan,cfg,take,prepared)
    writing=stage in ('compose','finish')
    if writing:
        gen(ep,mode,0,take=take)
    proof=assembly(ep,mode,take,stamp,cache,write=writing)
    if stage=='compose':
        return
    cover=None
    if mode=='final':
        record=ep/'检查/封面校验.json'
        if stage in ('cover','finish'):
            run('node',HERE/'封面.cjs',ep,Path(take['output']).parent)
            dump(record,cover_stamp(ep,job,cfg,take))
            if stage=='cover':
                return
        cover=cover_stamp(ep,job,cfg,take)
        need(read(record)==cover,'封面底图、标题或文件变化，请重新 cover')
    label='有声试镜-字幕' if native else mode
    if stage in ('verify','finish'):
        return verify(ep,job,声音设计.for_viewer(for_viewer(plan,cuts),scenes),take,label,proof,cover)
    reviewed(ep,job,label,take,proof,cover)
    if stage=='release':
        return release(ep,take,signature(proof,cover,sha(ep/'检查/final-审看.json')))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('episode',type=Path)
    parser.add_argument('stage',choices=['init','board','plan','capture','assets','sample','edit','voice','room','mix','bake','preflight','audience','status','render','compose','cover','verify','finish','review','release'])
    parser.add_argument('--script',default='',help='init 时指定相对本期的纯口播稿路径，可先于配音')
    parser.add_argument('--take',choices=['draft','final'],default='draft')
    parser.add_argument('--pair',help='capture 指定镜表中的两行文本 ID')
    parser.add_argument('--dest',help='capture 的素材目录，或 edit、audience 的本期试剪子目录')
    parser.add_argument('--part',choices=['actor','art','voice','clips','chapters','sample','picture','finish','verify'],help='仅做删剪试版的指定部分')
    parser.add_argument('--gpu',action='store_true')
    a=parser.parse_args()
    try:
        exclude_company(str(a.episode),a.script)
        ep=a.episode.resolve()
        exclude_company(str(ep))
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    trial=ep.parent.name=='试剪' and ep.parent.parent.parent==ROOT/'作品' and ep.name!='精剪'
    if ep.parent!=ROOT/'作品' and not trial:raise SystemExit('期目录应在作品内')
    if trial and (a.take!='draft' or a.stage in ('release','cover','edit')):
        raise SystemExit('独立试剪只生成样片，不能替换或发布正片')
    if not ep.is_dir():raise SystemExit('先建立本期目录')
    if a.pair and a.stage!='capture' or a.dest and a.stage not in ('capture','edit','audience') or a.part and a.stage!='edit':
        raise SystemExit('--pair 用于 capture，--dest 用于 capture、edit 和 audience，--part 用于 edit')
    if a.stage!='init' and a.script:raise SystemExit('--script 仅用于 init')
    job=json.loads((ep/'制作单.json').read_text()) if (ep/'制作单.json').exists() else {}
    try:
        exclude_company(job)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    try:
        return multitrack(ep,job,a)
    except (ValueError,KeyError,TypeError,FileNotFoundError,AssertionError,subprocess.CalledProcessError) as exc:
        raise SystemExit(f'{a.stage} 未通过 · {type(exc).__name__} {exc}') from None
if __name__=='__main__':main()
