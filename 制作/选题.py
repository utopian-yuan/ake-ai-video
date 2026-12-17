"""采集参考或整理选题提案。两者分开运行，不写入作品。"""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent/'选题库'))
import 编目
import 采集
import 检索
from 整理 import DB, HOME, HERE, FAILED, path_for, read, compile_batch
from 取材边界 import exclude_company


def dump(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'))


def write(path,text):
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(text,encoding='utf-8')
    temp.replace(path)


def make_page(bundle,catalog,notes,relative,history=()):
    table={x['uid']:x for x in bundle['items']}
    assert len(table)==len(bundle['items'])
    nodes={n['id']:dict(name=n['name'],question=n['question'],lens=n['lens']) for n in catalog[2]['nodes']}
    exclude_company(notes)
    for note in notes:
        编目.record(note,'label head text limit')
        if not note['refs'] or not all(ref in table and label for ref,label in note['refs']):
            raise ValueError('摘读必须能回到当前批次')
        if 'node' in note and note['node'] not in nodes:
            raise ValueError('没有对应的知识条目')
    data={**bundle,'nodes':nodes,'notes':notes,'path':relative,'history':history}
    text=dump(data).replace('<',r'\u003c')
    template=(HERE/'参考页模板.html').read_text(encoding='utf-8')
    assert template.count('%%COLLECTION%%')==1
    return template.replace('%%COLLECTION%%',text)


def render(key,catalog):
    directory=path_for(key)
    annotations=directory/'抽读.json'
    notes=read(annotations) if annotations.exists() else []
    bundle=compile_batch(key,catalog)
    archived=make_page(bundle,catalog,notes,'../../../')
    write(directory/'本轮参考.html',archived)
    write(directory/'条目.jsonl',''.join(dump(v)+'\n' for v in bundle['items']))
    summary=bundle['summary']
    with closing(sqlite3.connect(DB)) as db:
        history=db.execute('SELECT runs.batch,cutoff,count(*) FROM runs JOIN history USING(batch) GROUP BY runs.batch ORDER BY cutoff DESC').fetchall()
    if key==history[0][0]:
        write(HOME/'参考收件箱.html',make_page(bundle,catalog,notes,'../',history))
    print('参考批次',key,'· 本机索引去重后共',bundle['total'],'条')
    print(dump(summary))
    print('打开',directory/'本轮参考.html')
    if summary['endpoints']!=summary['success']:
        print('本批有未取得的入口，详见来源状态。')
        return 2
    return 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    cmd=parser.add_subparsers(required=True,dest='cmd')
    cmd.add_parser('sources',help='核对主动采集的入口，不联网')
    cmd.add_parser('history',help='列出本机已入库批次')
    pack=cmd.add_parser('pack',help='制作或核对提案的标题、双封面和无声开场')
    pack.add_argument('round',help='提案目录名')
    pack.add_argument('--only',nargs='+',help='只重建指定提案的媒体')
    pack.add_argument('--render',action='store_true',help='复用片场试排开头')
    pack.add_argument('--covers',action='store_true',help='复用两种封面版式')
    pack.add_argument('--check',action='store_true',help='只读核对全部包装')
    for op,help_text in [('seal','记录第一轮独立构思，不加载参考库'),('review','核对编辑决定并生成离线提案')]:
        task=cmd.add_parser(op,help=help_text)
        task.add_argument('round',help='选题库/提案下的目录名')
        if op=='review':
            task.add_argument('--check',action='store_true',help='只校验，不更新页面')
    fresh=cmd.add_parser('collect',help='公开请求一次，生成离线参考页')
    fresh.add_argument('--days',type=int,default=14)
    fresh.add_argument('--only',nargs='+',help='单独采集指定入口')
    rebuild=cmd.add_parser('replay',help='按原始快照重新归类，离线更新参考页')
    rebuild.add_argument('batch')
    retry=cmd.add_parser('retry',help='只补采失败或空响应的入口，保留原截止时间')
    retry.add_argument('batch')
    for name in ('search-plan','import-search','check-bi'):
        step=cmd.add_parser(name,help={'search-plan':'取得国内检索词','import-search':'登记公开索引数据','check-bi':'按组抽查 B 站公开单片'}[name])
        step.add_argument('batch')
        if name=='import-search':
            step.add_argument('payload')
    args=parser.parse_args()
    if args.cmd=='pack':
        import 包装
        try:
            包装.run(args)
        except (ValueError,KeyError,TypeError,FileNotFoundError) as exc:
            parser.error(str(exc))
        return 0
    if args.cmd in ('seal','review'):
        import 审题
        if args.cmd=='seal':
            审题.seal(args.round)
        else:
            审题.review(args.round,args.check)
        return 0
    catalog=编目.load()
    编目.validate(catalog)
    if args.cmd=='sources':
        for s in 采集.feeds(catalog):
            print(s['role'],s['id'],s['name'],s['endpoint'],sep='\t')
        return 0
    if args.cmd=='history':
        if not DB.exists():
            print('尚无入库批次')
            return 0
        with closing(sqlite3.connect(DB)) as db:
            for k,until,n in db.execute('SELECT runs.batch,cutoff,count(*) FROM runs JOIN history USING(batch) GROUP BY runs.batch ORDER BY cutoff DESC'):
                print(k,until,n)
        return 0
    if args.cmd in ('search-plan','import-search','check-bi'):
        from urllib.parse import unquote
        root=path_for(args.batch)
        snap=read(root/'来源快照.json')
        result=root/'公开检索.json'
        if args.cmd=='search-plan':
            print(dump(检索.plan(snap)))
            return 0
        if args.cmd=='import-search':
            if result.exists():
                raise ValueError('本批已有检索记录，请留存原件，新建批次再采。')
            bundle=检索.import_groups(snap,json.loads(unquote(args.payload)))
            if not any(f['rows'] for f in bundle['feeds']):
                raise ValueError('没有找到当期公开作品，未写入批次')
            write(result,json.dumps(bundle,ensure_ascii=False,indent=2))
            print('各组检索入窗数，合并前',[(f['name'],len(f['rows'])) for f in bundle['feeds']])
        else:
            check=root/'B站原作核对.json'
            if check.exists():
                raise ValueError('本批已经核对过原作')
            group=read(result)
            list(检索.validate(group,snap))
            checked=检索.verify_bi(group,snap)
            print('B 站复核',checked['attempted'],len(checked['rows']),checked['detailsFailed'])
            if not checked['rows']:
                raise ValueError('本批未取得原作，保留公开索引。')
            write(check,json.dumps(checked,ensure_ascii=False,indent=2))
        print('下一步用 replay 更新收件箱')
        return 0
    if args.cmd=='collect':
        key=采集.collect(args.days,args.only).parent.name
    else:
        key=args.batch
    if args.cmd=='retry':
        from datetime import date
        from 公开源 import now
        from 整理 import assemble
        snap=assemble(key,catalog)
        ids=[s['id'] for s in snap['feeds'] if s['status'] in FAILED and s['method']!='manual']
        if not ids:
            print('无需补采。')
            return 0
        days=(now().date()-date.fromisoformat(snap['fromDay'])).days+1
        ref=采集.collect(days,ids).parent.name
        p=path_for(key)/'重试.json'
        refs=read(p) if p.exists() else []
        write(p,dump(refs+[ref]))
    return render(key,catalog)


if __name__=='__main__':
    raise SystemExit(main())
