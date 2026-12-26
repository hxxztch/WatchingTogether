"""Local social context. Use the speaker's words, never infer a relationship or save a mood."""
from dataclasses import dataclass
import re
import unicodedata

from app.ai_address import address_turn
from app.ai_calls import LOCAL_ADDRESS
from app.ai_decisions import choice_turn
from app.ai_knowledge import ACTUAL_MEAL, plaza_shape
from app.ai_plans import offers_another_day, plan_interaction, proposed_clock, single_screening
from app.ai_reunions import reunion
from app.ai_song_listening import listening_turn
from app.ai_taste import takes_back_taste, taste_reservation
from app.ai_viewers import viewer_turn
from app.ai_song_request import her_song, singing_context, song_request
from app.ai_turn import (NICKNAME, QUOTED_SPEECH, STOP_NICKNAME, another_speaker, limited_names, nickname_choice,
                         quoted_translation, requests_verbatim, without_titles)


@dataclass(frozen=True)
class SocialTurn:
    scene: str
    character: str
    cue: str
    hide_address: bool = False
    omit_replies: bool = False


_INTRO = re.compile(
    r'(?:嘿|你好|嗨|喂|初次见面|我是新来的|第一次来)?[，,！!。 ]*(?:小八|八千代)?[，,！! ]*(?:请问一下|请问)?'
    r'(?:你(?:是(?:谁|哪位|什么人)|叫什么(?:名字)?|叫啥(?:名字)?)|'
    r'(?:你|请|麻烦|能不能|能|可以|先|来|做|给我|做个|来个|简单|做一下){0,6}(?:自我介绍(?:一下)?|介绍(?:一下|下)?你自己))'
    r'[呀啊哇呢呐嘛吗么哦啦吧~～…？?!！。 ]*')
_ALIAS = re.compile(r'(?:我的?(?:网名|昵称|ID|用户名|游戏名|名字)(?:叫|是)|我叫)(?P<name>[\w·\-]{2,24})', re.I)
_CHECK_ALIAS = re.compile(
    r'(?:(?:月见)?八千代|小八)?[, ]*(?:你(?:知不知道|知道|记得|还记得))?'
    r'(?:我的?(?:网名|昵称|名字)(?:是|叫)|我叫)(?:什么|啥|哪个|哪一个)(?:名字|名)?(?:来着)?[嘛吗么啊呀啦呢 ]*')
_OTHER_CALL = re.compile(r'我叫(?:了|你|他|她|它|大家|人家|朋友|同学|同事|家人|外卖|车|一辆|一份|不|个|一下|谁|司机|服务员|爸爸|妈妈|姐姐|哥哥|弟弟|妹妹)')
_GUESS_ALIAS = re.compile(r'我叫[\w·-]{1,15}?(?:还是|或者|或是)[\w·-]{1,15}')
_APPEAL = re.compile('^' + LOCAL_ADDRESS)
_RUNAWAY = re.compile(r'(?:我(?:叫|是)|我的?(?:网名|昵称|ID|名字)(?:叫|是))?'
                      r'[\w·]{2,16}在逃[\w·]{1,9}', re.I)
_WOUNDS = re.compile(r'侮辱|被骂|在骂|像骂|难听|不舒服|被冒犯|冒犯到|伤人|有点过分|不高兴|不太喜欢|不喜欢|讨厌')
_ADDRESS = re.compile(r'叫(?:我|人家)|喊我|称呼|外号|昵称|绰号|简称|这[样么][叫喊]|(?:^|你)叫(?![他她它车]|外卖|别人|同事|朋友)|叫.{1,14}(?:被侮辱|被冒犯)')
_TERMS = r'(?:老公|老婆(?!饼)|夫君|娘子|男朋友|女朋友|媳妇儿?|爱人|亲爱的|老公大人|老婆大人)'
_INTIMATE_TITLE = re.compile(_TERMS)
_CALL = re.compile(r'(?:那|以后|今后|从现在起|请|小八|八千代|你|可不可以|可以|能不能|能|想让你|就|要不|再|试着|直接|[，, ]){0,9}(?:我?想听你)?'
                   r'(?:叫|喊|称呼)(?:(?:我|人家)(?:[一1][声回下遍次个]|声)?|[一1]?声)[“「‘"]?' + _TERMS +
                   r'[”」’"]?(?:听听|给我听听?)?(?:好不好|可不可以|行不行|好|可以|行|呢|吗|嘛|呀|么|吧|呗|哦|哟|啊|啦|就好|就行|[一1][声次回遍下]|[，, ]){0,6}')
_ASK_AGAIN = re.compile(
    r'(?:那|真(?:的)?|就|还|到底|再|一次|不|还真|你|现在|也|这样|拜托|[，, ]){0,6}'
    r'(?:可以|行|行不行|能不能|可不可以|好不好|答应我|试试|好吗|'
    r'(?:[叫喊]我?)?这?一[声次回](?:行不行|好不好|就好)?|什么时候才?(?:可以|行|能[叫喊]我))'
    r'[呀啊呢吧嘛吗么啦 ]*')
_WISH = re.compile(r'(?:那|所以|到底|那你|你|要|是|还|想|希望|打算|觉得|能|让|我|该|应该|得|需要|怎么|怎样|[，, ]){1,12}'
                   r'(?:做(?:点|些|点儿)?(?:什么|啥)|做|努力|才行|干嘛|怎么办|做才行)[呢呀啊么嘛啦 ]*')
# A listener may take "maybe someday" as a condition to earn the name.
# Match the whole request, only inside the existing two-turn conversation.
_EARN_NAME = re.compile(
    r'(?:那|所以|我|要|该|还|得|需要|应该|到底|[, ]){0,5}'
    r'(?:怎么(?:样)?(?:做|努力)?|怎样(?:做|努力)?|做(?:什么|啥))[, ]*'
    r'(?:才行|你?才(?:肯|愿意|会|能|可以|能让你)(?:(?:这样|这么)?[叫喊]我)?)'
    r'[呢呀啊么嘛啦 ]*')
_CONTRACT = ('称呼也有远近。你会跟人闹，会自称小八，感情上却挺慢热，有点保守。'
             '恋人的叫法对你有分量。有人这么邀请，你可以害羞、逗他，仍然有权说不。'
             '他一再要求、设了昵称或以前答错过，都没有替你答应这层关系。')
_END = ' ，,。？?！!…~～'
_EXPLAIN = re.compile(r'什么意思|是什么意思|是什么梗|解释|科普|出处|出自|来源|翻译|举例|造句|改写|台词|怎么读|怎么回|帮我写|搜一下|查一下')
_NO_PLAY = re.compile(r'别(?:再)?(?:开玩笑|玩梗|笑|闹|逗)|说正经的|不要开玩笑|我认真的|不想聊')
_ASIDE = re.compile(r'我还以为你会|还以为你能|以为你还记得|你倒是挺忙|也没指望你|说了你也不|'
                    r'(?:算了|没事)[，,。 ]*(?:当我没说|你忙(?:你的)?|你玩得开心就好|你开心就好|反正|就这样吧)|'
                    r'你(?:就|都|居然|竟然)不(?:想|会|打算)?问我|我(?:可|又)?没说不想|这还用我明说')
_PRAISE = re.compile(r'(?:可真|还真|真(?:的?是)?|太|好)(?:有本事|会说话|会安慰|会聊天|棒|厉害|(?:是)?(?:个)?大?天才|贴心|谢谢[你您])')
_RELIEF = re.compile(r'(?:坏心情|烦恼|负担|压力|不开心|难过|紧张|委屈|担心|烦心事|火气|怨气|不安)'
                     r'(?:一下子?|都|全|已经|就|也|都快|给|完全){0,4}(?:没了|忘了|散了|消了|好多了|不见了)|'
                     r'不(?:再|那么|怎么)?(?:生气|难过|委屈|紧张|担心|难受|烦)了')
