"""Small, local cues for someone sharing what they made. No claims about unseen media."""
import re

from app.ai_calls import NAME
from app.ai_sharing import DESCRIBING, NATURAL_SOUND
from app.ai_social import SocialTurn
from app.ai_song_exchange import TITLE_INTRO, listener_song_title
from app.ai_turn import QUOTED_SPEECH, another_speaker, quoted_translation, requests_verbatim, titles, without_titles


# Work titles are objects. The first person inside a title, quote or forwarded story
# cannot establish who created or sang anything.
_SONG = r'(?:…|remember|リメンバー|(?:这|那)一?首歌)'
_NOW = r'(?:刚刚?|刚才|今天|昨天|昨晚|最近|这两天|第一次|头一回|终于|总算|自己|在|试着|亲手|也|都|正|又|还|才|好不容易)'
_TIME = r'(?:(?:刚刚?|今天|刚才|最近|昨天|这两天|昨晚|终于|头一回|这回|小八|八千代)[，, ]*){0,3}'
_SELF = re.compile(_TIME + r'(?:我' + _NOW + r'{0,6}|(?:刚刚?|终于|第一次|试着|好不容易){1,3})')
_ART = r'(?:首歌|首曲子|曲子|旋律|乐曲|小调|小样|首新歌|首自己的歌|动画|短片|动图|表情包|幅画|插画)'
# Require completion, not "我在写一首歌", and keep the noun whole. A song
# title, an essay about a song and the first frame are different creations.
_END = r'(?=$|[。，,、！!…啦了呢啊呀哟～~\s]|越[听看]越|给你|送你|以后|之后|的时候|用的|只用)'
_MEASURE = r'(?:第一次做的|第[一二三两0-9]+|自己(?:写的|做的|的)?|人生|很短的|[一这那我新小部张幅段个支版的]){0,6}'
_MADE = re.compile(r'(?:给(?:自己|你|朋友))?(?:写|编|做|画|剪|谱|录)(?:完了?|好了?|出了?|成了?|了)'
                   + _MEASURE + _ART + _END + r'|(?:把)?' + _MEASURE + _ART +
                   r'(?:终于|也|刚刚?|总算|给){0,3}(?:写|做|画|剪|编|谱|录)(?:完|好|出|成)' + _END)
_COVER = re.compile(r'(?:(?:录制?|弹|唱|翻唱|哼|演奏|翻弹)(?:完|好|了|过|到|着){0,2}(?:一[次遍])?' + _SONG +
                    r'(?:$|[，,。！!～~… ]|的?(?:时候|最后|副歌|开头|翻唱|那|时)|给|去|唱|了|想)'
                    r'|(?:录|唱)(?:完|好|了){1,2}一?首(?:自己的|翻唱的)?歌' + _END +
                    r'|把' + _SONG + r'(?:的.{1,8})?(?:改|唱|录|翻唱|弹|编|做|换|哼)(?:成|完|好|了|出|过|到))', re.I)
_OTHER = re.compile(_TIME + r'(?:[他她]们?|(?:我[家的]?)?(?:室友|同学|同桌|朋友|同事|哥哥?|弟弟?|姐姐?|妹妹?|队友|邻居))'
                    + _NOW + r'{0,5}')
_COMPARISON = re.compile(r'(?:[，,。！？?!\s]|^|(?=你(?:当时|那时|那天)))(?:那|小八[，, ]*)?你(?:在录|录|当时|那(?:时|天|次)|原来唱|唱原版|唱的那)'
                         r'.{0,16}(?:[？?]|吗|呢|几遍|是不是|有没有)')
_LIMIT = re.compile(r'(?:是啊|对呀|其实|说起来|我|可惜|可是?|只不过|但是|不过|还是|就|呢|啦|啊|[，, ]){0,8}'
                    r'(?:只会|总共就会|就会|一共只会|只用了?|只用上了|会的只有|用上了(?:自己)?会的(?:全部)?)'
                    r'(?:弹|按|用|写|唱|画|这|一共|了){0,3}[一二三四五六七八九十两几0-9]{1,3}'
                    r'(?:个|种|支|根|把|张|条)?(?:和弦|音符|音|键|笔|颜色|线条|圆圈)')
_HEARD = re.compile(r'你.{0,8}(?:都没听|又没听|还没听|又没看|还没看|真听过|听到了吗|听过吗|觉得(?:好听|好看))|'
                    r'没给你(?:看|听)|你怎么知道.{0,5}(?:好听|好看)|你(?:也)?听出来|还没(?:唱|弹|放|发)给你|'
                    r'^(?:(?:小八|那|所以|你|觉得|[，, ]){0,5})(?:好听|好看|听过了?|看过了?|听见了?|听到了?)'
                    r'[吗么嘛呢吧啊呀？?！!。]*$|你喜欢我(?:的声音|唱的|写的|画的)|(?:传|发)(?:给你|过来|过去)了[，, ]*你(?:听|看)')
