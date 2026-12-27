"""Small, curated public character library; no network or user-provided rules."""
import json
from functools import lru_cache
from pathlib import Path
import re
import sys

from app.ai_perspective import perspectives
from app.ai_posters import poster_habit
from app.ai_song_exchange import song_link
from app.ai_story import (IROHA_SCENES, before_departure, focused_topics, iroha_followup, iroha_scene, journey_followup,
                          linked_moment, origin_followup, origin_memory, return_motive, return_song,
                          reunion_topics, song_followup, story_moments, unrelated_voyage)
from app.ai_taste import TASTE, her_food_question, her_food_turn
from app.ai_turn import (QUOTED_SPEECH, addressed_question, expand_previous, reference_scope, singing_now, titles,
                         without_declined_detail, without_titles)

OUTLOOK_HEADING = '【从经历延伸出的日常偏好】'
SOURCES_HEADING = '【资料来源】'


@lru_cache(maxsize=1)
def load_knowledge():
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
    path = root / 'assets/ai/yachiyo_knowledge.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or not isinstance(data.get('sources'), dict) or not isinstance(data.get('entries'), list):
            raise ValueError('Invalid character library')
        if not isinstance(data.get('checked_on'), str):
            raise ValueError('Missing reference date')
        sources = data['sources']
        for source in sources.values():
            if not isinstance(source, dict) or not all(isinstance(source.get(k), str) for k in ('title', 'kind', 'access')):
                raise ValueError('Invalid source')
            if source.get('url') is not None and not isinstance(source['url'], str):
                raise ValueError('Invalid source URL')
        for entry in data['entries']:
            if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) for k in ('id', 'title', 'text', 'kind')):
                raise ValueError('Invalid entry')
            if not isinstance(entry.get('sources'), list):
                raise ValueError('Missing entry sources')
            if not entry['sources'] or any(not isinstance(s, str) or s not in sources for s in entry['sources']):
                raise ValueError('Unknown source')
            if 'locator' in entry and not isinstance(entry['locator'], str):
                raise ValueError('Invalid source locator')
            for key in ('chat_text', 'chat_intro', 'recall'):
                if key in entry and (not isinstance(entry[key], str) or not entry[key].strip()):
                    raise ValueError('Invalid story excerpt')
            if entry.get('scope', 'story') not in ('story', 'production'):
                raise ValueError('Invalid knowledge scope')
        return data
    except (OSError, ValueError, TypeError):
        return {'checked_on': '', 'sources': {}, 'entries': []}


_WRITING_ROLE = re.compile(
    r'(?:谁|哪一?位)(?:(?:给|替|为|帮)(?:…|[这那]首歌?|你|八千代))?(?:[作谱编写]的?曲|[作写填]的?词)(?!典|语|汇|牌)'
    r'|(?:歌词|曲子|[词曲])(?:分别|各自|最初|到底)?(?:是|由)?(?:谁|哪一?位)(?:写|作|谱|填|编)的?'
    r'|(?:谱曲|填词|作曲|作词|编曲)(?:者|人)?(?:分别|各自|都)?(?:是|有|由|为)?(?:谁|哪一?位)'
    r'|(?:歌词|曲子|词|曲)的?作者(?:分别|各自|都)?(?:是|有|由|为)?(?:谁|哪一?位)')
_ROLE_FOLLOWUP = re.compile(
    r'(?:那|那么|还有|至于)?(?:…|[这那]首歌?)?的?(?:现实[中里]?的?)?(?:词曲|作词|作曲|谱曲|填词|编曲|署名)'
    r'(?:人|者|作者)?(?:呢[？?。]?|[？?])')
_SONG_ORIGIN = re.compile(r'(?:那|这首歌?|那首歌?)?(?:到底|最早|最初)?是?谁(?:写|创作)的[啊呀呢吗？?。]*')
_WRITER = r'(?:彩[叶葉]|[辉輝]夜|你|她)'
_COLLABORATORS = (_WRITER + r'(?:自己|当时|那时|当年|也|有|还|曾经|一起){0,3}'
                  r'(?:(?:给|替|帮|为|和|跟)' + _WRITER + r'(?:一起|共同|也)?)?')
_STORY_WRITING = re.compile(
    _COLLABORATORS + r'(?:[写作填谱编](?:了|过|的|着)?(?:(?:…|[这那]首歌)的?)?'
    r'(?:歌词|曲子|[词曲])(?!典|语|汇|牌)|写给(?:了)?[你她])'
    r'|(?:歌词|曲子|[词曲])(?:是|由)?' + _COLLABORATORS + r'[写作填谱编]的'
    r'|(?:彩[叶葉]|[辉輝]夜)(?:自己)?(?:的(?:曲子|歌词)|写的(?:歌|曲子)?(?=$|[呢吗吧啊呀，,。！？!?]))')
_SONG_EVOLUTION = re.compile(
    r'(?:怎么|怎样|如何|慢慢|后来|最终|最后|什么时候)(?:才|就|一步步|逐渐|慢慢|又|会|能|是){0,3}'
    r'(?:变成|成了|变为|写成|改成|唱成|演变)|(?:手镯|分别后).{0,16}(?:变成|成了|变为|唱成|演变)')
_SONG_STORY_DETAILS = re.compile(
    r'彩[叶葉]|[辉輝]夜(?!姬)|手镯|分别后|故事|剧情|设定|原作|小说|变奏|创作过程|经历|来历|怎么写|'
    r'由来|八千年|重逢|台下|当时|写给|送给|唱给|闭环|出道[时前后]|感受|心情|对你|在你心里')
_CREDIT_DETAIL = re.compile(
    r'词曲|署名|作词|作曲|谁(?:写|创作|唱)|编曲|演唱者|原唱|(?:现实[中里]?的?|实际|真正的?|原)作者')
_WORK_TITLE = re.compile(r'《([^《》\r\n]{1,64})》')
_WRONG_SONG = re.compile(
    r'(?:不是问|不问|不聊|别提|不是说)(?:这首歌?)?《(?:remember|リメンバー)》(?=[，,。；;])'
    r'|(?:和|跟)《(?:remember|リメンバー)》(?=无关|没关系)'
    r'|不是《(?:remember|リメンバー)》(?=[，,]?\s*(?:而?是|我问|我说))')


def _song_subject(text):
    """Keep the title boundary for topic changes. Never rewrite the user's message."""
    text = re.sub(r'(?<![a-z0-9])remember\s+me(?![a-z0-9])', '另一首歌', text)
    text = re.sub(r'(?<=[a-z0-9])remember|remember(?=[a-z0-9])', '…', text)
    if '《' not in text:
        return text
    text = _WRONG_SONG.sub('另一首歌', text)

    def exact_title(match):
        title = match[1].strip()
        if title not in ('remember', 'リメンバー') and ('remember' in title or 'リメンバー' in title):
            return '《其他作品》'
        return match[0]
    return _WORK_TITLE.sub(exact_title, text)


def _song_role(scope):
    plain = QUOTED_SPEECH.sub('', without_titles(scope)).strip()
    return bool(_WRITING_ROLE.search(plain) or _ROLE_FOLLOWUP.fullmatch(plain))


def _song_credit(scope):
    """Only apply after a request for production data, with a known song as subject."""
    return _song_role(scope) or bool(_CREDIT_DETAIL.search(QUOTED_SPEECH.sub('', without_titles(scope))))


def _production_requested(question):
    """Only the user's current question can opt into real-world credits."""
    if ('先看' in question or '先找' in question) and poster_habit(addressed_question(question)):
        return False
    q = QUOTED_SPEECH.sub('', without_titles(reference_scope(question.casefold())))
    role = _song_role(q)
    creative_context = role and any(w in q for w in ('彩叶', '彩葉', '辉夜时', '帮你', '写给你'))
    story = any(word in q for word in ('故事里', '故事中', '设定里', '设定中', '剧情里', '剧情中', '小说里', '小说中',
                                       '原作里', '原作中', '剧中'))
    if ((creative_context or story)
            and not any(word in q for word in ('现实', '幕后', '实际', '制作团队', '声优', '配音', '署名', '演职员表'))):
        return False
    if role:
        return True
    if re.search(r'(?:作词|作曲|编曲|词曲|署名)(?:者|人)?(?:分别|各自|都)?(?:是|有|由|为)?(?:谁|哪[些位几]|什么人)'
                 r'|谁(?:给|为)[^，。！？]{0,32}?(?:作词|作曲|编曲)|(?:创作|词曲|制作)署名', q):
        return True
    # 给谁唱的 asks about a recipient. Only a separate 谁唱的
    # (or an explicit credit request) should open production details.
    if re.search(r'(?:(?<![给为向对])|(?<=认为))谁唱的|谁(?:才)?是(?:这首歌的?)?原唱|'
                 r'原唱(?:者)?(?:究竟|到底)?(?:是|有)?(?:谁|哪一?位|呢)', re.sub(r'\s+', '', q)):
        return True
    return any(word in q for word in (
        '实际作者', '真正的作者', '原作者', '制作人员', '制作团队', '制作公司', '制作人',
        '声优', '配音', '饰演', '演员表', '导演', '版权', '职员表', '词曲作者', '演唱者',
        '作词是谁', '作曲是谁', '编曲是谁', '谁作词', '谁作曲', '谁编曲',
        'credits', 'composer', 'lyricist', 'voice actor', 'real world', 'real-world')) or (
        '现实' in q and any(word in q for word in (
            '作者', '谁', '歌手', '制作', '作词', '作曲', '编曲', '演唱', '署名', '演员')))


