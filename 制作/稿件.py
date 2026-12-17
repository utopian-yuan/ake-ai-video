"""从口播 Word 或纯文本送审，作者指定版本后归档采用稿。离线，不合成、不发布。"""
import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile, BadZipFile
from 取材边界 import exclude_company

READY = '编剧/送审.json'
FINAL = '原稿/采用稿.txt'
LOG = '编剧/采用记录.json'
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def local(ep, name):
    exclude_company(str(name))
    path = (ep / name).resolve()
    exclude_company(str(path))
    require(not Path(name).is_absolute() and path.is_relative_to(ep.resolve()), '稿件路径必须在本期目录内')
    return path


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def save(dest, data):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
        f.write(data)
    os.replace(f.name, dest)


def record(path, obj):
    save(path, (json.dumps(obj, ensure_ascii=False, indent=2) + '\n').encode())


def word(path):
    """Read spoken styles only. Follow visible hyperlink labels, never the targets."""
    with ZipFile(path) as doc:
        root = ET.fromstring(doc.read('word/document.xml'))
        styles = ET.fromstring(doc.read('word/styles.xml'))
    names = {n.get(W+'styleId'): n.find(W+'name').get(W+'val') for n in
             styles.findall(W+'style') if n.find(W+'name') is not None}
    body = root.find(W+'body')
    require(body is not None, 'Word 没有正文')
    require(not any(body.find('.//'+W+t) is not None for t in
                    ('ins','del','moveFrom','moveTo','tbl','txbxContent','sdt','altChunk','vanish')),
            'Word 含修订、表格、控件或隐藏文字，请核对作者要念的文本，保留原件')
    parts, current = [], []
    for i, p in enumerate(body.findall(W+'p'), 1):
        tag = p.find(W+'pPr/'+W+'pStyle')
        style = names.get(tag.get(W+'val'),tag.get(W+'val')) if tag is not None else ''
        text = ''.join(t.text or '' if t.tag == W+'t' else '\n' if t.tag in (W+'br', W+'cr')
                       else '\t' if t.tag == W+'tab' else '' for t in p.iter()).strip()
        if not text:
            continue
        if style.casefold() in ('heading 1','标题 1'):
            if current:
                parts.append('\n'.join(current))
                current = []
        elif style.casefold() in ('情境','title','标题','subtitle','副标题','出处'):
            continue
        else:
            require(style in ('口播','落句'), f'Word 第 {i} 段不确定是否要念，请核对样式或以作者指定纯稿送审')
            current.append(text)
    if current:
        parts.append('\n'.join(current))
    return '\n\n'.join(parts)


def read(path):
    require(path.is_file(), '找不到本期稿件 ' + path.name)
    if path.suffix.lower() == '.docx':
        text = word(path)
    else:
        require(path.suffix.lower() == '.txt', '纯稿用 .txt，带情境的审稿版用 .docx')
        text = path.read_text(encoding='utf-8-sig')
    text = text.strip('\r\n')
    require(text.strip(), '没有可用口播')
    exclude_company(text)
    return (text+'\n').encode()


def candidate(ep, sources):
    require(1 <= len(sources) <= 2, '请指定一份作者稿或一组 Word 与 TXT')
    texts, files = [], {}
    for name in sources:
        p = local(ep, name)
        require(p != local(ep, FINAL), '采用稿是输出，请指定可编辑的上游稿件')
        texts.append(read(p))
        files[name] = checksum(p.read_bytes())
    if texts[0] != texts[-1]:
        a, b = (x.decode() for x in texts)
        idx = next((i for i,(u,v) in enumerate(zip(a,b)) if u!=v), min(len(a),len(b)))
        raise ValueError(f'两份正文第 {idx+1} 个字符起不同，核对后单独指定作者修改的那份，勿自动拼接')
    return dict(sha256=checksum(texts[0]), sources=files, characters=len(texts[0].decode().strip())), texts[0]