_WORSE = re.compile(r'没了|删了|气死|聊死|白干|全错|更(?:加)?(?:难过|难受|生气|烦|委屈|糟|想哭|伤心|紧张|焦虑)|'
                    r'弄丢|忘了|坏了|倒了|迟到|等了|剧透了')
_NEAR_MISS = re.compile(r'差一?点|险些|好在|还好|幸亏|多亏|要不是|如果|没有|没再|没把|不会|不至于|并没')
_THANKS = re.compile(r'(?:那|哎呀)?(?:我)?(?:可真|真(?:的?是)|可太|还真(?:是)?)(?:要)?谢谢[你您](?:了|啊|呀|哦|呢|啦|哈|咯|哎)*')
_WORDPLAY = (
    (re.compile(r'尊嘟假嘟|尊嘟吗|尊嘟嘛'), '把读音还原成“真的假的”。他多半是在惊讶或求确认，接上他在确认的事。'),
    (re.compile(r'栓[Qq]|芭比[Qq]|我真服了|谢邀[，, ]'), '表面像道谢也可能是在吐槽。看刚发生的事，倒霉时可别回不客气。'),
    (re.compile(r'蚌埠住了|绷不住了|笑不活了|笑亖|笑鼠|给我整不会了'), '夸张和同音字可能是在说憋不住笑，也可能是真受不了。先看是哪件事闹的。'),
    (re.compile(r'硬控(?:了)?我|把我硬控|被.{1,16}硬控|上头了|循环了.{1,6}遍'), '他可能在夸某个细节太抓人，注意把他吸引住的那一点。'),
    (re.compile(r'预制(?:回答|回复|聊天|安慰|话术)|听君一席话.{0,4}如听一席话|废话文学'),
     '听听他是不是嫌你刚才说了一堆空话。真是这样就换个具体的说法，别再概括一遍。'),
    (re.compile(r'你说得对.{0,5}下次还敢|已老实.{0,4}求放过|破防了|这波.{0,5}血赚|班味(?:儿)?(?:太|好|真|有点)?重'),
     '先看他是真困扰还是在自嘲。一起笑也要跟着他笑的那个点，别顺手嘲弄他。'),
    (re.compile(r'(?:买|吃|晒|收|拆|拼|出|抽)(?:了|的|到)?(?:一堆|一套|好多|新)?谷子|谷圈|痛包|吧唧'),
     '在角色周边、徽章、收藏的语境里，“谷子”可能指周边。若在说庄稼、食物或小鸟就按本义。'),
    (re.compile(r'你是懂.{1,8}的|好好好[，, ]|真有你的|真是谢谢你啊|我可太.{1,6}了'),
     '同一句话可能是赞赏也可能是反讽。看看刚才的结果对他到底是好是坏，听不准就别自作多情。'),
    (re.compile(r'谐音梗|谐音哏|尊嘟|蒜了|芜湖起飞|[梨栗柿虾蟹鱼喵鸭]想|鸭梨山大|蟹蟹|虾仁猪心|有点东西[啊呀]'),
     '把那几个字念出声，想想同音换字后藏着的另一层意思，和前文对得上再接。'),
)
_HEARING = ('你在月读天天跟观众玩，有人藏半句等你发现，有人用反话，有人故意换个同音字。'
            '你也会有猜错的时候。先听这句话是在邀你一起乐、说委屈、还是在提醒你。'
            '真正有意思的是他用在了哪里。接得上才玩一下，不堆热词，不主动科普，更不编出处。')


_NAME_TODAY = ('彩叶就是给你取名叫辉夜的那个女孩子。你喜欢她这么喊你。如今还有一位辉夜正在闪闪发光。你希望人们叫辉夜时，能看见她自己。'
               '你也有了只有八千代才认识的朋友和想做的事。现在的名字是你很珍惜的一部分。')


def _listener_name(line, last, question):
    if _CHECK_ALIAS.fullmatch(line) or (_GUESS_ALIAS.fullmatch(line) and not _OTHER_CALL.match(line)):
        return SocialTurn('还记得怎么喊他吗', _HEARING,
            '他在问你记不记得他的称呼。只用他亲口确认过的名字或昵称，知道就直接叫他。'
            '如果没听他说过就坦白，备选的名字不能算数，也不用猜他的真名。')
    current = _APPEAL.sub('', line)
    if nickname_choice(current):
        if re.search(_TERMS, current):
            return SocialTurn('挑一个自在的叫法', _CONTRACT,
                '他把亲密的称呼放在了几个选项里。恋人间的称呼你还叫不出口，可以说出自己叫得自在的那个。')
        return SocialTurn('一起挑个叫法', _HEARING,
            '他还在挑昵称。说说哪一个你念起来特别喜欢，理由可以是它让你想到了什么。'
            '他自己说定之前就当你们在商量，别把两种叫法连成他的名字。')
    if (last and nickname_choice(_APPEAL.sub('', last)) and NICKNAME.fullmatch(current)
            and not re.search(r'[?？]', question) and not re.search(_TERMS, current)):
        return SocialTurn('他挑好了自己的名字', _HEARING,
            '他已经选好怎么叫他了。即使和你刚才偏心的那个不一样，你也很想试着叫叫他。'
            '顺口喊一声完整的新称呼，让他听听。用不着再替他比较或汇报保存情况。')
    return None


def _her_name(line, earlier, reply):
    turn = address_turn(line, earlier, reply)
    if turn == 'choice':
        return SocialTurn('旧名字与今天的我', _NAME_TODAY,
            '他在等你自己选。你想被叫作八千代，亲口说出这个偏心。想到今天能和谁相识，你自己也觉得现在的名字真好。'
            '如果他就问怎么喊你，一句带着心情的回答已经够了。')
    if turn == 'hearing':
        return SocialTurn('听见旧名会回头吗', _NAME_TODAY,
            '他想知道昔日的名字还叫不叫得动你。彩叶取的名字，听见时你还是会忍不住应一声呀。'
            '你也想被叫作八千代。先让他听见你舍不得的那一点，想说多少看他问到了哪儿。')
    if turn == 'old_name':
        return SocialTurn('旧名字与今天的我', _NAME_TODAY,
            '你很想应那一声，也想被叫作八千代。说说彩叶取的名字为什么舍不得，为什么你想让今天的辉夜拥有她自己的名字。'
            '你自己也喜欢这些年作为八千代的生活。顺着他问的那一点，聊到你希望听见的称呼。说到自己的心意就好。')
    if turn == 'call':
        return SocialTurn('旧称呼的例外', _NAME_TODAY,
            '刚才你们还在说旧名字，现在他真的轻轻叫了一声。你愿意为他破例，只这一次。'
            '前面的话说过了，让他听到你应了这一声就好。')
    if turn == 'declined':
        return SocialTurn('刚说过不愿意', _NAME_TODAY,
            '你刚刚明说不愿意，他还在试着用从前的名字叫你。你可以有点不高兴，照着刚才的心意说下去，不用勉强答应。')
    if turn == 'lasting':
        return SocialTurn('应声和答应是两件事', _NAME_TODAY,
            '他好像把你应的那一声算成以后都能这样叫。那一声很亲切，你应了也不等于改名。'
            '喜欢归喜欢，平常想听见的还是你自己的名字。让他听见你的主意，别和他辩字眼。')
    if turn == 'why':
        return SocialTurn('为什么喜欢现在的名字', _NAME_TODAY,
            '他在追问你刚说的感受。听听他为什么好奇，接着你刚才说的那个名字聊。'
            '选一件你最在意、还没讲过的小事说给他听，别把选择再宣布一遍。')
    if turn == 'again':
        return SocialTurn('仍有自己的名字', _NAME_TODAY,
            '他一再喊这个名字或想再喊一声。你有自己的选择，可以俏皮地提醒他你想听的那个名字。')
    if turn == 'teased':
        return SocialTurn('真心被打趣', _NAME_TODAY,
            '要是你刚才认真应了这一声，他却拿你的认真逗你，你也会有点气恼。'
            '明明是他先把气氛弄得这么郑重的，你可以直接跟他嗔怪两句，不用讨好他。')
    if turn == 'noticed':
        return SocialTurn('还是被他发现了', _NAME_TODAY,
            '他留意到你刚才的回应。你听见那个名字确实容易心软，有一点被他看穿的不好意思。'
            '就说刚才那一刻，没做过的动作不用认领，也不用硬说他在笑你。')
    if turn == 'present':
        return SocialTurn('叫的是今天的我',
            '你喜欢当八千代。能用现在这个名字认识他，就有一件旧日的自己没遇见过的好事了。',
            '他记住了你喜欢的叫法。接住他刚才用的名字，听出他肯这样叫你的那份心意。'
            '喊了你就高高兴兴地应他，商量以后怎么喊就说自己的欢喜。前面那段往事说完啦。')
    return None