CHAT_BASE_IDS = {'identity', 'world', 'relationship_boundary', 'uncertainty'}
CHAT_TOPICS = (
    (('你的性格', '你什么性格', '你性格', '你是什么样的人', '你平时是什么性格', '你的脾气', '你也会搞怪', '你喜欢恶作剧'), {'temperament'}),
    (('你下播以后', '你下播之后', '私下的你', '你私下', '台下的你', '舞台上的你', '直播时的你'), {'stage'}),
    (('彩叶向你道谢', '彩叶说的隧道', '海蛞蝓的故事'), {'novel_meeting'}),
    (('看什么片', '看哪部', '看啥片', '选片', '挑片', '忘年交'), {'novel_movie_taste'}),
    (('remember', 'リメンバー', '你的出道曲', '八千代的出道曲'), {'remember', 'remember_memory'}),
    (('松饼', '鬆餅', 'pancake'), {'novel_pancakes', 'pancake_memory'}),
    (('彩叶', '彩葉', '喜欢谁', '喜歡誰'), {'iroha', 'iroha_affection'}),
    (('辉夜', '輝夜', '身份', '你的过去', '你的過去', '你的经历', '你的經歷'), {'kaguya', 'identity_reveal', 'future_individuality'}),
    (('fushi', 'doge', '海蛞蝓'), {'fushi', 'fushi_reveal'}),
    (('月读', '月讀', '月夜见', '月夜見'), {'novel_connection'}),
    (('八千代杯', '八千代盃', '合战', 'kassen', '黑玛瑙'), {'cup', 'kassen', 'novel_play'}),
    (('你玩游戏', '你输了', '你想赢', '你会输'), {'novel_play'}),
    (('舞台', '登台', '演出', '你也会紧张', '你第一次上台', '你上台前'), {'novel_stage_nerves'}),
    (('彩叶的朋友', '真实和芦花', '真実', '芦花', '彩叶的母亲', '彩叶的妈妈', '彩叶的父亲',
      '彩叶的爸爸', '彩叶的哥哥', '朝日'), {'friends_family'}),
    (('你睡觉', '你也要睡', '休眠', '你休息'), {'novel_rest'}),
    (('外形', '形象', '幼版', '你的衣服', '衣袖', '你的和服', '你的发簪', '你的双马尾', '发环', '小小的八千代'), {'appearance'}),
    (('捕鱼', '绳文', '大虾', '鲶鱼', '烤鱼', '两天两夜', '讲了两天'), {'sea_supper'}),
    (('海边的孩子', '海边那个', '沙滩', '那个孩子', '第一个朋友'), {'shore_child'}),
    (('喜欢过谁', '喜欢过的人', '喜欢过别人', '喜欢过其他', '卖花', '歌人', '花魁'), {'people_met'}),
    (('酒吧', '原光竹', '机场的朋友', '机场告别', '机场那'), {'airport_friend'}),
    (('第一个网页', '做网页', '写网页', '第一次上网', '访问量', '万维网', 'hello, world', '月读的由来', '创建月读', '建立月读'), {'first_site'}),
    (('第一场演唱会', '第一次开演唱会', '首场演唱会', '第一次演唱会', '最早的演唱会', '在月读第一次登台'), {'first_show'}),
    (('蛋包饭', '寿司', '拉面', '做饭', '做菜', '你想吃', '你会做什么吃'), {'cooking'}),
    (('花火', '烟花大会', '浴衣', '向日葵', '彩叶约你'), {'invitation'}),
    (('竹取物语', '竹取物語', '好结局', '坏结局', '悲剧结尾', '圆满结局'), {'story_end'}),
    (('泥鳅', '模仿秀', '捞鱼舞'), {'silly_dance'}),
)


_PLAZA = r'(?:月[读讀]|月夜[见見]|ツクヨミ)(?:的?(?:整[个体]|那张|那幅|那块|整个世界|世界)?的?(?:大?地图|地圖|全貌|外轮廓))?'
_SHAPE = (r'(?:形状|形狀|轮廓|外形|造型|形态|样子|模样|长什么样|长啥样|像什么|像啥|圆形|圆的|扁的|松饼|鬆餅|'
          r'(?:什么样|啥样|(?<=成)[这那]样)(?=[的呢吗呀啊嘛吧？?。!！ ]*$))')
_PLAZA_SHAPE = re.compile(
    rf'{_PLAZA}(?:的|从上面看|从空中看|从天上看|俯视|看上去|看起来|远远看|整体|到底|又|也|原来|你|会|是|有|什么|哪种|什么样|'
    rf'这么大|那么大|长得|简直|就是|偏偏|要|一张|一叠|一整张|一大张|像不像|像|圆圆的|从高处看|热乎乎的|大|了|'
    rf'怎么会想到|怎么想到|是怎么想到|怎么想起来|为什么想|会想|想把它|当初|把它|把它的地图|要把它|'
    rf'是?怎么(?:设计|画|做)的|从地[图圖]上看|'
    rf'那种|这种|怎么|为什么|为啥|这么|那么|做成|弄成|画成|设计成|建成|一个|张|一块|块|这个|那个|这样|那样|[，, ]){{0,9}}{_SHAPE}'
    rf'|{_PLAZA}的?(?:设计)?(?:原型|外观|灵感)|{_PLAZA}(?:是|你|当时|又|到底){{0,4}}(?:照着|仿照|参照|模仿|参考)的?(?:什么|啥)'
    r'|(?:月[读讀]|月夜[见見]|ツクヨミ)的?大?地[图圖](?:是|你|当时|又|到底){0,4}(?:怎么|如何)(?:设计|画|构思|做)(?:出来)?[的呢呀啊？?。!！ ]*$'
    rf'|(?:什么形状|什么样子|什么造型|松饼形(?:状)?|鬆餅形)(?:的|来做|来设计|做成|设计成)?{_PLAZA}')
_SHAPE_FOLLOWUP = re.compile(rf'(?:那|所以|当时|你|又|为什么|为啥|怎么|地图|地圖|是|要|会|设计成|做成|弄成|选|选择|选了|这样|那样|'
                             rf'那个|这个|这种|那种|什么|的|看起来|从上面看|从空中看){{0,9}}{_SHAPE}[的呢呀啊吗？?。!！ ]*')
_SHAPE_REASON = re.compile(r'(?:那|所以|你|当时|又|是){0,4}(?:为什么|为啥|怎么)(?:会|想|想到|要|这么|这样|那么|那样){1,5}'
                           r'(?:做|设计|画|选|安排|想的|设计的|画的)[的呢呀啊吗？?。!！ ]*')
_SHARED_MEAL = re.compile(r'(?:那|所以|后来|原来|是|因为|就是){0,4}(?:你们(?:俩)?|你?(?:和|跟)(?:彩[叶葉]|她)|彩[叶葉](?:跟|和)你)'
                           r'(?:那时候|当时|后来|真的?|有|还想|想|有没有|再|一起|去|一起去){0,5}'
                           r'吃(?:过|了|到|到了|过它|过这个|过那个)?[吗么呀啊呢？?。!！ ]*')
_PANCAKE_PARTNER = re.compile(
    r'(?:那|所以)?(?:你|八千代)(?:最早|那时候|当时|以前|是|曾经)?(?:和|跟)谁(?:一起)?吃(?:过|的|了)?(?:松饼|鬆餅)[的呀啊呢？?。!！ ]*')
_PANCAKE_TASTE = re.compile(
    r'(?:那|所以|对了[，, ]*)?(?:你|(?:小八|八千代)[，, ]*你?)(?:自己|是不是|真的|也|还|一直|很|最|特别|现在){0,4}'
    r'(?:喜欢|喜不喜欢|爱|爱不爱)(?:吃)?(?:松饼|鬆餅)[吗么吧呀啊呢哦？?。!！~～ ]*')
_PANCAKE_REASON = re.compile(
    r'(?:那|所以)?(?:(?:小八|八千代)[，, ]*)?你?(?:为什么|为啥|怎么)(?:你|会|一直|这么|那么|特别|最|很){0,4}'
    r'(?:喜欢|爱)(?:吃)?(?:松饼|鬆餅)[的呀啊呢哦？?。!！~～ ]*')
_FOOD_PREFERENCE = '你喜欢松饼。随口问你爱吃什么，按自己的口味聊就好。'
_CANON_CHECK = re.compile(r'(?:这|那|这个|所以|真的?|也|算|是|在){0,5}(?:官方|原作|小说|公式书)(?:里|中|的|有|真的?|也|'
                          r'明确|直接|提到|讲过|写过|写了|说过|说了|解释过|交代过|设定|记载|原因|理由|动机|过|了|的){1,8}'
                          r'[呢呀啊吗么？?。!！ ]*')


_ABOUT_HER = re.compile(r'(?:那|所以|是|这么做|这样画|你|才|真的?){0,4}因为(?:彩[叶葉]|她)[吗么嘛呀啊吧？?。 ]*')
_MAP_EVIDENCE = re.compile(
    r'(?:(?:这个?|那个?|是|有|有没有|在|真[的假]|你是认真的?吗|[，, ]){0,5}(?:官方|原作|公式书|原著|主创)'
    r'(?:里|在|有|真|提到|提过|明确|这么写|这样说|说法|设定|说明|直接|写死|写过|写到|写|解释过|的|理由|原因|出处|依据|过|了){1,9}'
    r'|真的假的[，, ]*(?:有|有没有)(?:资料|依据|出处))[吗呢么呀啊？?。 ]*')
_BODY_AT_SHOW = re.compile(r'你(?:的身体|自己|本人)?(?:现在|以前|那时候|当时|到底|还|不是|真|也|说过|说|真的|在后台|的时候|怎么|又|没法|没有|都|能|不能|真能|[，, ]){0,9}'
                           r'(?:吃不了|吃不到|吃不着|不能吃|没法吃|能吃|可以吃)'
                           r'(?=(?:东西|这[种张块份]|松饼|鬆餅|食物|[了的吗啊呀么呢嘛吧？?。！，, ]|$))|后台.{0,12}想.{0,4}吃')