def submit(ep, sources):
    meta, body = candidate(ep, sources)
    path = local(ep, READY)
    if path.exists():
        old = json.loads(path.read_text())
        if all(old.get(k)==value for k,value in meta.items()):
            return old
        record(local(ep, '编剧/历史/送审-'+checksum(path.read_bytes())+'.json'), old)
    meta['viewer']=1
    save(local(ep, '编剧/历史/'+meta['sha256']+'.txt'), body)
    record(path, meta)
    return meta


def current(ep):
    path = local(ep, READY)
    require(path.is_file(), '本期尚未送审')
    meta = json.loads(path.read_text())
    latest, body = candidate(ep, list(meta['sources']))
    require(meta['sha256'] == latest['sha256'], '送审后正文有修改，请按新版重新核对并请作者定稿')
    return meta, body


def adopt(ep, version, confirmation):
    """Record an existing author decision. Cannot establish who actually spoke."""
    meta, body = current(ep)
    require(version == meta['sha256'][:12], '版本与送审正文不符，请核对作者指定的稿件')
    require(confirmation.strip(), '需要作者本次明确采用的原话')
    exclude_company(confirmation)
    log, final = local(ep, LOG), local(ep, FINAL)
    data = dict(sha256=meta['sha256'], sources=meta['sources'], confirmation=confirmation.strip())
    if final.exists() or log.exists():
        require(final.is_file() and log.is_file(), '已有手工采用稿或记录缺失，保留原件，请先核对')
        old = json.loads(log.read_text())
        require(checksum(final.read_bytes()) == old['sha256'], '采用稿被单独修改，保留原件，请先核对')
        if old == data:
            return meta
        save(local(ep, '编剧/历史/'+old['sha256']+'.txt'), final.read_bytes())
        record(local(ep, '编剧/历史/采用-'+checksum(log.read_bytes())+'.json'), old)
    save(final, body)
    record(log, data)
    return meta


def verify(ep):
    meta, body = current(ep)
    log, final = local(ep, LOG), local(ep, FINAL)
    require(log.is_file() and final.is_file(), '待作者定稿，现可做送审预演，未进入正式制作')
    decision = json.loads(log.read_text())
    require(decision.get('sha256') == meta['sha256'] and decision.get('confirmation','').strip()
            and final.read_bytes() == body, '口播与作者采用版本不一致，先复核稿件')
    return body.decode()


def adopted_bytes(ep):
    """直接交付的定稿保持原文件字节，正式送审的稿件另核作者采用记录。"""
    if (ep/READY).is_file():
        return verify(ep).encode()
    path = local(ep, FINAL)
    require(path.is_file(), '请先指定本期采用稿')
    raw = path.read_bytes()
    text = raw.decode('utf-8-sig')
    exclude_company(text)
    require(text.strip(), '采用稿为空')
    return raw


def trim(ep, *, init=False):
    """新版本归档旧表，同版重复初始化保留已填内容。"""
    from 删减审稿 import REVIEW, blank, validate
    raw = adopted_bytes(ep)
    version = checksum(raw)
    path = local(ep, REVIEW)
    if init:
        if path.exists():
            previous = path.read_bytes()
            form = json.loads(previous)
            require(isinstance(form, dict) and form.get('sha256'), '已有审稿表格式异常，请先保留并核对')
            exclude_company(form)
            if form['sha256'] == version:
                return version
            save(local(ep, '编剧/历史/内容删减审稿-'+checksum(previous)+'.json'), previous)
        record(path, blank(version))
    else:
        require(path.is_file(), '缺少配音前内容删减审稿，请先用 trim-init 建表并按当前采用稿审读')
        validate(json.loads(path.read_bytes()), version)
    return version


def production(ep, script, *, for_voice=False):
    submitted = (ep/READY).is_file()
    review = for_voice and (submitted or script == FINAL or (ep/FINAL).is_file())
    if review:
        trim(ep)
    elif submitted:
        verify(ep)
    if submitted or review:
        require(script == FINAL, '正式镜表应指向原稿/采用稿.txt')