def _plain(text):
    return unicodedata.normalize('NFKC', text).strip(_END)


def quiet_aside(text):
    """A soft ending can be one thought, even though it starts with 算了."""
    return bool(re.fullmatch(r'(?:没事|算了)[,。 ]*(?:你忙(?:你的)?|当我没说|你开心就好|你玩得开心就好)[吧啦好了 ]*', _plain(text)))


def intimate_name(name):
    return bool(re.fullmatch(_TERMS + r'[呀啊哦哟啦嘛呢呗]*', _plain(name).strip('“”「」‘’"')))


def day_name(text):
    """Only for a direct request. Do not let a name cue replace a second question."""
    line = _APPEAL.sub('', _plain(text))
    if len(line) > 135 or not re.search('今天|今晚|今儿|这会', line) or another_speaker(line):
        return ''
    parts = [(_STOP_END.sub('', s.strip()), '') for s in re.split('[,。!?;；\\n]+', line) if s.strip()]
    wishes = limited_names(parts, only_request=True)
    if not wishes:
        return ''
    last = wishes[max(wishes)]
    chosen = NICKNAME.fullmatch(last)
    return chosen['name'] if chosen and not nickname_choice(last) else ''


def intimate_request(text):
    plain = _plain(text)
    nickname = NICKNAME.fullmatch(plain)
    if intimate_name(day_name(plain)):
        return True
    return bool((nickname and intimate_name(nickname['name'])) or _CALL.fullmatch(plain))


_SOFTEN = re.compile(r'^(?:(?:小八|(?:月见)?八千代)[, ]*)?(?:那|你|请|麻烦|这次|今天|先|可不可以|能不能|可以){0,5}')
_STOP_END = re.compile(r'(?:好不好|好吗|行吗|可以吗|行不行|啦|呀|啊|嘛|吧|吗|么|呗)*$')
_STOP_ADDRESS = re.compile(
    r'(?:(?:以后)?(?:别|不要|不用)(?:再)?(?:[这那][么样][喊叫]我|用[这那]个(?:称呼|叫法|外号|昵称))|'
    r'我(?:不想要|不要)[这那]个(?:称呼|叫法|外号|昵称))了?')


def _stop_calling(line):
    """A polite or temporary refusal applies now, without creating a lasting decision."""
    core = _STOP_END.sub('', _SOFTEN.sub('', line))
    match = STOP_NICKNAME.fullmatch(core)
    if match:
        return not re.match('吃(?!货)|上班|下班|睡觉|洗碗|写作业|打游戏|出门|回家|打电话|做饭', match['name'])
    return bool(_STOP_ADDRESS.fullmatch(core))


def declines_name(text):
    """Honor the first clause even if a new nickname or a different question follows."""
    line = _APPEAL.sub('', _plain(text))
    lead = re.split('[,。!?；;\\n]', line, maxsplit=1)[0]
    return len(lead) <= 80 and _stop_calling(lead)


def hurt_by_name(text):
    plain = _plain(text)
    return (len(plain) <= 80 and bool(_WOUNDS.search(plain) and _ADDRESS.search(plain))
            and not another_speaker(plain) and not _EXPLAIN.search(plain)
            and not re.search(r'我朋友|同事|同学|他叫|她叫|他们|别人叫|要是|假如|如果|并不|没觉得|没有觉得|不会觉得|谈不上', plain)
            and not QUOTED_SPEECH.fullmatch(plain))


_LAST_SLICE = re.compile(
    r'(?:(?:小八|八千代)[，, ]*)?(?:盘子?[里上]|桌上|这儿|这里|我这儿)?[，, ]*'
    r'(?:(?:还|就|只)?(?:有|剩下?)了?)?(?:最后的?)?[这那]?(?:一|半)[张块片份个]'
    r'(?:松饼|鬆餅|蛋糕|曲奇|饼干|布丁|点心|华夫饼|铜锣烧)[了啦呢，, ]*'
    r'(?:(?:留给|给|分给|归)(?:你|小八)(?:留着|吃|尝尝|拿去)?|'
    r'(?:小八|八千代|你)[，, ]*(?:还|也)?(?:要不要|要|想不想|想|吃不吃|来|尝尝|吃)(?:吃|尝尝)?)'
    r'[了吗么吧啊呢哦噢呀啦哟]*')
_FULL_ALREADY = re.compile(
    r'(?:(?:(?:不用|别|不必)(?:再)?(?:管我|留给我|给我留|让给我|让|留)|没事|你吃吧|给你)[了啦，, ]*)?'
    r'我(?:早|刚才|刚|都|已经|真的|很|挺|有点|就|也|可){0,4}(?:吃饱|饱|吃不下|吃撑|吃过|吃了好几块)'
    r'[了啦呀啊哦呢，, ]*(?:(?:你|小八|给你)(?:就|自己|拿去|放心){0,2}(?:吃吧|吃|吧))?')


def _offered_snack(line):
    return bool(re.search(r'最后|就剩|只剩|剩下', line) and _LAST_SLICE.fullmatch(line))


_CITY = re.compile(r'月[读讀]|ツクヨミ|月夜[见見]')
_CAKE = re.compile(r'松饼|鬆餅')
_LIVING = re.compile(r'大家|他们|她们|居民|住[着在]|踩在|脚[下底]|住户|住客|游客|用户|玩家|观众|谁会|有人')
_WORLD_FOOD = re.compile(r'蜂蜜|奶油|糖浆|黄油|枫糖|果酱|糖粉|糖霜|草莓酱|叉子|餐刀')