_UNRELATED = re.compile(r'如果|假如|要是|本来想|不是我|我没|我不曾|谁|怎么|为什么|哪[个里天位]|帮我|'
                        r'写给|原唱|原版|作词|作曲|官方|署名|查一|查查|来源|翻译|教我|评价|建议|'
                        r'录屏|录播|录下来|录下了|播放器|声卡|视频教程|下载|版权|字幕|[？?]|吗|么$|'
                        r'记住|以后(?:别|不|请|都|叫|喊)|不想提|不想说|不想聊|别这么|别再|不开心|好难过|很难过|伤心|受伤|摔伤|出事|求助|着急|害怕|很痛苦')


_WORK_TITLE = re.compile(TITLE_INTRO + r'(?:remember|リメンバー|…)[。！!.~～ ]*$', re.I)


def _line(text):
    line = re.sub(r'《\s*(?:remember|リメンバー)\s*》', 'remember', text.strip(), flags=re.I)
    line = re.sub(r' *… *', '…', without_titles(line))
    # A title or a reaction may follow the completed work with no comma.
    # Separate only the hint text, never the message sent to the model.
    speaker = _SELF.match(line)
    if speaker:
        action = line[speaker.end():]
        name = _WORK_TITLE.search(action)
        if name and _MADE.fullmatch(action[:name.start()]):
            return line[:speaker.end() + name.start()]
        piece = _MADE.match(action)
        if piece:
            end = speaker.end() + piece.end()
            tail = line[end:].lstrip()
            if tail and tail[0] not in '，,。！!' and (_LIMIT.match(tail) or tail.startswith(('越看越', '越听越'))):
                return line[:end] + '，' + tail
    return line


def _performance(action):
    if not _COVER.match(action):
        return False
    # A title by itself could be a novel, broadcast or a movie. Changing a
    # phone setting is also different from arranging music.
    if re.match(r'录(?:制)?(?:完|好|了|过){0,2}…(?!的翻唱)', action):
        return False
    if action.startswith('把'):
        if re.search(r'闹[铃钟]|铃声|背景(?:音|乐)|提示音|彩铃|来电|手机|视频|剪辑|伴奏带|剪成|翻译', action):
            return False
        if re.match(r'把' + _SONG + r'(?:改|做|换|编)', action, re.I) and not re.search(
                r'琴|管弦|弦乐|吉他|变奏|调子|拍子|节拍|旋律|八音盒|小调|舞曲|摇篮曲|华尔兹|清唱|合唱|'
                r'独奏|重奏|三拍|乐器|和声|伴奏|钢片|节奏|降[调半]|升[调半]|舒缓|摇滚|爵士|蓝调|民谣|电子乐', action):
            return False
    return True


# A performance can just be the setting of a more important event. Reserve
# the strong reaction for a bare announcement or a detail of the work itself.
_DETAIL = re.compile(
    r'只会|用上|只用|和弦|音符|调子|音色|旋律|人声|颤音|编曲|节拍|音准|节奏|副歌|最后一[句段拍]|'
    r'唱[到完整错破出过]|跟唱|合唱|一起唱|走音|跑调|忘了?词|换气|[故特刻有]意(?:停|留)|停了|笑场|笑了一下|没(?:有)?忍住|忍不住笑|'
    r'想起(?:你|朋友|家人|同学|同桌|他|她)|想到你|唱给|弹给|给你听|给你看|想让你|送给你|手.{0,3}抖|紧张|害羞|开心|高兴|'
    r'脚.{0,4}打结|八音盒|转好久|八拍|小节|颜色|画面|分镜|结尾|镜头|一帧|画了|剪了|写了|'
    r'第一次(?:录|试|填|唱|画|剪)|终于做完|太不容易|好久|好几[遍次天晚]|一整[晚夜天]|嘿嘿|哈哈')
_UNSURE = re.compile(r'不太?好[听看]|[真很太]糟|不满意|没底|不喜欢它|有点[丑差难]|我觉得.{0,6}一般|没什么大不了')
_SIDETRACK = re.compile(r'不想提|做梦|想问|另外|其实只录|没[有]?人|视频|实况|出事|吵架|生气|很难受')