def pickup(ep, raw, request, voice_id):
    """补录只能按采用稿原顺序选整行。角色和原件仍须通过正式镜表核对。"""
    path = local(ep, '编剧/补录.json')
    require(path.is_file(), '配音内容与采用稿不一致，跨段补录请先指定编剧/补录.json')
    spec = json.loads(path.read_bytes())
    exclude_company(spec)
    require(isinstance(spec,dict) and spec.get('sha256') == checksum(raw), '补录清单与当前采用稿不符')
    require(voice_id and spec.get('voice_id') == voice_id, '补录音色与指定角色不符')
    lines = raw.decode('utf-8-sig').splitlines()
    ids = spec.get('lines')
    require(isinstance(ids,list) and ids and all(type(n) is int and 1 <= n <= len(lines)
            and lines[n-1].strip() for n in ids) and ids == sorted(set(ids)),
            '补录请按顺序列出采用稿中不重复的非空行号，从 1 起算')
    require(request == '\n'.join(lines[n-1] for n in ids), '补录内容必须逐字对应清单里的完整台词')


def voice(text, *files, voice_id=None):
    """Check a submitted episode before a paid request. Other episode types keep their workflow."""
    seen = set()
    for file in files:
        if file is None:
            continue
        exclude_company(str(file))
        for ep in Path(file).resolve().parents:
            if ep in seen:
                break
            submitted=(ep/READY).is_file()
            if submitted or (ep/FINAL).is_file():
                from 观众 import enabled, before_voice
                path=local(ep,'画面.json')
                plan=json.loads(path.read_text()) if path.is_file() else {}
                fresh=submitted and json.loads(local(ep, READY).read_text()).get('viewer')
                job = local(ep, '制作单.json')
                experiment = not submitted and job.is_file() and json.loads(job.read_bytes()).get('experiment')
                if experiment and not enabled(plan):
                    continue
                seen.add(ep)
                raw=adopted_bytes(ep)
                body=raw.decode('utf-8-sig').strip()
                if text.strip() not in body:
                    # 分角时允许同一人只送一次。仅可跳过独占一行、已指定其他音色的完整对白。
                    lines=body.splitlines()
                    omitted={r['line'] for r in plan.get('director',{}).get('viewer',{}).get('voices',[])
                             if voice_id and r.get('voice_id') and r['voice_id']!=voice_id
                             and r.get('line') and lines.count(r['line'])==1}
                    same_role=omitted and text.strip() and text.strip()=='\n'.join(
                            line for line in lines if line not in omitted).strip()
                    if not same_role:
                        require(enabled(plan),'跨段补录请先建立正式镜表')
                        pickup(ep,raw,text,voice_id)
                if fresh or enabled(plan):
                    require(path.is_file(),'配音前先为本期建立正式镜表，确定开场、原件与留白')
                    before_voice(ep,plan,body,text.strip(),voice_id)
                if not experiment:
                    require(trim(ep) == checksum(raw), '配音检查期间稿件有改动，请重新审读')
                break


def board(ep):
    from 分镜 import package
    from 取材边界 import check
    meta, body = current(ep)
    folder = local(ep, '编剧/预演')
    plan = json.loads(local(ep,'编剧/预演/画面.json').read_text())
    require(plan.get('script') == '送审快照.txt', '草排只读送审快照')
    require(local(ep,'编剧/预演/送审快照.txt').read_bytes() == body, '草排对应别版稿子，请先重审分镜和词点')
    check(folder, plan, sketches_only=True)
    package(folder, {'title': plan.get('preview_title') or ep.name+' · 送审预演'}, plan)


