"""从同规格且输入完全一致的预演逐镜复制，独立工作目录并行拍剩余的镜头。"""
import os,shutil,tempfile
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from 镜表 import ROOT,HERE,digest,local,need,read,signature
from 对白 import dump
from 多路 import shoot
from 取材边界 import exclude_company

def valid(t,folder,record,expected):
    files=record.get('png',{})
    return (record.get('hash')==expected and set(files)=={f'{f:04d}.png' for f in t['frames']}
            and all((folder/name).is_file() and digest(folder/name)==h for name,h in files.items()))

def warm(ep,cfg,mode,take,tasks,gpu,run):
    dest=local(ep,take['path'])
    manifest=dest/'inputs.json'
    need(manifest.exists() or not dest.exists() or not any(dest.iterdir()),'镜头帧目录已占用')
    dest.mkdir(exist_ok=True,parents=True)
    cache=read(manifest) if manifest.exists() else dict(version=2,shots={})
    need(cache['version']==2,'不覆盖旧规格缓存')
    cache['size']=take['size']
    workers=cfg.get('workers',1)
    need(type(workers)==int and 1<=workers<=5,'并发镜数可设 1 至 5')
    prev=ep
    if mode=='draft' and cfg.get('reuse_from'):
        exclude_company(cfg['reuse_from'])
        prev=local(ROOT,cfg['reuse_from'])
        need((ROOT/'作品') in prev.parents,'预演须在本片场作品内')
    old=None
    if mode=='final' or prev!=ep:
        folder=local(prev,read(prev/'后期.json')['takes']['draft']['path'])
        if (folder/'inputs.json').exists():old=read(folder/'inputs.json')
    engine=digest(HERE/'多路.py')
    def run_one(t):
        k=t['key']
        with tempfile.TemporaryDirectory(dir=dest) as tmp:
            stage=Path(tmp)
            record=None
            if old and old.get('version')==2 and old.get('size')==take['size']:
                sample=old['shots'].get(k,{})
                # Only the directory may change. All pixel-affecting fields and engine hashes are verified.
                spec={a:b for a,b in t.items() if a!='hash'}
                src=local(prev,str(Path(spec['src']).relative_to(ep)))
                spec['src']=str(src)
                if src.is_file() and digest(src)==t['sha'] and valid(t,folder,sample,signature(spec,engine)):
                    for name in sample['png']:
                        # 本期内的缓存只靠 os.replace 原子换帧。同一画面不需要再占一份空间。
                        if prev==ep:
                            try:
                                os.link(folder/name,stage/name)
                                continue
                            except OSError:
                                pass
                        shutil.copyfile(folder/name,stage/name)
                    record=dict(hash=t['hash'],png=sample['png'])
            reuse=bool(record)
            if not reuse:record=shoot(ep,t,stage,gpu,run)
            for name in record['png']:os.replace(stage/name,dest/name)
            return k,record,reuse
    todo=[t for t in tasks if t['type']!='blender' and not valid(t,dest,cache['shots'].get(t['key'],{}),t['hash'])]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending={pool.submit(run_one,t):t['key'] for t in todo}
        failed=[]
        try:
            for f in as_completed(pending):
                try:
                    k,record,reuse=f.result()
                except Exception as exc:
                    failed.append(pending[f]+': '+str(exc))
                    print('本镜未完成，保留其他已核帧',failed[-1],flush=True)
                    continue
                cache['shots'][k]=record
                draft=manifest.with_suffix('.partial')
                dump(draft,cache)
                os.replace(draft,manifest)
                print(k,'复核复用' if reuse else '新拍',len(record['png']),'帧',flush=True)
            need(not failed,'请修正后补拍 '+' / '.join(failed))
        except BaseException:
            for f in pending:f.cancel()
            raise
