"""只验证公用模板，不访问本地创作数据。"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from 入门 import example
from 分镜 import validate
from 表演.正片 import assets
from 取材边界 import exclude_company
from 剪辑.声音设计 import project
from 剪辑.场景混音 import event_audio
from 频道配音 import channel_api_key

class Template(unittest.TestCase):
    def test_blank_profile(self):
        with patch.dict(os.environ,{},clear=True), self.assertRaises(ValueError):
            channel_api_key()

    def test_metadata(self):
        with patch.dict(os.environ,{'STUDIO_EXCLUDE':'private-tag'}):
            for blocked in ['%70rivate-tag',{'scope':'company'},[{'company_project':True}]]:
                with self.assertRaises(ValueError):
                    exclude_company(blocked)
            exclude_company('public')

    def test_actor(self):
        with TemporaryDirectory() as base:
            model,script=assets(Path(base),{'character':'placeholder'})
            self.assertIsNone(model)
            self.assertTrue(script.is_file())
            with self.assertRaises(ValueError):
                assets(Path(base),{'character':'角色/../outside'})

    def test_foley(self):
        job,plan=example()
        validate(plan,job)
        for style,name in [('现场','铅笔'),('回响','停顿'),('俏皮','提示')]:
            plan['director']['sound']={'desk':dict(style=style,why='练习',events=[dict(play=name)])}
            cue=project(plan,job)[0]['events'][0]
            self.assertEqual(cue['frame'],27)
            self.assertIsNotNone(event_audio(cue,style,96000))

if __name__=='__main__':
    unittest.main()