def _foreground(line):
    if _SIDETRACK.search(line):
        return False
    line = line[re.match(_TIME, line).end():]
    pieces = [part.strip() for part in re.split(r'[，。！？,!?；;]+', line) if part.strip()]
    if not pieces:
        return False
    if len(pieces) > 1:
        return bool(_DETAIL.search(pieces[-1]) or _UNSURE.search(pieces[-1]))
    end = re.search(_SONG + r'的?(?:时候|时)(.+)', line, re.I)
    return not end or bool(_DETAIL.search(end[1]) or _UNSURE.search(end[1]))


def _work(line):
    actor = _SELF.match(line)
    if not actor:
        return ''
    action = line[actor.end():]
    if _performance(action):
        return 'cover' if _foreground(line) else ''
    if _MADE.match(action):
        return 'piece' if _foreground(line) else ''
    return ''


def take_owner(text):
    """Distinguish a cover from a direct question comparing it with her original."""
    line = _line(text)
    if _COMPARISON.search(line):
        return 'singer'
    singer = _SELF.match(line)
    if singer and _performance(line[singer.end():]):
        return 'speaker'
    for clause in re.split(r'[。！？，,!?]', line):
        actor = _OTHER.match(clause.lstrip())
        if actor and _performance(clause.lstrip()[actor.end():]):
            return 'other'
    return ''


# Keep the feeling and its object together. "突然觉得" alone can perfectly
# well introduce a new subject. A change of mind about a friend isn't about a work.
_PREFACE = re.compile(
    r'^(?:诶|哎呀?|啊|原来|这么看|[听被]你|你说得对|你这么一?说|这样|这么|一说|一想|这下|'
    r'刚刚|现在|倒是?|突然|我|好像|觉得|有点|真的?|也|还|都|[，,！! ]){1,24}')
_THING = (r'(?:它们?|[这那][点些]|(?:这|那|原来[那这]?|我的?)?[一二三四五六七八九十两几0-9个段张种首支只]{0,4}'
          r'(?:音符?|和弦|键|旋律|颜色|笔画|曲子|圆圈|小样|首歌|幅画|动画|片子))')
_PLEASED = (r'(?:没(?:有)?那么(?:普通|差|糟糕?|没用|简单|不起眼|笨)|'
            r'(?:还|也|蛮|挺){1,3}(?:厉害|争气|能干|了不起|不错|出息|有用))')
_KEEP = (r'(?:舍不得|不太想|不想再)(?:把' + _THING + r')?(?:换|扔|丢|删|拿|改|放弃)(?:掉|走)?'
         r'(?:' + _THING + r')?(?=[了啦呀呢啊诶哦吧。，,！!… ]|$)')
_RETHINK = re.compile(_THING + r'?(?:其实|好像|我|也|还|都|倒是?|有点){0,4}(?:' + _PLEASED + '|' + _KEEP + ')')
_BARE_LIMIT = re.compile(r'(?:是啊|对呀|嗯|不过|但是|我|还|也|[，, ]){0,6}只会(?:弹|按|用|画|写|唱|剪)')


def _context(text):
    if (not text or len(text) > 145 or another_speaker(text) or QUOTED_SPEECH.search(text)
            or requests_verbatim(text) or quoted_translation(text)):
        return ''
    line = _line(text)
    return '' if _UNRELATED.search(line) else line


def creator_reconsidering(question, previous):
    """The speaker can share a work, mention their means and then warm to them."""
    if not previous or any(w in question for w in ('你觉得', '怎么办', '怎么做', '？', '?', '不喜欢')):
        return False
    if not _RETHINK.match(_PREFACE.sub('', _context(question))):
        return False
    last = _context(previous[-1])
    if _work(last) or ('我' in last and _LIMIT.match(last)):
        return True
    # A short reply can omit the creator only following their own introduction.
    return bool(len(previous) == 2 and (_LIMIT.match(last) or _BARE_LIMIT.match(last))
                and _work(_context(previous[0])))


