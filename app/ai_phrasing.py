"""Small, conservative paraphrase lookup for author-written public perspectives only."""
import re

from app.ai_turn import VERBATIM, without_titles


_END = r'(?=$|[，,。！？!?；;、…~～呀呢吧啊哦了嘛啦呐哎\s])'
_START = r'(?:我|^|[，,。；;！!]\s*)'


# Each entry requires two different, complete topic phrases supplied by the
# author. Only the last expression interprets a chat turn. Never use a title,
# a note body, the author's research or the user's history as a vocabulary.
_RULES = (
    ('难以开口',
     r'(?:我)?(?:不知道|不知|没想好)(?:该|要)?(?:从哪(?:里|儿)?[说讲]起|从何[说讲]起|怎么开口)'
     r'|我(?:不太会[讲说]|[讲说]得(?:有点|很|特别)?乱|[讲说]不太清)',
     _START + r'(?:也|真|有点|还|突然|一下子|其实|都|实在){0,3}(?:不知道|不知|没想好|想不好)'
     r'(?:这件?事[儿情]?)?(?:到底|要|该|得|应该){0,2}(?:从(?:哪(?:里|儿)?|何处|何)[讲说]起?|[咋怎]么?开口)' + _END
     + r'|我(?:怕|可能|有点怕)(?:自己|我)?(?:没法|没能|不能|会)?[讲说](?:不清楚?|得(?:太|一团|有点)乱)' + _END),
    ('强忍眼泪',
     r'(?:我)?(?:差点儿?(?:就)?哭(?:出来|了)?|忍[着住](?:没|不)哭|憋着眼泪|眼泪憋回去|(?:假)?装作没哭|一开口就要哭)',
     _START + r'(?:刚才?|就|都|真的?|刚刚|也|当时){0,3}(?:差一?点(?:点|儿)?(?:就要?)?(?:哭了|掉[下眼]泪|哭出声|哭出来)|'
     r'(?:硬是|好不容易|赶紧|才)?把眼泪(?:给|又|硬)?(?:憋|忍|咽|收)了?回去)'
     r'|眼泪(?:都|快|就|已经|要){1,4}(?:出来|掉下来|流出来)了.{0,16}(?:没[人让]|忍|藏|憋|躲|装)'),
    ('日子重复',
     r'(?:我|最近|生活|日子)?(?:每一?天|天天)(?:过得)?(?:都)?(?:一模一?样|一样|在重复(?:昨天|同样的事))'
     r'|(?:日子|生活)(?:一成不变|像在循环)',
     r'(?:我|^|日子|生活)(?:最近|感觉|觉得|好像|总|一直|每天|天天|都|似乎|仿佛|像|在|是|过着){1,6}'
     r'(?:重复(?:着|过着|过)?同一天|同一天(?:一直|在|不断)?(?:循环|重复)|复制粘贴(?:的)?(?:同一天|昨天|一样))' + _END
     + r'|(?:日子|生活)(?:每天|天天|最近|好像|过得|都|又|像){1,4}(?:没(?:有)?(?:一点|什么)?变化|在?复制粘贴|在循环)' + _END),
    ('反复唱一首歌',
     r'你(?:会不会|会|不会)?唱(?:不?腻|烦|了[这那]么多遍)|你(?:老|一直)唱同一首|唱了(?:几千|八千)年',
     r'(?:你(?:自己|一直|老是|每次|天天|反复|总是|都|已经|光|又|把){0,4}(?:这首歌?|同一首歌?|…)?'
     r'唱(?:…|这首歌?|同一首歌?|都|也|已经|唱|了){0,5}(?:[这那]么久|这么多年|那么多年|好多年|'
     r'[这那]么多(?:回|次|遍)|[0-9一二三四五六七八九十百千几多少]+[遍年次回]|同一首歌?)'
     r'|你(?:每次|一直|天天|总是|老是|反复)都?唱(?:这首歌?|…))'
     r'.{0,16}(?:唱烦|唱厌|厌倦|唱到腻|会腻|不腻|唱得烦|还想唱)'),
    ('想听她的往事',
     r'(?:你以前(?:的趣事|有什么好玩|遇到过)|你自己的故事|你经历过的趣事|[讲说][点说]你的往事|听你讲故事'
     r'|那八千年你|八千年(?:里有|都))',
     r'(?:你(?:在|的)?(?:那|过去的)?(?:八千年|以前|过去|从前)|(?:那|过去的)?八千年(?:里|中|间)?[，,]?你)'
     r'.{0,9}(?:什么|哪|有没有|有没|有过|最).{0,8}(?:难忘|忘不掉|好玩|有趣|印象深|记忆最深|趣事)'
     r'|(?:想听|能讲讲|跟我讲讲|给我说说)你(?:自己)?(?:过去|以前|从前|小时候)(?:的|发生的)(?:往事|故事|趣事|事)' + _END),
    ('自己造词',
     r'我(?:自己|刚|新)?(?:编|造|发明)(?:了|的)?(?:一?个)?词|(?:这个词是)?我(?:自己)?(?:编|造|发明)的(?:词)?',
     r'我(?:又|自己|刚刚?|今天|突然|给自己|临时|随口){0,3}(?:生造|编|造|发明|想出)(?:了|出来)?(?:一?个)?新词'
     r'|我(?:刚|刚才|又|自己)?给(?:这|那)种(?:困|感觉|心情|情绪|状态|现象|开心|快乐|难过)'
     r'(?:也|又)?(?:起|取|想)了?(?:一?个)?(?:新)?(?:名字|名儿|词)'),
)