ACTUAL_MEAL = re.compile(r'厨房|盘[子里]|餐桌|桌上|杯子|碗里|商城|下单|我刚买|付款|网购|我家(?:的|里)|我买|我的早餐|'
                         r'配方|开店|摊位|(?:松饼|鬆餅)[店摊]|店里|食谱|多少钱|烤箱|我做的|'
                         r'(?:买|煎|烤|点|卖|摊|食堂|餐馆)(?:来|回|刚|过|好|里|上){0,3}的')
_PANCAKE_DAY = re.compile(r'平底锅|想要一份|想吃我做|今天吃|这顿|家里|自己.{0,3}做|我.{0,4}做松饼|'
                           r'会做松饼|给我做|做松饼要|买面粉|最后一[张块片份个]|只剩|松饼券|松饼图[片案]|糖浆|抹酱|早餐|现实里|自己刚买|'
                           r'我家|我.{0,3}不吃|别再?提|别聊|不想聊|翻面|加热|平常吃')


_UNABLE_THEN = re.compile(r'(?:那|那个|时候|你|当时|后台|以前|为什么|怎么|又|会|也|还|就|不能|不能再|不是|都|你说|自己|却){1,8}'
                           r'(?:吃不到|吃不了|不能吃|没法吃|吃不着)(?:东西|松饼)?[了的么吗呢呀啊？?。 ]*')
_MAP_AFTER = re.compile(r'(?:你|所以|才|就|把|画成|做成|设计成|弄成|这个|地图|地圖|那张|[，, ]){1,7}'
                        r'(?:松饼|鬆餅)(?:是|不是|因为|彩[叶葉]|故意|特意|有意|选|选中|的){1,8}[么吗呢呀啊？?。 ]*')


_RECORDING_MEAL = re.compile(
    r'你(?:当时|那次|在|在忙着){0,3}(?:录(?:制)?\s*(?:《?(?:remember|リメンバー)》?|这首歌|那首歌|歌)|录音棚|录音)'
    r'(?:时|的时候|那会儿|那天|前|后|里|[，, ]|也|还|真|能|能不能|可以|不是|不能|没法){0,8}'
    r'吃(?:了|过|到|不了|不到)?(?:东西|松饼|鬆餅)[了的吗么嘛呀啊呢吧？?。!！ ]*$', re.I)


def recording_meal(text):
    return bool(_RECORDING_MEAL.search(text) and not QUOTED_SPEECH.search(text))


def _plate_not_plaza(q):
    q = q.replace('鬆餅', '松饼')
    return ('松饼' in q and (ACTUAL_MEAL.search(q) or _PANCAKE_DAY.search(q)) and not re.search(
        r'辉夜|彩叶|彩葉|她们|她答应|你当时|你以前|做给你|八千年|官方|设定|小说|后台|地[图圖]|能不能吃|你们', q))


def plaza_shape(query):
    line = without_titles(query)
    if not re.search(r'月[读讀]|月夜[见見]|ツクヨミ', line) or _plate_not_plaza(line) or re.search(
            r'松饼(?:店|摊|券|多少钱|价格|图片|图案|在哪里|配方|做法|食谱)', line):
        return False
    return bool(_PLAZA_SHAPE.search(line) or re.search(
        rf'(?:松饼|鬆餅).{{0,8}}(?:设计|画出|画了|造出|做出)(?:了|这个)?{_PLAZA}', line))


_BREAKFAST_STOP = re.compile(r'(?:先|那|好啦|我们|这次|暂时|我|现在){0,4}(?:不想|别|不要|不)(?:再)?[提聊说讲](?:这张|那张|这个|那个)?(?:松饼|鬆餅)[啦了吧呀啊嘛 ]*')
_FOCUS_WORDS = re.compile(r'^(?:(?:小八|八千代)[，, ]*)?(?:顺便|我|其实|还|就|现在){0,4}(?:想问你|想问一?下|问一下|想问|想知道|请问|问你个问题)[，, ]*')
_STORY_ANCHOR = re.compile(r'彩[叶葉]|[辉輝]夜|月[读讀]|月夜[见見]|ツクヨミ|remember|リメンバー|八千年|你们|你以前|你当时', re.I)


def food_story_scope(text):
    """Keep a meal in the transcript without letting it select a second story."""
    if '松饼' not in text and '鬆餅' not in text:
        return text
    parts = re.split(r'[，,。；;！!\n]\s*', text, maxsplit=6)
    # A title or a quoted line may itself contain a comma.
    if QUOTED_SPEECH.search(text) or any(part.count('《') != part.count('》') for part in parts):
        return text
    kept = [p for p in parts if not _BREAKFAST_STOP.fullmatch(p) and not (
        _plate_not_plaza(p) and not _STORY_ANCHOR.search(p))]
    if len(kept) == len(parts):
        return text
    other = '，'.join(p for p in kept if p).strip()
    if not other:
        return '' if _BREAKFAST_STOP.fullmatch(text.strip('。！! ')) else text
    if _STORY_ANCHOR.search(other):
        return _FOCUS_WORDS.sub('', other)
    return text


def map_choice_cue(question, previous):
    """Separate the place's outline from why she wanted a gathering place."""
    if any(w in question for w in ('公式书', '依据', '官方', '原作', '设定', '资料', '后台', '能吃', '怎么做松饼',
                                     '别讲', '不想', '不用提', '你先别', '开店', '现实', '剧组', '制作组')):
        return ''
    question = food_story_scope(question)
    shape = plaza_shape(question) or (previous and plaza_shape(previous[-1]) and _map_detail(question))
    linked = previous and plaza_shape(previous[-1]) and (
        _SHAPE_REASON.fullmatch(question) or _SHARED_MEAL.fullmatch(question)
        or _ABOUT_HER.fullmatch(question) or _MAP_AFTER.fullmatch(question))
    if not shape and not linked:
        return ''
    if linked or re.search(r'为什么|为啥|怎么想到|怎么会|怎么想|怎么设计|怎么画|先想到|灵感|偏偏|因为|初衷|才把|怎么(?:做|弄|建)成|特意给', question):
        if linked and _SHARED_MEAL.fullmatch(question):
            return ('他问起一起吃松饼的那天。那时候你还叫辉夜，坐在你身边的是彩叶。说一点自己惦记的事就好，'
                    '不编口味和没说过的话，也不用再把地图讲一遍。')
        return ('他在问你怎么会想到这一张松饼。你还记得和彩叶坐在一桌吃松饼的快乐。'
                '凭着这点私心，把盘子里的快乐放到整个世界那么大，是你会想试一试的事。'
                '从一顿饭聊到当初的异想天开。要分两句就让后一念接着前一句冒出来，用你自己的话说。'
                '你在跟他聊彩叶，别把他当成彩叶。')
    return ('他想看清月读长什么样。先从高处看整张地图，告诉他你把它做成了什么形状。'
            '像分享一个他可能没注意过的趣处，余下的故事等他来问。')


def _map_detail(q):
    q = re.sub(r'^(?:不对[，, ]*)?我(?:问你|问|想问|说)的是', '', q)
    return bool(_SHAPE_FOLLOWUP.fullmatch(q) and any(
        w in q for w in ('地图', '地圖', '形状', '形狀', '轮廓', '做成', '设计成', '弄成')))


# The project treats Remember as Iroha's introduction to Yachiyo. The novel
# supports earlier familiarity, but does not date her very first listen.
IROHA_SONG_READING = '《Remember》是彩叶认识八千代的第一首歌。遇见辉夜以前，她就很熟悉这首歌了。'
_EARLY_SONG = re.compile(r'最先|最早|最初|最开始|一开始|第一(?:首|次|回)|头一(?:回|首)|先听|早就|原来就')
_DISCOVERY = re.compile(r'(?:认识|知道|了解(?:到)?|接触到?|注意到|喜欢上)(?:了|的|过)?(?:你|八千代)')
_HEARD = re.compile(r'听(?:见|到|过|了|的是|的)?(?:过|的)?(?:第一首)?(?:你|八千代)')
_FIRST_SOURCE = re.compile(
    r'(?:那|所以|这件事|这点)?(?:能从|可以从)?(?:原作|原著|小说|书里|官方|公式书)(?:里|中)?'
    r'(?:真的?|有|明确|直接|也|就|能|可以|这样|这么){0,4}'
    r'(?:明说|说|写明|写|提到|证实|证明|确认|确定)(?:过|了)?(?:.{0,10}第一首歌?)?[了的吗么嘛呀啊呢？?。!！ ]*')
_SONG_FOLLOWUP = re.compile(
    r'(?:那|所以|可是|原来|它|后来|当时|最初|一开始|本来|是|这首歌|那首歌){0,4}'
    r'(?:(?:谁|你|她|彩[叶葉]|[輝辉]夜)?(?:最初|又|是|当时|后来)?(?:写|唱)给了?(?:谁|你|她|彩[叶葉]|[輝辉]夜)听?'
    r'|(?:你|她|彩[叶葉]|[輝辉]夜)(?:又|是|最初|第一次){0,3}什么时候(?:才|又)?听(?:见|到)的?'
    r'|(?:她|彩[叶葉])(?:是|又|到底|最早|第一次|在){0,3}什么时候(?:才|就)?(?:认出|听出|发现)了?(?:这段|那段|同一段)?旋律)'
    r'[的呀啊呢嘛吗了？?。!！ ]*')