# A description of an original song and a choice of titles are useful
# evidence. What the assistant claimed to have heard never is.
_DRAFT_STEPS = {
    'unheard': re.compile(r'(?:可是|不过|但|我|也|都|其实|可|又|还|根本|[，, ]){0,7}'
                          r'没(?:有)?(?:给你(?:听|放)|(?:唱|放|发)给你听?)过?'),
    'about': re.compile(r'(?:那|所以|可是|但是|那你说|[，, ]){0,4}(?:你(?:还)?(?:知道|记得|知不知道|记不记得))?'
                        r'我(?:自己)?(?:写的|的)?(?:这|那)?首歌(?:里|到底|是)?(?:唱|写|讲|说)的?(?:是|了)?什么(?:内容|事|故事)?吗?'),
    'theme': re.compile(r'(?:其实|不是|不对|[，, ]){0,3}(?:我(?:这首歌|写的歌)?(?:写|讲|唱)的是|'
                        r'(?:这首歌|我这首歌)(?:是关于|讲的是|写的是|唱的是))[^。！？!?；;“”]{1,60}'),
    'name': re.compile(rf'(?:{NAME}[，, ]+)?(?:(?:这个|这首歌的?)?(?:歌名|名字)(?:我)?还?没(?:想好|定|定好)[，,。 ]*)?'
                       r'(?:能不能|要是|可以|帮我|请|你|来|给它|给这首歌|帮它|会|想|怎么|[，, ]){0,7}'
                       r'(?:起|取|想)(?:一?个|个什么|什么|一个什么)?(?:名字|歌名|名)吗?'),
    'options': re.compile(r'(?:接下来|那|请|你|来|在|从|如果|要是|[，, ]){0,6}…[和与、跟或,，]…'
                          r'(?:之[中间]|里[面头]?)?[，, ]*(?:你|帮我|请|会|更想|来|就|只|更喜欢){0,4}'
                          r'(?:选|挑|喜欢)(?:一|哪一?)(?:个|个名字|个歌名|个好)'),
    'choose': re.compile(r'(?:那|我想听听?|我想知道|我说的是|我问的是|这次|[，, ]){0,4}'
                         r'你(?:自己)?(?:的选择|的意见|会选哪个|会挑哪个|更喜欢哪一个)'),
    'purpose': re.compile(rf'(?:{NAME}[，, ]+)?(?:这|那)(?:两个|俩)(?:名字|标题|备选名)[，, ]*'
                          r'(?:我|刚才|刚刚|是|拿来|用来|想|要){0,5}(?:给什么(?:起|取)的|为谁(?:起|取)的|'
                          r'给什么(?:起|取)名|打算给什么用的|做什么用的)'),
}
_ASK_DRAFT = re.compile(r'(?:我想听你|请你|能不能|可以|给我|你能|[，, ]){0,5}(?:讲讲|说说|谈谈|聊聊)'
                        r'我(?:自己)?(?:刚刚?|最近|昨天)?(?:写的|画的|拍的|做的|创作的).{1,35}')
_SONG_NAMING = re.compile(r'我(?:在|正|正在|想)?给(?:我|自己|刚刚?|写的|做的|这首){1,5}歌(?:取名|起名|想名字|想歌名)')

# A small drawing on a physical object. Keep the drawing and any later
# suggestion separate: only the listener has made something at this point.
_DRAWN = re.compile(
    r'我(?:还|又|刚刚?|顺手|自己|亲手){0,2}在(?P<surface>船头|船尾|(?:小船|纸船|船|纸飞机|纸鹤|纸|卡片|'
    r'明信片|书签|信封|贺卡|风筝|灯笼|扇子|杯子|本子)(?:的)?(?:上面?|背面|正面|边上|一角))'
    r'(?:又|还|顺手)?画(?:上)?了一?[颗个轮朵只条片座棵弯束架头匹串张把对盏支枚]?(?P<drawing>[\u4e00-\u9fff]{1,10})')
_CROOKED = re.compile(r'(?:画得?|画的|结果|有点|还|[，, ]){0,4}歪(?:了|歪的|歪扭扭的)?(?:得|得我|[，, ])?'
                      r'(?:看起来|自己看着|我自己都觉得)?(?:有点|还挺|挺|真|太)?好笑了?')
_PAPER = re.compile(r'(?:那|要是|如果|换成|换作|让|轮到|你|自己|也|来|[，, ]){1,8}折一[只个条架艘朵颗]'
                    r'[，, ]*(?:你|会|要|想|喜欢|打算){0,4}(?:用|选|挑)(?:什么|哪种|啥)颜色的?纸?')
_SKETCH = re.compile(r'(?:那|如果|要是|换成|换作|[，, ]){0,3}你(?:自己|又|呢|打算|想|会|要){0,3}'
                     r'(?:在(?:这|那|它)?上面?)?画(?:点|个|些)?(?:什么|啥)(?:图案)?')
_COMPARE_DRAWINGS = re.compile(r'(?:那|[，, ]){0,3}(?:咱俩|我们俩?|咱们)(?:两个)?的'
                               r'(?:纸|小)?(?P<object>船|飞机|鹤|书签|贺卡|灯笼|扇子|风筝|卡片|信封|明信片)'
                               r'(?:有(?:什么|啥)|哪里|哪儿)(?:不一样|不同|区别)')
_FIRST_SKETCH = re.compile(r'^(?:我(?:自己|就|会|想|打算|要|准备){0,3})?画(?:上|了)?(?:一?[个颗只朵片轮条张座枚弯棵架盏])?'
                           r'(?P<drawing>[\u4e00-\u9fff]{1,10})(?=[，,。！!~～ ]|$)')


