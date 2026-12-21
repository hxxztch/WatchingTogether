"""Offline, synthetic sources. The reader never requires the real archive."""
from dataclasses import asdict, replace
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

from app.ai_assistant import messages_for
from app.ai_author import AuthorLibrary, CharacterNote, archive, trial_notes
from app.ai_dialogue_examples import load_dialogue_examples
from app.ai_memory_store import StoreError
from app.ai_providers import _dpapi
from app.ai_reading import epub_sections, matches, read_material
from tools.yachiyo_studio import archive_novel_index, register, verify


def sample_epub(*, first='<h2>第一章</h2><p>🌙看见<b>松饼</b>。</p><p> </p><p>踢球。</p>'):
    result = io.BytesIO()
    with ZipFile(result, 'w', ZIP_DEFLATED) as book:
        book.writestr('META-INF/container.xml', '<container><rootfiles><rootfile full-path="item/book.opf"/>'
                      '</rootfiles></container>')
        book.writestr('item/book.opf', '''<package xmlns="http://www.idpf.org/2007/opf"><manifest>
          <item id="two" href="story/b.xhtml" media-type="application/xhtml+xml"/>
          <item id="one" href="story/first%20page.xhtml" media-type="application/xhtml+xml"/>
          <item id="nav" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/>
          <item id="remote" href="https://example.test/secret" media-type="application/xhtml+xml"/>
          <item id="outside" href="../../outside" media-type="application/xhtml+xml"/>
          </manifest><spine><itemref idref="one"/><itemref idref="remote"/><itemref idref="two"/>
          <itemref idref="outside"/></spine></package>''')
        book.writestr('item/nav.xhtml', '<html><body><a href="story/b.xhtml#p1">第二章</a></body></html>')
        book.writestr('item/story/b.xhtml', '<html><p>松饼和 REMEMBER。</p><p>松饼松饼</p></html>')
        book.writestr('item/story/first page.xhtml', '<html xmlns="http://www.w3.org/1999/xhtml"><body>' +
                      first + '<img src="https://example.test/img"/></body></html>')
        book.writestr('../outside', '<p>not in the spine</p>')
    result.seek(0)
    return result


class ReadingTests(unittest.TestCase):
    def test_only_local_spine_content_in_reading_order_and_stable_paragraphs(self):
        sections = epub_sections(sample_epub())
        self.assertEqual([s.title for s in sections], ['第一章', '第二章'])
        self.assertEqual(sections[0].member, 'item/story/first page.xhtml')
        self.assertEqual(sections[0].lines, ('第一章', '🌙看见松饼。', '踢球。'))
        self.assertEqual(list(matches(sections, '松饼')), [(0, 1, 4, 2), (1, 0, 0, 2), (1, 1, 0, 2), (1, 1, 2, 2)])
        self.assertEqual(list(matches(sections, ' Remember ')), [(1, 0, 4, 8)])
        self.assertEqual(list(matches(sections, '🌙')), [(0, 1, 0, 2)])
        self.assertEqual(len(list(matches(sections, '松饼', limit=2))), 2)
        self.assertFalse(list(matches(sections, '.*')))
        self.assertFalse(list(matches(sections, ' ')))

    def test_unreadable_or_oversized_book_and_interruption_are_clean_errors(self):
        for book in (io.BytesIO(b'not an epub'), sample_epub(first='<p>'),
                     sample_epub(first='<p>' + 'x' * (4 * 1024 * 1024) + '</p>')):
            with self.assertRaises(StoreError):
                epub_sections(book)
        with self.assertRaisesRegex(StoreError, '停止读取'):
            epub_sections(sample_epub(), lambda: True)


