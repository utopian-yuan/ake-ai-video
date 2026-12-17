"""把一轮公开来源存成独立、可重放的快照。这里没有任何作品写入接口。"""
import argparse
import json
from datetime import datetime
from pathlib import Path
import 编目
from 公开源 import feeds, gather, CN

HERE=Path(__file__).resolve().parent
HOME=HERE/'参考'
ARCHIVE=HOME/'批次'


def collect(days=14, only=()):
    catalog=编目.load()
    编目.validate(catalog)
    specs=feeds(catalog)
    if only:
        specs=[x for x in specs if x['id'] in only]
        if set(only)!={x['id'] for x in specs}:
            raise ValueError('请先用 sources 查看有效来源')
    if not 1<=days<=90:
        raise ValueError('时间窗应为 1 到 90 个自然日')
    result=gather(specs,days,catalog[1]['creators'] if not only or 'wx-video' in only else ())
    key=datetime.fromisoformat(result['until']).astimezone(CN).strftime('%Y%m%d-%H%M%S')
    directory=ARCHIVE/key
    directory.mkdir(parents=True,exist_ok=False)
    path=directory/'来源快照.json'
    with path.open('x',encoding='utf-8') as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    print('已写入',path.relative_to(HERE))
    return path


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--days',type=int,default=14)
    parser.add_argument('--only',nargs='+')
    args=parser.parse_args()
    collect(args.days,args.only)