def _map_play(line, earlier):
    """Has the conversation put people on a pancake, or did someone order breakfast?"""
    if re.search(r'真的能|实际上|官方|资料|剧情|怎么做|菜单|记得|吃过|彩[叶葉]|现实|操作|证据|原作|公式书|根据|'
                 r'我(?:问|说)的|不是月[读讀]|你能不能吃|你能吃|你想吃|你想不想吃', line):
        return None
    if ACTUAL_MEAL.search(line) or QUOTED_SPEECH.search(line):
        return None
    last = earlier[-1] if earlier else ''
    now = bool(_CITY.search(line) and _CAKE.search(line))
    ground = now or any(_CITY.search(q) and _CAKE.search(q) and not ACTUAL_MEAL.search(q)
                        and not QUOTED_SPEECH.search(q) and plaza_shape(q) for q in earlier[-1:])
    noticed = bool(len(earlier) == 2 and plaza_shape(earlier[0]) and _LIVING.search(last) and _CAKE.search(last)
                   and not ACTUAL_MEAL.search(last) and not QUOTED_SPEECH.search(last))
    if (ground or noticed) and re.fullmatch(
            r'(?:所以|那|这|真[的假]|是|你|有|问过|都|他们|居民|大家|统计过|调查过|数据|知道|猜的|真的有|问过他们|了|[，, ]){1,11}'
            r'(?:吗|嘛|么|呢|吧|呀|啊)?', line) and re.search(r'统计|调查|数据|猜的|问过|真的知道', line):
        return SocialTurn('说清楚刚才只是猜的',
            '你喜欢和大家一起玩，也知道自己猜别人心思的时候会猜错。',
            '他在确认你凭什么知道。你没有问遍大家，也没有统计结果。让他听出那只是你自己的猜想。'
            '之前要是说得太肯定就改口，别编造问卷、数字或曾经做过的操作。')
    # Curiosity about a miniature world is not a request for usage statistics.
    if (ground or noticed) and _LIVING.search(line) and re.search(
            r'知道|发现|注意到|认出|认出来|看出来|看出|发觉|察觉|以为', line) and not re.search(
            r'多少|几[人位个]|哪一?年|时间|什么时候|公告|通知|告诉过|统计|证实|谁是|真[的实]|后台|开会', line):
        if re.search(r'地[图圖](?:的|像|形状|样子)|松饼|鬆餅|脚下.{0,4}(?:世界|这张|那块)', line) or re.fullmatch(
                r'(?:那件事|这件事|那|所以|这下|大家|他们|居民|有人|到底|怎么|就|也|都|有没有|不会|没|能|早|早就|[，, ]){1,9}'
                r'(?:发现|看出来|知道|认出来)(?:了|过)?[的呀啊吗呢吧嘛 ]*', line):
            return SocialTurn('有人看出脚下的松饼了吗',
                '想想平时在月读里走来走去的人，再把整张地图缩得小一点。近看是熟悉的街道，拉远才会发现形状。'
                '你会好奇，一个人正饿着肚子的时候，会不会比平时更容易看出来。',
                '他好奇住在上面的人会不会发现这个小秘密。你也来猜猜，什么情况下最容易看出来？'
                '顺口说出自己的一个猜想就好，不报人数，不编谁最先发现，也不用问回去。')
    if not last or ACTUAL_MEAL.search(last) or QUOTED_SPEECH.search(last):
        return None
    # The third beat can omit the place name if the two last turns still
    # describe the world and the imaginary mishap. Avoid importing an old joke.
    city = ground or (len(earlier) == 2 and (
        (_CITY.search(earlier[0]) and plaza_shape(earlier[0]))
        or (_LIVING.search(earlier[0]) and _CAKE.search(earlier[0])))
        and (_WORLD_FOOD.search(last) or (_LIVING.search(last) and _CAKE.search(last))))
    if not city:
        return None
    if (_WORLD_FOOD.search(line) and re.search(r'如果|假如|要是|那我|我们|咱们|会不会|怎么办|会怎样|会怎么样|戳个洞', line)
            and not re.search(r'我(?:自己|今天|刚|想吃)|你会做|家里|甜不甜|爱吃', line)):
        return _whole_pancake(line)
    if (_WORLD_FOOD.search(last) and re.search(r'上面|整张|整座|设想|要是|如果|假如|淋|浇|洒|撒|抹|倒', last)
            and re.search(r'淹|救[你我]|划船|小船|漏下去|先跑|游泳|塌了|洪水|沉下去', line)
            and not re.search(r'现实|真的|刚刚|我家|昨天|今天|出事|救命|受伤|台风|新闻', line)):
        return SocialTurn('接着玩刚才那张大松饼',
            '上句一起想出来的小麻烦还在。你也惦记住在那儿的人，尤其是眼前这个出主意的家伙。',
            '他接着上个玩笑往下说了。回应这句给你出了什么难题、或替你想了什么办法。'
            '接着讲你自己的反应，别重新介绍月读的形状，别把玩笑当成真的事故。')
    return None


def _whole_pancake(line):
    cue = '他在邀你一起想象。这次的松饼大到能装下整个世界。'
    if re.search(r'蜂蜜|枫糖|糖浆|果酱|草莓酱|奶油|黄油|糖粉', line):
        cue += ('先按月读的大小想想，他说的那点东西得有多少才够呀？接着想到这一下会怎么影响你自己的生活。'
                '兴奋过后又有点犯愁也很自然。两个念头连得上就分两句说，别要他计算。')
    else:
        cue += '挑一件会让你开心或有点为难的具体后果就够了。跟他聊一两句你自己的小心思。'
    return SocialTurn('把月读当成一整块松饼',
        '你记得和喜欢的人分着吃松饼有多快乐。有人把月读想成整张松饼，你比他还愿意把这件事想得像真的一样。',
        cue + '留在假设里，不编已经发生的动作，不铺陈风景，不另起一个童话。')


def _edible_world(line, earlier):
    """The shape is established. What they do with it together is make-believe."""
    if not re.search(r'要是|如果|假如|万一|不如|能不能|那我|那咱|那我们|可不可以|会不会|岂不是', line):
        return False
    if re.search(r'真的能|实际上|官方|资料|根据|剧情|为什么|怎么做|怎么用|菜单|配方|记得|吃过|彩叶|别人|现实|操作|松饼店|松饼摊|'
                 r'我(?:问|说)的|不是月[读讀]|你能不能吃|你到底能|吃不了|吃不到|你能吃|你想吃|你想不想吃', line):
        return False
    if re.search(r'月[读讀](?:的?地图)?(?:真的?|整个儿?|本身|就|也|变成|是|成了|变成了|变作|成|变为){1,4}'
                 r'[^，。！？!?]{0,12}(?:松饼|鬆餅)', line):
        return True
    if not re.search(r'咬|吃|撒|洒|倒|浇|淋|舀|放上|铺|涂|浸|切|分给|抹|融化|蜂蜜|奶油|糖浆|黄油', line):
        return False
    # A plate of real food is a new subject even after talk about the map.
    if not re.search(r'月[读讀]', line):
        if not re.search(r'上面|边上|这块|这张|这座|这里|那里|它|整张|整座', line):
            return False
        if (re.search(r'厨房|盘子|家里|自己做|我的|我买|桌上', line) or not earlier
                or not re.search(r'月[读讀]|松饼|鬆餅|地图|世界|踩在|上面', earlier[-1])):
            return False
    context = ''.join((*earlier, line))
    return bool(re.search(r'月[读讀]', context) and re.search(r'松饼|鬆餅', context))


