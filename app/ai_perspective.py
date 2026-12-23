"""Match a small public collection of situations. Never index the user's words."""
import re

from app.ai_decisions import divided
from app.ai_story import names_remember
from app.ai_taste import REMEMBER_NAMES
from app.ai_turn import QUOTED_SPEECH, another_speaker, titles, without_titles


ASK_VIEW = re.compile(
    r'(?:那|所以|但是|不过)?[，, ]*(?:你(?:自己)?呢|(?:换成?|要是|如果是|轮到)你(?:自己)?呢|你怎么看|你觉得呢|'
    r'你怎么想|你会吗|你也会(?:这样|这么做)?吗|你也是吗|你会怎么选|你会留着吗|你会重录吗|你舍得删吗)'
    r'[呀呢嘛啊。？！!?~～\s]*')
_SEPARATE = re.compile(
    r'另(?:外|一)|说起来|换个|换首|不聊|不说了|不提|算了|对了|我改主意|不对|我说的是|你记错|你猜错|我没说|'
    r'我不是说|不是我|其实不是|是说别人|开玩笑|假如|假设|要是|如果|打个比方|比如|举例|翻译|转述|'
    r'你觉得|你会不会|你以前|你自己的|给我讲|怎么回|怎么答|帮我|怎么办|怎么做|给点建议|别劝|'
    r'搜索|联网|查一下|资料|出处|记住|忘掉|别记|保密|台词|^你还记得|^你记不记得')
_SINGER = re.compile(r'你的歌|你那首|你唱|你副歌|你的副歌|你的声音|你在歌里|你换气|你那声')
_LISTENING = re.compile(r'好听|喜欢|爱听|难听|讨厌|不爱|听腻|循环|听完|听到|听见|我听|我在听')
_OTHER_RECORDING = re.compile(r'我(?:自己|刚|刚才|也|在|还|最近){0,3}(?:录|翻唱|唱了|唱的)|我的歌|我那首|他唱|她唱|别人唱')
# Only allow light connective language before the detail. A new object or
# event ("体检报告快出来了，有点紧张") takes precedence over an earlier stage.
_BRIDGE = re.compile(
    r'[，,、 …~～！!]|[哈啊哎呀诶唉]+|可是|但是|不过|然而|然后|所以|因为|结果|居然|竟然|原来|没想到|其实|真的|确实|最后|刚刚?|'
    r'后来|现在|马上|眼看|突然|终于|才发现|发现|明明|一直|已经|开始|还是|有点|有些|有一点|特别|好像|'
    r'简直|反而|一下子|差点|有个人|有人|还好|好不容易|没忍住|一不小心|不小心|忍不住|'
    r'好长的|好长一篇|长长的|一条|一个|一篇|一小段|一段|一点|那样|这样|这回|这次|连皮|'
    r'跟我|给我|让我|写了|为了|特意|就是|还没|我们|他们|她们|[我他她它就都也才又还总已挺太很更好有是真可快只差刚在再想得把先一怕说会让]')
_LEAD_IN = {
    'rough_take': re.compile(r'听回放|听了一遍|自己|中间|有个地方|这一遍|唱完|一个音|要不要'),
    'heard_detail': re.compile(r'一句的?|一段的?|一个音的?'),
    'stage_fright': re.compile(r'越想越|到时(?:候)?|上去|走上去'),
    'kitchen_mishap': re.compile(r'第[一二三四五六七八九十两\d]+[张块个锅]'),
    'maker': re.compile(r'打算|准备'),
    'changed_self': re.compile(r'不知道|会不会|有点担心'),
}
_NEW_CONTEXT = re.compile(
    r'诊断|体检|医生|看病|就医|医院|护士|手术|检查报告|出事故|出事了|救护|车祸|损失|转账|诈骗|被骗|'
    r'不想(?:再)?(?:说|提|看|聊|听)|不是要|不是说|没打算|我说过|你刚才|另一个|别人[说唱写]|'
    r'别人的|房间号|邀请码|验证码|账号|密码|短信')


# A first-person pronoun alone doesn't establish who did something. In
# particular, “原来是我朋友” has almost the same surface form as “原来是我”.
_OWN_DOING = re.compile(r'(?:是|竟然|居然|原来)(?:以前的|那时的|当年的)?我(?:自己)?(?=$|[啊呀啦哎诶哦。！？，、…,.!?\s])'
                         r'|我自己(?!被|也|还|却)[\u4e00-\u9fff]{1,6}的|我(?:写|干|弄|挖|做|改|加|放|删|设|搞|留|藏|发)的')
