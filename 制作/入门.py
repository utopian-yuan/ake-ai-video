"""离线体验。仅生成新目录，所有输出保留在本地。"""
import argparse
import re
import subprocess
import sys

from 分镜 import skeleton, package
from 镜表 import ROOT, HERE, local, need, init
from 对白 import dump

def example():
    line = '圆点走到了哪一格？'
    job = dict(title='圆点去哪了', section='试排', poster='placeholder',
               experiment={'silent':True}, size=[1920,1080], fps=30,
               shots=[[1,60,'desk','圆点滑过刻度']], captions_ms=[[50,1850,line]])
    p = skeleton(job, '')
    p.update(audience='第一次看分镜的人', question=line, takeaway='对齐刻度认出落点',
             evidence='几何位置示意', opening=dict(A='圆点从起点出发', B='从终点反向追踪',
             choice='A',reason='先让观众猜终点'))
    d = p['director']
    d.update(line='从左到右追踪圆点', rhythm='中间加速，末端收住', limits='只演示位置变化',
             objects={'dot':'实心圆'})
    d['scenes']['S1'].update(space='平面刻度',framing='固定全景')
    d['beats']['B1'].update(mode='A',line=line,entry='起点',exit='终点',feel='跟随',expect='停在哪一格')
    s = p['shots']['desk']
    s.update(type='whiteboard',why='用刻度比较',before='第一格',after='第四格',
             handoff='停在最后一格',test='圆心是否对齐',src='镜头/刻度.html')
    s['actions'][0].update(move='平移',cue='走到',keys=[6,27,48],
                           states={'dot':['第一格','第四格']},focus=[280,290,1360,390])
    return job,p

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--name',default='本地练习')
    cli.add_argument('--preview',action='store_true',help='同时生成无声预演和占位封面')
    cli.add_argument('--actor',action='store_true',help='改用 Blender 方块做本地默戏试镜')
    args=cli.parse_args()
    need(re.fullmatch(r'[\w-]+',args.name),'请使用简单的练习名')
    root=local(ROOT,'作品')
    need(root==ROOT/'作品','作品目录不应是链接')
    need(not (root/args.name).is_symlink(),'请使用新练习目录')
    ep=local(root,args.name)
    need(ep.parent==root and not ep.exists(),'目录已存在，请用 --name 另起练习名')
    ep.mkdir(parents=True)
    job,p=example()
    if args.actor:
        job.update(character='placeholder', title='方块移位',experiment={'silent':True,'pose':'actor'},
                   shots=[[1,24,'desk','方块移位']],captions_ms=[])
        p.update(script='动作.txt',question='方块朝哪边移动？',takeaway='检查移动方向',opening=dict(
            A='先看位置', B='先看影子',choice='A',reason='用位置对照'))
        d=p['director']
        d.update(line='从左到右追踪方块',objects={'block':'方块'})
        d['scenes']['S1'].update(space='三维空间',cast=dict(goal='右移',belief='右侧有空位',
            obstacle='起点偏左',response='滑向右侧',trace='停住'))
        line='方块向右移。'
        (ep/'动作.txt').write_text(line)
        d['beats']['B1'].update(line=line,mode='C')
        s=p['shots']['desk']
        s.update(type='blender',actor=True,acting='react',src='',why='检查走位',before='偏左',after='偏右',
                 handoff='停在右边',test='方向是否清楚')
        s['actions'][0].update(cue='右移',keys=[2,12,22],states={'block':['左','右']},
                               focus=[320,100,1280,800])
    else:
        (ep/'镜头').mkdir()
        (ep/p['shots']['desk']['src']).write_text((HERE/'白板/刻度.html').read_text())
    dump(ep/'制作单.json',job)
    init(ep,job)
    dump(ep/'画面.json',p)
    package(ep,job,p)
    print('打开',ep/'分镜/分镜板.html',flush=True)
    if args.preview:
        subprocess.run([sys.executable,HERE/'片场.py',ep,'sample'],check=True)
        subprocess.run(['node',HERE/'封面.cjs',ep,'试剪'],check=True)
        print('查看',ep/'试剪')

if __name__=='__main__':
    main()