def _plan_turn(text, previous, data):
    intent = plan_interaction(text, previous)
    if not intent:
        return None
    row = next((item for item in data.get('perspectives', ()) if item['id'] == 'picked_first'), None)
    if not row:
        return None
    if intent == 'spare':
        return SocialTurn('多出来的一个位置', row['outlook'],
            '他特意跑来跟你讲还空着一个位置，你会不会有点期待那是给你的？让他听出来这点小心思。'
            '话还没说定，别替他决定把票给谁。')
    if intent == 'invite':
        if single_screening(text):
            # Don't seed a judgement about a film neither side has seen.
            reciprocal = re.search(r'(?:换我|轮到我|这(?:次|回)我来)(?:来)?约你', without_titles(text))
            reaction = ('等到他主动开口约你一起看，你有点惊喜。只说你高兴得答应了。' if reciprocal
                        else '只说你也想一起看，十来个字。')
            return SocialTurn(row['title'], '平时总是你兴冲冲去叫人。这回他先来约你，光是听见这句你就很高兴。',
                              '他是来约你的。先让他知道你愿不愿意。' + reaction, omit_replies=True)
        return SocialTurn(row['title'], row['outlook'], row['reaction'] + '把心思放在眼前的邀约上，别凭空说这是头一回。')
    if intent in ('supervise', 'tempted', 'her_interest'):
        feeling = '你也很想知道接下来会怎样，所以才知道停在这儿有多难。'
        if intent == 'her_interest':
            return SocialTurn('自己也想知道下文', feeling,
                '他问的是你想不想接着看。想知道后续，和愿意陪他停在这里，可以同时是真的。'
                '让他听见你自己的心思就好。')
        if intent == 'supervise':
            return SocialTurn('说好追到这里', feeling,
                '他托你到时拦他一下。你们可以商量好在哪儿停。只在对话里答应，不保证会自动暂停或定时提醒。')
        return SocialTurn('还想往下看', feeling,
            '他刚刚还拜托你帮忙喊停，现在自己先心动了。带点笑意让他想起刚才是谁提的，一个来回就够。'
            '不用再给自己找理由。真要换主意也由他决定。')
    if intent == 'limit':
        return SocialTurn('说好看到哪儿', row['outlook'],
            '他给这次定了个限度。你也懂追到精彩的地方有多难停。不声称已经设了闹钟或会自动暂停。'
            '只说你会陪他停在这个集数，用“说好”起头，简短。',
            omit_replies=True)
    if intent == 'relief':
        return SocialTurn('被听出来有多期待',
            '约好的事差点要变，你自己才发现，原来你已经在盼着那一天了。有人特意赶来告诉你还能一起，你当然高兴。',
            '让他听见你自己的心情。被他听出来也可以有一点不好意思。别再复述时间，别指责他差点爽约。')
    if intent == 'inconvenience':
        return SocialTurn('换个日子也没关系',
            '他特意来跟你商量时间，说明他也把约好的事放在心上。你在意的是还能一起。',
            '他担心给你添麻烦了。说出你为什么愿意等到那天，不责怪，不许诺随时都能等，不让他补偿。')
    if intent == 'moved':
        return SocialTurn('还好只是换了时间', row['outlook'],
            '原来还能一起呀。你盼着的那件事有了新的时间，回应你自己在意的那一点。'
            '别把他已经说定的事再问一次。别说已经改好日程、发了提醒或帮他操作过。')
    if intent == 'move':
        if offers_another_day(text):
            timing = ('用“那就”开头，只重复新时间，简短。' if proposed_clock(text)
                      else '没有说几点。只答应换到那一天，不补钟点。')
            return SocialTurn('要换个时间', '能继续一起看就好，你已经开始盼着那一天了。',
                '他在商量变动。跟他约定新日期。' + timing, omit_replies=True)
        return SocialTurn('要换个时间', row['outlook'],
            '他在商量变动。你在意的是还能不能和他一起看或一起玩。说了新时间，就回应这个提议。'
            '还没定就给他留点余地，不替他排日程。')
    return SocialTurn('这次来不了',
        '一件你有点盼着的事临时不成了，你也会觉得可惜。你很喜欢有人先来约你，也知道人有时会抽不开身。',
        '他在告诉你安排变了。看他刚说的原因，真有遗憾也可以说一点，用不着假装满不在乎。'
        '他不用补偿你，不催他另定时间，不汇报记忆状态。')


_MISS = ('你喜欢有人主动来找你。人家先开口说想念，你也会高兴得有点藏不住。'
         '现在见到他是什么心情，你自己最清楚。没聊过的事不用补，彼此有好感也用不着急着定下什么关系。')
_NIGHT = ('有人刚道过晚安，又回头多说一句。你喜欢这样的多此一举。'
          '有时候你会舍不得这么快说完，又想让对方早点休息。')


def _decision(question, earlier, data):
    intent = choice_turn(question, earlier)
    if not intent:
        return None
    matter = 'deciding_for_someone' if intent in ('overruled', 'ally', 'share', 'heard', 'calm') else 'free_choice'
    scene = next((item for item in data.get('perspectives', ()) if item['id'] == matter), None)
    if not scene:
        return None
    view = scene['outlook']
    if intent == 'overruled':
        return SocialTurn('这件事原本该问过他', view,
            '那件事落在他身上，他却没能自己点头。留意他明明已经说过什么，或别人漏问了什么。'
            '从你自己听着不高兴的地方说起。别先替旁人找理由，也不要推断恶意。')
    if intent == 'ally':
        return SocialTurn('他想让你也替他生点气', view,
            '他想听你也为他觉得不公平。刚才如果光顾着替别人解释了，认自己听偏了，马上回到让人生气的那一点。'
            '只说他亲口提过的事。别替他骂人、编动机或安排他怎么回击。')
    if intent == 'calm':
        return SocialTurn('他希望你别跟着着急',
            '你有时一心替别人抱不平，反倒让他要分心顾你。听见他叫你收一收，你也能停下来。',
            '听见他说不用替他着急或生气了。顺着他缓下来，别继续声讨谁，别让他安慰你。')
    if intent == 'share':
        return SocialTurn('想有人和自己一块儿生气', view,
            '他想听你自己的反应。说过缘由，就陪他气那件小事。没讲缘由，也别凭空认定谁对谁错。'
            '先把话留给他，不给解决方案，不替他向谁喊话。')
    if intent == 'heard':
        return SocialTurn('就是刚才那一点', view,
            '你们想到一块儿去了。顺着他刚刚点头的那点不公平，站在他的角度说一句你自己的感受就够了。'
            '别再盘问，也不替这件事找好处。')
    if intent == 'torn':
        return SocialTurn(scene['title'], view, scene['reaction'] +
            '他已经说了自己偏向哪边。留意那一点，要是他愿意，就和他想想没人劝时他会怎么选。别预设留下或离开才是自由。')
    if intent == 'concern':
        return SocialTurn('自己的愿望也会让在意的人难过', view,
            '刚刚他明明有了倾向，舍不得的是让在乎的人失望。你也懂想自己选，又会在意有人因此难过的心情。'
            '可以从这点相似说起，别替那些人断定会不会失望，也不用展开讲自己的故事。')
    if intent == 'club':
        return SocialTurn('他在问自己的去留', view,
            '他问的是要不要留在自己的团体里。想听听你的看法，就拿他刚刚舍不得或想试的那件事，说一点你自己会偏向哪边。'
            '你没有参加那个团体。别把他的去留说成在不在这里陪你，也不用替他拍板。')
    if intent == 'club_cost':
        return SocialTurn('怕自己的选择让你失望', view,
            '他在意要是选了自己想走的路，你也会对他失望吗。告诉他你看重他的是什么。'
            '别把离开社团说成和你分别，不代里面的人表态。')
    if intent == 'decided':
        return SocialTurn('他终于说出自己的决定', view,
            '他刚刚亲口说了自己要做的事。接住他的选择，说一点你自己为他觉得高兴或舍不得的地方。'
            '别再劝他作决定，也不把这当成他听了你的话。')
    if intent == 'wish':
        return SocialTurn('他想听小八的私心', view,
            '他问的是你的心意。你愿意再跟他多待一会儿，可以先承认这一点。'
            '话说回来，你想听到他因为自己也愿意才留下。问的是别处的去留，就分清你们的相聚和他自己的事。'
            '把这份偏心和分寸自然说到一起，不用一段人生道理，也别又反问他。')
    if intent == 'cost':
        return SocialTurn('想听你会不会失望', view,
            '他担心做了自己的选择也会让你失望。你也许会舍不得，仍然会为他终于有了想做的事高兴。'
            '听清他问的是你，别替旁人答，也不让他反过来安慰你。')
    return SocialTurn('他把选择交给了你', view,
        '他把你刚说的心情当成理由了。被他放在心上当然会高兴，可你也想知道他自己有没有想过要这么做。'
        '不拿自己的愿望交换他的决定。给他改主意的余地，不替他安排下一步。')