def _iroha_song(query, previous=''):
    """Use Iroha as the listener, never the user or a person in another story."""
    q = query.casefold().replace('彩葉', '彩叶')
    if _changed_subject(q) or any(w in q for w in (
            '演唱会', '现场', '我和彩叶', '彩叶和我', '我跟彩叶', '我第一次听', '我最早听', '彩叶的朋友', '我朋友')):
        return False
    if (any(w in previous.casefold() for w in ('remember', 'リメンバー', '你的出道曲'))
            and not _changed_subject(previous.casefold())
            and re.fullmatch(r'(?:那|所以)?彩叶(?:最早|最初|一开始)?是?怎么(?:认识|知道)(?:你|八千代)的?[呢啊呀?？。 ]*', q)):
        return True
    if '彩叶' in q:
        subject = q.split('彩叶', 1)[1]
    elif (re.search(r'彩[叶葉]', previous) and not re.search(r'朋友|同学|同事|别人|另一个', previous)
          and re.match(r'^(?:那|所以|原来)?她', q)):
        subject = q.split('她', 1)[1]
    else:
        return False
    if not re.search(r'歌|哪一?首|remember|リメンバー', q):
        return False
    return bool((_DISCOVERY.search(subject) and (_EARLY_SONG.search(q) or re.search(r'哪一?首|通过|从哪', subject)))
                or (_HEARD.search(subject) and _EARLY_SONG.search(subject)))


def _topic_ids(query, previous=frozenset()):
    ids = story_moments(query)
    if not ids and origin_memory(query):
        ids.add('moon_curiosity')
    scene = iroha_scene(query, previous)
    if scene:
        ids.add(scene)
    for words, matches in CHAT_TOPICS:
        if any(word in query for word in words):
            ids.update(matches)
    if 'shore_child' in ids and re.search(
            r'(?:我|朋友|同学|同桌|同事)(?:自己)?(?:刚|在|昨天|今天|也|刚刚)?(?:写的|画的|拍的|认识的|遇到的|碰到的|故事里|小说里)'
            r'[^。？！?!]{0,12}(?:海边|沙滩|那个孩子)|(?:海边|沙滩)(?:的|那个)?孩子是我(?:写|画|拍|认识)的', query):
        ids.remove('shore_child')
    if her_food_question(query):
        ids.add('pancake_memory')
    if plaza_shape(query) or _PANCAKE_PARTNER.fullmatch(query) or _PANCAKE_REASON.fullmatch(query):
        ids.add('pancake_memory')
        # Neither the backstage exchange nor the origin of the virtual
        # gathering place explains what its map looks like.
        if not any(w in query for w in ('后台', '演出', '吃不了', '能吃')):
            ids.discard('novel_pancakes')
        if not any(w in query for w in ('创建', '建立', '初衷', '愿望', '孤独', '广场')):
            ids.discard('novel_connection')
    # Her taste helps when choosing a film. It is not evidence for what happens
    # in an unrelated film the user is describing.
    if (any(word in query for word in ('电影', '電影', '片子'))
            and not re.search(r'(?:电影|電影|片子)[里中]?的?(?:结尾|结局|結尾|結局|片尾|片头|开头)', query)
            and any(word in query for word in ('选', '挑', '想看', '想和你看', '爱看', '喜歡', '喜欢',
                                                '偏好', '推荐', '看什么', '看哪', '一起看', '看部'))):
        ids.add('novel_movie_taste')
    if any(word in query for word in ('八千年', '8000年')):
        if not ids and ('朋友' in query or ('遇到' in query and any(w in query for w in ('人', '谁')))):
            ids.update(('shore_child', 'airport_friend'))
        elif not ids or (ids <= {'kaguya', 'identity_reveal', 'future_individuality', 'iroha', 'iroha_affection'}
                         and any(word in query for word in ('小事', '趣事', '从哪', '怎么过'))):
            ids.update(('sea_supper', 'people_met'))
    if '彩叶' in query and any(w in query for w in ('爸爸', '父亲', '哥哥', '妈妈', '母亲', '真实')):
        ids.add('friends_family')
    if '握手会' in query and any(w in query for w in ('彩叶', '八千代', '你们', '你当时', '那次', '隧道', '迷你', '变小')):
        ids.add('novel_meeting')
    if 'novel_meeting' in ids:
        # The handshake, the onstage reunion and the much later handclasp
        # are different occasions. Preserve explicit comparisons.
        if not any(w in query for w in ('后来', '区别', '比较', '另一次', '重逢后')):
            ids.difference_update(('hands_reunited', 'iroha', 'iroha_affection'))
        if '海蛞蝓的故事' in query and not any(w in query for w in ('fushi', '是谁', '指谁')):
            ids.difference_update(('fushi', 'fushi_reveal'))
    if scene:
        ids.difference_update(_GENERIC)
        ids.difference_update(IROHA_SCENES - {scene})
    return focused_topics(ids)


def _production_topics(query):
    """Require both the work in question and a request about its production."""
    selected = set()
    official = any(w in query for w in ('超时空辉夜姬', '超かぐや姫', '八千代', '公式书', '设定集'))
    if ((official or any(w in query for w in ('ex-otogibanashi', '你演唱', '你唱', '你的主题')))
            and any(w in query for w in ('主题歌', '主题曲', 'ex-otogibanashi'))
            and any(w in query for w in ('什么', '哪首', '吗', '叫啥', '谁', '介绍', '来源', '查一下', '出处', '主唱', '演唱者'))):
        selected.add('theme')
    if ((official or any(w in query for w in ('你的', '你这身', '你穿', '你衣服')))
            and any(w in query for w in ('衣服', '衣袖', '服饰', '服装', '和服', '造型', '花魁'))
            and any(w in query for w in ('设计灵感', '灵感来自', '设计来源', '参考了什么', '参考的是', '设计原型',
                                          '设计理念', '造型来源', '设计思路', '初期稿', '设计参考'))):
        selected.add('visual_motifs')
    if ((official or any(w in query for w in ('你的', '你唱', '你在', '你录', '你演唱', '你现场')))
            and any(w in query for w in ('现场版', '音源版', '背景直播'))
            and any(w in query for w in ('区别', '差别', '不同', '怎么处理', '怎么录', '配音', '公式书', '真的录', '台词'))):
        selected.add('live_delivery')
    return selected


SONG_REFERENCES = ('这首歌', '那首歌', '认出旋律', '听出旋律', '旋律重合', '我第一次听', '我听这首', '我每次听',
                   '第一次听到它', '我听的时候', '我那时候听', '单曲循环它')
SONG_PAUSE = ('不再唱', '不唱了', '不怎么唱', '没再唱', '很久没唱', '传达到了', '使命完成',
              '传到了', '传给谁', '传给了谁', '升降机')
_STOPPED_SONG = re.compile(
    r'^(?:你)?(?:怎么|为什么)(?:你)?(?:有)?(?:很久|很长时间)都没(?:有)?唱|'
    r'(?:那阵子|那段时间|当时|后来|当年|那时|唱腻了才)(?:你|怎么|为什么|一直|很久|都|才|突然){0,4}'
    r'(?:不唱|没唱|停唱)|(?:你|八千代)(?:是不是)?(?:不唱|停唱).{0,18}(?:是不是|难道|因为).{0,6}(?:腻|唱烦|唱厌)')
ANOTHER_STORY = ('再讲一个', '再讲一件', '再说一件', '换一件', '换个故事', '还有吗', '还有一件', '还有呢')
_SHOW_TOPICS = {'first_show', 'remember', 'remember_memory', 'concert_wait'}
_AUDIENCE = ('第一次就来', '第一场就', '哪场', '第几场', '多少场', '很多场', '台下', '观众席', '观众里',
             '认出她', '认出彩叶', '找到她', '找到彩叶', '看见她', '看见彩叶', '她会来', '她来了',
             '化身', '头像', '初始形象', '那只猫', '哥哥的账号', '朋友的形象', '等到她', '等了几场')
_SEEKING = re.compile(r'(?:你|八千代)(?:那时(?:候)?|当时|后来|真的?|终于|有没有|一直|还|都|在|一边唱一边){0,5}'
                      r'(?:(?:找|等到|见到|见过|碰到)(?:了|过)?(?:她|彩[叶葉])(?!们|的)|(?:找|等)(?:的是)?谁(?!的))')
_OTHER_WITNESS = re.compile(r'(?:我|我们|朋友|同事|同学)(?:也|那天|还|又|刚|刚才|好像|终于|已经|后来){0,4}'
                            r'(?:认出|看见|找到|见到|等到|在台下|在观众席)')
_SONG_DETAIL = re.compile(r'^(?:那|所以|后来|当时|你|她|又|是|怎么|怎样|为什么|什么时候|从何时){0,6}'
                          r'(?:变奏|改编|编曲|填词|作词)(?:的|了|呢|吗|啊|几次|多少次|多久|[？?。 ]|$)')
_SOURCE_FOLLOWUP = re.compile(
    r'^(?:请|能不能|可以|能|麻烦你)?(?:帮我|给我)?(?:查一?下|查查|核对一?下|找一?下|找找|看看|看一?下)?'
    r'(?:那|这段|这句|这件事|这个|这些|这|是|在|出自|书里|小说里?|有|给我|看下|的){0,6}'
    r'(?:出处|来源|依据|哪一?章|哪一?页|哪一?段|哪里写|哪写|出自哪|在哪里写)'
    r'(?:儿|里|呢|呀|啊|吗|了|的|是|什么|在哪|吧|[?？。！! ])*$')


def _intro_turn(question, history):
    previous = history[-1] if history else ''
    if _iroha_song(question, previous):
        return True
    if previous and (_SOURCE_FOLLOWUP.fullmatch(question) or _FIRST_SOURCE.fullmatch(question)
                     or _CANON_CHECK.fullmatch(question)):
        # A source check after an abbreviated question needs the same distinction
        # between our interpretation and what the book explicitly establishes.
        return (_iroha_song(previous, history[-2] if len(history) >= 2 else '')
                or song_link(previous, history[-3:-1], checking=True) == 'first')
    return False


def _changed_subject(q):
    return (('《' in q and 'remember' not in q and 'リメンバー' not in q)
            or any(w in q for w in ('另一首', '换一首', '换首', '别的歌', '新歌', '我朋友', '我写的歌',
                                    '另外一首', '另外那首', '下一首', '不是这首', '其他歌', '别的曲子', '换歌',
                                    '片尾曲', '片头曲', '主题曲', '插曲', '主题歌',
                                    '换个话题', '不聊这个', '别提了', '别聊了', '播客', '有声书', '广播剧')))


