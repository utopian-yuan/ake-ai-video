"""配音前核对删减审稿记录。程序只检查版本与填写情况，取舍由审稿人判断。"""
from 取材边界 import exclude_company
from 镜表 import fields, need


REVIEW = '编剧/内容删减审稿.json'
ACTIONS = ('保留', '压缩', '删除', '移到画面', '合并')


def blank(version):
    return dict(sha256=version, audience='',
                decisions=[dict(section='', action='', reason='')],
                continuity='', pauses='', facts='', status='')


def validate(form, version):
    exclude_company(form)
    need(isinstance(form, dict), '内容删减审稿记录格式不正确')
    need(form.get('sha256') == version, '内容删减审稿对应另一版，请用 trim-init 为当前采用稿重新核对')
    fields(form, 'audience continuity pauses facts', '内容删减审稿')
    rows = form.get('decisions')
    need(isinstance(rows, list) and rows, '请记录删减或保留的取舍，不要求删字')
    for i, row in enumerate(rows, 1):
        label = f'内容删减审稿第 {i} 项'
        need(isinstance(row, dict), label+' 请记录位置、决定与理由')
        fields(row, 'section action reason', label)
        need(row['action'] in ACTIONS, label+' 请选择'+'、'.join(ACTIONS))
    need(form.get('status') == '通过', '内容删减审稿尚未通过，请先处理遗留问题')