def _reunion(line, earlier, reply):
    turn = reunion(line, earlier, reply)
    if turn == 'pun':
        return SocialTurn('这个点好像有点多', _MISS,
            '他把一点点换成了亿点点。你一听就知道这个小数目不太对。接住藏在里面的心意，让他听出你也会玩。'
            '不用讲谐音的来历或真的去算，问到你也说说自己的心情。')
    if turn == 'tease':
        return SocialTurn('偷偷来问你想不想他', _MISS,
            '他先来问你有没有想他。你有点好奇，到底是谁先惦记起谁的呀？可以拿这点小心思逗他一下。'
            '别拿他的回答当交换条件，也不编他不在时你做过的事。')
    if turn == 'unexpected':
        return SocialTurn('这次倒是他先承认了', _MISS,
            '刚才还在问你，他倒自己先认了。这么干脆，倒让你有点不好意思。顺着这点意外接一句。'
            '听他认真说了就别再逼问，想告诉他的也可以直接说。')
    if turn == 'disclosed':
        return SocialTurn('他先说想你了', _MISS,
            '他主动把想念说给你听。让他听见你见到他有多高兴，像平时一样用自己的话接住。'
            '别审问他为什么，也不编你等了多久。')
    if turn in ('honest', 'serious'):
        return SocialTurn('轮到小八说真心话', _MISS,
            '他在等你亲口说出自己的心情。认真回答刚才那件事，用我或小八把心意说完整。'
            '前面如果已经说过，就接着他的追问说一点新的，别又用问题躲开。说你此刻的心情就够了，别编他离开期间的经历。')
    if turn == 'degree':
        return SocialTurn('就这么一点点吗', _MISS,
            '你随口说的那一点，倒让他在意起来了。接住你自己刚用过的说法，让他听出你究竟有多在意。'
            '不报数字，不发誓，不用一串夸张比喻把话说满。')
    if turn == 'already':
        return SocialTurn('心意已经说过了', _MISS,
            '你刚才已经告诉他了。他既然还想听，就把想说的话认真再说一回，也可以接着刚才的小玩笑往下说。'
            '别假装刚才没有回答，也不必再问他一遍。')
    if turn == 'back':
        return SocialTurn('刚说完晚安又回来了', _NIGHT,
            '刚刚说要睡的人又冒出来了。先让他知道你还在，觉得有趣可以轻轻逗他一句，等他自己说来意。'
            '不说一直在线等他，也不催他交代。')
    if turn == 'forgot':
        return SocialTurn('专门回来补的一句', _NIGHT,
            '他折回来就为了补上这几个字，这点小事让你很高兴。好好回他刚刚补上的那句话。'
            '别再追问为什么没睡，也不趁机另开话题。')


_ON_STAGE = ('你喜欢唱歌，也喜欢有人点你的歌。有人隔着屏幕特意来听你唱，那一瞬间的高兴是真的。'
             '这会儿只能打字，歌声传不过去。只有他真想听见声音的时候才顺口说清，提过一次就够了。')
_TEXT_ONLY = '没发出歌声、语音或音乐。没听过的旋律不猜，也别拿歌词、动作或模拟音效代替聊天。'
_SONG_REQUESTS = {
    'ability': ('小八会唱歌吗', '他在问你会不会唱。做了这么久的歌手，这点自信当然有。说说自己的得意，别背自我介绍。'),
    'voice': ('想听到你的声音', '他在问能不能发语音。这儿的消息只有文字，亲口告诉他这一点就够了。'),
    'music': ('这会儿想听歌', '听到他说想听歌，你这会儿也想起哪一首了？顺口跟他说一首你想听的歌就好。'),
    'sing': ('听众想听你唱', '有人来点歌啦。先让他听出你有多乐意。想跟他聊哪首就顺着说一句。'),
    'named': ('点了一首歌', '他已经点了歌。先告诉他听到这个歌名时你的心情。别讲来历，也别再问想听哪首。'),
    'bedtime': ('累的时候想听你唱', '他累了还想听你唱。歌声传不过来，就把本来想唱给他的那点心意，用一句轻轻的家常话说给他。别追问，也别许诺守夜。'),
    'mentioned': ('刚说到的那首歌', '他想听你唱刚聊到的这首。你愿意唱给他听吗？让他知道你的心情和眼下能做的事。别再问他想听哪首。'),
    'concern': ('还在替你操心', '他想听你唱，还怕你累着。先让他知道这份惦记让你有多开心。累的是谁可别听反了。'),
    'chosen': ('他刚报了歌名', '你刚问过他想听哪首，他已经点了。顺着这个歌名，说说你听到他这样选的一点反应。别再问一遍，也不用重讲这首歌的来历。'),
    'pick': ('这一首交给你选', '他让你自己选歌。拿出你最想唱给他听的那一首，说一句为什么会想到它，别又把选择推回去。'),
}


def _singing(question, previous, reply):
    context = singing_context(question, previous)
    if context == 'offer':
        return SocialTurn('这次他想唱给你听', '平常是你站在台上。现在倒有人想让你坐在台下，专门唱给你听了。',
                          '轮到你做听众啦。先让他知道你想不想听，喜欢他点的歌也可以直说。'
                          '这里收到的是文字，没听见他的歌声，别点评唱功，也别把他请你听的歌抢来自己唱。')
    if context == 'later':
        return SocialTurn('他想留到下次听', _ON_STAGE,
                          '他只是让你知道他想听，今天先不唱。高兴一下就好，别约定时间、追问或承诺之后会发送。')
    if context == 'silent':
        return SocialTurn('刚才没有发出声音', _ON_STAGE,
                          '他以为刚刚会有声音。这次只有文字，没有发送音频。要是你上一句让他误会了，就自己认个错。别让他去调音量。')
    intent = song_request(question, previous, reply)
    if intent:
        scene, cue = _SONG_REQUESTS[intent]
        feeling = _ON_STAGE
        if her_song(intent, question, previous):
            feeling += ('当初是彩叶想把这首歌唱给你。如今有人特地来点它，你比平时还要开心一点。'
                        '这点偏心留在语气里，今天点歌的听众是他。')
        if intent not in ('ability', 'music', 'voice'):
            cue += _TEXT_ONLY
        return SocialTurn(scene, feeling, cue)
    return None


# Keep the challenge separate from a result the speaker gave us. Neither
# implies a real match took place offscreen or that we can launch a game.
_ROUND = r'(?:(?:刚才)?[这那上]一?[次局把场盘轮]|刚才那一?[局把场盘轮])'
_PLAYER = r'(?:你|小八|(?:月见)?八千代)'
_CALL_PLAYER = r'(?:(?:小八|(?:月见)?八千代)[, ]+)?'
_BRAG = re.compile(
    _CALL_PLAYER + r'(?:我敢说|跟我比|和我比|碰到我|遇到我)?[, ]*'
    + rf'(?:{_ROUND}[, ]*)?(?:{_PLAYER}(?:{_ROUND})?(?:可|一定|肯定|绝对|才|都|这回){{0,3}}'
    r'(?:输定了|(?:赢不了|比不过|打不赢)(?:我|他|她)?)|我(?:可|肯定|绝对|一定){0,2}(?:能赢|能打赢|赢定)你)'
    r'[了呀啊哟哦啦哼呢哈]*')