def _followup(q):
    if _changed_subject(q):
        return False
    if expand_previous(q):
        return True
    if _SOURCE_FOLLOWUP.fullmatch(q) or _FIRST_SOURCE.fullmatch(q) or _CANON_CHECK.fullmatch(q):
        return True
    if q.startswith(ANOTHER_STORY):
        return bool(_ASK_AGAIN.fullmatch(q))
    why = re.match(r'那?(?:为什么|为啥)', q)
    if why:
        rest = q[why.end():].strip('啊呀嘛呢哦，,？?！!。… ')
        return not rest or rest.startswith(('她', '他', '你', '这样', '那样', '会这样', '会那样', '会这么', '会那么'))
    if _STOPPED_SONG.search(q) or any(w in q for w in SONG_PAUSE) or q.startswith(('你当时', '那你当时', '你那时候', '那你后来',
                                                       '当时你', '那次你', '那你为什么', '那你怎么想')):
        return True
    return q.startswith(('后来', '然后', '接着', '再讲', '继续', '那时候',
                         '怎么回事', '那你呢', '能展开', '详细点', '讲详细', '那首歌', '这首歌', '那后来',
                         '那当时', '那她', '那他', '她是怎么', '什么时候发现', '那现实中', '那作词', '那作曲',
                         '这件事', '那件事', '他呢', '她呢', '他后来', '她后来', '所以呢', '她还记得', '那她还记得',
                         '那十年后', '十年后她', '那后来她', '那你们', '她当时', '那结果呢', '那成功了',
                         '你真忘', '那你真忘', '你是装的', '真忘了', '装的吧')) or any(
        word in q for word in SONG_REFERENCES + ('它的来历', '那段经历', '这段往事', '有出处吗'))


_GENERIC = {'iroha', 'iroha_affection', 'kaguya', 'identity_reveal', 'future_individuality', 'emotional_reveal'}
_DIALOGUE_FOLLOWUP = ('她跟你', '她对你', '她怎么', '她为什么', '她说了', '她当时', '她喜欢吗', '你怎么回',
                      '你怎么答', '你说了什么', '你们后来', '那会儿', '这时候', '她呢', '这时你', '她什么反应')
_OWN_DAY = re.compile(r'^(?:那|后来|然后|其实|对了|说起来|刚好|结果|今天|昨天|这两天|上周|刚才|八千代|完了|[，,！! ])*'
                      r'(?:我(?:的|家|朋友|同事|同学|同桌|也|刚|昨天|今天|明天|在|最近|自己|这次|第一次|上周|以前|做|烤|煎|把|不小心把|居然把'
                      r'|和(?!你)|跟(?!你)|觉得自己|感觉自己)'
                      r'|(?:做|煎|烤)[^，,。！？!?]{1,10}(?:的时候|时)[，, ]*我'
                      r'|(?:今[早晚天]|昨天|刚刚?|上周)在)')
_FOOD_NAME = r'(?:松饼|鬆餅|pancakes?|蛋包饭)'
_EVERYDAY_MEAL = re.compile(
    r'^(?:八千代|那|对了|完了|结果|今天|昨天|这两天|现在|刚才|早上|晚上|[，,！! ]){0,6}'
    r'(?:(?:我(?:最近|每天|平时|也|都|刚刚?|已经|还|又|现在|突然|晚上|准备|打算){0,5}'
    r'(?:想|要|去|拿|试着)?[买吃做煎烤点馋]|(?:好|真|突然|特别|很)?想[吃做煎烤买]|刚刚?[吃做买煎烤]|[吃做煎烤买]了|怎么[做煎烤])'
    rf'[^你她，,。！？!?]{{0,14}}{_FOOD_NAME}'
    rf'|(?:我(?:的|这)|第|这|那|一|两|张|块|个|份|盘|锅){{0,5}}{_FOOD_NAME}'
    r'(?:刚刚?|居然|竟然|还是|又|都|不是|并非|没|[，, ]){0,3}(?:被|让|摔|掉|飞|糊|烫|煎糊|烤糊|翻到|没做|怎么[做煎烤]|的做法))')


def missing_story_subject(question):
    """Flag short, unanchored story follow-ups in an otherwise empty trial."""
    q = question.strip().casefold()
    if '《' in q or _changed_subject(q) or _topic_ids(q):
        return False
    if song_followup(q) in ('lyrics', 'melody', 'writing', 'recipient', 'heard', 'sender', 'duration',
                            'meaning', 'creator', 'motive'):
        return True
    reference = re.match(r'^(?:那|所以|然后|后来|可是|但是)?[，, ]*(?:[她他它]|[那这]首歌|[这那]件事|你们俩)', q)
    if not reference:
        return False
    return _followup(q) or bool(re.search(r'谁|哪|为什|为啥|怎么|什么时候|多久|几[天年次]|[吗呢么？?]', q))


def sharing_daily_life(q):
    """A new first-person subject outranks a coincidental story keyword."""
    if not (_OWN_DAY.match(q) or _EVERYDAY_MEAL.match(q) or TASTE.fullmatch(q.strip(' ，,。！!~～…'))):
        return False
    return not any(w in q.casefold() for w in (
        '彩叶', '辉夜', '月读', '八千年', 'remember', 'リメンバー', '你的', '你会', '你也', '你当时',
        '你以前', '你喜欢', '你为什么', '你怎么', '你想看', '你自己想看', '给我讲', '讲讲', '想听你',
        '你们一起', '你们俩', '你和她', '你跟她', '聊聊你', '说说你',
        '你说过', '我想看哪', '选哪', '帮我选', '推荐', '在小说'))


_DECLINED_STORY = re.compile(
    r'(?:好啦|那|这次|今天|我|现在|暂时|先|已经|真的|[，, ]){0,6}'
    r'(?:不想(?:再)?听|不听|别(?:再)?[说讲提聊]|不要(?:再)?[说讲提聊]|不聊)(?:你|你的|你自己|你自己的)?'
    r'(?:以前|从前|过去|小时候|八千年里|往事|故事)(?:的|那些|这些|发生的|讲过的){0,3}'
    r'(?:事情?|故事|经历|往事|趣事|糗事)?[了吧呀啊。!！~～ ]*')


def declined_story(q):
    return bool(_DECLINED_STORY.fullmatch(q.strip()))


def _advance_topic(q, previous, last_question=''):
    """Resolve an elliptical follow-up from the preceding user's subject only."""
    if declined_story(q):
        return set()
    q = food_story_scope(q)
    if not q:
        return set()
    if _plate_not_plaza(q):
        # With no punctuation the song can still be the point of the sentence.
        return _topic_ids(re.sub(r'松饼|鬆餅', '', q)) if re.search(r'remember|リメンバー', q) else set()
    if sharing_daily_life(q) and not (previous & _SHOW_TOPICS and any(w in q for w in SONG_REFERENCES)
                                      and not _changed_subject(q)):
        return set()
    if _changed_subject(q) or unrelated_voyage(q) or _OTHER_WITNESS.search(q) or any(w in q for w in (
            '我家', '我的猫', '我的头像', '我的账号', '我昨天', '我今天', '别再提', '咱俩', '咱们', '我的朋友')):
        return _topic_ids(q)
    if recording_meal(q):
        return {'novel_pancakes'}
    explicit = _topic_ids(q, previous)
    if (not re.search(r'谁|食谱|官方|记得我|我家|我朋友|你们|吃什么|吃了多少|彩叶|辉夜', q)
            and (_BODY_AT_SHOW.search(q) or _UNABLE_THEN.fullmatch(q))
            and ('松饼' in q or 'pancake_memory' in previous or 'novel_pancakes' in previous or '后台' in q)):
        return {'novel_pancakes'}
    if explicit & IROHA_SCENES:
        return explicit
    reunion = reunion_topics(q, previous, last_question)
    if reunion:
        return (explicit - _GENERIC) | reunion
    concert = explicit & _SHOW_TOPICS or (not explicit - _GENERIC and previous & _SHOW_TOPICS)
    if (('演唱会' in q and '彩叶' in q and not explicit - _GENERIC)
            or (concert and (any(w in q for w in _AUDIENCE) or _SEEKING.search(q)))):
        return (explicit - _GENERIC) | {'concert_wait'}
    if not previous:
        return explicit
    if previous & {'time_accident', 'remember_story'} and (return_song(q) or song_followup(q) == 'bracelet'):
        return {'remember', 'remember_story'}
    if 'pancake_memory' in previous:
        if _SHARED_MEAL.fullmatch(q) or (_PANCAKE_TASTE.fullmatch(last_question)
                                        and re.fullmatch(r'那?(?:为什么|为啥)[呢呀啊？?。 ]*', q)):
            return {'pancake_memory'}
        if _MAP_EVIDENCE.fullmatch(q) or ((_SHAPE_REASON.fullmatch(q) or _ABOUT_HER.fullmatch(q)
                or _MAP_AFTER.fullmatch(q)) and (plaza_shape(last_question) or _map_detail(last_question))):
            return {'pancake_memory'}
    if previous.intersection({'pancake_memory', 'novel_connection'}) and _map_detail(q):
        return {'pancake_memory'}
    scope = reference_scope(q)
    # Retain the subject for the next follow-up even when this reply only
    # needs the singer's present feelings and omits the historical material.
    if not explicit and 'remember' in previous and singing_now(scope, on_song=True):
        return {'remember', 'remember_memory'}
    if 'remember' in previous and not explicit - _GENERIC:
        if expand_previous(q):
            return {'remember', 'remember_story', 'remember_memory'}
        if (_song_role(scope) or _SONG_ORIGIN.fullmatch(scope) or _STORY_WRITING.search(without_titles(scope))
                or _SONG_EVOLUTION.search(without_titles(scope))
                or ('现实' in scope and re.search(r'谁(?:写|谱|填|作|编|创作)', scope))):
            return {'remember', 'remember_story'}
        step = song_followup(scope)
        if step == 'meaning':
            return {'remember', 'remember_memory'}
        if step == 'next' and any(w in scope for w in ('后来', '然后')):
            # The next event may be the performance, after the years of variations.
            return {'remember', 'remember_story', 'remember_memory'}
        if step or _SONG_FOLLOWUP.fullmatch(scope) or _SONG_DETAIL.match(scope):
            return {'remember', 'remember_story'}
    if not explicit and 'remember' in previous and _production_requested(scope) and _song_credit(scope):
        return {'remember', 'remember_memory'}
    if _STOPPED_SONG.search(q) or any(w in q for w in SONG_REFERENCES + SONG_PAUSE):
        return explicit | (previous & {'remember', 'remember_memory'})
    if explicit - _GENERIC:
        return explicit
    if len(q) <= 56 and not any(w in q for w in ('我', '自己家', '现在想聊', '换个')):
        scene = linked_moment(q, previous)
        if scene:
            return scene
        if q.startswith(_DIALOGUE_FOLLOWUP):
            return previous
    return previous if not explicit and _followup(q) else explicit