_SOMEONE_ELSE = re.compile(
    r'^(?:(?:昨天|刚才|今天|结果|原来|明天|今晚|周末|上周|下周|我看到|我看见|我听说|听说|我听到)[，, ]*){0,2}'
    r'(?:[他她]们?|(?:我(?:的)?)?(?:朋友|同学|同事|同桌|室友|闺蜜|妹妹?|哥哥?|姐姐?|弟弟?|妈妈?|爸爸?|队友))')
_MORE_TIME = re.compile(r'(?:聊|陪|想听|不想挂|舍不得|多说|再说|[多再]待|待在一起|一起走|多看[他她你])')
_I_COOKED = re.compile(r'我(?:刚刚?|今天|昨天|早上|刚才|自己|亲手|第一次|试着|学|在|正|又|也|居然|不小心){0,5}'
                       r'(?:(?:做|烤|煎|翻面|下厨)|(?P<object>把(?:[我这那第最一二三两后个张块份盘锅]{1,6})?))')
_MY_ACCIDENT = re.compile(r'(?:又|刚刚?|居然|竟然|还是|[，, ]){0,3}(?:被|让|叫)我'
                           r'(?:自己|一不小心|不小心|直接|给|又|一下子){0,3}(?:弄|摔|翻|烤|煎)')


def _wording(text):
    """Fold common spoken variants for matching only. Never rewrite the chat or evidence."""
    if '录' in text:
        text = re.sub(r'录(?:完了?|好了?|了)?一?首(?:我?自己(?:写)?的|原创的?|新|翻唱的)歌', '录了首歌', text)
    return re.sub(r'手(?:就|都|已经|开始|一直){1,4}抖', '手抖', text.replace('唱破了', '破音了'))


def _shared_by_speaker(key, question, setting):
    if key in ('rough_take', 'close_game', 'stage_fright', 'last_minutes', 'maker', 'first_response',
               'picked_first', 'song_in_day', 'tiny_craft', 'own_time'):
        actor = _SOMEONE_ELSE.match(question)
        if actor and not re.match(r'(?:和|跟|陪|带着?)我', question[actor.end():]):
            return False
    if key == 'close_game' and re.search(
            r'(?:你|小八|八千代)(?:(?:刚才)?[这那上下]一?[把场局盘轮]|刚才|已经|又|可|都|才|快|差点|差一分|就){0,4}'
            r'(?:输了|赢了|输定|想赢|打赢|反超|险胜|输得|赢不了)', question):
        # A result attributed to Yachiyo doesn't describe the listener's game.
        return False
    if key == 'tiny_craft':
        return bool(re.search(r'我(?:自己|为了|昨天|今天|刚才|又|花了|把|做|调|剪|改|磨|画|重|连|就|在|光|给|为)', question)
                    and not any(s in question for s in ('别人', '如果', '假如', '朋友', '同事', '帮我', '？', '?')))
    if key == 'free_choice':
        return divided(question)
    if key == 'own_time':
        return '你' in question and not re.search(r'他会|她会|朋友|我自己|我会|怎么回|假装|翻译', question)
    if key == 'song_in_day':
        return not (_OTHER_RECORDING.search(question) or re.search(
            r'别人|翻唱|朋友|打算|我想|假如|如果|要是|帮我|我没|我不|我会|[？?]', question))
    if key == 'rough_take':
        # A breath someone liked hearing is not a request to decide which
        # take they should keep, let alone proof of how we recorded a song.
        if '录音笔' in question:
            return False
        return not (_SINGER.search(question) or _LISTENING.search(question)) or bool(
            re.search(r'重录|修音|剪掉|重唱|删掉|我录|我唱|我的小样|我自己录', question))
    if key == 'heard_detail':
        return not _OTHER_RECORDING.search(question) and '不是说' not in question
    if key == 'first_response':
        return not _NEW_CONTEXT.search(question)
    if key not in ('own_blunder', 'linger', 'kitchen_mishap'):
        return True
    if _SOMEONE_ELSE.match(question) or any(w in question for w in ('“', '「', '"', '怎么回', '如果我', '假如我')):
        return False
    if key == 'kitchen_mishap':
        if re.search(r'没(?:有)?(?:煎|烤)?糊|(?:照片|拍|画面|图片|模|镜头).{0,8}糊了', question):
            return False
        if any(w in question for w in (
                '《', '？', '?', '怎样', '怎么', '建议', '为什么', '原因', '翻译', '不是我', '要是', '假如', '如果',
                '不是被我', '不是让我', '没被我', '没让我', '并非我', '并非被我')):
            return False
        cook = _I_COOKED.search(question)
        if not cook:
            # In a passive construction require the food, speaker and verb
            # together. “被我朋友” is a different cook.
            return any(_MY_ACCIDENT.match(question.partition(food)[2]) for food in setting)
        if cook.group('object'):
            # In 把 constructions check the object and action together. Another
            # cook's accident in “我把朋友煎糊的松饼吃了” doesn't belong to me.
            rest = question[cook.end():]
            return any(rest.startswith(food) and re.match(r'(?:也|给|又|都|直接){0,2}[煎烤翻摔弄]', rest[len(food):])
                       for food in setting)
        return True
    if key == 'own_blunder':
        return bool(_OWN_DOING.search(question)) and not any(w in question for w in (
            '笑不出来', '没开玩笑', '闯祸', '搞砸', '难过', '被骗', '自责', '后悔', '不是我', '并非我', '不怪我'))
    return bool(_MORE_TIME.search(question)) and not any(w in question for w in (
        '不得不', '不是为了', '不想多聊', '不想再聊', '不想和', '不想跟', '不想听', '并不想', '并不是想', '不想再待', '躲开', '为难'))