@unittest.skipUnless(os.name == 'nt', 'DPAPI')
class PrivateReaderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=temp.name)
        env.start()
        self.addCleanup(env.stop)
        register()
        self.lib = AuthorLibrary()

    def test_verified_novel_update_keeps_the_last_valid_index_when_the_next_copy_is_wrong(self):
        book = sample_epub(first='<h2>序章</h2><p>「一  二」</p><p>「三」</p>')
        digest = sha256(book.getvalue()).hexdigest()
        quote = '「一  二」'

        def index(text=quote, n=2, source=digest, member='item/story/first page.xhtml'):
            scene = dict(id='a', chapter='序章', member=member, title='试读', context='试读的场景', keywords=['试读'],
                         turns=[dict(speaker='八千代', quote=text, paragraph=n)])
            return io.BytesIO(json.dumps(dict(source='测试', source_sha256=source, scenes=[scene])).encode())

        archive(self.lib, sample_epub(), '另一本.epub', '小说原件')
        with self.assertRaisesRegex(StoreError, 'EPUB'):
            archive_novel_index(self.lib, index())
        self.assertFalse(load_dialogue_examples()['scenes'])
        archive(self.lib, book, '译本.epub', '小说原件')
        self.assertTrue(archive_novel_index(self.lib, index()))
        self.assertFalse(archive_novel_index(self.lib, index()))
        self.assertEqual(verify(self.lib)[0], 3)
        original = self.lib.novel_index()
        for broken in (index(n=3), index(n=123), index(n=0), index(text='「一 二」'), index(text='「改动」'),
                       index(member='item/story/b.xhtml'), index(source='0' * 64), io.BytesIO(b'{}')):
            with self.assertRaises(StoreError):
                archive_novel_index(self.lib, broken)
            self.assertEqual(self.lib.novel_index(), original)
            self.assertEqual(load_dialogue_examples()['scenes'][0]['turns'][0]['quote'], quote)
        self.assertTrue(archive_novel_index(self.lib, index(text='「三」', n=3)))
        self.assertEqual(load_dialogue_examples()['scenes'][0]['turns'][0]['quote'], '「三」')
        self.assertEqual(verify(self.lib)[0], 4)

    def test_read_does_not_create_a_second_copy_or_change_the_archive(self):
        archive(self.lib, sample_epub(), 'local.epub', 'test')
        item, = self.lib.materials()
        before = self.lib.path.read_bytes()
        progress = []
        self.assertEqual(read_material(self.lib, item, progress=progress.append).kind, 'epub')
        self.assertEqual(progress[-1], 100)
        self.assertEqual(before, self.lib.path.read_bytes())
        self.assertFalse(tuple(Path(os.environ['LOCALAPPDATA']).rglob('*.epub')))
        with self.assertRaisesRegex(StoreError, '停止读取'):
            read_material(self.lib, item, cancelled=lambda: True)
        with self.assertRaises(StoreError):
            read_material(self.lib, replace(item, sha256='0' * 64))
        with self.assertRaises(StoreError):
            read_material(self.lib, replace(item, size=257 * 1024 * 1024))
        with patch('sys.frozen', True, create=True), self.assertRaises(StoreError):
            read_material(self.lib, item)

    def test_old_notes_and_new_pointers_are_private_and_specific_to_one_version(self):
        marker = 'a-only-source-phrase'
        archive(self.lib, io.BytesIO((marker + '\r\n第二行').encode('utf-8-sig')), 'only-source-title.txt', 'test')
        first, = self.lib.materials()
        note = CharacterNote('persona', '本地人物笔记', '另写的想法', '提到星星', first.uid, True)
        old = asdict(note)
        old.pop('section')
        old.pop('paragraph')
        with self.lib.connect(write=True) as db:
            data = _dpapi(json.dumps(old).encode(), encrypt=True)
            db.execute('INSERT INTO notes VALUES (?, ?)', (note.uid, data))
        self.assertEqual(self.lib.notes(), [note])
        linked = replace(note, section=1, paragraph=2)
        self.lib.update(note, linked)
        archive(self.lib, io.BytesIO(b'different edition'), first.name, 'test')
        self.assertEqual(self.lib.notes(), [linked])
        self.assertEqual(read_material(self.lib, first).sections[0].lines, (marker, '第二行'))
        self.assertEqual(trial_notes('提到星星'), {'人物理解': ['另写的想法']})
        contents = str(messages_for([{'role': 'user', 'content': '提到星星'}], {'author_notes': True}))
        self.assertIn('另写的想法', contents)
        for private in (marker, first.uid, first.name, first.sha256, '本地人物笔记', 'paragraph', 'section'):
            self.assertNotIn(private, contents)
        for invalid in (replace(note, section=1, source=''), replace(note, paragraph=3),
                        replace(note, section=False), replace(note, section=-1)):
            with self.assertRaises(ValueError):
                invalid.validate()