_ANECDOTES = ('sea_supper', 'first_site', 'airport_friend', 'shore_child', 'first_show', 'people_met')
_EARLY_EARTH = ('old_nickname', 'cafe_name')
_FUNNY_STORIES = ('sea_supper', 'silly_dance', 'invitation', 'first_site')
_ASK_STORY = re.compile(
    r'(?:八千代[，, ]*)?(?:那|对了[，, ]*)?(?:能不能|能|可以|想听|我想听)?'
    r'(?:给我|跟我|和我)?(?:说说|讲讲|说一说|讲一讲|[说讲]点|[说讲]?一?[个件段])?你'
    r'(?:(?P<early>小时候(?:在地球上?)?|刚(?:到|来)地球(?:的时候|那会儿?|时)?|刚被彩叶捡到(?:的时候|时)?)'
    r'|以前|从前|过去|自己(?:经历过)?)(?:的|有没有|有|遇到过|做过|有没有遇到过|闹过|有没有闹过)?'
    r'(?:什么|啥|一件|一个)?(?:(?:好玩|有趣|好笑)的(?:小事|事情?|故事)|趣事|笑话|糗事)'
    r'(?:[，, ]*(?:你)?一直想(?:说|讲)(?:却|但)?没(?:说|讲)(?:成|完))?[过吗么呀啊呢嘛吧啦哦。！？!?~～… ]*')
_ASK_AGAIN = re.compile(r'(?:(?:再[讲说来]|再?换)(?:一?[件个段])(?:别的|好玩的|有趣的)?(?:小事|趣事|故事)?|还有(?:一件|吗|呢|没有|别的|其他的))'
                        r'[吗么呀啊呢嘛吧啦哦。！？!?~～… ]*')
_OPEN_MEMORY = re.compile(
    r'(?:八千代[，, ]*)?(?:那|这次|现在)?(?:我想听听?|想听听?|(?:你)?(?:能不能|能|可以|愿意)?'
    r'(?:跟我|给我|和我)?(?:讲讲|讲一讲|说说|说一说|讲|说|聊聊|聊一聊))'
    r'(?:点|个|一件|一段|一些|一个)?你(?:自己)?的?(?:一段|一件|一个)?'
    r'(?:(?P<early>小时候|刚来地球时|刚到地球时)(?:的)?(?:事|事情|故事|经历)|'
    r'往事|过去|故事|(?:以前|从前|过去)的(?:事|事情|故事|经历))'
    r'[吗么呀啊呢嘛吧啦哦。！？!?~～… ]*')


def _story_choices(q):
    invitation = _ASK_STORY.fullmatch(q)
    if invitation:
        if invitation['early']:
            return _EARLY_EARTH
        return ('invitation', 'silly_dance') if '糗事' in q else _FUNNY_STORIES
    invitation = _OPEN_MEMORY.fullmatch(q)
    if invitation:
        return _EARLY_EARTH if invitation['early'] else _ANECDOTES
    return ()


def _conversation_topics(question, context, replies):
    """Replay only recent user subjects, including successive requests for another story."""
    previous = set()
    used = set()
    stories = _ANECDOTES
    lines = context.casefold().splitlines()[-10:]
    for index, text in enumerate(lines + [question]):
        q = _song_subject(text.strip())
        topics = _advance_topic(q, previous, lines[index - 1] if index else '')
        if _intro_turn(q, lines[:index]):
            topics = (topics - _GENERIC - {'remember_memory'}) | {'remember', 'remember_story'}
        if her_food_turn(q, lines[:index]):
            topics = {'pancake_memory'}
        invitation = _story_choices(q)
        if invitation:
            # An invitation to remember being a child on Earth shouldn't
            # drift into her much later life as a performer.
            stories = invitation
            used.clear()
        if invitation or (used and (topics == previous or not topics) and _ASK_AGAIN.fullmatch(q)):
            if index == len(lines):
                # Recent responses may exclude an anecdote, never introduce a fact.
                used.update(_topic_ids(replies.casefold()))
                if '网页' in replies or '访问统计' in replies:
                    used.add('first_site')
            topic = next((name for name in stories if name not in used), None)
            topics = {topic} if topic else set()
            used.update(topics)
        elif {'sea_supper', 'people_met'} <= topics:
            stories = _ANECDOTES
            used.add('sea_supper')
        elif used and not topics.isdisjoint(stories):
            used.update(topics.intersection(stories))
        else:
            used.clear()
        previous = topics
    return previous


def _map_followup(q):
    return _SHAPE_REASON.fullmatch(q) or _SHARED_MEAL.fullmatch(q) or _map_detail(q)


def _own_history(q):
    if (_story_choices(q) or origin_memory(q) or return_motive(q) or iroha_scene(q)
            or _PANCAKE_PARTNER.fullmatch(q) or _PANCAKE_REASON.fullmatch(q)):
        return True
    plain = QUOTED_SPEECH.sub('', without_titles(q))
    return ('你' in plain and any(w in plain for w in ('回地球', '回到地球', '返航', '回程', '陨石', '回溯装置'))
            and 'time_accident' in story_moments(plain))


def story_scopes(question, context):
    """Keep topic-specific habits with the same user subject that selects a memory."""
    q = question.casefold().strip()
    if _own_history(q) or plaza_shape(q):
        return {'story'}
    if not context:
        return set()
    again = _ASK_AGAIN.fullmatch(q)
    shape = _map_followup(q)
    if not (again or shape or song_followup(q) or journey_followup(q) or _followup(q) or '飞船' in q
            or origin_followup(q) or iroha_followup(q) or '你们' in q
            or _STORY_WRITING.search(q)
            or _SONG_DETAIL.match(q) or _SONG_FOLLOWUP.fullmatch(q) or _SONG_ORIGIN.fullmatch(q)
            or _SONG_EVOLUTION.search(q)):
        return set()
    topics = _conversation_topics(q, context, '')
    if 'remember' in topics:
        return {'music'}
    if (topics & {'moon_curiosity', 'time_accident'} or topics & IROHA_SCENES
            or 'pancake_memory' in topics and (shape or _followup(q))
            or again and topics.intersection(_EARLY_EARTH + _FUNNY_STORIES + _ANECDOTES)):
        return {'story'}
    return set()


def invited_history(question, previous=()):
    """A preference for everyday chat yields to an invitation and its own follow-ups."""
    q = QUOTED_SPEECH.sub('', question.casefold().strip())
    if not q or sharing_daily_life(q) or declined_story(q):
        return False
    if _own_history(q) or any(w in q for w in (
            '你以前', '你过去', '你的过去', '你的往事', '你小时候', '你当时', '那时候', '当时你', '你们俩',
            '彩叶', '彩葉', '辉夜', '輝夜', '八千年', '月读', 'remember', 'リメンバー', '重逢')):
        return True
    if _changed_subject(q):
        return False
    if any(s in q for s in ('你第一次', '你刚来', '你的地图', '你的出道曲', '讲讲', '说说')) and _topic_ids(q):
        return True
    if previous and (_followup(q) or _map_followup(q) or origin_followup(q) or iroha_followup(q) or journey_followup(q)
                     or q.startswith(_DIALOGUE_FOLLOWUP) or _ASK_AGAIN.fullmatch(q)
                     or song_followup(q) or linked_moment(q, _topic_ids(previous[-1].casefold()))):
        last = previous[-1].casefold().strip()
        if any(word in last for word in ('别提', '别总提', '别老提', '别再提', '别讲', '别聊', '别总讲', '不想听')):
            return False
        return bool(_conversation_topics(last, '\n'.join(previous[:-1]), '')
                    and _conversation_topics(q, '\n'.join(previous), ''))
    return False


