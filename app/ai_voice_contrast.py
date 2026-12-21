"""Local descriptions of speaking choices. Never treat either writer as a teacher."""
from dataclasses import dataclass
import re

from app.ai_habit_context import SCOPES
from app.ai_reply import _sentences, _whole_reply, delivery_batches, spoken_text
from app.ai_review_patterns import FEATURES, reply_clues
from app.ai_tuning import habit_states
from app.ai_turn import active_request, length_request, opening_key
from app.ai_voice import (HABIT_LABELS, invites_question, requests_question_list, separate_turn_habit,
                          split_key)


# A link is only a place to look in the tuning window. It has no direction,
# strength, newly learned instruction, source identifier, or saved vote.
_FEATURES = {
    'long': (FEATURES['long'], 'brief'),
    'several': (FEATURES['several'], 'brief'),
    'question_run': (FEATURES['question_run'], 'one_question'),
    'handoff': ('把话题交回听众', 'direct'),
    'approval': ('重答后征求评价', 'no_questions'),
    'credits': ('主动提制作信息', 'no_credits'),
    'gesture': ('夹有动作旁白', 'natural'),
    'pairing': ('用短句安排分工', 'natural'),
    'thanks': ('开头道谢', 'direct'),
    'debut': ('先介绍出道曲', 'direct'),
    'question': ('问句收尾', 'no_questions'),
    'invited': ('应邀提问', None),
}
_THANKS = re.compile(r'^(?:很|好|非常|真的|真是|太)?(?:谢谢|感谢)(?:你|您|喜欢|[，,。！!呀啊哦～~ ])')


@dataclass(frozen=True)
class VoiceShape:
    length: int
    sentences: int
    features: tuple
    whole: bool

    def description(self):
        info = f'{self.length} 字'
        if self.whole:
            return info + ' · 整段保留'
        return ' · '.join([info, f'约 {self.sentences} 句', *(_FEATURES[k][0] for k in self.features)])


def describe_voice(question, text, *, retry=False):
    text = text.strip()
    if _whole_reply(text, question):
        return VoiceShape(len(text), 0, (), True)
    features = list(reply_clues(question, text, retry=retry))
    if _THANKS.match(text):
        features.append('thanks')
    if opening_key(text) == '介绍出道曲':
        features.append('debut')
    if text.endswith(('?', '？')):
        _, current = separate_turn_habit(active_request(question))
        features.append('invited' if invites_question(current) or requests_question_list(current) else 'question')
    return VoiceShape(len(text), len(_sentences(text, minimum=1)), tuple(features), False)


def contrast_habits(left, right):
    """Both sides are interchangeable. The author decides which difference matters."""
    if left.whole or right.whole:
        return ()
    changed = set(left.features).symmetric_difference(right.features)
    keys = [habit for clue, (_, habit) in _FEATURES.items() if habit and clue in changed]
    if left.sentences != right.sentences:
        keys.append('brief')
    return tuple(dict.fromkeys(keys))


def playback_groups(question, text, mode, *, retry=False):
    """A group is one click. Beats within it appear automatically, as in the chat."""
    if mode == 'original':
        return ((text,),)
    if mode not in ('ordinary', 'sentence', 'expanded'):
        raise ValueError('请选择试读方式。')
    spoken = spoken_text(text, question)
    batches = delivery_batches(spoken, question, one_sentence=mode == 'sentence' or length_request(question) == 'brief',
                            more_room=mode == 'expanded', retry=retry)
    return tuple(tuple(batch) for batch in batches)


def playback(question, text, mode, *, retry=False):
    """Preview delivery of existing words; never rewrite the stored text or contact a model."""
    return tuple(''.join(batch) for batch in playback_groups(question, text, mode, retry=retry))


# Fresh, public, self-contained prompts, independent of author materials or feedback.
_PRACTICE = {
    '': ('明明说好早点睡，我又在窗边站了半个小时。', '刚才我路过一家店，店主养的猫正在收银台上打盹。'),
    'film': ('有一部电影我每年都看一遍，还是会在同一个地方笑。', '如果今晚只看一部电影，你会选喜剧还是悬疑片？'),
    'music': ('我喜欢一首歌喜欢到把前奏设成了闹钟。', '你自己写歌的时候，一般先有歌词还是先有曲子？'),
    'food': ('我今天做的松饼只有边上是脆的。', '半夜突然想吃甜点，你会挑什么？'),
    'game': ('我连输了三局游戏，最后一局倒是特别开心。', '打游戏的时候，你最怕碰到什么样的队友？'),
    'story': ('你刚到地球的时候，最先喜欢上了什么？', '你以前和彩叶在一起时也会吵架吗？'),
    'vent': ('我今天有点难过，跟谁都不太想说话。', '忙了一整天还被说没做什么，挺委屈的。'),
}

# A topic alone doesn't always activate a habit. Keep the general examples
# as controls. These ask for an opinion, mention a work or leave the past open.
_SPECIFIC = {
    'game/own_opinion': '打游戏时，你自己最怕遇到什么样的队友？',
    'story/own_opinion': '你刚到地球的时候，你觉得什么最有意思？',
    'vent/own_opinion': '忙了一整天还被说没做什么，挺委屈的。你觉得这事公平吗？',
    'story/present': '说起你的身世，我倒是想起了一个朋友。',
    'food/no_credits': '我照着《小森林》里的做法烤了个蛋糕。',
    'game/no_credits': '《星灯》这款游戏，我最喜欢的其实是开场那段。',
    'vent/no_credits': '《雨停以前》的结尾让我好难过，到现在都没缓过来。',
}


def practice_questions(current, candidate, *, exclude=()):
    """Exercise each changed setting on a fresh subject, plus unrelated controls."""
    before, after = habit_states(current), habit_states(candidate)
    changed = {k for k in HABIT_LABELS if before.get(k) != after.get(k)}
    scopes = {split_key(k)[0] for k in changed}
    if not scopes:
        return ()

    def signature(q):
        return re.sub(r'[\W_]', '', q.casefold())

    held = {signature(q) for q in exclude}
    prompts = []
    for scope in ('', *SCOPES):
        choices = [q for q in _PRACTICE[scope] if signature(q) not in held]
        prompts.extend(choices if scope in scopes or '' in scopes else choices[:1])
        prompts.extend(q for key, q in _SPECIFIC.items() if key in changed and split_key(key)[0] == scope
                       and signature(q) not in held)
    return tuple(prompts)
