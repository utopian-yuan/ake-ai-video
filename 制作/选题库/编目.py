"""离线核对四份选题资料，更新手册里的嵌入数据。不抓取、不评分。"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from 取材边界 import exclude_company

NAMES = ['信息源', '创作者名单', '知识地图', '观察视角']
PLATFORMS = {'dy', 'bi', 'wx', 'yt', 'interview'}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def record(row, keys):
    for key in keys.split():
        value = row.get(key)
        require(isinstance(value, str) and value.strip(), f"{row.get('id', '?')} 缺少 {key}")


def index(rows, keys):
    result = {}
    for item in rows:
        record(item, 'id ' + keys)
        key = item['id']
        require(re.fullmatch('[a-z][a-z0-9-]*', key) and key not in result, f'编号无效或重复 {key}')
        result[key] = item
    require(result, '目录不能为空')
    return result


def links(ids, dest, label, empty=False):
    require(isinstance(ids, list) and (empty or ids) and len(set(ids)) == len(ids), f'{label} 引用为空或重复')
    missing = set(ids) - dest.keys()
    require(not missing, f'{label} 指向不存在的条目 {missing}')


def url(href):
    p = urlsplit(href)
    require(p.scheme == 'https' and p.hostname and not p.username and not p.password, '须使用公开 HTTPS 链接')


def local(ref):
    exclude_company(ref)
    p = Path(ref)
    require(not p.is_absolute() and '..' not in p.parts, '本地路径越界')
    current = ROOT
    for part in p.parts:
        current /= part
        require(not current.is_symlink(), '资料不应通过链接指向别处')
    require(current.is_file(), f'找不到本地资料 {p}')
    return current


def config(name):
    path=HERE/name
    require(not path.is_symlink(),'本地选题配置不能是链接')
    return path if path.is_file() else HERE/'模板'/name


def load():
    files = [json.loads(config(name + '.json').read_text(encoding='utf-8')) for name in NAMES]
    exclude_company(files)
    for d in files:
        require(d['version'] == 1, '未知数据版本')
        date.fromisoformat(d['asOf'])
    return files


def validate(files):
    a, b, c, d = files
    group = index(a['groups'], 'name role rule')
    source = index(a['sources'], 'name group ref kind look limit')
    creator = index(b['creators'], 'name field tier study angle limit') if b['creators'] else {}
    branch = index(c['branches'], 'name question audience')
    node = index(c['nodes'], 'branch name question guess show limit lens')
    lens = index(d['lenses'], 'name when change voice check exit example')
    require({x['role'] for x in group.values()} == set('ABCD'), '选题来源需分工')
    require(set(branch) == {x['branch'] for x in node.values()}, '分支未覆盖或拼写错误')
    require(set(group) == {x['group'] for x in source.values()}, '存在无来源的类别或拼写错误')
    require(set(lens) == {x['lens'] for x in node.values()}, '视角未覆盖或拼写错误')
    known = set()
    for key, x in creator.items():
        require(x['tier'] in ('常看', '按需', '待核') and x['works'], key + ' 需要作品或来源')
        links(x['nodes'], node, key)
        for w in x['works']:
            record(w, 'platform kind title url')
            url(w['url'])
            require(w['platform'] in PLATFORMS, key + ' 入口不明')
            require(w['kind'] != '用户短链' or x['tier'] == '待核', key + ' 短链须先复核')
        if 'channelId' in x:
            cid = x['channelId']
            require(x['tier'] != '待核' and cid not in known and re.fullmatch(r'UC[\w-]{22}', cid, re.ASCII)
                    and any(w['platform'] == 'yt' for w in x['works']), key + ' 频道 ID 待核')
            known.add(cid)
        if 'breakdown' in x:
            clip = json.loads(local(x['breakdown']).read_text(encoding='utf-8'))
            require(clip['url'] in {w['url'] for w in x['works']}, key + ' 与参考片不符')
    for key, x in node.items():
        if lens[x['lens']]['example'] != key:
            record(x, 'voice')
        links(x['basis'], source, key)
        links(x['signals'], source, key, empty=True)
        for field, role in [('basis', 'C'), ('signals', 'B')]:
            for ident in x[field]:
                require(group[source[ident]['group']]['role'] == role, key + ' 依据和需求混用')
        require(x['terms'] and key not in x['next'], key + ' 需要检索词与不同的追问')
        links(x['next'], node, key)
    for key, x in source.items():
        ref = x['ref']
        if ref.startswith('https://'):
            url(ref)
        elif ref.startswith('creators:'):
            require(ref == 'creators:' + key and any(w['platform'] == key for p in creator.values()
                    for w in p['works']), key + ' 创作者索引为空')
        elif ref not in ('manual:inbox', 'manual:zhihu'):
            local(ref)
        if 'candidate' in x:
            a = x['candidate']
            url(a['docs'])
            for f in a.get('feeds', []):
                url(f)
            if 'comments' in a:
                url(a['comments'])
        if 'explore' in x:
            links(x['explore'], node, key)
        else:
            require(ref.startswith('creators:') or any(key in t['basis'] + t['signals'] for t in node.values()),
                    key + ' 未关联问题')
    for key, x in lens.items():
        links([x['example']] + x['related'], node, key)
        require(node[x['example']]['lens'] == key, key + ' 代表题没有回指')
    for sample in d['contrasts']:
        links(sample['source'], source, sample['subject'])
        opts = sample['options']
        require(len(opts) > 1, '同题需要不同问法')
        links([o['lens'] for o in opts], lens, sample['subject'])
        links([o['node'] for o in opts], node, sample['subject'])
        for o in opts:
            record(o, 'question check state')
    return f'{len(group)} 类 · {len(source)} 条来源 · {len(creator)} 位创作者 · {len(known)} 个频道 ID · {len(branch)} 条主线 · {len(node)} 个问题 · {len(lens)} 个视角'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', action='store_true', help='检查通过后生成离线手册')
    args = parser.parse_args()
    files = load()
    print(validate(files))
    text = json.dumps(files, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    template = (HERE / '手册模板.html').read_text(encoding='utf-8')
    require(template.count('%%DATA%%') == 1, '手册缺少唯一的数据插入点')
    content = template.replace('%%DATA%%', text)
    out = HERE / '选题手册.html'
    if args.build:
        out.write_text(content, encoding='utf-8')
    require(out.is_file() and out.read_text(encoding='utf-8') == content, '手册待更新，请运行编目.py --build')
    print('本地引用、角色分工与手册版本一致。未联网复核外链。')


if __name__ == '__main__':
    main()