def perspectives(data):
    """An optional interpretation must reference existing story material."""
    rows = data.get('perspectives')
    if not isinstance(rows, list):
        return []
    known = {e['id'] for e in data['entries'] if e.get('scope') != 'production'}
    return [row for row in rows if isinstance(row, dict)
            and all(isinstance(row.get(k), str) and row[k].strip()
                    for k in ('id', 'title', 'outlook', 'setting', 'detail'))
            and isinstance(row.get('exclude', ''), str)
            and isinstance(row.get('continuation', ''), str)
            and isinstance(row.get('reaction', ''), str)
            and isinstance(row.get('basis'), list) and row['basis']
            and all(isinstance(key, str) and key in known for key in row['basis'])]


_SONG_USE = re.compile(
    r'^(?:今天|这几天|最近|昨天|后来|然后|结果|现在|[，, ]){0,4}'
    r'(?:(?:要说)?(?P<front>[这那]首?歌)[，, ]*)?'
    r'(?:(?P<other>(?:我的?|我家)?(?:朋友|室友|同学|同事|妹妹|哥哥|姐姐|弟弟)|[他她])|我)'
    r'(?:自己|今天|最近|还|竟然|又|刚刚?|昨天|也|都|每天){0,4}'
    r'(?:(?:把|拿|用)?(?P<song>(?:你唱的|你的)?…|你(?:唱的|的|那首)歌|[这那]首?歌|它))?'
    r'(?:的?(?:前奏|副歌|最后一句|开头))?'
    r'(?:(?:拿来|拿去|用来|当[作成]?|[剪做换设弄改]成|设置?[成为]|用[作来])'
    r'(?:了|当)?(?:手机|起床|来电|上课|下课)?(?:铃声?|彩铃|闹钟|闹铃|提示音|计时器|伴奏|背景音)'
    r'|(?:拿来|用来)[\u4e00-\u9fff]{1,10}(?:计时|正好|刚好|正合适))')
_ANOTHER_SONG = re.compile(r'翻唱|另一首|别的歌|换首|换一首|不是|别提|不聊|不说|不听|猜|假如|如果|比如')


def song_user(question, adjacent):
    """Who used her music? Only a preceding, contiguous listener remark can identify 'it'."""
    if (not 5 <= len(question) <= 160 or QUOTED_SPEECH.search(question) or another_speaker(question)
            or titles(question) - REMEMBER_NAMES or _ANOTHER_SONG.search(question)
            or _SEPARATE.search(question) or _NEW_CONTEXT.search(question) or _OTHER_RECORDING.search(question)
            or re.search(r'谁|哪|怎么|为什么|想问|想知道|请问|讲讲|故事|写的|故意|录音|记得|吗|[？?]', question)):
        return ''
    match = _SONG_USE.match(without_titles(question.strip()))
    if not match or bool(match['front']) == bool(match['song']):
        return ''
    song = match['front'] or match['song']
    if '…' in song:
        if not names_remember(question):
            return ''
    elif not song.startswith('你'):
        last = adjacent[-1] if adjacent else ''
        if (not last or '没听' in last or _ANOTHER_SONG.search(last) or QUOTED_SPEECH.search(last) or another_speaker(last)
                or titles(last) - REMEMBER_NAMES or _OTHER_RECORDING.search(last)
                or not (names_remember(last) or re.search(r'你(?:的|唱的)(?:那首|这首)?歌|你那首歌', last))):
            return ''
    return 'other' if match['other'] else 'listener'


