"""Who heard, wrote or sang Remember? Check actual assembled turns without a provider."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_knowledge import IROHA_SONG_READING
from app.ai_memory_store import MemoryStore
from app.ai_persona import SONG_EXCHANGE
from app.ai_providers import PROVIDERS
from app.ai_song_exchange import song_link


SONG = '小八，想听你说说《Remember》。'
ANSWER = '彩叶写了首歌想送给我，那时候我还叫辉夜呢。'
STORY = 'Remember与彩叶的歌'
EVIDENCE = '没有单独确认她初听的顺序'


def pair(question=SONG, answer=ANSWER, **flags):
    return [dict(role='user', content=question), dict(role='assistant', content=answer, **flags)]


class SongParts(unittest.TestCase):
    def test_who_is_on_each_side(self):
        groups = {
            'direction': ('是她写的？', '她写给谁的？', '你写给她的？', '是她写给你，还是你写给她？'),
            'singing': ('是她唱给你听的？', '她唱给谁的？', '后来你又唱给她听了？'),
            'listener': ('所以是写给我的吗？', '真的不是我写的吗？', '她是给你的还是给我的？'),
            'joint': ('她一个人写完的？', '你们一起写的？', '她跟你一起写的吗？'),
            'first': ('她是听了哪首歌认识你的？', '她第一次听你唱的是这首歌吗？', '她是因为这首歌才知道你的？'),
            'heard': ('她是不是后来才听见？', '那她后来听见没有？', '在遇见辉夜以前她就听过了？'),
            'loop': ('那她先听后写的？', '可是她先写的，还是先听见的？', '听到的岂不是她自己后来写的歌？',
                     '她写完之前就听过了？', '她怎么可能听过自己还没写的歌？'),
            'sang': ('八千年里你一直在唱吗？', '之后是谁改的呀？', '你一直都在唱这首歌吗？'),
        }
        for label, questions in groups.items():
            for question in questions:
                with self.subTest(question=question):
                    self.assertEqual(song_link(question, (SONG,), (ANSWER,)), label)
        for title in ('《Remember》', 'リメンバー', 'REMEMBER', '你的出道曲'):
            self.assertEqual(song_link(title + '是你写给彩叶的吗？'), 'direction')
            self.assertEqual(song_link('彩葉是先听见' + title + '还是先写出来的？'), 'loop')

    def test_do_not_infer_a_song_or_listener_from_a_request_or_a_quotation(self):
        for question in ('给我唱', '我给你唱', '你给我写', '你写', '我写', '你给她唱吧', '帮我写一首送给她的歌。',
                         '她写的字好看吗？', '她知道你唱的是这首歌吗？', '她知道你听过这首歌吗？',
                         '我第一次听你唱歌也是这首吗？', '小说里是她写的吗？', '请翻译“是她写给你的吗”。',
                         '《Remember Me》也是她写的？', '我给你唱《晚风》吧。', '原唱是谁？'):
            with self.subTest(question=question):
                self.assertFalse(song_link(question, (SONG,), (ANSWER,)))
        self.assertFalse(song_link('她先听还是先写？', ('猜猜我在听什么。',), ('彩叶的《Remember》吗？',)))
        self.assertFalse(song_link('她写的？', ('你认识彩叶吗？', SONG), (ANSWER, '是我的出道曲呀。')))
        self.assertEqual(song_link('她写的？', (SONG,), ('彩叶是我最好的朋友。',)), 'direction')

    def test_no_carry_across_a_break_or_a_different_work(self):
        for prior in ('《Remember Me》是首好歌。', '《晚风》和《Remember》你喜欢哪首？',
                      '她说“听《Remember》”。', '先别提《Remember》了。', '上网查一下《Remember》的作词人。'):
            with self.subTest(prior=prior):
                self.assertFalse(song_link('她是先听后写吗？', (prior,), (ANSWER,)))
        for change in ('你喜欢雨天吗？', '《晚风》是她写的吗？', '明天再聊。', '陪我吃块蛋糕。'):
            self.assertFalse(song_link('她是先听后写吗？', (SONG, change), (ANSWER, '嗯。')))


class SongConversation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for action in (patch.dict(os.environ, LOCALAPPDATA=temp.name, APPDATA=temp.name),
                       patch('socket.socket.connect', side_effect=AssertionError('Offline test')),
                       patch('app.ai_assistant._open_chat', side_effect=AssertionError('Offline test'))):
            action.start()
            self.addCleanup(action.stop)
        self.store = MemoryStore(Path(temp.name) / 'songs.db', codec=lambda data, **kw: data)

    def packet(self, question, history=(), *, preview=True, adjacent=True, gaps=(), provider='deepseek'):
        _, endpoint, model = PROVIDERS[provider]
        prefs = dict(provider=provider, endpoint=endpoint, model=model, api_key='', author_notes=False,
                     learning_mode='auto', _no_private_sources=True)
        if preview:
            prefs = Preview.current().preferences(prefs)
        self.growth = GrowthTurn(question, prefs, store=self.store, previous_adjacent=adjacent)
        messages = messages_for(list(history) + [dict(role='user', content=question)],
                                dict(prefs, _growth=self.growth, _turn_gaps=gaps))
        self.references = self.growth.references.knowledge
        self.cue = messages[-1]['content']
        self.system = messages[0]['content']
        self.assertIn(question, self.cue)
        parts = [k for k, v in SONG_EXCHANGE.items() if v in self.cue]
        self.assertLessEqual(len(parts), 1)
        return parts[0] if parts else ''

    def test_song_fact_keeps_an_independent_opening_hint(self):
        first = '《Remember》是八千代的出道曲。'
        second = '《Remember》是我的出道曲。'
        history = pair('好喜欢你的《Remember》，能给我讲讲这首歌吗？', first) + pair('那后来呢？', second)
        signal = '刚才几次起头有点像'
        for preview in (True, False):
            for provider in ('deepseek', 'qwen'):
                options = dict(preview=preview, provider=provider)
                self.assertEqual(self.packet('你是唱给谁的？', history, **options), 'singing')
                self.assertIn(signal, self.cue)
                self.assertNotIn(first, self.cue)
                self.assertNotIn(second, self.cue)
                self.packet('我也可以收下这首歌吗？', history, **options)
                self.assertNotIn(signal, self.cue)
                self.packet('详细说说《Remember》的来历', history, **options)
                self.assertNotIn(signal, self.cue)
                self.packet('你是唱给谁的？', history[:2], **options)
                self.assertNotIn(signal, self.cue)

    def test_one_piece_at_a_time_and_no_biography_of_the_listener(self):
        for preview in (True, False):
            for provider in ('qwen', 'deepseek'):
                with self.subTest(provider=provider, preview=preview):
                    h = pair(answer=ANSWER + '她在不存在的剧场把歌送给了兔子。')
                    self.assertEqual(self.packet('是她写给你，还是你写给她？', h, preview=preview,
                                                 provider=provider), 'direction')
                    self.assertEqual(self.references, (STORY,))
                    self.assertIn('彩叶想送你的那首歌', self.system)
                    self.assertNotIn('不存在的剧场', self.system + self.cue)
                    self.assertNotIn('航行事故', self.system)
                    self.assertEqual(self.packet('那是给我的吗？', h, preview=preview, provider=provider), 'listener')
                    self.assertIn('别把你和彩叶的往事安到对方身上', self.cue)
                    self.assertFalse(self.growth.ask)
                    self.assertFalse(self.growth.proposals)
                    self.assertFalse(self.growth.commit())

    def test_composer_contribution_and_performance_are_distinct(self):
        self.assertEqual(self.packet('她一个人写完的吗？', pair()), 'joint')
        self.assertIn('父亲写到一半', self.cue)
        self.assertIn('帮她填过词', self.system)
        self.assertFalse(self.packet('是你一个人写的吗？', pair()))
        self.assertIn('父亲写到一半', self.cue)
        self.assertEqual(self.packet('她唱给谁的？', pair()), 'singing')
        self.assertIn('通过手镯把歌唱给你', self.system)
        self.assertEqual(self.packet('之后是谁改的呀？', pair()), 'sang')
        self.assertIn('变奏无数次', self.system)
        self.assertNotIn('手镯', self.system)

    def test_her_time_and_my_time_are_two_different_questions(self):
        h = pair() + pair('那后来你一直唱着吗？', '嗯，总还想再改一点。')
        self.assertEqual(self.packet('她怎么会听过自己以后写的歌呢？', h), 'loop')
        self.assertEqual(self.references, (STORY,))
        for detail in ('遇见辉夜以前', '你还叫辉夜', '变奏无数次'):
            self.assertIn(detail, self.system)
        self.assertNotIn(IROHA_SONG_READING, self.system)
        self.assertEqual(self.packet('所以她还没见到辉夜就听过了？', h), 'heard')
        self.assertNotIn('航行事故', self.system)
        self.assertEqual(self.packet('她第一次听你唱的歌是这首吗？', h), 'first')
        self.assertIn(IROHA_SONG_READING, self.system)
        self.assertFalse(self.packet('我第一次听你唱的也是这首吗？', h))
        self.assertNotIn(IROHA_SONG_READING, self.system)

    def test_first_song_reading_is_not_a_verified_first_listen(self):
        for q, h in (('彩叶是听了《Remember》认识你的吗？', []), ('她第一次听你唱的是这首歌吗？', pair()),
                     ('她是听了哪首歌才认识你的呀？', pair('《Remember》和彩叶有关系？', '嗯。'))):
            self.assertEqual(self.packet(q, h), 'first')
            self.assertIn(IROHA_SONG_READING, self.system)
            for source in ('那原作里明说了吗？', '这件事有出处吗？', '原著中能确定这是第一首吗？', '能从小说里确认吗？'):
                with self.subTest(q=q, source=source):
                    self.assertFalse(self.packet(source, h + pair(q, '嗯。')))
                    self.assertIn(EVIDENCE, self.system)
                    self.assertIn('p-002.xhtml', self.system)
                    self.assertNotIn(IROHA_SONG_READING, self.system)
        h = pair('我朋友翻唱过《Remember》。', '她喜欢唱吗？') + pair('她第一次听你唱的是这首吗？', '我也不清楚。')
        self.packet('原作有明说吗？', h)
        self.assertNotIn(EVIDENCE, self.system)

    def test_third_person_is_not_assumed_to_be_iroha(self):
        for h in (pair('我朋友也翻唱过《Remember》。', '她平时也唱吗？'), pair('我妈以前总唱《Remember》。', '她喜欢这首呀。'),
                  pair('请翻译“我给她唱了《Remember》”。', '好的。'), pair(answer='你朋友也喜欢这首歌吗？')):
            with self.subTest(q=h[0]['content']):
                self.assertEqual(self.packet('她写给谁的？', h), 'other')
                self.assertFalse(self.references)
                self.assertNotIn('彩叶想送你的那首歌', self.system)
        h = pair('你猜我朋友最喜欢哪首歌？', '彩叶的《Remember》吗？')
        self.assertFalse(self.packet('她先听后写？', h))
        self.assertNotIn(STORY, self.references)
        self.assertFalse(self.packet('是她写给你的吗？', pair() + pair('先说说眼前的事吧。', '好呀。')))
        self.assertNotIn(STORY, self.references)

    def test_recipient_and_real_singer_use_different_information(self):
        for q in ('你给谁唱的？', '那是谁给谁唱的？', '《Remember》是谁给谁唱的？'):
            with self.subTest(q=q):
                self.assertEqual(self.packet(q, pair()), 'singing')
                self.assertIn(STORY, self.references)
                self.assertNotIn('Remember现实制作署名', self.references)
        for q in ('谁唱的？', '《Remember》现实里是谁唱的？', '你给谁唱的，还有现实里是谁唱的？',
                  '原唱是谁呀？', '你认为谁唱的？', '谁才是原唱？', '给谁唱的，原唱是谁？'):
            self.assertFalse(self.packet(q, pair()))
            self.assertIn('Remember现实制作署名', self.references)

        for q in ('我很喜欢原唱。', '原唱比我唱得好听。', '你给 谁唱的？', '故事里谁是原唱？'):
            self.packet(q, pair())
            self.assertNotIn('Remember现实制作署名', self.references)

    def test_a_new_performance_changes_which_time_they_mean(self):
        for history in (pair() + pair('小时候我妈常唱这首歌哄我睡觉。', '你还记得她怎么唱吗？'),
                        pair('有一年我录了《Remember》唱给我妹妹。', '她也会唱吗？'),
                        pair('同学翻唱了《Remember》送给我。', '她唱的版本你听了呀。')):
            for q in ('当时是谁唱给谁的？', '那是谁给谁唱的？', '是谁唱给谁听的？'):
                with self.subTest(earlier=history[-2]['content'], question=q):
                    self.assertEqual(self.packet(q, history), 'other')
                    self.assertFalse(self.references)
                    self.assertNotIn('分开后是彩叶先唱给你听', self.system)
            self.assertNotEqual(self.packet('那彩叶唱给谁听的？', history), 'other')
            self.assertIn(STORY, self.references)
        self.assertEqual(self.packet('当时是谁唱给谁的？', pair()), 'singing')
        self.assertNotEqual(self.packet('当时是谁唱给谁的？', pair() + pair(
            '我妹妹很喜欢这首歌。', '她听过呀。')), 'other')
        self.assertFalse(self.packet('当时是谁唱给谁的？', pair(
            '妈妈唱过生日歌。', '她唱给你听的吗？')))

    def test_an_original_with_the_same_title_is_not_the_debut(self):
        for q in ('我自己写了一首《Remember》。', '我有一首歌也叫《Remember》。', '我的《Remember》终于写好了！'):
            self.assertEqual(self.packet(q), 'own')
            self.assertFalse(self.references)
            self.assertEqual(self.packet('那是我写给谁的？', pair(q, '连名字都一样呀。')), 'own')
            self.assertFalse(self.references)
        self.assertFalse(self.packet('我写过一首给别人的，想听你讲讲《Remember》。'))
        self.assertIn(STORY, self.references)
        self.assertNotEqual(self.packet('我也翻唱了《Remember》。'), 'own')

    def test_can_i_receive_it_now_is_not_was_it_written_for_me(self):
        for q in ('我也能把它当成你送给我的歌吗？', '她送给你的，那我也可以收下吗？',
                  '可以当成是写给我的吗？', '我想把它当作你唱给我的歌。'):
            with self.subTest(question=q):
                self.assertEqual(self.packet(q, pair(), preview=False), 'share')
                self.assertIn('你现在的心意', self.cue)
                self.assertNotIn('通过手镯', self.system)
                self.assertFalse(self.growth.proposals)
                self.assertFalse(self.growth.commit())
        self.assertEqual(self.packet('可以把《Remember》当成你送给我的礼物吗？'), 'share')
        self.assertEqual(self.packet('那我也能收下吗？', pair(answer='彩叶想送我一首歌。')), 'share')
        self.assertEqual(self.packet('写给我的吗？', pair()), 'listener')
        self.assertNotEqual(self.packet('那你现在能唱给我听吗？', pair()), 'share')
        for h in (pair(answer='唱过很多回。'), pair('我刚拿到两张票。', '那你可要收好呀。'),
                  pair('我朋友把她翻唱的《Remember》送给我了。', '好贴心。')):
            self.assertNotEqual(self.packet('我也能收下吗？', h), 'share')

    def test_boundaries_and_real_credits(self):
        for h, options in ((pair(web_search=True), {}), (pair(local_reference=True), {}),
                           (pair(), dict(adjacent=False)), (pair(), dict(gaps=(1,)))):
            self.assertEqual(self.packet('她写给谁的？', h, preview=False, **options), 'other')
            self.assertNotIn(STORY, self.references)
        self.assertFalse(self.packet('那现实中谁作词？', pair()))
        self.assertIn('Remember现实制作署名', self.references)
        self.assertFalse(self.packet('请翻译“是她写给你的吗”。', pair()))
        self.assertNotIn(STORY, self.references)
