"""临时工程检验观众导览、真实画面、分角和干声。全程离线，禁止获取密钥。"""
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import 观众 as viewer
import 稿件
from 频道配音 import synthesize
from 镜表 import digest, read
from 对白 import write,dump,pcm
from 分镜 import skeleton,package
from 入门 import example


class Audience(unittest.TestCase):
    def reviewed(self, ep):
        version = 稿件.trim(ep, init=True)
        dump(ep/'编剧/内容删减审稿.json', dict(sha256=version, audience='自己数出砖块',
             decisions=[dict(section='问题',action='保留',reason='给数砖的机会')],
             continuity='问完再回答', pauses='等待自己数清', facts='虚构题，只核对数目', status='通过'))

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ep=Path(tmp.name).resolve()
        (self.ep/'声音').mkdir()
        self.script='有几块？两块。'
        self.src=self.ep/'台词.txt'
        self.src.write_text(self.script)
        meta=稿件.submit(self.ep,[self.src.name])
        稿件.adopt(self.ep,meta['sha256'][:12],'仅测试临时样本')
        self.p=skeleton({},稿件.FINAL)
        self.p['shots']={'问':dict(type='motion'),'答':dict(type='blender',acting='react')}
        self.p['director']['beats']['B1']['line']=self.script
        self.v=self.p['director']['viewer']
        self.v.update(format='单题',intro=dict(shot='问',see='拖出一片空地',gain='亲自数砖'),
                      no_source='虚构的铺砖小游戏，推演两端和区域的区别')
        self.v['pauses']['问']=dict(ms=500,see='松手前的选框',hear='环境声')
        self.job=dict(shots=[[1,30,'问','悬停'],[31,60,'答','结果']],sources={'外音':'答'},
                      captions_ms=[[0,340,'有几块？'],[1100,1700,'两块。']])
        self.clock=dict(duration_ms=2000,frames=60,
                        characters=[dict(char=c,take='外音',start_ms=t) for c,t in zip('两块',[1100,1400])],
                        takes=[dict(take='外音',voice_id='v2')])
        self.v['voices']=[dict(shot='答',role='同学',line='两块。',take='外音',voice_id='v2')]
        dump(self.ep/'声音/时间线.json',self.clock)
        self.audio=self.ep/'声音/对白.wav'
        self.signal=np.full(96000,.1)
        self.signal[480*40:480*100]=0
        write(self.audio,self.signal)

    def test_multi(self):
        self.v['format']='多段'
        with self.assertRaisesRegex(ValueError,'总览'):viewer.validate(self.p)
        self.v.update(map='问',route=[dict(shot='问',label='看范围'),dict(shot='答',label='看结果')])
        self.v['return']='每段回到原地砖'
        viewer.validate(self.p,self.job)
        self.v['route'].reverse()
        with self.assertRaisesRegex(ValueError,'顺序'):viewer.validate(self.p)
        self.assertNotIn('viewer',skeleton({},'试镜.txt')['director'])

    def test_sources_gate(self):
        self.v['sources']['问']=dict(kind='作品',target='镜头穿过桥洞',credit='演示原件',scope='仅本机')
        with self.assertRaisesRegex(ValueError,'screen'):viewer.validate(self.p)
        self.p['shots']['问'].update(type='screen',source='原片',in_ms=20,src='原件.mp4',proves='看到桥洞')
        with self.assertRaisesRegex(ValueError,'原件'):viewer.before_voice(self.ep,self.p,self.script)
        media=self.ep/'原件.mp4'
        subprocess.run(['ffmpeg','-nostdin','-loglevel','error','-f','lavfi','-i',
                        'color=c=blue:s=120x80:r=30:d=0.4','-an',media],check=True)
        self.p['shots']['问']['sha256']=digest(media)
        viewer.before_voice(self.ep,self.p,self.script)
        self.p['shots']['问']['in_ms']=450
        with self.assertRaisesRegex(ValueError,'长度不足'):viewer.before_voice(self.ep,self.p,self.script)
        self.p['shots']['问']['in_ms']=20
        media.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'原件'):viewer.before_voice(self.ep,self.p,self.script)
        self.v['sources']['问']['kind']='转述'
        with self.assertRaisesRegex(ValueError,'tried'):viewer.validate(self.p)

    def test_split_narration(self):
        self.script='有几块？\n两块。\n再数一次。'
        self.src.write_text(self.script)
        meta=稿件.submit(self.ep,[self.src.name])
        稿件.adopt(self.ep,meta['sha256'][:12],'临时分角样本')
        self.p['director']['beats']['B1']['line']=self.script
        dump(self.ep/'画面.json',self.p)
        self.reviewed(self.ep)
        with patch('频道配音.channel_api_key',side_effect=AssertionError('仅作离线校验')):
            稿件.voice('有几块？\n再数一次。',self.src,voice_id='v1')
            稿件.voice('两块。',self.src,voice_id='v2')
            for txt,who in [('有几块？\n再数一次。','v2'),('再数一次。\n有几块？','v1'),
                            ('有几块？\n再数两次。','v1'),('两块。','v1')]:
                with self.assertRaises(ValueError):
                    稿件.voice(txt,self.src,voice_id=who)

    def test_before_service(self):
        with patch('频道配音.channel_api_key',side_effect=AssertionError('must not query a key')):
            with self.assertRaisesRegex(ValueError,'正式镜表'):
                synthesize(self.script,self.ep/'声',self.src,voice_id='example')
            dump(self.ep/'画面.json',self.p)
            with self.assertRaisesRegex(ValueError,'独立送配'):
                synthesize(self.script,self.ep/'声',self.src,voice_id='example')
            self.reviewed(self.ep)
            稿件.voice('两块。',self.src,voice_id='v2')
            self.v['intro']['gain']=''
            dump(self.ep/'画面.json',self.p)
            with self.assertRaisesRegex(ValueError,'gain'):
                synthesize('有几块？',self.ep/'声',self.src,voice_id='example')

    def test_wrong_pause_and_caption(self):
        viewer.validate(self.p,self.job)
        notes=viewer.check_audio(self.ep,self.p,self.job)
        self.assertIn('600 ms',notes[0])
        self.job['captions_ms'][0][1]=600
        self.assertIn('抢读',viewer.check_audio(self.ep,self.p,self.job)[1])
        write(self.audio,self.signal[::-1])
        with self.assertRaisesRegex(ValueError,'计划 500'):viewer.check_audio(self.ep,self.p,self.job)
        self.v['pauses']['问']['window_ms']=[0,300]
        with self.assertRaisesRegex(ValueError,'时间不足'):viewer.validate(self.p,self.job)

    def test_roles(self):
        r=self.v['voices'][0]
        r['voice_id']='v1'
        with self.assertRaisesRegex(ValueError,'音色'):viewer.check_audio(self.ep,self.p,self.job)
        r['voice_id']='v2'
        r['line']='三块'
        with self.assertRaisesRegex(ValueError,'角色台词'):viewer.check_audio(self.ep,self.p,self.job)
        self.p['shots']['答']['acting']='speak'
        with self.assertRaisesRegex(ValueError,'只做反应'):viewer.validate(self.p,self.job)

    def test_direct_author_text(self):
        d=self.ep/'独立成片'
        (d/'原稿').mkdir(parents=True)
        (d/稿件.FINAL).write_text(self.script)
        dump(d/'画面.json',self.p)
        with self.assertRaisesRegex(ValueError,'独立送配'):
            稿件.voice(self.script,d/'原声',voice_id='v1')
        self.reviewed(d)
        稿件.voice('两块。',d/'原声',voice_id='v2')

    def test_blank_and_dry_probe(self):
        with redirect_stdout(io.StringIO()) as out:
            viewer.room(self.ep,self.p)
            viewer.audit(self.ep,self.p,self.job)
        self.assertIn('干声',out.getvalue())
        src=self.ep/'声音/原声/留白-1s'
        self.assertEqual(read(src/'纯台词时间戳.json')['characters'],[])
        data=pcm(src/'旁白.mp3')
        self.assertEqual(len(data),48000)
        self.assertFalse(data.any())
        with self.assertRaisesRegex(ValueError,'已存在'):viewer.room(self.ep,self.p)

    def test_board_guide(self):
        j,p=example()
        p['script']=''
        p['director']['viewer']=dict(format='单题',intro=dict(shot='desk',see='一张纸',gain='认出区别'),
                                       route=[],sources={},no_source='纯原理示意',pauses={},voices=[])
        package(self.ep,j,p,timed=True)
        for name in ('制作工单.md','导演方案.md','分镜板.html'):
            self.assertIn('认出区别',(self.ep/'分镜'/name).read_text())


if __name__=='__main__':
    unittest.main(verbosity=2)