def match_perspective(data, question):
    """Require independent evidence of both a situation and a detail that matters."""
    if not 4 <= len(question) <= 160:
        return None
    if another_speaker(question):
        return None
    original = QUOTED_SPEECH.sub('…', question)
    question = _wording(without_titles(original))
    match = None
    for row in perspectives(data):
        if any(term in question for term in row.get('exclude', '').split()):
            continue
        setting = [term for term in row['setting'].split() if term in question]
        detail = [term for term in row['detail'].split() if term in question]
        # One term containing the other is insufficient evidence. Two different
        # plausible readings are better left to the conversation itself.
        if not any(a not in b and b not in a for a in setting for b in detail):
            continue
        if row['id'] == 'song_in_day':
            named = titles(original)
            if named - REMEMBER_NAMES or not (names_remember(original) or _SINGER.search(question)):
                continue
        if not _shared_by_speaker(row['id'], question, setting):
            continue
        if match:
            return None
        match = row
    return match


def _connected(row, first, last):
    """Each message needs distinct evidence, including a specific continuation, not just a pronoun."""
    marks = [last.index(w) for w in row.get('continuation', '').split() if w in last]
    if not marks:
        return False
    before = last[:min(marks)]
    pos = 0
    extra = _LEAD_IN.get(row['id'])
    while pos < len(before):
        match = (extra and extra.match(before, pos)) or _BRIDGE.match(before, pos)
        if not match:
            return False
        pos = match.end()
    if row['id'] == 'maker' and '自己做' in last and not re.search(
            r'自己做(?:的|了|出来|一下|一次|一遍)?[了啊呢呀。！! ]*$', last):
        return False
    if row['id'] == 'heard_detail' and not re.search(
            r'副歌|换气|颤音|尾音|气声|这首歌|那首歌|[这那](?:一?[句段声])(?:我|的|真|太|也|特|最|好|很|有|[，, ])', last):
        return False
    if row['id'] == 'own_ending' and '幸福' in last and not re.search(r'她|他|结局|从此|主角', last):
        return False
    if row['id'] == 'remembered_together' and not re.search(r'年|同学|同桌|朋友|小时候|从前|很久', first):
        return False
    if row['id'] == 'unlikely_friends' and re.search(r'不是|没成|不再|没有|不想', last):
        return False
    if row['id'] == 'playing_along' and '你' in first:
        return False
    if row['id'] == 'receive_thanks':
        # Struggling to say something can precede the actual thanks.
        first, last = last, first
    a = [w for w in row['setting'].split() if w in first]
    b = [w for w in row['detail'].split() if w in last]
    return any(x not in y and y not in x for x in a for y in b)


def adjacent_perspective(data, first, last):
    """A detail in the very next user message can complete an unfinished situation."""
    if not (2 <= len(first) <= 100 and 2 <= len(last) <= 80 and len(first) + len(last) < 160):
        return None
    if ('《' in last or any(c in first for c in '？?') or another_speaker(first) or another_speaker(last)
            or any(w in last for w in ('同事', '同学', '我朋友', '我的朋友', '我家', '我妈', '我爸', '室友'))):
        return None
    first, last = _wording(without_titles(first)), _wording(last)
    joined = first + ' ' + last
    if _SEPARATE.search(joined) or _NEW_CONTEXT.search(joined) or any(c in joined for c in '“「『"‘'):
        return None
    if (_SOMEONE_ELSE.match(last) and not re.match(r'[他她]会不会(?:认不出|不认识)我', last)
            and not last.startswith(('他俩', '她俩', '他们', '她们', '他居然', '她居然',
                                     '他还', '她还', '他竟然', '她竟然', '他让我', '她让我'))):
        return None
    row = match_perspective(data, joined)
    if not row or not _connected(row, first, last):
        return None
    if row['id'] == 'rough_take' and (_SINGER.search(first) or _LISTENING.search(first)):
        return None
    if row['id'] == 'kitchen_mishap' and (not _I_COOKED.search(first) or any(w in last for w in '他她')):
        return None
    # No rerun of an already complete reaction. The next message can be a
    # scene of its own or an explicit invitation to give an opinion.
    if match_perspective(data, first):
        return None
    return row


def conversation_perspective(data, question, recent=()):
    """The returned text is only for local checks, never inserted into the system prompt."""
    text = question.strip()
    indirect = bool(recent and ASK_VIEW.fullmatch(text))
    if indirect:
        text = recent[-1].strip()
        recent = recent[:-1]
    row = match_perspective(data, text)
    if not row and not indirect and song_user(text, recent) == 'listener':
        row = next((p for p in perspectives(data) if p['id'] == 'song_in_day'
                    and not any(word in text for word in p.get('exclude', '').split())), None)
    if not row and recent:
        first = recent[-1].strip()
        row = adjacent_perspective(data, first, text)
        if row:
            text = first + ' ' + text
    if indirect and row and row['id'] != 'rough_take' and re.search(r'重录|留着|舍得删', question):
        return None, text, indirect
    return row, text, indirect
