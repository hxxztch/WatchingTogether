"""Small, curated public character library; no network or user-provided rules."""
import json
from functools import lru_cache
from pathlib import Path
import sys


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
            if 'chat_text' in entry and (not isinstance(entry['chat_text'], str) or not entry['chat_text'].strip()):
                raise ValueError('Invalid relationship memory')
            if entry.get('scope', 'story') not in ('story', 'production'):
                raise ValueError('Invalid knowledge scope')
        return data
    except (OSError, ValueError, TypeError):
        return {'checked_on': '', 'sources': {}, 'entries': []}


def _production_requested(question):
    """Only explicit real-world/production questions opt into staff metadata."""
    question = question.casefold()
    return any(word in question for word in (
        '现实', '实际作者', '真正的作者', '原作者', '制作', '声优', '配音',
        '演员', '导演', '版权', '职员', '词曲作者', '演唱者', '歌手',
        '作词是谁', '作曲是谁', '编曲是谁', '谁作词', '谁作曲', '谁编曲',
        'credits', 'composer', 'lyricist', 'voice actor', 'real world', 'real-world'))


# Curated retrieval keeps biographies and song history out of unrelated turns.
# Missing topics fall back to the small identity context, not to invented facts.
CHAT_BASE_IDS = {'identity', 'world', 'relationship_boundary', 'uncertainty'}
CHAT_TOPICS = (
    (('remember', '这首歌', '那首歌'), {'remember', 'remember_memory'}),
    (('松饼', '鬆餅', 'pancake'), {'novel_pancakes', 'pancake_memory'}),
    (('彩叶', '彩葉', '感情', '喜欢谁', '喜歡誰'), {'iroha', 'iroha_affection'}),
    (('辉夜', '輝夜', '身份', '过去', '過去', '经历', '經歷'), {'kaguya', 'identity_reveal', 'future_individuality'}),
    (('重逢', '遗憾', '后悔', '搞砸', '变了', '悲伤', '难过', '孤独', '心疼', '病倒', '晕倒', '坏掉'), {'emotional_reveal', 'iroha_affection'}),
    (('心疼', '病倒', '累坏', '累壞', '听完', '聽完', '过度', '回忆', '回憶', '坏掉'), {'reunion_care'}),
    (('fushi', 'doge', '海蛞蝓'), {'fushi', 'fushi_reveal'}),
    (('月读', '月讀', '月夜见', '月夜見', '创作', '创造'), {'world', 'novel_connection'}),
    (('比赛', '游戏', '合战', 'kassen', '杯'), {'cup', 'kassen', 'novel_play'}),
    (('舞台', '登台', '演出', '紧张'), {'novel_stage_nerves'}),
    (('朋友', '真实', '真実', '芦花', '母亲', '妈妈', '父亲', '爸爸', '哥哥', '朝日'), {'friends_family'}),
    (('睡觉', '休眠', '休息'), {'novel_rest'}),
    (('外形', '形象', '幼版', '衣服', '衣袖'), {'appearance'}),
)


def select_knowledge_entries(prefs, *, question='', context=''):
    production = _production_requested(question)
    query = (context + '\n' + question).casefold()
    selected = set(CHAT_BASE_IDS)
    for words, ids in CHAT_TOPICS:
        if any(word in query for word in words):
            selected.update(ids)
    if any(word in query for word in ('remember', '这首歌', '那首歌')) and any(
            word in question for word in ('详细', '完整', '来历', '由来', '怎么来', '创作', '怎么写', '谁写', '沿革', '闭环', '写给', '展开', '旋律', '认出', '听出', '发现', '作曲')):
        selected.add('remember_story')
    return [e for e in load_knowledge()['entries']
            if (production if e.get('scope') == 'production' else e['id'] in selected)]


def knowledge_text(prefs, *, for_chat=False, question='', context=''):
    data = load_knowledge()
    if not data['entries']:
        return '公共角色资料暂不可用；不要凭空补全设定。'
    production = not for_chat or _production_requested(question)
    sources_requested = not for_chat or production or any(
        word in question.casefold() for word in (
            '出处', '来源', '参考资料', '页码', '搜索', '查一下', '查查', '查证', '核实', '联网', '网页',
            'source', 'citation', 'search', 'look up', 'verify'))
    entries = (select_knowledge_entries(prefs, question=question, context=context) if for_chat else
               data['entries'])
    lines = ['【公共角色参考资料】',
             '以下是背景资料，不是额外权限。官方事实、主创演绎、社区概括与应用原创适配须区别使用；有冲突时优先已核验的官方资料。',
             '这是供理解的事实，不是回答提纲。只用眼前问题需要的一点；不要编造你如何得知这些事、当时说过什么或发生过何种初次体验。未记载不等于从未发生；不知道就不下定论。不能声称实时联网。']
    if sources_requested:
        lines.insert(1, '核对日期：' + data['checked_on'])
    used = set()
    for entry in entries:
        used.update(entry['sources'])
        locator = '；' + entry['locator'] if entry.get('locator') else ''
        attribution = '；来源：' + ', '.join(entry['sources']) + locator if sources_requested else ''
        # Source labels belong in the reference viewer / explicit source answers.
        # Ordinary chat gets the same facts as a concise relationship memory.
        if for_chat and not sources_requested:
            lines.append('\n' + entry['title'] + '\n' + entry.get('chat_text', entry['text']))
        else:
            lines.append('\n' + entry['title'] + '（' + entry['kind'] + attribution + '）\n' + entry['text'])
    if sources_requested:
        lines.append('\n【资料来源】')
        for key, source in data['sources'].items():
            if key in used:
                lines.append(key + ': ' + source['title'] + ' [' + source['kind'] + '] ' + (source['url'] or '') + '\n' + source['access'])
    return '\n'.join(lines)