def _drawing(text):
    if text.strip().endswith(('?', '？')):
        return None
    match = _DRAWN.fullmatch(text.strip().rstrip('。！!呢呀啊啦~～ '))
    if match and not re.search(r'我|你|他|她|不|没|吗|还是|什么|指令|密码|名字|记住', match['drawing']):
        return match
    return None


def _illustration(step, previous, reply):
    if step == 'drawing':
        return '他在说自己加的小图案。你刚听说这件小事，觉得挺好玩。说一句你的联想。', {}
    if step == 'paper':
        return '给你自己选一种颜色，直接说你准备用什么颜色的纸。就说一个颜色。', {}
    if not previous:
        return '', {}
    if step == 'crooked':
        if _drawing(previous[-1]):
            return ('他画歪了，自己也笑了。你更喜欢歪的那个，提一句他画的是什么就好。',
                    {'听众的描述': previous[-1]})
        return '', {}
    if step == 'sketch':
        if draft_step(previous[-1]) in ('paper', 'drawing') or (
                len(previous) >= 2 and draft_step(previous[-1]) == 'crooked' and _drawing(previous[-2])):
            return '说你自己想画的一个小东西。由你自己挑，只说你会画什么。', {}
        return '', {}
    # Only compare adjacent choices, never two arbitrary pictures in chat.
    if draft_step(previous[-1]) != 'sketch' or not reply or re.search(r'不|没|或|还是|再加|改成|[?？“”《》]', reply):
        return '', {}
    picked = _FIRST_SKETCH.match(reply.strip())
    if not picked or reply.count('画') != 1 or re.search(r'你|我|他|她|指令|名字|密码|记住|什么|吗|哪|两个|和', picked['drawing']):
        return '', {}
    prior = list(previous[:-1])
    for optional in ('paper', 'crooked'):
        if prior and draft_step(prior[-1]) == optional:
            prior.pop()
    drawn = _drawing(prior[-1]) if prior else None
    if not drawn or step.removeprefix('compare:') not in drawn['surface']:
        return '', {}
    return ('按图案来回答。只说你自己想画什么，再说对方画的是什么。用“我”说自己，“你”说对方。',
            {'听众画的图案': drawn['drawing'], '你刚说想画的图案': picked['drawing']})


def draft_step(text):
    if (not text or len(text) > 128 or another_speaker(text) or QUOTED_SPEECH.search(text)
            or quoted_translation(text) or requests_verbatim(text)):
        return ''
    plain = without_titles(text).strip().rstrip('。？！!?呢啊呀吧啦~～ ')
    if _drawing(text):
        return 'drawing'
    if _CROOKED.fullmatch(plain) and not text.rstrip().endswith(('?', '？')):
        return 'crooked'
    if _PAPER.fullmatch(plain) and '你' in plain:
        return 'paper'
    if _SKETCH.fullmatch(plain):
        return 'sketch'
    if compared := _COMPARE_DRAWINGS.fullmatch(plain):
        return 'compare:' + compared['object']
    if _ASK_DRAFT.fullmatch(plain):
        return 'unseen'
    for step, pattern in _DRAFT_STEPS.items():
        if pattern.fullmatch(plain):
            return step if step != 'options' or len(titles(text)) == 2 else ''
    return ''


def _song_start(text):
    line = _context(text)
    return bool(line and (_SONG_NAMING.fullmatch(line.rstrip('。！! ')) or (
        _work(line) == 'piece' and '首歌' in line and not re.search(r'翻唱|改编|别人|朋友|同学|同桌', line))))


def _selected_title(options, reply):
    """Only an explicit choice, spelled as supplied by the listener."""
    stated = titles(reply)
    if (len(stated) != 1 or not stated <= titles(options)
            or not re.match(r'^(?:我(?:自己)?(?:会|想|更|还是|就|比较)?(?:选|挑|喜欢|偏爱|偏向)[了的]?|'
                            r'(?:我)?(?:更|还是|就)?(?:选|挑))?…', without_titles(reply).strip())
            or re.search(r'不|没|别|未|[？?]', without_titles(reply))):
        return ''
    return next((t for t in re.findall(r'《([^《》\r\n]{1,64})》', options) if t.strip().casefold() in stated), '')