_MATCHERS = tuple((title, re.compile(terms), re.compile(utterance)) for title, terms, utterance in _RULES)
# A hint about the speaker's mood should not be inferred from other people's
# words, factual questions, hypotheticals, editing requests or rejected topics.
_UNCERTAIN = re.compile(
    r'[“”‘’「」『』"\x60]|比如|例如|假设|假如|要是|如果|举例|怎么回|如何回|这句话|什么意思|语法|'
    r'朋友|同学|同事|室友|家人|妹妹|姐姐|哥哥|弟弟|别人|[他她它]|有人说|听说|'
    r'并没|并不|并非|(?<!是)不是|没有说|没说|(?<!想)不想|别再|别提|别说|(?<!要)不要|不用|别聊|'
    r'帮我|替我|帮忙|这几个字|拼音|查一?[查下]|联网|搜索|作者|作词|作曲|译成|英语|日语|'
    r'角色|剧情|台词|原文|小说|编剧|出处|电影[里中]|游戏[里中]|剧[里中]|梦[里中]|'
    r'笑哭|笑得|笑到|辣得|洋葱|眼药|过敏|哈欠|犯困|眼睛疼|我听|听腻|听烦|我唱')


def related_situations(words):
    """Only an unambiguous set of author-supplied phrases enables a paraphrase."""
    words = set(words)
    if len(words) < 2:
        return ()
    return tuple(title for title, terms, _ in _MATCHERS if sum(bool(terms.fullmatch(w)) for w in words) >= 2)


def similar_perspective(notes, subject):
    """At most one inference. A tie, two situations or an unclear speaker means no extra note."""
    if not 4 <= len(subject) <= 128 or any(w in subject for w in VERBATIM):
        return None
    plain = without_titles(subject)
    if '《' in plain or '》' in plain or _UNCERTAIN.search(plain):
        return None
    matches = [title for title, _, pattern in _MATCHERS if pattern.search(plain)]
    if len(matches) != 1:
        return None
    if matches[0] == '日子重复' and re.search(r'[？?]|你(?:的)?(?:日子|生活)', plain):
        return None
    candidates = [note for note in notes if note.kind == 'persona' and matches[0] in related_situations(note.keywords())]
    return candidates[0] if len(candidates) == 1 else None