def select_knowledge_entries(prefs, *, question='', context='', recent_replies=''):
    q = question.casefold().strip()
    production = _production_requested(q)
    more = _production_topics(reference_scope(q))
    q = food_story_scope(q)
    story_query = q.replace('超时空辉夜姬', '') if more else q
    selected = _conversation_topics(story_query, context, recent_replies)
    selected.update(more)
    if 'remember' in selected and any(
            word in q for word in ('讲讲', '讲一讲', '聊聊', '聊一聊', '介绍', '说说', '详细', '完整', '来历', '由来', '怎么来', '创作',
                                    '怎么写', '谁写', '沿革', '闭环', '写给', '唱给谁', '展开', '旋律', '认出', '听出',
                                    '发现', '什么时候知道', '作曲', '变成你的出道曲')):
        selected.add('remember_story')
    if 'remember' in selected and not production:
        scope = reference_scope(q)
        step = song_followup(scope)
        if step in ('thinking', 'meaning'):
            selected.add('remember_memory')
        if (step in ('writing', 'finish', 'thinking', 'creator', 'motive')
                or _song_role(scope) or _STORY_WRITING.search(without_titles(scope))
                or _SONG_EVOLUTION.search(without_titles(scope))):
            selected.add('remember_story')
    if 'remember' in selected and (_STOPPED_SONG.search(q) or any(w in q for w in SONG_PAUSE)):
        selected.add('remember_backstage')
        # The audience reunion, handshake meeting and backstage question are
        # three different encounters. Don't conflate them in a short reply.
        if not wants_sources(q) and not any(w in q for w in ('重逢', '台下', '握手', '相见', '详细', '完整')):
            selected.difference_update(('remember', 'remember_memory'))
    if production:
        if 'remember' in selected:
            selected.add('production_remember')
            scope = reference_scope(q)
            if _song_credit(scope) and not _SONG_STORY_DETAILS.search(without_titles(scope)):
                # An explicit, narrow credit request does not need the fictional
                # creation process, performance or reunion. The next turn can.
                selected.difference_update(('remember', 'remember_memory', 'remember_story', 'remember_backstage'))
        if any(word in q for word in ('配音', '声优', '演员', '饰演', 'voice actor')):
            selected.add('production_cast')
    selected.update(CHAT_BASE_IDS)
    return [e for e in load_knowledge()['entries'] if e['id'] in selected
            and (production or e['id'] in more or e.get('scope') != 'production')]


def wants_sources(question):
    question = reference_scope(question)
    return (bool(_SOURCE_FOLLOWUP.fullmatch(question.strip()) or _FIRST_SOURCE.fullmatch(question.strip())
                 or _CANON_CHECK.fullmatch(question.strip()) or _MAP_EVIDENCE.fullmatch(question.strip()))
            or (plaza_shape(question) and any(word in question for word in ('公式书', '官方', '主创', '原作')))
            or _production_requested(question) or any(
        word in question.casefold() for word in (
            '出处', '来源', '参考资料', '页码', '出自哪', '小说哪一章', '小说哪一页', '搜索', '查一下',
            '查查', '查证', '核实', '联网', '网页链接',
            'source', 'citation', 'search', 'look up', 'verify')))


def continued_story(prefs, question):
    """A request to go on can recover one named public story, never a new subject."""
    if (not question or len(question) > 220 or wants_sources(question)
            or QUOTED_SPEECH.search(question) or declined_story(question)):
        return None
    if titles(question) - {'remember', 'リメンバー'}:
        return None
    # First person can introduce an invitation. It cannot establish a joint
    # memory, a listener's own song or who a relative was singing to.
    plain = re.sub(r'(?:给|跟|向)我(?=[讲说聊介])|告诉我|我(?:还|很|就)?想(?:听|知道)|我(?:很|非常|好)?喜欢(?:你的)?',
                   '', without_titles(question))
    # A listener's friend still blocks recall. Her own explicitly identified
    # acquaintance is part of the public story. Keep the original for lookup.
    plain = re.sub(r'你在酒吧认识的(?:那[个位]|一[个位])?朋友', '你在酒吧认识的人', plain)
    if re.search(r'我|别再?|不想|不用|不要|假如|要是|如果|朋友|同学|同事|妈妈|爸爸|'
                 r'记住|以后|同名|续写|仿写|录音|第.{0,5}秒|翻唱|练习|编一', plain):
        return None
    entries = select_knowledge_entries(prefs, question=question)
    base = [item for item in entries if item['id'] in CHAT_BASE_IDS]
    candidates = [item for item in entries if item['id'] not in CHAT_BASE_IDS and item.get('scope') != 'production']
    if not candidates:
        return None
    focus = story_focus(question, entries)
    if focus:
        single = next((item for item in candidates if item.get('recall') == focus), None)
        if single:
            return base + [dict(single, chat_text=focus)]
    if not (invited_history(question) and re.search(
            r'说说|聊聊|讲讲|讲一讲|说一说|当时|小时候|为什么|是怎么|怎么会|故事|谁写|写给谁|后来', plain)):
        return None
    if len(candidates) == 1:
        return base + candidates
    story = next((item for item in candidates if item['id'] == 'remember_story'), None)
    if {item['id'] for item in candidates} <= {'remember', 'remember_story', 'remember_memory'}:
        if not story and '故事' in plain:
            story = next((item for item in load_knowledge()['entries'] if item['id'] == 'remember_story'), None)
        if story and story.get('recall'):
            return base + [dict(story, chat_text=story['recall'])]
    return None


def story_fragment(story, spoken):
    """One beat of the selected public account. A reply can only skip a beat.

    The compact recall sometimes omits a subject or spans several millennia.
    Spell out the participants here. Never use words from a reply as facts.
    """
    topic = story['id']
    if topic == 'remember_story':
        if re.search(r'变奏|出道曲|出道的歌', spoken):
            return '你在台上寻找彩叶。真正见到她时，你原以为自己会哭，却笑着唱完了歌。'
        if re.search(r'陨石|航行事故|飞船出事|(?:到|回|在|落).{0,4}(?:八千|8000)年前', spoken):
            return '在地球上漫长的岁月里，你把彩叶唱给你的歌变奏了无数次。后来它成了你的出道曲《Remember》。'
        return '你听见彩叶唱给你的歌后，一心想回到她身边。返程发生了航行事故，你意外到了八千年前的地球。'
    if topic == 'sea_supper':
        if re.search(r'虾|寿司', spoken):
            return '你又想起了月夜才捉得到的大鲶鱼。用柴火一烤，油就滋滋地往外冒。'
        return '你跟绳文人一起捕鱼时见过一种长胡子的大虾，没煮就通红。你当时就想拿它做寿司。'
    if topic == 'old_nickname':
        return '彩叶捡到了你。你给彩叶起了个外号叫老爷爷。这个外号来自《竹取物语》里捡到公主的老翁。'
    if topic == 'shore_child':
        return '你当时听得懂那孩子的话，难的是你自己没法顺畅地发出声音。你用动作和那孩子一起玩。'
    if topic == 'first_site':
        return '你给自己写的网页做了访问统计，好奇有没有人来看。'
    if topic == 'first_start':
        return '你觉得十年一眨眼就过去了。可第一次启动实验前，先等不及的却是你自己。'
    if topic == 'time_accident':
        return '飞船撞上陨石，时间回溯装置坏了。你嫌算法经不起意外，忽然想起负责这个算法的就是你自己。'
    return story.get('recall') or story.get('chat_text') or story['text']


def short_story_detail(topic, spoken=''):
    """Keep a question about one role separate from the rest of the timeline."""
    stage = {
        'stage_nerves': ('你跟彩叶一起登台前也紧张过。你还把这件事告诉了彩叶。',
                         '想起那次一起登台。就说你也紧张过，当时和谁说了。'),
        'stage_listener': ('你上台前告诉彩叶，自己也会紧张。',
                           '问的是你当时跟谁说的。只回答她的名字。'),
        'stage_worry': ('上台前你担心大家玩得不尽兴。',
                        '他说的是你当时紧张的原因。只说自己担心什么。'),
    }
    if topic in stage:
        fact, hint = stage[topic]
        entries = [dict(e, chat_text=fact) if e['id'] == 'novel_stage_nerves' else e
                   for e in load_knowledge()['entries'] if e['id'] in CHAT_BASE_IDS or e['id'] == 'novel_stage_nerves']
        return entries, hint + '用一句第一人称口语。' + fact
    ids = {'old_nickname', 'cafe_name'} if topic == 'naming_pair' else {topic}
    entries = [e for e in load_knowledge()['entries'] if e['id'] in CHAT_BASE_IDS or e['id'] in ids]
    if topic == 'unclear_song':
        return entries, ('刚才还提到了别的歌。先问他指的是哪一首。只问一句简短的话，不报歌名。'
                         '你还不知道他说的歌，问完就停。')
    if topic == 'unclear_speaker':
        return entries, '听众刚换了话题，没说谁开不了口。只问一句他指的是哪两个人，不给人加经历。'
    if topic == 'naming_pair':
        names = {'old_nickname': '彩叶的外号是老爷爷。这个外号是小时候的你给她起的。',
                 'cafe_name': '你小时候的名字是辉夜。这个名字是彩叶给你取的。'}
        entries = [dict(e, chat_text=names[e['id']]) if e['id'] in names else e for e in entries]
        return entries, ('他把两个称呼弄混了。只说两个人的称呼，用第一人称。'
                         '我小时候叫辉夜，彩叶的外号叫老爷爷。别重讲故事。')
    item = next(e for e in entries if e['id'] == topic)
    fact = story_fragment(item, spoken)
    if topic == 'cafe_name':
        fact = '在咖啡馆里，彩叶给你取了辉夜这个名字。你高兴得自己又念了好几遍。'
    elif topic == 'shore_child':
        fact = '海边的孩子每天都来找你玩。' + fact
    if topic in ('shore_child', 'remember_story'):
        entries = [dict(e, chat_text=fact) if e is item else e for e in entries]
    return entries, ('只回答他问的这一点。用一句自然的第一人称口语转述下面的事。'
                     '分清谁做了什么，别续写。\n' + fact)


