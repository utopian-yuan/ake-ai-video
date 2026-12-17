"""按显式归属和本地排除词检查元数据。"""
import os
import unicodedata
from urllib.parse import unquote


def _company(value):
    if isinstance(value, dict):
        return (str(value.get('scope', '')).strip().casefold() == 'company'
                or value.get('company_project') is True
                or any(_company(k) or _company(v) for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return any(_company(x) for x in value)
    if not isinstance(value, str):
        return False
    normalized = unicodedata.normalize('NFKC', unquote(value)).casefold()
    blocked = os.getenv('STUDIO_EXCLUDE', '').split(',')
    return any(unicodedata.normalize('NFKC', token.strip()).casefold() in normalized
               for token in blocked if token.strip())


def exclude_company(*metadata):
    if _company(metadata):
        raise ValueError('涉及公司项目，停止取材。请改用个人或公开素材。')


def check(ep, plan, *, sketches_only=False):
    from 镜表 import MEDIA, need, local, digest
    # Check all declarations first, even when a source has no storyboard thumbnail.
    exclude_company(plan)
    registry = plan.get('captures') or {}
    checked = set()
    for key, s in plan['shots'].items():
        if s['type'] not in MEDIA:
            continue
        if 'component' in s:
            need(s['type']=='screen' and isinstance(s['component'],dict) and
                 s['component'].get('preset')=='选区实录',key+' 画材与镜种不匹配，示意不能充当实录或引用')
        sha = s.get('sha256')
        record = registry.get(sha, {}) if isinstance(registry, dict) else {}
        if not isinstance(record, dict):
            record = {}
        if 'native-right' in (s.get('pet'), record.get('pet')):
            need(not s.get('overlay_actor'), key+' 右侧已有主角，请勿重复叠加')
        if sketches_only and not any('sketch' in a for a in s.get('actions', [])):
            continue
        src = local(ep, s['src'])
        token = (src, sha, s['type'])
        if token not in checked:
            need(src.is_file() and digest(src) == sha, key+' 原件已变化，重新核对来源与镜头')
            checked.add(token)
    return len(checked)
