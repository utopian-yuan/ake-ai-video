"""只用临时虚构稿做离线检查，不获取凭据，不合成或写入真实作品。"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import 稿件
from 删减审稿 import REVIEW, validate
from 频道配音 import synthesize
from 片场 import multitrack
from 分镜 import skeleton


class Trimming(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ep = Path(temp.name).resolve()
        self.body = '猜猜有几颗？\n两颗。\n\n再数一次。\n这里还藏着一颗。\n'
        self.final = self.ep/稿件.FINAL
        self.final.parent.mkdir()
        self.final.write_text(self.body)
        self.path = self.ep/REVIEW
        self.version = 稿件.checksum(self.final.read_bytes())
        self.doc = dict(sha256=self.version, audience='先猜数量，再看漏掉了哪颗',
                        decisions=[dict(section='第一问', action='保留', reason='自己先数能发现遗漏')],
                        continuity='第一问接猜测，重数接揭晓', pauses='重数时留给观众自己找',
                        facts='虚构示意，另核实画面总数', status='通过')
        self.plan = skeleton({}, 稿件.FINAL)
        self.plan['shots'] = {'看':dict(type='motion')}
        self.plan['director']['beats']['B1']['line'] = self.body
        self.plan['director']['viewer'].update(
            format='单题', intro=dict(shot='看',see='桌上的珠子',gain='发现漏掉的珠子'),
            no_source='虚构示意', voices=[dict(shot='看',role='同学',line='两颗。',take='答',voice_id='v2')])
        稿件.record(self.ep/'画面.json',self.plan)

    def test_commands_preserve_and_reopen_after_revision(self):
        def run(cmd, ok=True):
            p = subprocess.run([sys.executable, '-B', 稿件.__file__, self.ep, cmd],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode == 0, ok, p.stdout+p.stderr)
        run('trim-init')
        self.assertEqual(json.loads(self.path.read_text())['status'], '')
        run('trim-check', False)
        稿件.record(self.path, self.doc)
        run('trim-init')
        self.assertEqual(json.loads(self.path.read_text()), self.doc)
        run('trim-check')
        self.final.write_text(self.body+'瞧。')
        run('trim-check', False)
        run('trim-init')
        run('trim-check', False)
        history = list((self.ep/'编剧/历史').glob('内容删减审稿-*.json'))
        self.assertEqual([json.loads(p.read_text()) for p in history], [self.doc])

    def test_review_requires_both_editorial_and_fact_notes(self):
        validate(self.doc, self.version)  # 审读后全保留也成立。
        for field in ['audience','facts','continuity','pauses','status','decisions']:
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate(dict(self.doc, **{field:'  '}), self.version)
        for action, reason in [('保留',''),('跳过','不检查'),('压缩','待填')]:
            with self.assertRaises(ValueError):
                validate(dict(self.doc,decisions=[dict(section='开头',action=action,reason=reason)]),
                         self.version)

    def test_paid_entry_blocked_before_key_access(self):
        with patch('频道配音.channel_api_key',side_effect=AssertionError('禁止读取凭据')):
            for src, dest in [(self.final,self.ep.parent/'不生成'), (None,self.ep/'原声')]:
                with self.assertRaisesRegex(ValueError,'删减审稿'):
                    synthesize('猜猜有几颗？', dest, src,voice_id='example')
        稿件.record(self.path,self.doc)
        稿件.voice('猜猜有几颗？',self.final,voice_id='v1')
        self.final.write_text(self.body.replace('猜猜','猜一猜'))
        self.plan['director']['beats']['B1']['line'] = self.final.read_text()
        稿件.record(self.ep/'画面.json',self.plan)
        with self.assertRaisesRegex(ValueError,'另一版'):
            稿件.voice('再数一次。', self.final, voice_id='v1')

    def test_local_voice_checks_before_reusing_audio(self):
        # 直交采用稿和旧版复核不做送审迁移。纯实验不要求删减审稿。
        稿件.production(self.ep, 稿件.FINAL)
        job = dict(shots=[[1,60,'看','数数']])
        stage = SimpleNamespace(stage='voice',take='draft')
        稿件.record(self.ep/'画面.json', dict(script=稿件.FINAL))
        with patch('多路.sound') as local_audio:
            with self.assertRaisesRegex(ValueError,'删减审稿'):
                multitrack(self.ep,job,stage)
            local_audio.assert_not_called()
            multitrack(self.ep,dict(job, experiment=dict(silent=True)),stage)
            稿件.record(self.path,self.doc)
            multitrack(self.ep,job,stage)
            self.assertEqual(local_audio.call_count,2)
        稿件.voice('独立试音',self.ep.parent/'无采用稿的独立试音')

    def test_pickup_uses_only_whole_lines_and_assigned_voice(self):
        稿件.record(self.path,self.doc)
        path = self.ep/'编剧/补录.json'
        take = '猜猜有几颗？\n再数一次。'
        spec = dict(sha256=self.version,voice_id='v1',lines=[1,4])
        with self.assertRaisesRegex(ValueError,'补录'):
            稿件.voice(take, self.final, voice_id='v1')
        稿件.record(path,spec)
        稿件.voice(take, self.final, voice_id='v1')
        for text in [take[::-1], take[:-1], take+'别的台词', take.replace('几','三')]:
            with self.assertRaises(ValueError):
                稿件.voice(text, self.final, voice_id='v1')
        for change in [dict(sha256='0'*64), dict(voice_id='v2'), dict(lines=[4,1]),
                       dict(lines=[1,1]), dict(lines=[True,4]), dict(lines=[1,3]),
                       dict(lines=[0,4]), dict(lines=[1,6])]:
            稿件.record(path,dict(spec,**change))
            with self.subTest(change=change), self.assertRaises(ValueError):
                稿件.voice(take, self.final, voice_id='v1')
        稿件.record(path,dict(spec,lines=[2,5]))
        with self.assertRaisesRegex(ValueError,'独立送配'):
            稿件.voice('两颗。\n这里还藏着一颗。',self.final,voice_id='v1')


if __name__ == '__main__':
    unittest.main()