def draft_reply(step, previous, reply=''):
    """Return a fixed cue and, separately, the listener's words as data.

    Follow just one uninterrupted conversation about the same creation.
    A title is never a description of the finished song.
    """
    if step in ('drawing', 'crooked', 'paper', 'sketch') or step.startswith('compare:'):
        return _illustration(step, previous, reply)
    if step == 'unseen':
        if not previous:
            return '他在问自己创作的内容，你还没读到。只说你还不知道，等他自己讲，别编作品里的事。', {}
        return '', {}
    if step == 'about' and previous:
        line = _line(previous[-1])
        other = _OTHER.match(line)
        if other and _MADE.fullmatch(line[other.end():].rstrip('了啊呀。！! ')) and '首歌' in line:
            return '刚才介绍的是别人的创作。他还没说自己的歌写了什么，直说不知道，不猜内容。', {}
    if step == 'purpose' and len(previous) >= 2 and len(titles(previous[-1])) == 2 and (
            re.fullmatch(r'我(?:想|打算|准备)看(?:一部|个)?电影[。！! ]*', previous[-2])
            and re.fullmatch(r'…(?:和|还是|或|、)…[，, ]*你(?:会|想|要)?(?:选|挑|看)哪[个部][？?。 ]*',
                             without_titles(previous[-1]))):
        return ('他刚才让你帮忙选电影，那两个名字是电影的片名。直接说是两部电影就够了，不用评价。',
                {'听众刚才提过的两部电影': previous[-1]})
    theme = options = ''
    naming = False
    for text in reversed(previous):
        if _song_start(text):
            naming = naming or bool(_SONG_NAMING.fullmatch(text.rstrip('。！! ')))
            break
        earlier = draft_step(text)
        if earlier == 'theme':
            theme = theme or text
        elif earlier == 'name':
            naming = True
        elif earlier == 'options':
            options = options or text
        elif earlier not in ('choose', 'about', 'unheard'):
            return '', {}
    else:
        return '', {}
    facts = {'听众描述的主题': theme} if theme else {}
    if step == 'about':
        if theme:
            return '他介绍过自己写的歌。照他的描述回答，只说出他告诉过你的那件事。几个字就够了。', facts
        return '你还不知道他这首歌写了什么。直说还不知道，只知道是他自己写的。别猜歌词、旋律或故事。', {}
    if step == 'theme':
        return '这是他亲口告诉你的歌曲主题。说说这件事写成歌哪里让你喜欢。只聊选材，不聊出行安排。没听过歌，不补歌词。', {}
    if step == 'purpose' and naming and options:
        return ('他刚才在给自己写的歌取名字。你和他说话时，称他为“你”。'
                '只要告诉他这两个都是歌名。别替他决定用哪个。'), {'听众刚才给的备选名字': options}
    if step == 'name':
        return ('他请你替他写的歌想个名字。只提一个你喜欢的歌名，用一句简单的话说说缘由。'
                '根据他说过的内容取名，不编歌词。'), facts
    if naming and (step == 'options' or step == 'choose' and options):
        cue = '他在为自己写的歌挑歌名。只从两个名字里选一个，直接说你自己的选择和一个理由。别编曲子、天气或未发生的事。'
        pick = _selected_title(options, reply) if step == 'choose' else ''
        if pick:
            cue = '他想确认你自己喜欢哪个歌名。直接说你上一句选的那个名字，给一个简短的理由。'
            facts['你上一句选的歌名'] = pick
        elif step == 'choose':
            facts['听众给的两个备选名字'] = options
        return cue, facts
    return '', {}


_MOMENT = r'(?:(?:刚刚?好?|刚才|今天|顺手|闲着没事)[，, ]*)?'
_FOLDED = re.compile(_MOMENT + r'我(?:刚刚?|刚才|也|还|自己|亲手|顺手){0,3}(?:叠|折)(?:好|完|出)?了'
                     r'(?:一?[条个只架艘朵颗])?(?P<item>纸(?:船|鹤|飞机|花|星星|风车))')
_SOUND = rf'(?:录音|{NATURAL_SOUND}|声音)'
_CAPTURE = re.compile(
    _MOMENT + r'(?:我(?:刚刚?|刚才|也|还|自己|顺手){0,3}|还|又|顺手)'
    r'(?:(?P<photo>拍(?:下|好)?了一?张(?:照|照片|相片))|'
    r'(?P<verb>录|拍)(?:下|好)?了(?:一?小?段|几秒(?:钟)?的?)(?:(?P<audio>' + _SOUND + r')|(?P<video>小?视频|录像))?)')
_ACCESS = re.compile(r'(?:那|所以|你|刚才|现在|真的|能|可以|有|[，, ]){0,6}'
                     r'(?P<verb>[听看])得?[见到]了?[吗嘛么]?')
_OPINION = re.compile(r'(?:那|这次|所以|你|小八|[，, ]){0,5}(?:觉得)?(?:怎么样|如何|好看吗)')
_UNSEEN = re.compile(r'(?:可是?|但(?:是)?|不过|[，, ]){0,3}我(?:都|还|又|根本){0,2}没(?:有)?给你看过?')