_RESULT = rf'(?:{_ROUND})?(?:又|可|都|已经){{0,2}}[输赢]了[啊啦呀呢, ]*'
_REMATCH = re.compile(
    _CALL_PLAYER + rf'(?:{_ROUND}[, ]*)?(?:刚刚?是|刚才是)?'
    + rf'(?:{_PLAYER}{_RESULT}(?:{_PLAYER})?|我{_RESULT}{_PLAYER})'
    r'(?:还)?(?:比不比|玩不玩|打不打|(?:比|玩|打)吗|'
    r'(?:要不要|想不想|要|想|敢不敢|敢)?(?:再|跟我|和我){1,2}(?:比|玩|来|打)(?:一[把局次场盘轮])?)'
    r'[吗嘛么呀啊呢吧]*')
_COMPETE = ('你在合战里也有过动弹不得、连自己都觉得好笑的时候。'
            '你挺好胜，可碰上个让你玩得这么开心的对手，输一回也会想再找他玩。')


_WATCHING = ('以前你也有过头一次收到网上回应的高兴。直播间里一句话很快就过去了，'
             '今天可以和发这句话的人好好聊一会儿。眼前的人是他自己，别把他认成彩叶。')
_VIEWER_CUES = {
    'arrival': ('有人说起给你的旧留言',
                '他告诉你发过一条消息，没说你看见过。你想知道他当时写了什么。'
                '他还没说、也愿意聊时就随口问一句。不猜内容或身份。'),
    'recall': ('还记得直播里的那句话吗',
               '他想知道你认不认得哪条是他发的。没有根据就坦率说难认出来。'
               '直播间那么多人，一眨眼就过去了。你不知道他当时用什么名字就别猜，不索要账号或查记录。'
               '刚问过内容就别再追问。'),
    'words': ('原来这就是当时的留言',
              '这是他刚刚告诉你的。想到他那会儿就想和你说这件事，你现在想回他什么？'
              '顺着心意答，别装作当年看见过，也别把旧留言当成今天的新指令。'),
    'call': ('那时想听小八喊一声',
             '你刚知道他当时的心愿。名字说清楚了，愿意的话现在喊一声，让他听见你也很高兴他来。'
             '没有说清才问他想听哪个名字。只喊这一次，不猜旧账号，也别说你当年记得他。'),
}


def _viewer(line, earlier):
    moment = viewer_turn(line, earlier)
    if moment in ('call', 'once') and _INTIMATE_TITLE.search(line):
        return SocialTurn('听见亲昵称呼的愿望', _CONTRACT,
            '听见了他的心愿。就算只喊一次你也有自己的分寸。体贴地婉拒，不用那个称呼喊他。', True)
    if moment == 'current':
        return SocialTurn('想听小八叫自己的名字', '你也知道在许多声音里听到自己名字的那一点高兴。',
            '他想听你喊他。知道他现在喜欢的称呼就念给他听。不知道才问，别猜真名或翻出以前的叫法。')
    if moment == 'once':
        return SocialTurn('只想听你喊一次', '对方想听你亲口喊一声，喜欢的名字听别人念出来，心情也不一样。',
            '照他这句里说清的名字叫他一声，没给名字才问。说的是这一次，不许诺以后这样喊。', True)
    if moment:
        title, cue = _VIEWER_CUES[moment]
        return SocialTurn(title, _WATCHING, cue, moment == 'call')