def compare(ep, base):
    """Export a read-only local reading desk from the exact submitted body."""
    meta, body = current(ep)
    before = read(local(ep, base)).decode().rstrip('\n')
    after = body.decode().rstrip('\n')
    notes = local(ep, '编剧/改稿说明.json')
    config = json.loads(notes.read_text()) if notes.exists() else {}
    if config.get('version'):
        require(config['version'] == meta['sha256'][:12] and
                config['base'] == checksum((before+'\n').encode())[:12],
                '改稿说明对应另一版，请先更新说明或另存旧说明')
    old, new = before.split('\n\n'), after.split('\n\n')
    if len(old) != len(new):
        old, new = [before], [after]
    notes_by_chapter = config.get('chapters') or [{} for _ in old]
    require(len(notes_by_chapter) == len(old), '章节已重组，请更新说明。章数不同时默认整篇对照')
    chapters = [dict(name=n.get('name',f'第 {i} 段'), reason=n.get('reason',''),
                     observe=n.get('observe',''),old=x,now=y)
                for i,(x,y,n) in enumerate(zip(old,new,notes_by_chapter),1)]
    links = []
    for label, name in config.get('links',{}).items():
        p = local(ep,name)
        require(p.is_file() and p.suffix.lower() in ('.txt','.html','.docx','.md','.png'), '核对审稿链接 '+label)
        links.append(dict(label=label,href=os.path.relpath(p,ep/'编剧')))
    count = lambda s: len(''.join(s.split()))
    data = dict(title=config.get('title',ep.name), chapters=chapters, links=links,
                names=config.get('names',['对照稿','送审稿']), id=meta['sha256'][:12],
                summary=f'不计空白，含标点　{count(before):,} → {count(after):,} 字符')
    exclude_company(data)
    template = Path(__file__).with_name('对稿.html').read_text()
    payload = json.dumps(data, ensure_ascii=False).replace('<',r'\u003c')
    save(local(ep,'编剧/对稿.html'), template.replace('__DRAFT_DATA__',payload).encode())
    print('对稿页',len(chapters),'段',data['summary'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('episode', type=Path)
    sub = parser.add_subparsers(dest='cmd', required=True)
    for cmd in ('check','submit'):
        sub.add_parser(cmd).add_argument('sources', nargs='+')
    for cmd in ('verify','status','board'):
        sub.add_parser(cmd)
    sub.add_parser('trim-init', help='按采用稿建立空的内容删减审稿表，同版保留已填写内容')
    sub.add_parser('trim-check', help='配音前检查删减审稿表是否完整并对应当前采用稿')
    sub.add_parser('compare').add_argument('base')
    sign = sub.add_parser('adopt', help='仅记录本人对这一版的明确决定')
    sign.add_argument('--version',required=True)
    sign.add_argument('--confirmation',required=True)
    args = parser.parse_args()
    exclude_company(str(args.episode))
    ep = args.episode.resolve()
    exclude_company(str(ep))
    require(ep.is_dir(), '请指定现有作品目录')
    if args.cmd in ('trim-init','trim-check'):
        from 删减审稿 import REVIEW
        init = args.cmd == 'trim-init'
        version = trim(ep,init=init)
        print(version[:12], REVIEW, '请逐项填写或复核' if init else '审稿记录与当前采用稿一致')
        return
    if args.cmd == 'board':
        return board(ep)
    if args.cmd == 'compare':
        return compare(ep,args.base)
    if args.cmd == 'status':
        meta, _ = current(ep)
        try:
            verify(ep)
        except ValueError as err:
            print(meta['sha256'][:12], str(err))
            return
        print(meta['sha256'][:12], '已留存作者采用记录，配音与发布范围另核')
        return
    if args.cmd == 'verify':
        print('采用稿核对一致',checksum(verify(ep).encode())[:12])
        return
    if args.cmd == 'adopt':
        meta = adopt(ep, args.version, args.confirmation)
    elif args.cmd == 'submit':
        meta = submit(ep, args.sources)
    else:
        meta = candidate(ep, args.sources)[0]
    print(args.cmd, meta['sha256'][:12], meta['characters'], '字符，', len(meta['sources']), '份来源')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, BadZipFile, ET.ParseError) as exc:
        raise SystemExit(str(exc)) from None