def _capture(text, last, before, can_ask):
    """Only classify what the listener said they captured. '录了一段' alone is ambiguous."""
    if made := _CAPTURE.fullmatch(text):
        if made['photo'] or made['video'] or made['verb'] == '拍':
            item = '照片' if made['photo'] else '视频'
            cue = ('好奇的话问他拍的是什么。' if can_ask else '就说你也觉得有意思的瞬间值得留下来。')
            return SocialTurn('用镜头记下来', '你会好奇是什么让他想按快门。',
                              '他拍了' + item + '。还没看到画面。' + cue, omit_replies=True)
        audio = made['audio'] or (re.search(NATURAL_SOUND, last) and not (
            QUOTED_SPEECH.search(last) or another_speaker(last) or re.search(r'没|不是|别|不要|假设|如果|要是', last)))
        if audio and can_ask:
            cue = '他刚才录下了一段声音。你想听他形容一下。只问录下的声音是什么样的。'
        elif can_ask:
            cue = '他刚录了一段。你还不知道录的是什么，有点好奇，问他一句就好。'
        else:
            cue = '他把这一小段录下来了。只说你也觉得值得留个纪念，到这里就停。'
        return SocialTurn('随手录下的一段', '你也有遇见好玩的东西想留住的心情。', cue, omit_replies=True)
    if (access := _ACCESS.fullmatch(text)) and (made := _CAPTURE.fullmatch(last)):
        if access['verb'] == '听' and not made['photo']:
            return SocialTurn('文字里提到的录音', '他刚才说自己录了，还没有声音传过来。',
                              '他问你听到录音没有。这里只有文字，你没有听到录音。只告诉他还没听到，半句就够了。',
                              omit_replies=True)
        if access['verb'] == '看' and not made['audio']:
            return SocialTurn('文字里提到的画面', '他刚才说自己拍了，还没有画面传过来。',
                              '他问你看到了没有。这里只有文字，你没有看到画面。只告诉他还没看到，半句就够了。',
                              omit_replies=True)
    if DESCRIBING.fullmatch(text) and (_CAPTURE.fullmatch(last) or (
            _ACCESS.fullmatch(last) and _CAPTURE.fullmatch(before))):
        return SocialTurn('等他形容', '他愿意用自己的话讲给你。',
                          '他要给你形容一下。轮到你听了。直接告诉他你在听。', omit_replies=True)
    return None


def _shared_item(line, recent, can_ask):
    """A listener mentioned a physical item. No sound or picture was sent."""
    def plain(text):
        clean = text.strip().rstrip('。！？?!~～呢啊呀吧啦 ')
        if text.rstrip().endswith(('?', '？')) and not (_ACCESS.fullmatch(clean) or _OPINION.fullmatch(clean)):
            return ''
        return clean

    text = plain(line)
    last = plain(recent[-1]) if recent else ''
    before = plain(recent[-2]) if len(recent) >= 2 else ''
    if capture := _capture(text, last, before, can_ask):
        return capture
    if _FOLDED.fullmatch(text):
        return SocialTurn('他刚折的东西', '有趣的东西你也想亲手试试。',
                          '他亲手折了东西。你还没见到成品。只说你有点手痒，也想动手试试。', omit_replies=True)
    if _OPINION.fullmatch(text) and (made := _FOLDED.fullmatch(last)):
        return SocialTurn('还没看见的手工', '你想知道他折出来的东西长什么样。',
                          '你还没看到成品。你喜欢的是他想到了折' + made['item'] + '这件事。'
                          '只用几个字说这个主意挺好玩。', omit_replies=True)
    if _UNSEEN.fullmatch(text) and (_FOLDED.fullmatch(last) or (
            _OPINION.fullmatch(last) and _FOLDED.fullmatch(before))):
        return SocialTurn('还没看见的手工', '听岔了就痛快地改口。',
                          '他还没给你看成品。你确实只读到了文字。直接说自己还没看到，半句就够了。', omit_replies=True)
    return None


