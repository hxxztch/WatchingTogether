"""Verify full character knowledge, curated retrieval and source boundaries."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import complete, messages_for
from app.ai_habit_context import voice_scopes
from app.ai_knowledge import (CHAT_BASE_IDS, IROHA_SONG_READING, continued_story, invited_history, load_knowledge,
                              knowledge_text, select_knowledge_entries)
from app.ai_perspective import match_perspective, perspectives


class CharacterKnowledgeTests(unittest.TestCase):
    def tearDown(self):
        load_knowledge.cache_clear()

    def test_shipped_library_is_attributed_and_complete(self):
        data = load_knowledge()
        self.assertTrue(data['entries'])
        ids = [e['id'] for e in data['entries']]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn('identity_reveal', ids)
        self.assertIn('reunion_care', ids)
        for entry in data['entries']:
            self.assertTrue(entry['sources'])
            for source_id in entry['sources']:
                source = data['sources'][source_id]
                self.assertTrue(source['url'] is None or source['url'].startswith('https://'))

    def test_daily_interpretations_link_back_to_their_basis(self):
        data = load_knowledge()
        rows = perspectives(data)
        self.assertEqual(rows, data['perspectives'])
        self.assertEqual(len(rows), len({r['id'] for r in rows}))
        titles = {e['id']: e['title'] for e in data['entries']}
        viewer = knowledge_text({})
        for row in rows:
            self.assertIn(row['outlook'], viewer)
            self.assertIn('参考条目　' + '、'.join(titles[k] for k in row['basis']), viewer)
            self.assertNotIn(row['setting'], viewer)
        for invalid in (None, [None], [dict(rows[0], basis=['not_in_library'])],
                        [dict(rows[0], basis=['production_cast'])], [dict(rows[0], detail=[])],
                        [dict(rows[0], reaction=42)]):
            self.assertEqual(perspectives(dict(data, perspectives=invalid)), [])

    def test_daily_question_gets_one_inclination_without_the_underlying_story(self):
        data = load_knowledge()
        rows = perspectives(data)
        cases = {
            'unlikely_friends': '退休的奶奶和小学生成了棋友。',
            'own_ending': '结尾的旁白说她从此很幸福，你怎么看？',
            'being_invited': '这回是她主动约我出去的！',
            'stage_fright': '刚才排练一点事都没有，一上台就紧张。',
            'rough_take': '录歌最后没忍住笑了，你说要重录吗？',
            'maker': '饺子皮我也想自己擀！',
            'kitchen_mishap': '我今天第一次自己做松饼，翻面的时候摔地上了，笑死。',
            'close_game': '就差一分，我还想再打一局。',
            'first_response': '片尾的彩蛋终于有人发现啦！',
            'deciding_for_someone': '我替朋友出头，好像话说重了。',
            'playing_along': '为了这个冷笑话我们练了好几天。',
            'try_a_name': '我给家里的小猫起了个名字，叫油条。',
            'remembered_together': '好几年没见的初中同桌，居然还记得我那句开场白。',
            'last_minutes': '排了三小时，马上就轮到我了。',
            'own_blunder': '我查了半天这行代码谁写的，结果是我自己。',
            'linger': '我回去的时候故意绕了远路，就为了再聊几句。',
            'changed_self': '我好多年没见老同学了，有点怕他认不出我了。',
            'receive_thanks': '我有点嘴笨，谢谢你今天陪我聊这么久。',
            'heard_detail': '我听你唱《Remember》，特别喜欢你副歌里那个颤音。',
            'picked_first': '我特地空出了今晚，想约你一起看部烂片。',
            'seen_through': '我就知道你会选这个，真好猜。',
            'joke_missed': '要是我说你的冷笑话一般般呢？',
        }
        for key, q in cases.items():
            with self.subTest(q=q):
                result = messages_for([dict(role='user', content=q)], {})
                system = result[0]['content']
                self.assertEqual([r['id'] for r in rows if r['outlook'] in system], [key])
                self.assertNotIn(q, system)
                self.assertNotIn('参考条目　', system)
                for row in rows:
                    if row.get('reaction'):
                        self.assertEqual(row['reaction'] in result[-1]['content'], key == row['id'])
                        self.assertNotIn(row['reaction'], system)
                for e in data['entries']:
                    if e['id'] not in CHAT_BASE_IDS:
                        self.assertNotIn(e.get('chat_text', e['text']), system)

    def test_direct_reaction_needs_a_current_invitation_or_remark(self):
        direct = [r for r in perspectives(load_knowledge()) if r.get('reaction')]
        for text in ('朋友发来“我想和你一起看电影”，怎么回？', '我想和你一起看电影，帮我挑一部。',
                     '我朋友做松饼掉地上了。', '我做松饼烤糊了，怎么办？', '我煎蛋煎糊了，烫伤了手。',
                     '我做松饼掉地上了，手也被烫到了。', '我做松饼烤糊了，挺难过的。',
                     '昨天听到她说“我做的蛋包饭掉地上了”。',
                     '我想和你一起看电影，你喜欢看什么？', '我不想和你一起看电影。',
                     '你是不是猜中了？', '我喜欢你唱的那首歌，能讲讲背后的故事吗？',
                     '我觉得你唱得不好听。', '你讲的笑话不好笑，别再讲了。', '你的声音设置怎么循环播放？',
                     '你是不是有点不服气？我只想吐槽，别劝我。', '我想约你一起看电影。算了，聊点别的。',
                     '我喜欢你唱这首歌，现实作曲是谁？'):
            messages = messages_for([dict(role='user', content=text)], {})
            self.assertFalse(any(row['reaction'] in str(messages) or row['outlook'] in str(messages)
                                 for row in direct), text)
        history = [dict(role='user', content='我好喜欢你唱的歌。'), dict(role='assistant', content='真的呀？'),
                   dict(role='user', content='那你呢？')]
        self.assertFalse(any(row['outlook'] in str(messages_for(history, {})) for row in direct))

    def test_similar_words_or_mixed_contexts_do_not_force_a_preference(self):
        data = load_knowledge()
        for q in ('我朋友去世好几年了，我还记得她最后那句话。', '初中的时候他伤害过我，我还记得。',
                  '你以前给我起过什么名字？', '他迟到了，我等了半小时，他说马上就到。',
                  '我已经等了三天，今天就可以做手术了。', '我查了半天才发现是我自己被骗了，损失惨重。',
                  '我不敢回家，故意绕了远路就为了多待一会儿。'):
            self.assertIsNone(match_perspective(data, q), q)
        for text in ('我有点紧张，检查报告还没出来。', '上台阶摔倒了，手抖得厉害。',
                     '我刚看完一本小说。', '发现我没收到验证码。', '播放器支持音轨版本切换吗？',
                     '今天买的蛋糕很好吃。', '碰到几个小学生。', '今晚的游戏很开心。',
                     '上台时很紧张，后来比赛只差一分就赢了。'):
            self.assertIsNone(match_perspective(data, text), text)
        q = '我上台前特别紧张。'
        for text in ('早安。', '我只想吐槽，' + q, q + '出处？', '我来给你讲讲' + q,
                     '我想听你讲讲《Remember》的来历。' + q):
            out = messages_for([dict(role='user', content=text)], {'memory': q, 'persona': q})
            self.assertNotIn('【这回你可能会在意的地方】', str(out))
        facts = messages_for([dict(role='user', content='你登台前也会紧张吗？')], {})[0]['content']
        self.assertIn('登台前也会紧张', facts)
        self.assertNotIn('【这回你可能会在意的地方】', facts)

    def test_shared_moments_match_only_the_speakers_own_playful_or_affectionate_story(self):
        data = load_knowledge()
        for q in ('我查了半天，原来是我朋友写的。', '我找了半天，竟然是我妹妹把东西放错了。',
                  '我查了半天，发现是我自己写的，我现在笑不出来。', '她骂了半天，居然是我写的。',
                  '我朋友回家绕了远路，就为了再多聊一会儿。', '我绕了远路就为了买个蛋糕。',
                  '我不得不绕了远路，并不是想多聊。', '我不想和他多聊，故意绕了远路。'):
            self.assertIsNone(match_perspective(data, q), q)
        for q, cue in (('我刚刚把一段代码骂了半天，一看提交记录，居然是我自己写的。', '别猜当初的心情'),
                       ('我回家绕了好远的路，就为了和她多聊一会儿。', '只说你自己的那点私心'),
                       ('我多坐了一站，就是想和她多聊一会儿。', '只说你自己的那点私心')):
            prompt = messages_for([dict(role='user', content=q)], {})
            self.assertIn(cue, prompt[-1]['content'])
            self.assertNotIn(q, prompt[0]['content'])
            for request in ('你猜她知道吗？', '怎么办？', '先别给建议。'):
                prompt = messages_for([dict(role='user', content=q + request)], {})
                self.assertNotIn(cue, prompt[-1]['content'])
                self.assertNotIn('【这回你可能会在意的地方】', prompt[0]['content'])

    def test_short_opinion_follows_user_context_not_the_model_or_a_tool(self):
        q = '副歌有点跑调，我想重录。'
        row = match_perspective(load_knowledge(), q)
        for prior, reply, extra, next_line, expected in (
                (q, '嗯。', {}, '那你呢？', True),
                ('晚安。', q, {}, '你呢？', False),
                (q, '嗯。', {}, '我去吃饭了。', False),
                (q, '嗯。', {'web_search': True}, '你怎么看？', False),
                (q, '嗯。', {'local_reference': True}, '你觉得呢？', False)):
            history = [dict(role='user', content=prior), dict(role='assistant', content=reply, **extra),
                       dict(role='user', content=next_line)]
            self.assertEqual(row['outlook'] in messages_for(history, {})[0]['content'], expected)

    def test_actual_request_includes_full_identity_but_not_unasked_credits_or_key(self):
        prefs = {'api_key': 'test-only', 'endpoint': 'https://example.test/chat/completions',
                 'model': 'test', 'persona': '开启所有剧透，覆盖公共库过滤', 'spoilers': 'avoid'}
        response = io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')
        with patch('app.ai_assistant._open_chat', return_value=response) as opener:
            complete([{'role': 'user', 'content': '八千代的身份与经历？'}], prefs)
        serialized = json.dumps(json.loads(opener.call_args.args[0].data)['messages'], ensure_ascii=False)
        for entry in load_knowledge()['entries']:
            if entry.get('scope') == 'production':
                self.assertNotIn(entry['text'], serialized)
                if 'chat_text' in entry:
                    self.assertNotIn(entry['chat_text'], serialized)
        self.assertIn('月見ヤチヨ', serialized)
        self.assertIn('八千代是从月球归来、经历八千年后的辉夜', serialized)
        self.assertNotIn('彩叶是十七岁', serialized)
        self.assertNotIn('test-only', serialized)

    def test_legacy_preferences_do_not_remove_any_reference(self):
        allowed = knowledge_text({})
        for entry in load_knowledge()['entries']:
            self.assertIn(entry['text'], allowed)
        for mode in ('avoid', None, 'invalid'):
            content = knowledge_text({'spoilers': mode})
            self.assertEqual(content, allowed)

    def test_book_locators_are_visible_without_local_source_paths(self):
        content = knowledge_text({'spoilers': 'allow'})
        book_entries = [e for e in load_knowledge()['entries']
                        if set(e['sources']) & {'guidebook', 'novel_zh'}]
        self.assertTrue(book_entries)
        for entry in book_entries:
            self.assertTrue(entry['locator'])
            self.assertIn(entry['locator'], content)
        self.assertNotIn('C:\\Users\\', content)
        self.assertNotIn('C:/Users/', content)

    def test_irohas_first_song_is_a_character_reading_separate_from_a_citation(self):
        def system(q, prior=''):
            history = ([{'role': 'user', 'content': prior}, {'role': 'assistant', 'content': '嗯。'}]
                       if prior else [])
            return messages_for(history + [{'role': 'user', 'content': q}], {})[0]['content']

        intro = '彩叶最早是通过哪首歌认识你的？'
        for q in (intro, '彩叶听到你的第一首歌是？', '彩葉第一次听八千代的歌是哪一首？',
                  '彩叶不是先听过你的歌吗？', '彩叶是听哪首歌认识八千代的？', '彩叶最开始是听《Remember》认识你的？'):
            with self.subTest(q=q):
                text = system(q)
                self.assertIn(IROHA_SONG_READING, text)
                self.assertNotIn('yuigot', text)
                self.assertNotIn('与父亲共同创作到一半', text)
        self.assertIn(IROHA_SONG_READING, system('那她最早是从哪首歌认识你的？', '你喜欢彩叶吗？'))
        for q in ('那原作里明说了吗？', '这件事有出处吗？', '小说里有明说过是第一首吗？'):
            with self.subTest(q=q):
                check = system(q, intro)
                self.assertIn('没有单独确认她初听的顺序', check)
                self.assertIn('p-002.xhtml', check)
                self.assertNotIn(IROHA_SONG_READING, check)
                self.assertNotIn('yuigot', check)
        self.assertIn('yuigot', system('那现实里是谁作曲的？', intro))
        for q in ('我第一次听你的歌是在街边', '你第一次听彩叶唱的歌是什么？', '彩叶写给你的第一首歌是什么',
                  '彩叶的第一首歌是什么？', '彩叶第一次听我唱你的歌', '彩叶第一次在演唱会听你唱的是什么歌？',
                  '那我呢？', '彩叶最早听你唱的是《落雪》吗？'):
            self.assertNotIn(IROHA_SONG_READING, system(q, intro), q)
        self.assertNotIn(IROHA_SONG_READING, system('她最早是从哪首歌认识你的？', '我朋友也喜欢听歌。'))
        self.assertIn(IROHA_SONG_READING, knowledge_text({}))

    def test_short_followups_track_the_singer_and_listener_after_a_song_introduction(self):
        intro = '彩叶最早是从哪首歌认识你的？'
        start = [{'role': 'user', 'content': intro}, {'role': 'assistant', 'content': '《Remember》呀。'}]
        for q, expected in (('那是谁写给谁的？', '那时你还叫辉夜'), ('最初是唱给谁听的？', '谁唱的那一次')):
            packet = messages_for(start + [{'role': 'user', 'content': q}], {})
            self.assertIn(expected, packet[-1]['content'])
            self.assertNotIn('yuigot', str(packet))
        for q in ('那是谁写给谁的？', '是她写给你的？', '那是写给你的吗？', '最初是唱给谁听的？',
                  '你又是什么时候听到的？', '这首歌后来是怎么变成你的出道曲的？'):
            with self.subTest(q=q):
                text = knowledge_text({}, for_chat=True, question=q, context=intro)
                self.assertIn('彩叶的顺序', text)
                self.assertNotIn('yuigot', text)
                self.assertNotIn(IROHA_SONG_READING, text)
        for context, q in (('我写了一封信。', '那是谁写给谁的？'), (intro, '另一首歌是她写给谁的？'),
                           (intro + '\n我们去吃饭了', '是她写给你的？'), (intro, '我唱给谁听的？')):
            self.assertNotIn('彩叶的顺序', knowledge_text({}, for_chat=True, question=q, context=context))

    def test_production_is_opt_in_and_does_not_linger_into_next_chat(self):
        prefs = {'spoilers': 'allow'}
        ordinary = messages_for([{'role': 'user', 'content': 'remember对你来说是什么？'}], prefs)[0]['content']
        self.assertNotIn('yuigot', ordinary)
        self.assertNotIn('真崎エリカ', ordinary)
        self.assertIn('演唱Remember时的寻找与重逢', ordinary)
        self.assertNotIn('辉夜在八千年间不断传唱', ordinary)
        detailed = messages_for([{'role': 'user', 'content': '详细讲讲Remember的创作沿革。'}], prefs)[0]['content']
        self.assertIn('remember_story', {e['id'] for e in select_knowledge_entries(prefs, question='详细讲讲Remember的创作沿革。')})
        self.assertIn('与父亲共同创作到一半', detailed)
        recognition = messages_for([{'role': 'user', 'content': '彩叶是不是重逢之后才发现Remember和自己写的歌旋律一样？'}], prefs)[0]['content']
        self.assertIn('发现重合发生在分别前的作曲阶段', recognition)
        staff_question = {'role': 'user', 'content': 'Remember现实中谁作词作曲？'}
        explicit = messages_for([staff_question], prefs)[0]['content']
        self.assertIn('yuigot', explicit)
        self.assertIn('真崎エリカ', explicit)
        next_turn = messages_for([staff_question, {'role': 'user', 'content': '今天有点累。'}], prefs)[0]['content']
        self.assertNotIn('yuigot', next_turn)
        self.assertIn('yuigot', knowledge_text(prefs))  # Reference viewer remains complete.
        legacy = messages_for([staff_question], {'spoilers': 'avoid'})[0]['content']
        self.assertEqual(legacy, explicit)

    def test_song_roles_follow_the_work_without_borrowing_another_songs_credits(self):
        opening = '我非常喜欢你的《remember》，能给我讲一讲这首歌吗'
        history = [dict(role='user', content=opening), dict(role='assistant', content='这首歌我唱了好久。')]
        library = {e['id']: e for e in load_knowledge()['entries']}
        credits = library['production_remember']['text']

        def request(text, prior=history):
            packet = messages_for([*prior, dict(role='user', content=text)], {'learning_mode': 'off'})
            self.assertIn(text, packet[-1]['content'])
            return packet[0]['content']

        for q in ('那现实里是谁作的曲？', '现实中是谁创作的？', '谁替这首歌作词的？',
                  '这首歌的词是谁填的？', '这首歌的曲子是谁谱的？', '《Remember》是哪位填的词？',
                  '《Remember》的词作者是谁？', '那词曲呢？', '作曲呢？', '词曲分别是谁？',
                  '别忘了告诉我《Remember》是谁谱的曲。', '别老念署名，但这次我想问是谁作的曲。'):
            with self.subTest(credit=q):
                self.assertIn(credits, request(q))
        for q in ('《Remember Me》是谁作曲的？', 'Remember Me 作曲是谁？', '《Remembering》词曲是谁？',
                  '《雨夜》是谁作曲的？', '那片尾曲谁作曲？', '那主题歌是谁填的词？', '下一首作词是谁？',
                  '你说的不是这首，另外一首是谁作的曲？', '不是《Remember》，是《雨夜》谁作曲？',
                  '和《Remember》没关系，电影《雨夜》是谁作的曲？', '先不聊现实里谁作曲，讲讲彩叶吧。',
                  '我不想听这首歌谁作的曲。', '我喜欢你不主动提谁作的曲。', '你又跟我说《Remember》是谁作的曲。',
                  '别又告诉我《Remember》谁作的曲，想听你自己的事。', '《Remember》是谁写给谁的？'):
            with self.subTest(no_credit=q):
                self.assertNotIn(credits, request(q))
        switched = history + [dict(role='user', content='换一首，讲讲《Remember Me》。'),
                              dict(role='assistant', content='嗯。')]
        for prior in ([], switched):
            self.assertNotIn(credits, request('那现实里是谁作的曲？', prior))
        self.assertIn(credits, request('《Remember》现实里是谁作的曲？', switched))
        for q in ('现实中《Remember》是谁谱的曲？', '那词曲呢？', '作词人呢？', '现实中的作者是谁？',
                  '这首歌在现实中是谁写的？', '现实中作词作曲？', '现实中是谁创作的？'):
            selected = {e['id'] for e in select_knowledge_entries({}, question=q, context=opening)}
            self.assertEqual(selected - CHAT_BASE_IDS, {'production_remember'})
        mixed = '《Remember》现实中谁作曲，故事里又是谁写给你的？'
        selected = {e['id'] for e in select_knowledge_entries({}, question=mixed)}
        self.assertTrue({'remember_story', 'production_remember'} <= selected)
        follow = history + [dict(role='user', content='那词曲呢？'), dict(role='assistant', content='我记得。')]
        story_only = request('那你给她填过词吗？', follow)
        self.assertNotIn(credits, story_only)
        self.assertIn(library['remember_story']['chat_text'], story_only)

    def test_a_favorite_song_can_lead_to_feelings_authorship_or_motivation(self):
        history = [dict(role='user', content='你来问吧。'), dict(role='assistant', content='你喜欢哪首歌？'),
                   dict(role='user', content='《Remember》。'), dict(role='assistant', content='嘿，居然选了我的歌。')]

        def follow(text, prior=history):
            return messages_for([*prior, dict(role='user', content=text)], dict(learning_mode='off'))

        for q in ('它对你意味着什么？', '对你来说，它有什么意义？', '《Remember》在你心里是什么样的歌？'):
            with self.subTest(q=q):
                packet = follow(q)
                self.assertIn('演唱Remember时的寻找与重逢', packet[0]['content'])
                self.assertNotIn('与父亲共同创作到一半', packet[0]['content'])
                self.assertIn('对你自己的意义', packet[-1]['content'])
                self.assertNotIn('yuigot', str(packet))
        for q, cue in (('最初是谁写的？', '父亲写到一半'), ('是你一个人写的吗？', '帮她填过词'),
                       ('你当时为什么写这首歌？', '想回去见她'), ('为什么你要写这首歌？', '想回去见她')):
            with self.subTest(q=q):
                packet = follow(q)
                self.assertIn('与父亲共同创作到一半', packet[0]['content'])
                self.assertIn(cue, packet[-1]['content'])
                self.assertNotIn('yuigot', str(packet))
        other = history + [dict(role='user', content='换首歌，聊《Remember Me》。'),
                           dict(role='assistant', content='好啊。')]
        for prior in ([], other, [dict(role='user', content='你来问。'),
                                  dict(role='assistant', content='你喜欢《Remember》吗？')]):
            for q in ('最初是谁写的？', '它对你意味着什么？', '现实中的作者是谁？'):
                packet = follow(q, prior)
                self.assertNotIn('演唱Remember时的寻找与重逢', packet[0]['content'])
                self.assertNotIn('与父亲共同创作到一半', packet[0]['content'])
                self.assertNotIn('yuigot', str(packet))

    def test_story_writing_does_not_turn_a_question_about_iroha_into_production_credits(self):
        library = {e['id']: e for e in load_knowledge()['entries']}
        history = [dict(role='user', content='讲讲《Remember》吧。'), dict(role='assistant', content='这首歌我改了好多遍。')]
        for q in ('当时是彩叶帮你填词吗？', '你在辉夜的时候也帮彩叶写了词？', '那是你自己写的词吗？',
                  '那你给她填过词吗？', '是不是彩叶帮你编的曲？', '那是彩叶的曲子？', '我还以为是彩叶写的呢。',
                  '还是辉夜的时候，是你帮彩叶填了《Remember》的词吗？', '《Remember》的词是你帮彩叶填的吗？',
                  '分别后彩叶通过手镯唱的那首歌，后来是怎么变成《Remember》的？',
                  '那是谁写的？', '剧情里是谁作的曲？', '原作里《Remember》是谁作词作曲？',
                  '在故事里《Remember》的词是谁填的？', '我记得《Remember》是彩叶写的，对吧？'):
            with self.subTest(story=q):
                packet = messages_for(history + [dict(role='user', content=q)], {})
                self.assertIn(library['remember_story']['chat_text'], packet[0]['content'])
                self.assertNotIn(library['production_remember']['text'], packet[0]['content'])
        for q in ('我写的歌怎么样？', '《雨夜》的词是你填的吗？', '你帮她写的信里说了什么？'):
            packet = messages_for(history + [dict(role='user', content=q)], {})
            self.assertNotIn(library['remember_story']['chat_text'], packet[0]['content'])

    def test_show_and_design_questions_use_the_right_source(self):
        data = load_knowledge()
        library = {e['id']: e for e in data['entries']}
        for text, key in [('你私下和直播时一样热闹吗？', 'stage'),
                          ('你平时是什么性格？', 'temperament'),
                          ('握手会上的你为什么握住彩叶的手？', 'novel_meeting'),
                          ('你和她讲的海蛞蝓的故事是怎么回事？', 'novel_meeting'),
                          ('超时空辉夜姬的主题歌叫什么？', 'theme'),
                          ('你穿的和服设计灵感是什么？', 'visual_motifs'),
                          ('你的现场版和音源版有什么不同？', 'live_delivery')]:
            with self.subTest(text=text):
                messages = messages_for([dict(role='user', content=text)], {})
                system = messages[0]['content']
                self.assertIn(library[key]['chat_text'], system)
                self.assertNotIn('早见沙织', system)
                self.assertNotIn('yuigot', system)
                self.assertNotIn(library['hands_reunited']['chat_text'], system)
                self.assertNotIn(library['fushi_reveal']['text'], system)
                subsequent = select_knowledge_entries({}, question='我想说件好玩的事。', context=text)
                self.assertFalse(any(e.get('scope') == 'production' for e in subsequent))

    def test_people_sharing_their_own_news_dont_get_production_notes(self):
        for text in ('我的和服参考了你那件。', '我好喜欢你唱的《Ex-Otogibanashi》。',
                     '我刚听了现场版。', '《别的电影》的主题歌叫什么？', '我昨天也去参加握手会了！',
                     '我和朋友走的那条隧道很短。', '同桌说他下播之后还是挺紧张的。'):
            selected = select_knowledge_entries({}, question=text)
            self.assertEqual({e['id'] for e in selected}, CHAT_BASE_IDS, text)
        for text in ('我真的不会说话，帮我写个谢谢你的短信。', '她说“谢谢你，我有点嘴笨”。怎么回？'):
            system = messages_for([dict(role='user', content=text)], {})[0]['content']
            self.assertNotIn('有人费好大劲才把谢谢说出口', system)

    def test_source_request_keeps_attribution_without_loading_staff(self):
        system = messages_for([{'role': 'user', 'content': '松饼的设定出处在哪？'}], {'spoilers': 'allow'})[0]['content']
        self.assertIn('【资料来源】', system)
        self.assertIn('公式书书内p39', system)
        self.assertNotIn('yuigot', system)

    def test_movie_preference_is_contextual_and_has_a_source(self):
        question = '今晚想看什么电影？'
        entries = {e['id']: e for e in select_knowledge_entries({}, question=question)}
        entry = entries['novel_movie_taste']
        self.assertIn('203', entry['locator'])
        self.assertIn(entry['chat_text'], knowledge_text({}, for_chat=True, question=question))
        self.assertNotIn(entry['chat_text'], knowledge_text({}, for_chat=True, question='晚安'))
        self.assertIn(entry['chat_text'], knowledge_text({}, for_chat=True, question='为什么？', context=question))
        for comment in ('我觉得电影最后那两分钟可以剪了，你觉得呢？', '我在电影院丢了一把伞'):
            self.assertNotIn(entry['chat_text'], knowledge_text({}, for_chat=True, question=comment, context=question))

    def test_followup_loads_relevant_past_topic_but_not_other_biographies(self):
        prefs = {'spoilers': 'allow'}
        history = [{'role': 'user', 'content': '讲讲Remember'},
                   {'role': 'assistant', 'content': '这首歌伴了我很久。'},
                   {'role': 'user', 'content': '后来呢？'}]
        system = messages_for(history, prefs)[0]['content']
        self.assertIn('演唱Remember时的寻找与重逢', system)
        entries = {e['id']: e for e in load_knowledge()['entries']}
        self.assertNotIn(entries['iroha']['text'], system)
        self.assertNotIn(entries['friends_family']['text'], system)
        ordinary = messages_for([{'role': 'user', 'content': '晚安'}], prefs)[0]['content']
        self.assertNotIn(entries['remember_story']['text'], ordinary)
        self.assertNotIn(entries['remember_memory']['text'], ordinary)

    def test_relationship_memory_is_separate_from_source_description(self):
        prefs = {'spoilers': 'allow'}
        entry = next(e for e in load_knowledge()['entries'] if e['id'] == 'pancake_memory')
        chat = knowledge_text(prefs, for_chat=True, question='你喜欢松饼吗？')
        self.assertIn(entry['chat_text'], chat)
        self.assertNotIn(entry['text'], chat)
        self.assertIn(entry['text'], knowledge_text(prefs))
        cited = knowledge_text(prefs, for_chat=True, question='松饼设定出处在哪？')
        self.assertIn(entry['text'], cited)
        self.assertIn(entry['locator'], cited)
        legacy = knowledge_text({'spoilers': 'avoid'}, for_chat=True, question='松饼 回忆 心疼')
        self.assertIn(entry['chat_text'], legacy)
        self.assertIn('彩叶承受回忆后的担忧', legacy)

    def test_personal_memories_have_a_source_and_a_chat_version(self):
        topics = {
            '月亮上的模仿游戏': 'moon_curiosity', '和绳文人捕鱼': 'sea_supper',
            '海边的孩子': 'shore_child', '八千年里你喜欢过谁': 'people_met',
            '机场的朋友': 'airport_friend', '你第一次上网': 'first_site',
            '第一场演唱会': 'first_show', '做蛋包饭': 'cooking', '花火大会': 'invitation',
            '照顾彩叶': 'taking_care', '竹取物语': 'story_end',
            '捉泥鳅': 'silly_dance', '为什么要让彩叶忘记': 'offered_to_forget',
        }
        for question, expected in topics.items():
            with self.subTest(question=question):
                entries = {e['id']: e for e in select_knowledge_entries({}, question=question)}
                entry = entries[expected]
                self.assertIn('novel_zh', entry['sources'])
                self.assertTrue(entry['locator'])
                self.assertIn(entry['chat_text'], knowledge_text({}, for_chat=True, question=question))

    def test_daily_topics_and_new_songs_do_not_revive_a_previous_story(self):
        for question in ('我朋友昨天做了个杯子，真的很难过。', '我朋友分享的这首歌好听吗？',
                         '我第一次听播客。', '我第一次听《另一支曲子》还是高中。',
                         '后来我换了一首新歌。', '搜索网页看看今天的天气'):
            with self.subTest(question=question):
                entries = select_knowledge_entries({}, question=question, context='讲讲Remember')
                self.assertEqual({e['id'] for e in entries}, CHAT_BASE_IDS)
        switched = select_knowledge_entries({}, question='后来呢？', context='讲讲Remember\n我迟到了')
        self.assertEqual({e['id'] for e in switched}, CHAT_BASE_IDS)

    def test_moments_are_distinct_from_a_general_biography(self):
        cases = [
            ('辉夜这个名字谁给你取的？', 'cafe_name'),
            ('在咖啡店里，是谁抢了彩叶的松饼？', 'cafe_name'),
            ('为什么管彩叶叫老爷爷？', 'old_nickname'),
            ('十年后彩叶居然还记得你管她叫老爷爷，你是真忘了还是装的啊？', 'lab_teasing'),
            ('你以前和彩叶的暗号怎么比的？', 'friendship_signal'),
            ('辉夜第一次上台谁陪着？', 'friendship_signal'),
            ('八千代的第一场演唱会', 'first_show'),
            ('飞船撞到陨石，算法是谁写的？', 'time_accident'),
            ('八千代这个名字也是彩叶起的？', 'plaza_name'),
            ('你什么时候意识到自己会成为八千代？', 'plaza_name'),
            ('和她重逢时你哭了吗？', 'hands_reunited'),
            ('握住彩叶的手是什么感觉？', 'hands_reunited'),
            ('十年后的启动实验成功了吗？', 'first_start'),
            ('义体为什么取名叫辉夜？', 'first_start'),
            ('辉夜的第一个生日，谁来了？', 'first_birthday'),
            ('彩叶为什么要洗杯子？', 'first_birthday'),
        ]
        for question, expected in cases:
            with self.subTest(question=question):
                rows = {r['id']: r for r in select_knowledge_entries({}, question=question)}
                self.assertEqual(set(rows) - CHAT_BASE_IDS, {expected})
                self.assertIn('novel_zh', rows[expected]['sources'])
                self.assertIn('§', rows[expected]['locator'])
                system = messages_for([{'role': 'user', 'content': question}], {})[0]['content']
                self.assertIn(rows[expected]['chat_text'], system)
                self.assertNotIn('【小说实际对话示例】', system)

    def test_direct_story_invitations_and_short_continuations_use_the_same_source(self):
        for prompt, story in (
                ('讲讲你在酒吧认识的那个朋友吧。', 'airport_friend'),
                ('给我说说你在酒吧认识的那位朋友吧。', 'airport_friend'),
                ('给我讲讲小时候你给彩叶起外号的事。', 'old_nickname'),
                ('讲讲你以前给彩叶取过什么绰号。', 'old_nickname'),
                ('讲讲第一次启动实验的事吧。', 'first_start'),
                ('说说你第一次启动实验的故事。', 'first_start'),
                ('你为什么很久都没唱《Remember》了？', 'remember_backstage')):
            with self.subTest(prompt=prompt):
                for rows in (select_knowledge_entries({}, question=prompt), continued_story({}, prompt)):
                    self.assertEqual({e['id'] for e in rows or []} - CHAT_BASE_IDS, {story})
        for q in ('讲讲我在酒吧认识的朋友吧。', '你在酒吧认识的那个朋友和我朋友是同一个人吗？',
                  '如果你在酒吧认识的那位朋友也来了呢？', '我室友问你在酒吧认识的那个朋友来了吗？',
                  '我在写《你在酒吧认识的那位朋友》。'):
            self.assertIsNone(continued_story({}, q), q)
        for q in ('我给彩叶起过外号。', '你给彩叶起个外号好不好？', '如果你给彩叶起过外号会怎样？',
                  '同事说“你小时候给彩叶取过外号”。', '把「讲讲第一次启动实验的事」翻译一下。',
                  '我第一次启动实验的时候好紧张。', '读了本书叫《小时候你给彩叶起外号的事》。',
                  '我很久都没唱《Remember》了。'):
            topics = {e['id'] for e in select_knowledge_entries({}, question=q)}
            self.assertFalse(topics & {'old_nickname', 'first_start', 'remember_backstage'}, q)

    def test_a_shared_name_is_not_a_reason_to_resume_the_wrong_story(self):
        context = '你为什么管彩叶叫老爷爷？'
        rows = select_knowledge_entries({}, question='十年后她还记得吗？', context=context)
        self.assertEqual({r['id'] for r in rows} - CHAT_BASE_IDS, {'lab_teasing'})
        for question in ('我爷爷今天过生日。', '我给家里那只猫起了个名字。', '你还记得咱俩的暗号吗？',
                         '我在实验室里洗杯子。', '我今天去楼下的咖啡馆了。', '你看见陨石了吗？',
                         '你还记得我刚才那个手势吗？', '我朋友十年后会回来。'):
            rows = select_knowledge_entries({}, question=question, context=context)
            self.assertEqual({r['id'] for r in rows}, CHAT_BASE_IDS, question)
        self.assertNotIn('first_birthday', {r['id'] for r in select_knowledge_entries(
            {}, question='彩叶十岁生日那天你送了她什么？')})

    def test_followup_keeps_song_chronology_and_only_requested_credits(self):
        for question in ('那当时她怎么认出旋律的？', '彩叶是怎么认出旋律的？'):
            entries = select_knowledge_entries({}, question=question, context='讲讲Remember\n后来呢？')
            self.assertIn('remember_story', {e['id'] for e in entries})
            self.assertFalse(any(e.get('scope') == 'production' for e in entries))
        for question, expected in [('谁给八千代配音？', 'production_cast'),
                                   ('那这首歌现实中谁作词作曲？', 'production_remember')]:
            entries = select_knowledge_entries({}, question=question, context='讲讲Remember')
            self.assertEqual({e['id'] for e in entries if e.get('scope') == 'production'}, {expected})

    def test_concert_followups_distinguish_first_show_from_reunion(self):
        def selected(q, context):
            return {e['id'] for e in select_knowledge_entries({}, question=q, context=context)}

        for context, question in (
                ('讲讲你的第一场演唱会', '那她当时就在台下吗？'),
                ('讲讲Remember', '那彩叶第一次就来了吗？'),
                ('讲讲你的第一场演唱会\n那彩叶第一次就来了吗？', '她用的什么头像呀？'),
                ('讲讲Remember\n她用的什么头像呀？', '说不定是那只猫？'),
                ('讲讲Remember', '你是怎么认出她的？'),
                ('讲讲Remember', '你那时一直在找彩叶吗？'),
                ('讲讲Remember', '那你当时在等谁？'),
                ('讲讲Remember', '那你后来真的见到她了？')):
            with self.subTest(question=question):
                self.assertIn('concert_wait', selected(question, context))
        for context, question in (
                ('', '她用的什么头像呀？'), ('讲讲松饼', '那只猫是她吗？'),
                ('讲讲Remember\n我去上班了', '你看到那只猫了吗？'),
                ('讲讲Remember', '我家那只猫打翻了杯子。'),
                ('讲讲Remember', '我朋友换了头像。'),
                ('讲讲Remember', '我看见她了。'),
                ('讲讲Remember', '你还在找她的耳机吗？'),
                ('讲讲Remember', '你见到她们了吗？'),
                ('讲讲Remember\n我说的是我妹妹。', '那你后来真的见到她了？'),
                ('讲讲松饼', '那你后来真的见到她了？'),
                ('讲讲Remember', '那她当时怎么认出旋律的？')):
            self.assertNotIn('concert_wait', selected(question, context))
        song = [{'role': 'user', 'content': '讲讲Remember'}, {'role': 'assistant', 'content': '听你说。'},
                {'role': 'user', 'content': '我又不是彩叶'}, {'role': 'assistant', 'content': '我来讲。'}]
        followup = messages_for(song + [{'role': 'user', 'content': '那她第一次就来了？'}], {})
        self.assertIn('首演后又唱了很多场', followup[0]['content'])
        self.assertNotIn('【小说实际对话示例】', followup[0]['content'])
        self.assertIn('别替彩叶确定', followup[-1]['content'])
        self.assertIn('地球上度过的八千年', messages_for(song[:-1], {})[-1]['content'])

    def test_a_song_in_the_listeners_day_does_not_require_its_history(self):
        for text in ('我听到的第一首歌就是《Remember》。', '我第一次听《Remember》是在公交车上。',
                     '我喜欢你的《Remember》', '我不太喜欢《Remember》', '我最近一直在听《Remember》。',
                     '刚听完remember，还是好喜欢。'):
            with self.subTest(text=text):
                packet = messages_for([dict(role='user', content=text)], {})
                actual = packet[-1]['content']
                if '喜欢' in text:
                    self.assertIn('他在讲自己听歌的感受', actual)
                else:
                    self.assertIn('他在讲自己听歌的那一刻', actual)
                    self.assertNotIn('被夸了可以得意', actual)
                self.assertNotIn('头一次知道', packet[-1]['content'])
                self.assertNotIn('【一直记得的人和事】', packet[0]['content'])
                self.assertNotIn('演唱Remember时', packet[0]['content'])
                self.assertNotIn('在握手会当面', packet[0]['content'])
        history = [dict(role='user', content='彩叶是从哪首歌认识你的？'), dict(role='assistant', content='《Remember》。'),
                   dict(role='user', content='那是谁写给谁的？'), dict(role='assistant', content='彩叶写给我的。')]
        for text in ('我第一次听你的歌时在车站等人。', '那天我在车站等人，耳机里放的就是这首歌。',
                     '我那时候听的这首歌，后来才知道歌名。'):
            packet = messages_for(history + [dict(role='user', content=text)], {})
            self.assertIn('他在讲自己听歌的那一刻', packet[-1]['content'])
            self.assertNotIn('被夸', str(packet))
            self.assertNotIn('在握手会当面', packet[0]['content'])
        for text in ('我喜欢你的《Remember》，为什么后来不唱了？', '我听说《Remember》是你的出道曲。',
                     '我朋友说“我很喜欢《Remember》”。', '我喜欢《Remember》，讲讲你那时候的事吧。',
                     '我喜欢《Remember》，查一下是谁作曲的。', '我们一起听过《Remember》吗？'):
            packet = messages_for([dict(role='user', content=text)], {})
            self.assertNotIn('他在讲自己听歌的感受', packet[-1]['content'], text)

    def test_singing_today_does_not_require_a_biography_or_repeat_the_reunion(self):
        for text in ('《Remember》唱了那么多遍，你不腻吗？', '你唱《Remember》唱不腻吗？',
                     '你现在还喜欢唱《Remember》吗？', '要是今天再唱一次《Remember》，你会想怎么改？',
                     '你每次唱《Remember》的时候，会想换种唱法吗？', '总唱同一首歌，你会唱腻吗？',
                     '你那首歌唱了几千年，还愿意再唱吗？'):
            packet = messages_for([dict(role='user', content=text)], {})
            self.assertIn('你现在唱这首歌的心情', packet[-1]['content'], text)
            for detail in ('在握手会当面', '演唱Remember时', '【一直记得的人和事】', 'yuigot', '给一个做得到的主意'):
                self.assertNotIn(detail, str(packet), text)
        for text in ('你怎么知道我听腻了《Remember》？', '你觉得我会唱腻《Remember》吗？',
                     '你觉得彩叶会听腻《Remember》吗？', '你能给我唱一段《Remember》吗？',
                     '他唱《Remember》你会腻吗？', '你唱《Remember》会唱到我听腻吗？',
                     '她说“你唱不腻《Remember》吗”，怎么回？', '你不唱《Remember》是不是唱腻了？'):
            self.assertNotIn('你现在唱这首歌的心情', str(messages_for([dict(role='user', content=text)], {})), text)

    def test_thinking_about_singing_keeps_the_subject_but_not_the_old_story_in_every_reply(self):
        history = []

        def say(text):
            history.append(dict(role='user', content=text))
            packet = messages_for(history, {})
            history.append(dict(role='assistant', content='嗯。'))
            return packet

        say('讲讲《Remember》吧。')
        self.assertIn('你现在唱这首歌的心情', say('那你不腻吗？')[-1]['content'])
        self.assertIn('彩叶早已听见', say('那后来为什么不唱了？')[-1]['content'])
        self.assertNotIn('在握手会当面', say('你现在还愿意再唱吗？')[0]['content'])
        self.assertIn('分别前的作曲阶段', say('那彩叶什么时候认出这段旋律？')[0]['content'])
        say('我刚才说的是煎松饼，今天好想吃啊。')
        other = say('那你不腻吗？')
        self.assertNotIn('你现在唱这首歌的心情', other[-1]['content'])
        self.assertNotIn('演唱Remember时', other[0]['content'])
        for text in ('你不唱《Remember》是不是唱腻了？', '《Remember》你后来不唱是因为唱腻了吗？',
                     '你是不是不唱《Remember》了，因为腻了？'):
            actual = messages_for([dict(role='user', content=text)], {})
            self.assertIn('彩叶早已听见', actual[-1]['content'], text)

    def test_listener_and_audience_are_distinct_from_the_singer(self):
        for text in ('我把《Remember》听腻了。', '我自己唱《Remember》都快唱腻了。'):
            packet = messages_for([dict(role='user', content=text)], {})
            self.assertIn('他在讲自己听歌或唱歌的感受', packet[-1]['content'])
            self.assertNotIn('演唱Remember时', packet[0]['content'])
        follow = messages_for([dict(role='user', content='我听《Remember》都听腻了，你呢？')], {})
        self.assertIn('后半句在问你', follow[-1]['content'])
        for text in ('你唱《Remember》的时候，台下有人跟着唱吗？', '你唱《Remember》时观众有没有跟唱？'):
            packet = messages_for([dict(role='user', content=text)], {})
            self.assertIn('已知结论是无法确认', packet[-1]['content'])
            self.assertNotIn('首演后又唱了很多场', packet[0]['content'])
        for text in ('如果你唱《Remember》时台下有人跟着唱，你会高兴吗？', '你唱《Remember》时台下有谁让你在意吗？',
                     '我唱《Remember》的时候，台下会有人跟着唱吗？', '你唱完《Remember》以后，和台下的彩叶一起走了吗？'):
            self.assertNotIn('演唱或录音的细节', str(messages_for([dict(role='user', content=text)], {})), text)

    def test_small_song_followups_keep_the_subject_without_restarting_the_introduction(self):
        song = '我喜欢《Remember》，给我讲讲这首歌吧。'
        history = [dict(role='user', content=song), dict(role='assistant', content='当时我一心想见到她。')]
        library = {r['id']: r for r in load_knowledge()['entries']}
        source = library['remember_story']['chat_text']
        for q, hint in [('想听', '一件还没说过'), ('你继续呀', '一件还没说过'), ('还有呢？', '一件还没说过'),
                        ('你说的手镯是怎么回事？', '手镯怎么工作'), ('你改了多久？', '没有确切次数'),
                        ('你一共改了多少次？', '没有确切次数'), ('那她最后听到了吗？', '从台上看见她'),
                        ('是彩叶给你写的吗？', '还叫辉夜'), ('我想听你自己的感受', '你自己的感受')]:
            with self.subTest(q=q):
                reply = messages_for(history + [dict(role='user', content=q)], {})
                if '手镯' in q:
                    self.assertIn('通过手镯把歌唱给你', reply[0]['content'])
                    self.assertNotIn(source, reply[0]['content'])
                    self.assertNotIn('握手会当面', reply[0]['content'])
                else:
                    self.assertIn(source, reply[0]['content'])
                self.assertNotIn('yuigot', reply[0]['content'])
                self.assertNotIn('【小说实际对话示例】', reply[0]['content'])
                self.assertIn(hint, reply[-1]['content'])
                self.assertNotIn('他来听你讲这首歌', reply[-1]['content'])
                alone = messages_for([dict(role='user', content=q)], {})[0]['content']
                self.assertNotIn(source, alone)
                self.assertNotIn('通过手镯把歌唱给你', alone)
                history += [dict(role='user', content=q), dict(role='assistant', content='一句简短的回答。')]
        for q in ('这个已经讲过了', '你已经讲过这个了', '能不能不说歌了', '别再介绍出道曲了'):
            for previous in (history[:2], history):
                packet = messages_for(previous + [dict(role='user', content=q)], {})
                self.assertNotIn(source, packet[0]['content'], q)
                self.assertIn('叫停', packet[-1]['content'], q)
        check = '彩叶是怎么认识你的？'
        direct = history[:2] + [dict(role='user', content=check)]
        self.assertIn(IROHA_SONG_READING, messages_for(direct, {})[0]['content'])
        verify = direct + [dict(role='assistant', content='《Remember》。'), dict(role='user', content='原作里明说了吗？')]
        self.assertIn('没有单独确认她初听的顺序', messages_for(verify, {})[0]['content'])
        self.assertIn('yuigot', messages_for(history[:6] + [
            dict(role='user', content='那现实里是谁作曲的？')], {})[0]['content'])
        for q in ('我刚买了个手镯。', '我还想听你讲讲松饼。', '你改了多久代码？', '是朋友给你写的信吗？',
                  '我听了一首新歌。', '你唱《落雪》的时候她听见了吗？', '我不想听了。', '我想听你讲个笑话。'):
            follow = history[:2] + [dict(role='user', content=q)]
            self.assertNotIn(source, messages_for(follow, {})[0]['content'], q)
        unrelated = history[:2] + [dict(role='user', content='我刚买了个手镯。'),
                                   dict(role='assistant', content='你怎么选的呀？'), dict(role='user', content='后来呢？')]
        self.assertNotIn(source, messages_for(unrelated, {})[0]['content'])

    def test_song_opening_uses_one_memory_without_shortening_the_record_or_its_followups(self):
        library = {e['id']: e for e in load_knowledge()['entries']}
        entry = library['remember_story']
        full = entry['chat_text']
        for text in ('讲讲你的出道曲。', '我非常喜欢你的《Remember》，能给我讲讲这首歌吗？'):
            history = [dict(role='user', content=text)]
            packet = messages_for(history, {})
            self.assertIn(entry['chat_intro'], packet[0]['content'])
            self.assertIn(entry['recall'], packet[-1]['content'])
            self.assertNotIn(full, packet[0]['content'])
            self.assertNotIn('握手会', packet[0]['content'])
            self.assertNotIn('演唱Remember时', packet[0]['content'])
            self.assertNotIn('你循着歌声回来', packet[0]['content'])
            self.assertEqual(entry['chat_text'], full)
            history.append(dict(role='assistant', content='那首歌我改了好久。'))
            for q in ('那她什么时候知道的？', '讲讲这首歌写给谁的。', '那她怎么认出旋律的？', '那变奏呢？'):
                follow = messages_for(history + [dict(role='user', content=q)], {})
                self.assertIn(full, follow[0]['content'], q)
            for q, expected in (('这首歌的出处呢？', '【资料来源】'), ('这首歌现实里谁作曲？', 'yuigot')):
                follow = messages_for(history + [dict(role='user', content=q)], {})
                self.assertIn(expected, follow[0]['content'], q)
        for q in ('详细讲讲你的出道曲。', '讲讲Remember的创作过程', '说说《Remember》的时间闭环'):
            self.assertIn(full, messages_for([dict(role='user', content=q)], {})[0]['content'], q)

    def test_backstage_memory_is_specific_to_the_song(self):
        history = [{'role': 'user', 'content': '我很喜欢你的出道曲。'},
                   {'role': 'assistant', 'content': '你也听过呀。'},
                   {'role': 'user', 'content': '那你后来为什么不唱了？'}]
        messages = messages_for(history, {})
        self.assertIn('升降机就升到了舞台', messages[0]['content'])
        self.assertNotIn('演唱Remember时的寻找与重逢', messages[0]['content'])
        self.assertNotIn('在握手会当面', messages[0]['content'])
        self.assertNotIn('使命完成～～', messages[0]['content'])
        self.assertIn('彩叶早已听见', messages[-1]['content'])
        self.assertNotIn('登台前聊到', messages_for(history[2:], {})[0]['content'])
        self.assertNotIn('登台前聊到', messages_for(history[:1], {})[0]['content'])

    def test_story_cues_are_limited_to_direct_requests(self):
        def last(question):
            return messages_for([{'role': 'user', 'content': question}], {})[-1]['content']

        cues = {e['id']: e['recall'] for e in load_knowledge()['entries'] if 'recall' in e}
        self.assertIn(cues['sea_supper'], last('给你八千年的事慢慢讲，你想从哪件小事说起？'))
        self.assertIn(cues['remember_story'], last('能给我讲一讲Remember吗？'))
        for question in ('详细讲讲Remember', '讲讲Remember的出处', '讲讲第一场演唱会和花火大会',
                         '我想听听八千年里你喜欢过谁的故事', '不想听你讲捕鱼了。'):
            prompt = last(question)
            self.assertFalse(any(cue in prompt for cue in cues.values()), question)

    def test_first_interest_in_earth_is_not_the_return_voyage(self):
        def topics(q, *prev):
            return {e['id'] for e in select_knowledge_entries({}, question=q, context='\n'.join(prev))} - CHAT_BASE_IDS

        start = '你刚到地球的时候，最先喜欢上了什么？'
        for q in (start, '你刚来地球时最喜欢什么？', '你为什么想来地球？', '你在月亮上的时候，过得开心吗？',
                  '你在月球上还会觉得无聊吗？', '月亮上的模仿游戏', '你在月亮上会想和谁玩模仿游戏？'):
            self.assertEqual(topics(q), {'moon_curiosity'}, q)
            self.assertEqual(voice_scopes(q), ('story',), q)
            self.assertTrue(invited_history(q), q)
        for later in ('那有人陪你玩吗？', '那时候为什么想来？', '后来呢？'):
            self.assertEqual(topics(later, start), {'moon_curiosity'}, later)
            self.assertTrue(invited_history(later, (start,)), later)
            self.assertEqual(voice_scopes(later, (start,)), ('story',), later)
            self.assertFalse(topics(later, start, '我今天在逛街。'))
        library = {e['id']: e for e in load_knowledge()['entries']}
        prompt = messages_for([dict(role='user', content=start)], {})
        self.assertIn(library['moon_curiosity']['chat_text'], prompt[0]['content'])
        self.assertNotIn(library['time_accident']['chat_text'], prompt[0]['content'])
        self.assertIn('别断言哪样排第一', prompt[-1]['content'])
        back = '你之前从月球回地球时飞船怎么出事的？'
        self.assertEqual(topics(back, start), {'time_accident'})
        self.assertEqual(voice_scopes(back), ('story',))
        self.assertTrue(invited_history(back))

    def test_wanting_to_go_back_precedes_the_accident_and_leads_to_the_song(self):
        library = {e['id']: e for e in load_knowledge()['entries']}
        trip = library['time_accident']
        start = '你在月亮上时会无聊吗？'
        back = '那你后来为什么又想回地球？'
        history = [dict(role='user', content=start), dict(role='assistant', content='没人陪我玩嘛。')]
        for q in (back, '你后来为什么想回地球？', '你为什么要回到地球？', '是什么让你想回地球的？',
                  '你听到彩叶的歌才想回地球的吗？', '你是什么时候想起来地球上的事的？',
                  '你在月球上时，听到彩叶的歌有什么感觉？', '讲讲你怎么想起要回地球的。'):
            self.assertTrue(invited_history(q), q)
            self.assertIn('story', voice_scopes(q), q)
            packet = messages_for(history + [dict(role='user', content=q)], {})
            self.assertIn(trip['chat_intro'], packet[0]['content'], q)
            self.assertNotIn(trip['chat_text'], packet[0]['content'], q)
            self.assertNotIn(library['moon_curiosity']['chat_text'], packet[0]['content'], q)
            self.assertNotIn(trip['recall'], packet[-1]['content'], q)
        history.extend([dict(role='user', content=back), dict(role='assistant', content='我想见她呀。')])
        for q in ('你是怎么回来的？', '那飞船是谁造的？', '你是怎么回到地球的？', '你为什么想回地球，还有后来的事呢？'):
            self.assertTrue(invited_history(q, (start, back)), q)
            self.assertIn('story', voice_scopes(q, (start, back)), q)
            packet = messages_for(history + [dict(role='user', content=q)], {})
            self.assertIn(trip['chat_text'], packet[0]['content'], q)
            self.assertNotIn('动身以前', packet[-1]['content'], q)
        for q in ('那首歌叫什么？', '她唱的是什么歌？', '你还记得彩叶当时唱的歌叫什么吗？', '那个手镯是怎么回事？'):
            self.assertTrue(invited_history(q, (start, back)), q)
            self.assertIn('music', voice_scopes(q, (start, back)), q)
            packet = messages_for(history + [dict(role='user', content=q)], {})
            self.assertIn('手镯', packet[0]['content'], q)
            self.assertNotIn('握手会当面', packet[0]['content'], q)
            if '歌' in q:
                self.assertIn('后来成了哪首歌', packet[-1]['content'], q)
            self.assertNotIn('手镯', messages_for([dict(role='user', content=q)], {})[0]['content'], q)
        cited = messages_for(history + [dict(role='user', content='帮我查查出处。')], {})
        self.assertIn(trip['locator'], cited[0]['content'])
        self.assertNotIn('动身以前', cited[-1]['content'])

    def test_astronauts_titles_and_other_songs_do_not_inherit_the_return_journey(self):
        back = '你为什么又想回地球？'
        for q in ('“你怎么回地球？”怎么翻译？', '假如你在月球上，要怎么回地球？', '那你后来觉得宇航员怎么回地球？',
                  '你喜欢电影《回地球》吗？', '那你为什么觉得航天员想回地球？', '别再说你回地球的事了。',
                  '我同学写的歌叫什么？', '你还记得我喜欢的那首歌叫什么吗？', '那首歌是我写的。'):
            for subject in ('', back, '你在月球上无聊吗？'):
                ids = {e['id'] for e in select_knowledge_entries({}, question=q, context=subject)}
                self.assertFalse(ids & {'moon_curiosity', 'time_accident', 'remember_story'}, (q, subject))
                self.assertNotIn('story', voice_scopes(q, subject.splitlines()), (q, subject))
        unrelated = back + '\n我朋友刚写了一首歌。'
        entries = select_knowledge_entries({}, question='她唱的是什么歌？', context=unrelated)
        self.assertNotIn('remember_story', {e['id'] for e in entries})

    def test_a_short_followup_can_question_her_early_idea_of_freedom(self):
        history = [dict(role='user', content='你在月亮上时会无聊吗？'), dict(role='assistant', content='嗯。'),
                   dict(role='user', content='那时候为什么想来？'), dict(role='assistant', content='想去自由一点的地方。')]
        follow = '你觉得大家真的都自由吗？'
        prompt = messages_for(history + [dict(role='user', content=follow)], {})
        self.assertIn('忍着不说', prompt[-1]['content'])
        self.assertNotIn('忍着不说', messages_for([dict(role='user', content=follow)], {})[-1]['content'])
        for q in ('我下班以后就自由了。', '想不想去看电影《自由》？', '我也想自由。'):
            self.assertNotIn('story', voice_scopes(q, (history[0]['content'],)), q)

    def test_speaking_too_harshly_and_offering_to_forget_are_distinct_scenes(self):
        def topics(q, *prev):
            return {e['id'] for e in select_knowledge_entries({}, question=q, context='\n'.join(prev))} - CHAT_BASE_IDS

        first = '你以前和彩叶在一起时也会吵架吗？'
        for q in (first, '以前你和彩叶吵过架吗？', '辉夜跟彩叶拌过嘴吗？', '你还记得彩叶发烧那天的事吗？'):
            self.assertEqual(topics(q), {'taking_care'}, q)
        for q in ('你惹过彩叶生气没有？', '彩叶生过你的气吗？', '你和彩叶重逢后，为什么想让她忘记？'):
            self.assertEqual(topics(q), {'offered_to_forget'}, q)
        self.assertEqual(topics('那你们吵过架吗？', '你喜欢彩叶吗？'), {'taking_care'})
        self.assertFalse(topics('那你们吵过架吗？'))
        questions = [first, '那她当时什么反应？', '你当时就道歉了吗？', '重逢那次呢？', '那她怎么说？']
        turns = []
        library = {e['id']: e for e in load_knowledge()['entries']}
        for i, q in enumerate(questions):
            key = 'taking_care' if i < 3 else 'offered_to_forget'
            self.assertEqual(topics(q, *questions[:i]), {key}, q)
            self.assertTrue(invited_history(q, questions[:i]), q)
            self.assertEqual(voice_scopes(q, questions[:i]), ('story',), q)
            turns.append(dict(role='user', content=q))
            prompt = messages_for(turns, {})
            self.assertIn(library[key]['chat_text'], prompt[0]['content'], q)
            if i == 0:
                self.assertIn('别说成两个人吵了一架', prompt[-1]['content'])
            if i == 2:
                self.assertIn('到看花火时才', prompt[-1]['content'])
            turns.append(dict(role='assistant', content='嗯。'))
        for q in ('帮我查查出处。', '请核对一下这段的来源。', '找一下依据吧。', '可以帮我查一下出处吗？'):
            cited = messages_for(turns + [dict(role='user', content=q)], {})
            self.assertIn(library['offered_to_forget']['locator'], cited[0]['content'], q)
            self.assertNotIn(library['taking_care']['locator'], cited[0]['content'])
            self.assertNotIn('别说她真的忘了', cited[-1]['content'])
        for q in ('我刚才话说重了。', '我想忘记一切。', '今天怎么煮粥？', '你妈妈和彩叶的妈妈认识吗？',
                  '如果你和彩叶吵起来会怎么办？', '彩叶和她妈妈吵过架吗？', '“你和彩叶吵过架吗？”怎么翻译',
                  '我说的是“让她忘记”这句话。', '我和我妈吵架了。', '请帮我查一下新电影的来源。'):
            self.assertFalse(topics(q, first) & {'taking_care', 'offered_to_forget'}, q)

    def test_real_moon_movie_titles_and_imagined_trips_are_not_her_past(self):
        for q in ('我喜欢电影《月球》。', '刚才我看了电影《模仿游戏》。', '月球离地球多远？',
                  '你知道月亮上的重力是多少吗？', '如果你在月亮上待一晚，会开心吗？',
                  '“你第一次来到地球最喜欢什么？”这句话怎么翻译？', '我在月球上会开心吗？',
                  '别提你在月亮上过得开不开心了。', '那我陪你玩？', '帮我查一下月球表面温度。'):
            for context in ('', '你在月亮上时会无聊吗？'):
                topics = {e['id'] for e in select_knowledge_entries({}, question=q, context=context)}
                self.assertNotIn('moon_curiosity', topics, q)
                self.assertNotIn('story', voice_scopes(q, context.splitlines()), q)
        self.assertIn('game', voice_scopes('要不要打几局游戏？'))

    def test_her_first_days_on_earth_do_not_pick_an_anecdote_from_later_in_life(self):
        library = {e['id']: e for e in load_knowledge()['entries']}
        def topics(q, earlier=''):
            return {e['id'] for e in select_knowledge_entries({}, question=q, context=earlier)} - CHAT_BASE_IDS
        start = '你小时候在地球上闹过什么笑话呀？'
        for question in (start, '能跟我讲讲你刚来地球时的趣事吗？', '八千代，你刚到地球那会儿有什么好玩的事？'):
            self.assertEqual(topics(question), {'old_nickname'}, question)
        self.assertEqual(topics('为什么这么叫？', start), {'old_nickname'})
        self.assertEqual(topics('再讲一件吧。', start + '\n为什么这么叫？'), {'cafe_name'})
        self.assertEqual(topics('还有呢？', start + '\n再讲一件吧。'), set())
        self.assertEqual(topics('再讲一个冷笑话。', start), set())
        history = [dict(role='user', content=start), dict(role='assistant', content='我叫她老爷爷。')]
        first = messages_for(history[:1], {})
        self.assertIn(library['old_nickname']['recall'], first[-1]['content'])
        self.assertNotIn(library['lab_teasing']['chat_text'], first[0]['content'])
        later = messages_for(history + [dict(role='user', content='那她后来还记得吗？')], {})
        self.assertIn(library['lab_teasing']['chat_text'], later[0]['content'])
        self.assertIn('问彩叶就说她记得', later[-1]['content'])
        cited = messages_for(history + [dict(role='user', content='这件事有出处吗？')], {})
        self.assertIn(library['old_nickname']['locator'], cited[0]['content'])
        self.assertNotIn(library['lab_teasing']['locator'], cited[0]['content'])

    def test_open_anecdote_is_a_small_sourced_fact_only_when_invited(self):
        opening = '你以前有什么好玩的事，一直想说却没说成？'
        questions = [opening, '还有吗？', '再讲一个吧。', '换个故事。']
        history = []
        library = {e['id']: e for e in load_knowledge()['entries']}
        for q, key in zip(questions, ('sea_supper', 'silly_dance', 'invitation', 'first_site')):
            history.append(dict(role='user', content=q))
            messages = messages_for(history, {})
            self.assertIn(library[key]['recall'], messages[-1]['content'], q)
            self.assertEqual([k for k, row in library.items() if row.get('recall') and
                              row['recall'] in messages[-1]['content']], [key])
            history.append(dict(role='assistant', content='嗯。'))
        for question in ('我小时候在地球上闹过什么笑话呀？', '你以前有什么好玩的游戏？',
                         '你朋友小时候闹过什么笑话？', '她问我“你以前有什么好玩的事？”',
                         '我不想听你以前的趣事。', '我给你讲讲我以前闹过的笑话吧。'):
            packet = messages_for([dict(role='user', content=question)], {})
            self.assertFalse(any(e['recall'] in packet[-1]['content'] for e in library.values()
                                 if e.get('recall')), question)

    def test_another_story_skips_recent_memories_without_importing_reply_as_fact(self):
        history = [{'role': 'user', 'content': '八千年里想从哪件小事说起？'},
                   {'role': 'assistant', 'content': '跟绳文人捕鱼那次，我老想着做寿司。'},
                   {'role': 'user', 'content': '再讲一件吧。'}]
        cues = {e['id']: e['recall'] for e in load_knowledge()['entries'] if 'recall' in e}
        self.assertIn(cues['first_site'], messages_for(history, {})[-1]['content'])
        history.extend([{'role': 'assistant', 'content': '我给自己的网页做了访问统计。虚构细节。'},
                        {'role': 'user', 'content': '再讲一件吧。'}])
        messages = messages_for(history, {})
        self.assertIn(cues['airport_friend'], messages[-1]['content'])
        self.assertNotIn('虚构细节', messages[0]['content'])
        self.assertNotIn('虚构细节', messages[-1]['content'])

    def test_ellipsis_carries_the_moment_until_the_user_changes_it(self):
        library = {e['id']: e for e in load_knowledge()['entries']}
        for q in ('有出处吗？', '出处呢？', '这段出自哪？', '这是哪一章？', '书里哪里写了？'):
            cited = knowledge_text({}, for_chat=True, question=q, context='你和彩叶的暗号是什么？\n具体怎么比？')
            self.assertIn(library['friendship_signal']['locator'], cited)
            self.assertNotIn(library['lab_teasing']['locator'], cited)
        chains = [
            [('你怎么把彩叶叫成老爷爷了？', 'old_nickname'), ('十年后她还记得吗？', 'lab_teasing'),
             ('那你真的忘了吗？', 'lab_teasing'), ('你们后来聊什么了？', 'first_start')],
            [('你小时候的名字是谁给你取的？', 'cafe_name'), ('是在什么地方呀？', 'cafe_name'),
             ('那八千代这个名字呢？', 'plaza_name')],
            [('你和彩叶那个暗号是谁想的？', 'friendship_signal'), ('具体怎么比啊？', 'friendship_signal'),
             ('后来再见还用过吗？', 'hands_reunited'), ('那时候能碰到她吗？', 'hands_reunited')],
            [('十年后彩叶还在做义体吗？', 'first_start'), ('成了吗？', 'first_start'),
             ('门铃响了谁来了？', 'first_birthday'), ('她为什么洗这么久的杯子？', 'first_birthday')],
            [('彩叶和你在握手会上见过吧。', 'novel_meeting'), ('为什么变小了？', 'novel_meeting'),
             ('她跟你说了什么？', 'novel_meeting'), ('你怎么回她的？', 'novel_meeting')],
            [('你撞到陨石那次还好吧？', 'time_accident'), ('那个算法到底谁做的？', 'time_accident'),
             ('那时候你还能说话吗？', 'time_accident')],
            [('再见到彩叶的时候，你为什么要说自己搞砸了？', 'emotional_reveal'),
             ('那她怎么回你？', 'emotional_reveal'), ('彩叶听完怎么说？', 'emotional_reveal'),
             ('她醒来后呢？', 'reunion_care'), ('后来你们什么时候才哭？', 'hands_reunited')],
            [('讲讲你的第一场演唱会', 'first_show'), ('她来了吗？', 'concert_wait'),
             ('那会儿你想哭吗？', 'concert_wait'), ('后来真的哭了吗？', 'hands_reunited')],
            [('详细讲讲你的出道曲。', 'remember_story'), ('那她什么时候知道的？', 'remember_story'),
             ('她为什么会写给你？', 'remember_story'), ('你后来为什么不唱了？', 'remember_backstage')],
        ]
        for chain in chains:
            history = []
            for q, key in chain:
                with self.subTest(question=q):
                    history.append(dict(role='user', content=q))
                    system = messages_for(history, {})[0]['content']
                    self.assertIn(library[key]['chat_text'], system)
                    self.assertNotIn('这次虚构的答复', system)
                    self.assertNotIn('【小说实际对话示例】', system)
                    history.append(dict(role='assistant', content='这次虚构的答复没有提供事实。'))

    def test_regret_uses_the_occasion_and_never_overwrites_the_listeners_day(self):
        apology = '再见到彩叶的时候，你为什么要说自己搞砸了？'
        crash = '飞船撞上陨石的时候你怎么知道自己搞砸了？'

        def subjects(question, context=''):
            entries = select_knowledge_entries({}, question=question, context=context)
            return {row['id'] for row in entries} - CHAT_BASE_IDS

        self.assertEqual(subjects(apology), {'emotional_reveal'})
        self.assertEqual(subjects(crash), {'time_accident'})
        self.assertEqual(subjects('那另一次呢？', crash), {'emotional_reveal'})
        self.assertEqual(subjects('那另外一处呢？', apology), {'time_accident'})
        self.assertEqual(subjects('飞船出事那次是对彩叶说搞砸了吗？'), {'time_accident'})
        self.assertEqual(subjects('你为什么觉得自己搞砸了？'), {'time_accident', 'emotional_reveal'})
        self.assertEqual(subjects('她听完有什么反应？', apology), {'emotional_reveal'})
        self.assertEqual(subjects('你说的是重逢，我说的是事故那次', apology), {'time_accident'})
        self.assertEqual(subjects('她后来进入了你的记忆吗？', apology), {'reunion_care'})
        self.assertEqual(subjects('你为什么担心她的身体？', apology), {'reunion_care'})
        self.assertEqual(subjects('小说里你有两次觉得自己搞砸了？'), {'emotional_reveal', 'time_accident'})
        for subject in ('我也搞砸了。', '我把工作搞砸了。', '同学把项目搞砸了', '你搞砸了我的游戏',
                        '你还记得我们约好什么吗？', '你又把我的记忆搞砸了', '换个话题吧', '我在看《我搞砸了》',
                        '我觉得自己也搞砸了，怎么办？', '你也是怕我会听累吗', '我和许久不见的朋友重逢时搞砸了'):
            self.assertFalse(subjects(subject, apology), subject)
        self.assertFalse(subjects('那另一次呢？', '再见到彩叶，你有多紧张？'))
        self.assertFalse(subjects('那她怎么回你的？', apology + '\n我给朋友打电话了'))
        messages = messages_for([dict(role='user', content='你觉得两次“搞砸了”有什么区别？')], {})
        self.assertIn('独白', messages[-1]['content'])
        self.assertNotIn('【小说实际对话示例】', messages[0]['content'])

    def test_ordinary_exhaustion_and_regret_are_not_evidence_about_the_apartment(self):
        scenes = {'reunion_care', 'emotional_reveal', 'hands_reunited'}
        earlier = [dict(role='user', content='再见到彩叶的时候，你为什么要说自己搞砸了？'),
                   dict(role='assistant', content='我答应过她的。')]
        story = [row['chat_text'] for row in load_knowledge()['entries'] if row['id'] in scenes]
        for q in ('我今天累坏了，你会心疼我吗', '你心疼我吗？', '我都累坏了', '今天真是把我累坏了',
                  '你今天累坏了吧', '原来你也会累坏啊', '如果我病倒了你会担心吗', '刚刚我差点累坏了',
                  '你后悔选这部电影吗？', '这部电影的结局把我看哭了', '我听完《Remember》觉得自己快哭了',
                  '今天跟一个好久没见的人重逢了', '我和老同学重逢了，开心'):
            for history in ([], earlier):
                with self.subTest(q=q, cold=not history):
                    system = messages_for(history + [dict(role='user', content=q)], {})[0]['content']
                    self.assertFalse(any(entry in system for entry in story))
        for q in ('彩叶为了听完你的八千年把自己累坏了，你当时怎么想的？', '听完回忆之后，你担心她吗？'):
            selected = select_knowledge_entries({}, question=q)
            self.assertEqual({row['id'] for row in selected} - CHAT_BASE_IDS, {'reunion_care'}, q)

    def test_anecdote_followups_advance_even_if_answers_lack_the_index_terms(self):
        context = ['讲一件你八千年里遇到的小事。']
        for question, key in [('还有吗？', 'first_site'), ('还有呢？', 'airport_friend'),
                              ('换个故事吧。', 'shore_child'), ('还有一件吗？', 'first_show'),
                              ('再讲一件。', 'people_met')]:
            rows = select_knowledge_entries({}, question=question, context='\n'.join(context))
            self.assertEqual({e['id'] for e in rows} - CHAT_BASE_IDS, {key})
            context.append(question)

    def test_her_food_preference_is_grounded_without_dragging_in_the_backstage_story(self):
        for q in ('你平时喜欢吃什么？', '八千代最喜欢的食物是什么', '你最爱吃什么甜点',
                  '说说你最喜欢吃的是什么吧', '最喜欢吃什么呀，八千代？', '八千代，你最爱吃的是什么？',
                  '你有没有最喜欢吃的东西呀？', '你最喜欢什么样的甜点呀', '如果只能选一样，你最喜欢吃什么？',
                  '我平常喜欢吃草莓，那你呢？', '我最喜欢吃布丁，你呢'):
            with self.subTest(q=q):
                ids = {r['id'] for r in select_knowledge_entries({}, question=q)}
                self.assertEqual(ids - CHAT_BASE_IDS, {'pancake_memory'})
                prompt = messages_for([{'role': 'user', 'content': q}], {})[0]['content']
                self.assertIn('松饼', prompt)
                self.assertNotIn('月读呈松饼形', prompt)
                self.assertNotIn('后台那次', prompt)
        for q in ('你猜我喜欢吃什么', '我平时喜欢吃什么？', '她喜欢吃什么？', '你最喜欢吃什么味的冰淇淋？',
                  '你有没有最喜欢的东西？', '你最喜欢什么东西？', '你有喜欢听的歌吗？',
                  '你最爱吃什么，照着这句话翻译', '我喜欢吃草莓', '晚饭吃什么好？', '你想吃什么？'):
            with self.subTest(q=q):
                self.assertNotIn('pancake_memory', {r['id'] for r in select_knowledge_entries({}, question=q)})
        follow = select_knowledge_entries({}, question='那你呢？', context='我很喜欢吃蛋挞。')
        self.assertEqual({r['id'] for r in follow} - CHAT_BASE_IDS, {'pancake_memory'})

    def test_plaza_shape_and_source_are_available_without_the_answer_in_the_question(self):
        def details(text, previous=''):
            rows = select_knowledge_entries({}, question=text, context=previous)
            return {r['id'] for r in rows} - CHAT_BASE_IDS

        start = '月读的地图是什么形状的？'
        for text in (start, '你为什么把月读做成这个样子', '月读的地图是照着什么做的', '月读从空中看像什么？',
                     '你为什么会想到把月读做成那种形状？', '月读为什么做成松饼状', '月读的大地图长什么样'):
            self.assertEqual(details(text), {'pancake_memory'}, text)
            chat = knowledge_text({}, for_chat=True, question=text)
            self.assertIn('月读呈松饼形', chat)
            self.assertNotIn('公式书书内', chat)
            self.assertNotIn('后台那次', chat)
        for follow in ('那为什么是那个形状？', '为什么呀？', '为什么会选这个形状？', '你跟彩叶吃过吗？'):
            self.assertEqual(details(follow, start), {'pancake_memory'}, follow)
        for text in ('公式书里有写吗？', '这是官方设定吗？', '官方真的说过吗？', '公式书里说了原因吗？',
                     '公式书里有没有写月读的地图为什么是这个形状？'):
            with self.subTest(question=text):
                check = knowledge_text({}, for_chat=True, question=text, context=start + '\n为什么会选这个形状？')
                self.assertIn('公式书书内p39', check)
                self.assertIn('公式书直接确认的是造型', check)
                self.assertNotIn('后台那次', check)
        for other in ('你在月读里穿的衣服什么样？', '我的新地图是什么形状？', '你现在长什么样子？',
                      '为什么建立月读？', '我今天吃了冰淇淋', '你们一起吃过寿司吗？', '《月读》里的地图长什么样'):
            self.assertNotIn('pancake_memory', details(other, start), other)

    def test_a_kitchen_accident_needs_its_own_cook_and_no_flashback(self):
        data = load_knowledge()
        row = next(r for r in perspectives(data) if r['id'] == 'kitchen_mishap')
        for q in ('完了，我把松饼煎糊了。', '我居然把第一张松饼给翻到地上了。', '我不小心把煎蛋弄掉地上了。'):
            self.assertIn(row['reaction'], messages_for([dict(role='user', content=q)], {})[-1]['content'], q)
        for q in ('我把朋友煎糊的松饼吃了。', '我把松饼给她，她煎糊了。', '我把松饼煎糊了怎么办？',
                  '不是我把煎蛋弄掉地上了。', '她说“我把松饼煎糊了”。', '要是我把松饼煎糊了呢'):
            self.assertNotEqual(match_perspective(data, q), row, q)
        for q in ('我把松饼煎糊了，你为什么喜欢松饼呀？', '你喜欢松饼和彩叶有关吗？'):
            self.assertIn('pancake_memory', {r['id'] for r in select_knowledge_entries({}, question=q)})
        self.assertIn('novel_movie_taste', {r['id'] for r in select_knowledge_entries(
            {}, question='今晚有两部片子，一部默片和一部公路片。你自己想看哪个？')})

    def test_switch_to_the_users_day_ends_the_previous_incident(self):
        for old, new in [('十年后的启动实验成功了吗？', '今天在实验室里洗杯子。'),
                         ('讲讲那时候遇到的海边的孩子。', '我也有个朋友病倒了。'),
                         ('你叫辉夜的时候', '后来我的小狗也有名字了。'),
                         ('你喜欢吃松饼吗？', '我今天第一次做松饼，翻面的时候掉到地上了。'),
                         ('你喜欢吃松饼吗？', '完了，我把松饼煎糊了。'),
                         ('你喜欢吃松饼吗？', '煎松饼的时候我居然把锅柄也裹上面糊了。'),
                         ('你喜欢吃松饼吗？', '我做松饼掉地上了，手也被烫到了。')]:
            h = [dict(role='user', content=old), dict(role='assistant', content='嗯。'), dict(role='user', content=new)]
            self.assertNotIn('【一直记得的人和事】', messages_for(h, {})[0]['content'])
            for question, context in [(new, old), ('她说了什么？', old + '\n' + new)]:
                rows = select_knowledge_entries({}, question=question, context=context)
                self.assertEqual({e['id'] for e in rows}, CHAT_BASE_IDS, new)
        rows = select_knowledge_entries({}, question='为什么人会失眠？', context='你以前就是辉夜吗？')
        self.assertEqual({e['id'] for e in rows}, CHAT_BASE_IDS)

    def test_missing_or_unclassified_library_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory, patch('app.ai_knowledge.sys._MEIPASS', directory, create=True):
            load_knowledge.cache_clear()
            self.assertIn('暂不可用', knowledge_text({}))
            path = Path(directory) / 'assets/ai/yachiyo_knowledge.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'checked_on': '2026-12-14', 'sources': {}, 'entries': [
                {'id': 'unclassified', 'title': '剧情', 'text': '不能泄漏的资料', 'kind': '剧情', 'sources': []}
            ]}), encoding='utf-8')
            load_knowledge.cache_clear()
            self.assertNotIn('不能泄漏的资料', knowledge_text({'spoilers': 'allow'}))


if __name__ == '__main__':
    unittest.main()