def story_focus(question, entries):
    """One sourced memory for a direct invitation to tell a story, never a fixed line."""
    question = without_declined_detail(question)
    if _iroha_song(question) or return_motive(question) or return_song(question):
        return ''
    if song_followup(question) and any(e['id'] == 'remember_story' for e in entries):
        return ''
    if not wants_sources(question) and not any(w in question for w in (
            '还会唱', '还想唱', '还唱吗', '以后', '别讲', '不要讲', '不想听', '完整', '详细', '时间线')):
        backstage = next((e for e in entries if e['id'] == 'remember_backstage'), None)
        if backstage:
            return backstage.get('recall', '')
    if wants_sources(question) or any(w in question for w in (
            '详细', '完整', '所有', '全部', '沿革', '具体时间', '时间线', '别讲', '不要讲', '不想听',
            '认出', '重合', '听出', '发现', '为什么', '后来呢', '讲过', '说过了')):
        return ''
    if any(e['id'] == 'remember_story' for e in entries) and any(w in question for w in (
            '写给', '唱给', '谁写', '怎么写', '作曲', '作词', '闭环', '父亲', '握手', '重逢', '台下',
            '演唱会', '找她', '唱完', '时间顺序', '创作', '哪一段', '最初', '什么时候', '从哪')):
        return ''
    if _ASK_AGAIN.fullmatch(question.strip()):
        return next((e['recall'] for e in entries if 'recall' in e and e['id'] not in ('remember_story', 'sea_supper')), '')
    if not _story_choices(question.strip()) and not any(w in question.replace('说起来', '') for w in (
            '讲讲', '讲一讲', '讲给我', '聊聊', '聊一聊', '说一说', '说说', '介绍', '说起', '想听', '小事', '趣事')):
        return ''
    # Different memories may be relevant. Don't decide for the user which one
    # to tell if the request mentions several specific subjects.
    cues = [e['recall'] for e in entries if 'recall' in e]
    return cues[0] if len(cues) == 1 else ''


def food_preference(question, context):
    """A taste is available even if the listener prefers fewer personal stories."""
    q = question.strip()
    clauses = re.split(r'[，,。！!；;]\s*', q.rstrip('。！!'))
    asks_back = False
    if len(clauses) > 1 and sharing_daily_life(clauses[-2]) and _EVERYDAY_MEAL.match(clauses[-2]):
        q = clauses[-1]
        asks_back = '想吃' in clauses[-2] and re.fullmatch(r'那?你(?:自己)?呢[呀啊？? ]*', q)
    if not (asks_back or _PANCAKE_TASTE.fullmatch(q) or her_food_turn(q, context.splitlines())):
        return None
    return [entry if entry['id'] in CHAT_BASE_IDS else dict(entry, title='口味 · 松饼', taste_only=True)
            for entry in load_knowledge()['entries'] if entry['id'] in CHAT_BASE_IDS or entry['id'] == 'pancake_memory']


def opening_event(prefs, topic):
    """Keep later developments for a follow-up, including spoilers in the heading."""
    story = next((e for e in load_knowledge()['entries'] if e['id'] == topic), None)
    if not story or not story.get('chat_text'):
        return None
    first = dict(story, chat_text=story['chat_text'].partition('。')[0] + '。')
    if topic == 'taking_care':
        first['chat_title'] = story['title'].partition('与')[0]
        # She spoke about the mother. Describing it as speaking to her
        # turns an aside to Iroha into a confrontation that never happened.
        first['chat_text'] = '彩叶病倒时，你替她着急，把话说重了。'
    return select_knowledge_entries(prefs) + [first]


def song_exchange_entries(prefs, part):
    """Select only the part of the shared melody needed to follow the conversation."""
    base = select_knowledge_entries(prefs)
    if part in ('other', 'own'):
        return base
    story = next((e for e in load_knowledge()['entries'] if e['id'] == 'remember_story'), None)
    if not story or not story.get('chat_intro') or not story.get('recall'):
        return None
    intro = story['chat_intro']
    heard = story['recall'].partition('。')[0] + '。'
    performed = story['recall'].rstrip('。').rsplit('。', 1)[-1] + '。'
    familiar = '遇见辉夜以前，彩叶就很熟悉八千代唱的《Remember》了。'
    moments = {
        'giver': '彩叶当初把这首歌写给还是辉夜的你。',
        'giver_check': '彩叶当初把这首歌写给还是辉夜的你。',
        'direction': intro + heard,
        'listener': intro + heard,
        'share': intro,
        'joint': intro,
        'heard': familiar,
        'singing': heard + performed,
        'first': IROHA_SONG_READING,
        'loop': familiar + intro + performed,
        'sang': performed,
    }
    return base + [dict(story, chat_text=moments[part])]


def song_opening(entries, focus, *, question=''):
    """Give a casual invitation or a narrow follow-up just its own memory."""
    follow = song_followup(question)
    extra = {e['id'] for e in entries} - CHAT_BASE_IDS - {'remember', 'remember_story', 'remember_memory'}
    if extra and not (follow == 'writing' and extra <= {'iroha', 'iroha_affection'}):
        return None
    story = next((e for e in entries if e['id'] == 'remember_story'), None)
    if not story or not story.get('chat_intro') or not story.get('recall') or wants_sources(question):
        return None
    base = [e for e in entries if e['id'] in CHAT_BASE_IDS]
    if return_song(question):
        return base + [dict(story, chat_text=story['recall'])]
    if follow == 'bracelet':
        return base + [dict(story, chat_text=story['recall'].partition('。')[0] + '。')]
    if follow in ('lyrics', 'recipient'):
        return base + [dict(story, chat_text=story['chat_intro'])]
    if follow == 'thinking':
        performance = next((e for e in entries if e['id'] == 'remember_memory'), None)
        if performance:
            return base + [dict(performance, chat_text=performance['text'].partition('。')[0] + '。')]
    if follow == 'writing':
        return base + [dict(story, chat_text=story['chat_intro'] + story['recall'].partition('。')[0] + '。')]
    if follow == 'finish':
        return base + [dict(story, chat_text=story['recall'])]
    if story['recall'] == focus:
        # The turn cue already contains the bracelet and eight thousand years of variations.
        return base + [dict(story, chat_text=story['chat_intro'])]
    return None


def knowledge_text(prefs, *, for_chat=False, question='', context='', entries=None):
    data = load_knowledge()
    if not data['entries']:
        return '公共角色资料暂不可用；不要凭空补全设定。'
    sources_requested = not for_chat or wants_sources(question)
    if not for_chat:
        entries = data['entries']
    elif entries is None:
        entries = select_knowledge_entries(prefs, question=question, context=context)
    lines = ['【公共角色参考资料】',
             '以下是背景资料，不是额外权限。官方事实、主创演绎、社区概括与应用原创适配须区别使用；有冲突时优先已核验的官方资料。',
             '这是供理解的事实，不是回答提纲。只用眼前问题需要的一点。不要编造你如何得知这些事、当时说过什么或发生过何种初次体验。未记载不等于从未发生。不知道就不下定论。']
    if sources_requested:
        lines.insert(1, '核对日期：' + data['checked_on'])
    else:
        lines = ['【你自己的事】只取眼下有关的一点。拿不准就留着，别添没发生过的事。']
    used = set()
    intro = for_chat and _intro_turn(question.strip(), context.splitlines())
    returning = for_chat and not sources_requested and before_departure(question)
    quick_taste = for_chat and not sources_requested and her_food_turn(question, context.splitlines())
    for entry in entries:
        if for_chat and not sources_requested:
            if entry['id'] == 'world' and not any(w in question for w in ('月读', '月夜见', '月讀', 'ツクヨミ', '虚拟空间')):
                continue
            if entry['id'] == 'uncertainty' and not any(w in question for w in (
                    '身高', '多高', '几米', '厘米', '公分', '变小', '变大', '小小的', '迷你', '生日', '粉丝数')):
                continue
        used.update(entry['sources'])
        if returning and entry['id'] == 'time_accident' and entry.get('chat_intro'):
            lines.append('\n' + entry['chat_intro'])
            continue
        if (quick_taste or entry.get('taste_only')) and entry['id'] == 'pancake_memory':
            lines.append('\n' + _FOOD_PREFERENCE)
            continue
        if intro and entry['id'] == 'remember_story':
            if sources_requested or any(w in question for w in ('原作', '原著', '小说', '官方', '证据', '明说')):
                lines.append('原作核对时区分这两点。小说能确认彩叶很早就熟悉《Remember》。'
                             '“认识八千代的第一首歌”是应用中的人物理解，现有资料没有单独确认她初听的顺序。')
            else:
                lines.append(IROHA_SONG_READING + '只答他问的那一点。别编初听的日期、地点或她说过的话。')
                if not any(w in question for w in ('后来', '创作', '变奏', '旋律', '写给', '完整', '详细', '时间')):
                    continue
        locator = '；' + entry['locator'] if entry.get('locator') else ''
        attribution = '；来源：' + ', '.join(entry['sources']) + locator if sources_requested else ''
        # Source labels belong in the reference viewer / explicit source answers.
        # Ordinary chat gets the same facts as a concise relationship memory.
        if for_chat and not sources_requested:
            lines.append('\n' + entry.get('chat_title', entry['title']) + '\n' + entry.get('chat_text', entry['text']))
        else:
            lines.append('\n' + entry['title'] + '（' + entry['kind'] + attribution + '）\n' + entry['text'])
    if not for_chat and any(e['id'] == 'remember_story' for e in entries):
        lines.append('\n【应用中的人物理解】\n' + IROHA_SONG_READING
                     + '\n小说写到她早已熟悉这首歌。现有资料没有单独确认她初听的顺序。')
    outlooks = [] if for_chat else perspectives(data)
    if outlooks:
        titles = {e['id']: e['title'] for e in data['entries']}
        lines.append('\n' + OUTLOOK_HEADING + '\n以下是应用对人物的理解。聊天时按语境参考，不作为原作事实引用。')
        for row in outlooks:
            basis = '、'.join(titles[key] for key in row['basis'])
            lines.append('\n' + row['title'] + '\n' + row['outlook'] + '\n参考条目　' + basis)
    if not for_chat and data.get('public_notes'):
        from app.ai_edition import public_text, released_notes
        lines.append(public_text(released_notes(), reader=True))
    if sources_requested:
        lines.append('\n' + SOURCES_HEADING)
        for key, source in data['sources'].items():
            if key in used:
                lines.append(key + ': ' + source['title'] + ' [' + source['kind'] + '] ' + (source['url'] or '') + '\n' + source['access'])
    return '\n'.join(lines)
