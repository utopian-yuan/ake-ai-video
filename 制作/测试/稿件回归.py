"""Offline editorial checks on temporary fiction only, with synthesis credentials disabled."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import 稿件 as script
from 频道配音 import synthesize


class Editorial(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ep = Path(temp.name).resolve()
        self.file = self.ep/'口播.txt'
        self.file.write_text('今天。\n')
        self.version = script.submit(self.ep, [self.file.name])['sha256'][:12]

    def word(self, extra=''):
        ns = script.W[1:-1]
        def p(style, text):
            return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>'
        lines = p('Title','章节') + p('情境','不念') + p('A','今')[:-6] + \
            '<w:hyperlink><w:r><w:t>天。</w:t></w:r></w:hyperlink></w:p>' + extra
        with ZipFile(self.ep/'稿.docx','w') as doc:
            doc.writestr('word/styles.xml',f'<w:styles xmlns:w="{ns}"><w:style w:styleId="A"><w:name w:val="口播"/></w:style></w:styles>')
            doc.writestr('word/document.xml',f'<w:document xmlns:w="{ns}"><w:body>{lines}</w:body></w:document>')

    def use(self):
        return script.adopt(self.ep, self.version, '单元测试，仅限临时目录')

    def test_word_labels_and_no_stage_notes(self):
        self.word()
        self.assertEqual(script.candidate(self.ep,['稿.docx','口播.txt'])[1], '今天。\n'.encode())
        self.assertFalse((self.ep/script.FINAL).exists())

    def test_unclear_style_and_revision(self):
        for extra in ('<w:p><w:r><w:t>未知</w:t></w:r></w:p>', '<w:ins/>','<w:tbl/>'):
            self.word(extra)
            with self.assertRaises(ValueError):
                script.candidate(self.ep,['稿.docx'])

    def test_pending_blocks_real_production_and_audio_before_keys(self):
        with self.assertRaisesRegex(ValueError,'待作者'):
            script.production(self.ep,script.FINAL)
        with patch('频道配音.channel_api_key',side_effect=AssertionError('no key access')):
            for src, dest in ((self.file,self.ep.parent/'临时输出'),(None,self.ep/'旁白')):
                with self.assertRaisesRegex(ValueError,'待作者'):
                    synthesize('今天。',dest,src,voice_id='example')

    def test_wrong_version_or_empty_confirmation(self):
        for v, statement in [('000', '单元测试'), (self.version, ' ')]:
            with self.assertRaises(ValueError):
                script.adopt(self.ep,v,statement)
        self.assertFalse((self.ep/script.FINAL).exists())

    def test_version_change_and_legacy(self):
        script.production(self.ep/'separate',None)
        self.use()
        self.assertEqual(script.verify(self.ep),'今天。\n')
        script.production(self.ep,script.FINAL)
        with self.assertRaises(ValueError):
            script.production(self.ep,'口播.txt')
        with self.assertRaises(ValueError):
            script.voice('明天。',self.file)
        self.file.write_text('今天？\n')
        with self.assertRaisesRegex(ValueError,'正文有修改'):
            script.verify(self.ep)

    def test_word_only_and_restore_earlier_text(self):
        self.word()
        self.file.write_text('前天。\n')
        with self.assertRaisesRegex(ValueError,'不同'):
            script.submit(self.ep,['口播.txt','稿.docx'])
        self.version = script.submit(self.ep,['稿.docx'])['sha256'][:12]
        old = self.use()
        self.version = script.submit(self.ep,['口播.txt'])['sha256'][:12]
        with self.assertRaises(ValueError):
            script.verify(self.ep)
        self.use()
        self.assertEqual(script.verify(self.ep),'前天。\n')
        self.assertEqual((self.ep/'编剧/历史'/(old['sha256']+'.txt')).read_text(),'今天。\n')

    def test_no_silent_replacement(self):
        self.use()
        p = self.ep/script.FINAL
        p.write_text('手工修改')
        for fn in (self.use,lambda: script.verify(self.ep)):
            with self.assertRaises(ValueError):
                fn()
        self.assertEqual(p.read_text(),'手工修改')
        with self.assertRaisesRegex(ValueError,'本期目录'):
            script.candidate(self.ep,['../其他.txt'])


if __name__ == '__main__':
    unittest.main()