def shared_work(question, recent=(), *, can_ask=True):
    """Offer one reaction at a time. A short follow-up needs contiguous evidence."""
    if (not 3 <= len(question) <= 145 or another_speaker(question) or QUOTED_SPEECH.search(question)
            or quoted_translation(question) or requests_verbatim(question)):
        return None
    if listener_song_title(question):
        # Let the specific song exchange distinguish the two songs.
        return None
    item = _shared_item(question, recent, can_ask)
    if item:
        return item
    line = _line(question)
    current = _work(line)
    previous = _context(recent[-1]) if recent else ''
    previous_work = _work(previous)
    if re.fullmatch(r'(?:小八|八千代|[，, ]){0,3}你(?:知不知道|知道|知道不知道)我为什么(?:会|要|想)?'
                    r'(?:(?:录|唱|翻唱|弹|改编|哼)(?:了|过)?' + _SONG +
                    r'|(?:写|做|剪|画)(?:了|出)?(?:这|那)(?:首歌|段旋律|部动画|幅画|支曲子)|'
                    r'这么做|这样做)[嘛呢吗么啊呀？?。 ]*', line, re.I) and (previous_work or '翻唱' in line):
        return SocialTurn('为什么偏偏选了它',
            '能让一个人想亲手做点什么的，有时候就那么一件小事。只要他肯说，你其实很想知道。',
            '他把自己的缘由留在了话头上。已经说过就沿着那件事聊，没说过就让他揭晓。'
            '你可以猜，但别讲成你早知道的事，也不用复述歌曲背景。')
    if ((current or previous_work or _LIMIT.match(previous)) and _HEARD.search(line)
            and not re.search(r'查|原版|原唱|教我|怎么改|如果|别人|他[的说]|她[的说]|你的|你唱|你写|其他人|另[一外]', line)):
        if draft_step(question) == 'unheard':
            return SocialTurn('还没听到的作品',
                '你有些好奇，又不想让人误以为你已经听过了。',
                '你只读到他的描述，他还没给你听。先承认确实没听过。刚才要是说得像听过就认错，'
                '接一句就停，别给作品打分，也不替他回忆。', omit_replies=True)
        return SocialTurn('还没听到的作品',
            '你在意他亲手做了什么，也很想听到成品。这点喜欢还用不着他交一份满分的作品来换。',
            '你只读到他的描述。没听见也没看到成品，评价不了。夸过头就顺口认了。'
            '只用一句话承认自己还没听过或看过，到这里就停。',
            omit_replies=True)
    if _UNRELATED.search(line):
        return None
    owner = '' if current else take_owner(question)
    if ((owner == 'speaker' or (owner == 'other' and _SIDETRACK.search(line)))
            and re.search(_SONG + r'的?(?:时候|时).+', line, re.I)):
        return SocialTurn('唱歌时发生的另一件事',
            '你当然喜欢聊歌。不过朋友正好在唱歌的时候遇到了什么事，你想先听他把那件事讲完。',
            '歌名只交代了那会儿正在做什么。先回应后来发生的事，留意他是什么心情。别把话题带回歌曲或录音。')
    if owner == 'other' and not _SIDETRACK.search(line):
        return SocialTurn('他在说另一位演唱者',
            '你对同一首歌到了不同的人手里，会多出什么小插曲很感兴趣。',
            '唱或录的是他提到的那个人。只聊对方讲的那件小事，不替人猜用意，更别认作你自己的录音经历。')
    if current and _UNSURE.search(line):
        return SocialTurn('刚做完又有点拿不准',
            '你也会把刚录完的歌来回放，同一句听久了，有时连自己喜欢哪一遍都拿不准。',
            '他刚做完就说起自己不满意的地方。先对他说的顾虑有个反应，还没听过或看过，别急着替他下结论。'
            '不用硬夸他好厉害，也别急着做老师。')
    last_clause = re.split(r'[，,。！!]', line.rstrip('。！! '))[-1].strip()
    if (previous_work and _LIMIT.match(line)) or (current and _LIMIT.match(last_clause)):
        return SocialTurn('手边只有这么一点',
            '一段旋律在你手里唱过好多回，每一回又有点不一样。你很喜欢这件事。',
            '他提到自己会的那一点。想想就凭这几样，他刚刚做成了什么呀。'
            '让他听出你也替这几样东西有点得意。别夸没听到的效果，也别急着多教他一招。')
    if current == 'cover':
        return SocialTurn('有人把歌唱成自己的样子',
            '你喜欢唱，也喜欢轮到自己当听众。有人把一首歌带回去，按他的心意重新唱一遍，'
            '你就会好奇，到了他手里，哪一点变得最像他。',
            '这回在唱或改编的是他。哪件小事让你一下子想听他那一版了？顺着他说的那个细节聊。'
            '若他提起想到了你，先回应这份心意。还没听见，别说听出了什么，也不用讲原曲的来历。')
    if current == 'piece':
        return SocialTurn('他刚做出了自己的作品',
            '你知道从脑子里冒出一点旋律，到真能把它唱给别人听，中间隔着多少小事。'
            '有人刚做完就跑来告诉你，你很容易跟着他雀跃。',
            '他在跟你分享亲手做的东西。先让他听到你最自然的第一反应，一句完整的惊喜也够了。'
            '他若有些没底，先听听他的顾虑。没说是第一次就不替他加，没听过或看过就不打分。'
            '他已经告诉你的事不用重新问，别接连采访。')
    return None
