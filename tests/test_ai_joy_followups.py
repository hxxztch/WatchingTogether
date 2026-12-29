"""Listen to her last visible reaction before resolving a short follow-up."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import DONE, HEARD, MOOD, MY_WHY, NEWS, SAVE
from test_ai_news_details import TICKET


CAUGHT = ('那你呢？', '我也跟着开心起来啦。')
FINISHED = ('那你呢？', '我替你高兴，报告写完啦！')
RELIEF = ('你为什么替我高兴？', '听你说终于写完了，我都松了口气。')
MORE = '除了替我高兴呢？'
SO_SOON = '我还没说是什么事，你就高兴啦？'
WHICH = '是我开心还是你开心？'


class PickingUpHerReaction(Exchange):
    def test_only_respond_to_her_own_visible_joy(self):
        for reply in (HEARD, CAUGHT, ('那你呢？', '我也跟着你开心呀！'), ('那你呢？', '我也跟着笑了。')):
            for q in (SO_SOON, '我还没告诉你就开心啦？', '就因为我开心？', '你跟着开心什么呀？'):
                self.assertIn('跟着', self.cue(q, MOOD, reply))
                self.assertNotIn('什么好事', self.packet[-1]['content'])
                self.short()
            for q in (WHICH, '你和我都开心吗？', '咱俩都高兴吗？'):
                self.assertIn('我们俩', self.cue(q, MOOD, reply))
                self.short()
            self.assertIn('他亲口说', self.cue('那我呢？', MOOD, reply))
            self.assertIn('还没说原因', self.cue(MY_WHY, MOOD, reply, SO_SOON))
        for reply in ('你也高兴吗？', '我也高兴吗？', '我也不高兴。', '我说的是她很开心。', '她也跟着笑了。', '我也跟着笑了才怪。'):
            for q in (WHICH, SO_SOON, '那我呢？'):
                cue = self.cue(q, MOOD, ('那你呢？', reply))
                self.assertNotIn('我们俩', cue)
                self.assertNotIn('跟着', cue)
                self.assertNotIn('他亲口说', cue)
        self.assertNotIn('我们俩', self.cue(WHICH, NEWS, CAUGHT))
        self.assertNotIn('我们俩', self.cue(WHICH, MOOD, CAUGHT, flag=(1, 'local_reference')))
        self.assertNotIn('我们俩', self.cue(WHICH, MOOD, CAUGHT, '我现在不开心了。'))
        self.assertNotIn('跟着', self.cue(SO_SOON, MOOD, DONE, FINISHED))

    def test_more_than_an_echo_with_no_claim_of_having_done_the_work(self):
        for q in (MORE, '你就只会替我高兴呀？', '你就没有自己的感受吗？', '我是问你自己。'):
            for reply in (FINISHED, ('你呢？', '我替你开心，报告终于写完了。'), HEARD):
                cue = self.cue(q, MOOD, DONE, reply)
                self.assertIn('击掌', cue)
                self.assertNotIn('我也写完', self.packet[-1]['content'])
                self.short()
        self.assertNotIn('击掌', self.cue(MORE, MOOD, SAVE))
        self.assertNotIn('击掌', self.cue(MORE, MOOD, DONE, ('你呢？', '我写完了。')))
        self.assertNotIn('击掌', self.cue(MORE, MOOD, DONE, ('你呢？', '你写完报告了吗？')))
        self.assertNotIn('击掌', self.cue(MORE, MOOD, DONE, FINISHED, '不是报告，是作业。'))
        self.assertNotIn('击掌', self.cue(MORE, NEWS, TICKET, FINISHED))
        self.assertNotIn('击掌', self.cue(MORE, MOOD, DONE, FINISHED, gaps=(2,)))
        self.assertIn('还没说原因', self.cue('那我为什么开心？', MOOD, CAUGHT, '那我呢？'))

    def test_she_can_explain_her_own_relief_without_inventing_his(self):
        for reply in (RELIEF, ('你怎么这么开心？', '听你说终于写完了，我都松了口气！')):
            for q in ('你刚才为什么松了口气？', '为什么松了一口气？', '为什么？'):
                self.assertIn('听到他', self.cue(q, MOOD, DONE, FINISHED, reply))
                self.assertNotIn('累', self.packet[-1]['content'])
                self.short()
            for q in ('谁松了口气？', '是你松了口气吗？'):
                self.assertIn('是我', self.cue(q, MOOD, DONE, reply))
                self.short()
            self.assertIn('没说', self.cue('我说过我松了一口气吗？', MOOD, DONE, reply))
            self.assertIn('终于写完了那份报告', self._reason_after(reply))
        for reply in ('听你说终于背完了，我都松了口气。', '我很累。', '你写完了，松了口气吧？', '我没有松一口气。'):
            self.assertNotIn('是我', self.cue('谁松了口气？', MOOD, DONE, ('你为什么开心？', reply)))
        self.assertNotIn('听到他', self.cue('为什么？', MOOD, DONE, RELIEF, gaps=(2,)))

    def _reason_after(self, reply):
        self.cue(MY_WHY, MOOD, DONE, FINISHED, reply, '谁松了口气？')
        return self.data().values()

    def test_her_interest_has_a_limit(self):
        for q in ('那你知道是什么事吗？', '你知道发生了什么吗？', '我告诉过你为什么吗？'):
            self.assertIn('还没说原因', self.cue(q, MOOD, CAUGHT))
            self.short()
            self.assertNotIn('还没说原因', self.cue(q, MOOD, DONE, CAUGHT))
            self.assertNotIn('还没说原因', self.cue(q, MOOD, CAUGHT, '先聊点别的。'))
