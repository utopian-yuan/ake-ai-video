"""只读检索本地授权素材，避开已在本项目使用的表情。"""
import argparse
import re
from 取材边界 import exclude_company
from 镜表 import ROOT,read,digest,local

def used():
    ids=set()
    for episode in (ROOT/'作品').glob('*'):
        plan=episode/'画面.json'
        if episode.is_symlink() or plan.is_symlink() or not plan.is_file():
            continue
        exclude_company(str(episode))
        for shot in read(plan)['shots'].values():
            c=shot.get('component') or {}
            if c.get('preset')=='表情':
                ids.add(c['sha256'])
    return ids

def find(query,limit=5):
    exclude_company(query)
    words=set(re.findall(r'\w+',query.casefold()))
    found=[]
    seen=used()
    for kind in ('插画','表情'):
        folder=local(ROOT,'素材库/'+kind)
        for path in sorted(folder.glob('*')):
            if path.is_symlink() or not path.is_file() or path.suffix.lower() not in ('.png','.jpg','.jpeg','.webp','.gif'):
                continue
            exclude_company(str(path))
            score=sum(word in path.stem.casefold() for word in words)
            if not score:continue
            key=digest(path)
            if key in seen:continue
            seen.add(key)
            found.append(dict(kind=kind,file=str(path.relative_to(ROOT)),id=key[:12],sha256=key,score=score))
    return sorted(found,key=lambda row:-row['score'])[:limit]

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('query')
    cli.add_argument('--limit',type=int,default=5,choices=range(1,21))
    args=cli.parse_args()
    results=find(args.query,args.limit)
    for r in results:print(r['kind'],r['file'],r['sha256'])
    if not results:print('未命中。可在素材库/插画或素材库/表情中放入有权使用的本地文件。')