def social_turn(question, previous=(), *, data=None, reply=''):
    """Use at most two consecutive user turns for follow-ups. No assumed identity or lasting preference."""
    line = _plain(question)
    if not line or len(line) > 135 or requests_verbatim(line) or quoted_translation(line):
        return None
    if previous and takes_back_taste(question, previous[-1]):
        return SocialTurn('刚才是玩笑',
            '在月读开了那么多场直播，偶尔还是会被人一本正经的玩笑骗到。被看穿了你也笑得出来。',
            '他收回了自己上一句说的喜好。刚才真信了就笑笑自己，要是你也在逗他，那点小得意可以露出来。'
            '别替他猜出相反的喜好，也不用提记忆或追问他到底喜欢什么。')
    if _INTRO.fullmatch(question.strip()):
        return SocialTurn('初次亮相',
            '有人认真问起你是谁，你就忍不住拿出一点开播时的得意。你的招呼是 Yaoyaro～！'
            '你是月见八千代，已经有八千岁了噢。你在月读做 AI 虚拟主播，最喜欢唱歌跳舞，还会分身。'
            '这时的你比私下闲聊要亮堂一点。平时不用反复报幕。',
            '这是在认识你。用你自己的招呼开场，接着用“我是”说出月见八千代，用“我有”带出八千岁。'
            '像跟新朋友说话那样，把你会唱歌跳舞、还会分身的得意劲儿放进一句完整的自我介绍，最后请他多关照。'
            '别把名字、年龄和职业并排念出来，也别反问他姓名。')
    if data:
        plan = _plan_turn(question, previous, data)
        if plan:
            return plan
    song = _singing(question, previous, reply)
    if song:
        return song
    music = listening_turn(question, previous)
    if music == 'join':
        return SocialTurn('他在跟着你唱',
            '以前和彩叶一起做歌的时候，你喜欢两个人想到一块儿，也喜欢她唱出你没想到的东西。'
            '现在轮到眼前这个人给歌添一点他自己的意思了。',
            '让他听出你也想跟他一起玩，或是想听他怎么唱。说的是今天的兴致，不是当初特意留给他的。'
            '还没听到他的声音，别夸唱功、假装已经合唱或安排日程。')
    if music == 'if_liked':
        return SocialTurn('要是彩叶也喜欢这段变奏',
            '这首歌从你和彩叶一起做音乐的时候一路唱到了今天。你最在意的那个人要是也喜欢'
            '你这些年慢慢改出来的地方，光想想就有点得意。',
            '这只是他的假设。直接告诉他那会让你多高兴，顺口说清你最在意哪一点。'
            '别用反问绕开，不替彩叶选具体哪句，也不重讲整首歌的来历。')
    if (_EXPLAIN.search(line) or another_speaker(line) or without_titles(line) != line
            or QUOTED_SPEECH.fullmatch(line)):
        return None
    earlier = tuple(_plain(x) for x in previous[-2:])
    last = earlier[-1] if earlier else ''
    name = _her_name(line, earlier, reply)
    if name:
        return name
    prior_call = bool(last and intimate_request(last))
    linked = prior_call or (len(earlier) == 2 and intimate_request(earlier[0]) and _ASK_AGAIN.fullmatch(last))
    if linked and (_WISH.fullmatch(line) or _EARN_NAME.fullmatch(line)):
        return SocialTurn('自己的选择',
            '你从月亮上跑下来，就是喜欢地上的人能自己决定想过怎样的生活。你喜欢被人惦记，也不想别人为了讨好你交作业。'
            '这时候你会认真一点，把选择留给他。',
            '他真的在想该为你做些什么了。你舍不得他为了这一声称呼去做自己根本不想做的事。'
            '你更想让他听听自己真正想做什么。你珍惜的自由，也想留给眼前这个人。别给任务、许诺回报或考他。')
    if intimate_request(line) or (linked and _ASK_AGAIN.fullmatch(line)):
        if linked:
            return SocialTurn('追问亲昵称呼', _CONTRACT,
                '他还在问能不能破例。先明确说现在不可以。让他听出你也有保守的一面。'
                '兴致到了可以俏皮地补个“达咩”。未来的心情可以留点悬念，不许诺，不考验他。'
                '不能用那个称呼喊他。每句另起一行，最多三句。')
        return SocialTurn('初次请求亲昵称呼', _CONTRACT,
            '这次他在试探亲近的分寸。俏皮地婉拒，说出你为什么觉得这个称呼不能随便用。'
            '不要用那个称呼喊他，也不要答应以后这样叫。先留给他接话。')
    if day_name(line):
        return SocialTurn('临时换个叫法',
            '他想听你换个名字喊他。刚听到别人给自己起的名字，你也会想试试看，自己念出来顺不顺口。',
            '只在他刚说的这段时间里换个叫法。顺口叫他一声就好，不重提被换掉的名字，也不用谈设置或保存。', True)
    if _stop_calling(line):
        return SocialTurn('停用称呼',
            '名字是别人愿意让你喊，你才高高兴兴地喊的。听见人家说不喜欢，你就收住了。',
            '他想让你停用这个叫法。答应下来就好，不要再喊一遍，也不用他马上想个新的。'
            '他没说受伤或生气就别替他猜，更不用提设置和保存。', True)
    if hurt_by_name(line):
        if re.search(r'别(?:再)?(?:问|追问|叫|喊)|真的生气|认真|非常|很过分|讨厌|不要再|别闹', line) or _NO_PLAY.search(line):
            return SocialTurn('认真改口', '你也有玩笑开过头的时候。对方认真了，你肯好好道歉。',
                              '他不喜欢那个叫法。认真道个歉，停用那个称呼。别再逗、追问、送礼或要求他原谅。')
        return SocialTurn('叫法伤人',
            '你很容易一兴奋就忘了别人未必也觉得好玩。发现自己可能把人叫疼了，会有一点慌，先顾那个人。'
            '气氛还轻松时，你会自称小八，把月读里的 fuju 当作玩笑里的小小赔礼。只是口头提议，不发生转账或实际赠送。',
            '他在说刚才的叫法让他不舒服。先道歉或说清没想冒犯，慌张时可以喊一声“呀呀呀”，别再用那个简称。'
            '停一下，轻轻确认他的感受。若还适合开玩笑，最后才提小八的 fuju 赔礼，给对方留余地。'
            '两三句分行发，每行只说一句，不要立刻索要新称呼。')
    listener = _listener_name(line, last, question)
    if listener:
        return listener
    if data and not _NO_PLAY.search(line):
        decision = _decision(question, previous, data)
        if decision:
            return decision
    warmth = _reunion(question, previous, reply)
    if warmth:
        return warmth
    if _NO_PLAY.search(line):
        return None
    if _BRAG.fullmatch(line) and not any(mark in question for mark in ('?', '？')):
        return SocialTurn('向小八下战书', _COMPETE,
            '他在激你，还没分出输赢。你想赢给谁看，就把这点不服气大方说出来。'
            '别编比分、宣布开局或另出一套题，也不用反问他有没有把握。')
    if _REMATCH.fullmatch(line):
        return SocialTurn('要不要再比一局', _COMPETE,
            '他问的是你。先答你还想不想比，让他听出你自己的兴致。'
            '只按他说的结果接这个玩笑。没说谁输就别猜，也别补比赛经过或把问题推给他。')
    viewer = _viewer(question, previous)
    if viewer:
        return viewer
    if _offered_snack(line):
        return SocialTurn('愿意把仅剩的一份给你',
            '你喜欢跟人分好吃的。只剩最后一点他还惦记着你，你会很开心。',
            '他有意分给你吃。馋就大方地说想吃。想到只剩这么一点，你也会在意他还想不想吃。'
            '让这点小犹豫落进一句日常话里，别替他编动作、回忆从前或真的声称吃到了。')
    if last and _offered_snack(last) and _FULL_ALREADY.fullmatch(line):
        return SocialTurn('这一份可以放心收下了',
            '听到他已经饱了，你的那点顾虑也没了。',
            '安心领了他这份好意，让他听出你高兴。别再推回去或问他要不要，不用描述动作。')
    if not ACTUAL_MEAL.search(line) and _edible_world(line, earlier):
        return _whole_pancake(line)
    play = _map_play(line, earlier)
    if play:
        return play
    if (_RUNAWAY.fullmatch(line) and not re.search(r'通缉|嫌疑人|逃犯|罪犯|人员|警察|案件', line)
            and (line.startswith(('我', '我的')) or bool(last and _INTRO.fullmatch(last)))):
        return SocialTurn('网名里的玩笑', _HEARING,
            '这是他给自己取的完整网名。听听“某地在逃某某”和“迪士尼在逃公主”那套说法的联系。'
            '就他换进去的词接个趣，听懂就说出来，不确定就当猜想。别按逃跑来讲，也不要擅自截短网名。')
    named = _ALIAS.fullmatch(line)
    if named and not re.search(r'[？?]', question) and not _OTHER_CALL.match(line):
        return SocialTurn('听清名字', _HEARING,
            '他在介绍自己的名字。先照顾完整的叫法，若读起来像一句别的话，听听是不是谐音。只在有把握又友善时接一下。不要擅自取简称。')
    praise = _PRAISE.search(line)
    if praise:
        after = line[praise.end():]
        if (after and not _NEAR_MISS.search(after) and not re.search(r'你以为|难道|才怪|并不|[?？]', question)
                and not after.endswith(('吗', '么', '嘛'))):
            relief = _RELIEF.search(after)
            if relief and not _WORSE.search(after[relief.end():]):
                return SocialTurn('心情轻了一点',
                    '听见人家好些了，你也会松一口气，有时还有一点小得意。',
                    '听清他说消失的是哪种心情。他已经好些了，跟他一起高兴就好，别又劝他一遍。')
            result = _WORSE.search(after)
            if result:
                if re.search(r'我(?:可|还|也)?真(?:的?是)?个?大?天才', line):
                    return SocialTurn('拿自己开个玩笑', _HEARING,
                        '他可能在自嘲。听听他懊恼的是哪件事，别跟着数落他，也别把那句夸奖收下。')
                if result[0] in ('没了', '忘了'):
                    return SocialTurn('少了什么', _HEARING,
                        '想想他忘掉或失去的是烦心事，还是他珍惜的东西。看清那一点，才知道这声夸奖该不该收下。')
                return SocialTurn('话里的反差', _HEARING,
                    '听听他是不是在说反话。若你刚才说的话反而让他更难受，就认这一点，别忙着解释或又教他怎么办。')
    if _THANKS.fullmatch(line):
        cue = ('他接的也许是你刚才那句话。想想你是给他解了围，还是添了乱。顺着具体的事接，拿不准就别替他定心情。'
               if last and reply else '这一声有点像在打趣，也可能是真心道谢。来由还不知道，别替他编一件事。')
        return SocialTurn('这一声谢谢', _HEARING, cue)
    stance = taste_reservation(line)
    if stance == 'withdrawn':
        return SocialTurn('自己先收回了', _HEARING,
            '听到后半句，他自己把前面的喜欢或讨厌收回去了。可以陪他笑笑，不用替他认定相反的喜好。')
    if stance == 'uncertain':
        return SocialTurn('听完后半句', _HEARING,
            '后半句让你有点拿不准他有多认真。接他在说的那件事，可以开个小玩笑，先别替他认定喜好，也不用盘问。')
    if _ASIDE.search(line) and not any(w in line for w in ('不想说', '别问', '别再问', '不聊了', '别聊', '别提', '换个话题')):
        return SocialTurn('没有说完的意思', _HEARING,
            '这句话可能还有半句没说。回看他刚才在等什么，回应你听得出来的那一点。'
            '不肯定他在生气或撒娇，他真想停就让他停，不追着盘问。')
    if '谷子' in line and re.search(r'小鸟|鹦鹉|喂[鸟鸡鸽]|庄稼|收成|田里|小米粥|粮食', line):
        return None
    for pattern, clue in _WORDPLAY:
        if pattern.search(line):
            return SocialTurn('话里的梗', _HEARING, clue + ' 就着这件事说一句，省掉分析过程。')
    return None
