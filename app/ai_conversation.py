"""Recall a short, attributed exchange from the current window, without saving it."""
import re

from app.ai_authorship import author_fact, authorship_question
from app.ai_dialogue_examples import original_dialogue_requested
from app.ai_credits import about_the_scene, credit_bridge, credit_reply, credit_turn, no_longer_applies
from app.ai_experiences import event_denial
from app.ai_foyer import poster_reply_used
from app.ai_handoffs import in_script
from app.ai_knowledge import wants_sources
from app.ai_listener import CINEMA_TURNS, cinema_setting, cinema_turn
from app.ai_other_screening import guest_fact, guest_question
from app.ai_outings import outing_fact, outing_question, unclear_companion
from app.ai_plans import (breaks_watch_plan, mentioned_day, other_screening_change, plan_indices, plan_question,
                          rescheduling, screening_answer, unrelated_plan)
from app.ai_memory_requests import memory_request, temporary_scope
from app.ai_personal_context import personal_issue
from app.ai_persona import CHOICE_KEPT, correction_at
from app.ai_search import search_query, sensitive_text
from app.ai_snacks import remaining_flavour, remaining_question
from app.ai_story import story_moments
from app.ai_taste import stance_for_taste, takes_back_taste, taste_reservation, taste_target
from app.ai_turn import (RECENT_MESSAGES, active_request, addressed_question, another_speaker,
                         describes_someone_remembering, titles)

# Only short, completed exchanges are eligible. No summarizer or second API call.
_SCAN_MESSAGES = 160
_RETURN = ('还记得', '记不记得', '上次', '上回', '之前', '先前', '刚才说', '刚刚说', '当时', '刚提过',
           '那个', '那次', '那部', '那支', '那条', '那首', '咱们的', '咱俩的', '我们俩的', '后来',
           '又来', '又开', '又要', '终于', '改好了', '剪完了', '做完了', '有后续', '继续上次',
           '跟你讲过', '跟你说过', '给你讲过', '和你说过', '告诉过你')
_STOP = ('别再提', '不要再提', '不许再提', '别再说', '忘掉', '别记住', '当我没说', '不想再聊',
         '别记了', '别提这', '不聊这个', '不要记住', '不要翻', '别翻旧账')
# A song or film title by itself is not a request to revisit a conversation.
_QUOTE = re.compile(r'[“「"]([\w·]{2,24})[”」"]')
_PAST_SEARCH = re.compile(
    r'^(?:八千代[，, ]*)?(?:说回|回到|接着说|再说说|还记得|那|你还记得)?(?:你)?(?:刚才|刚刚|刚|之前|上次|前面)'
    r'(?:你|帮我|的|那[次条个份]|联网|上网|在网上){0,4}(?:[查搜](?:到|过)?的|(?:查询|搜索)(?:的)?结果)')
_RESULT_TAIL = re.compile(r'(?:的)?(?:那个|那条|那次|那个结果|结果|内容|简答|回答|是什么|有哪些|都?说了?什么|'
                          r'怎么说的?|怎么样|再说一遍|还记得吗)?[呢啊呀吗么吧。！!？?，, ]*$')
# Prevent generic conversation glue from being the only evidence of a match.
_WORDS = re.compile(r'[\w·]+')
_FILLER = re.compile('|'.join(_RETURN + (
    '记得', '你刚才', '我刚才', '我当时', '你觉得', '我觉得', '你喜欢', '我喜欢', '我不喜欢',
    '你说的', '我说的', '你知道', '我知道', '你说过', '我说过', '你还想', '我还想', '你看过',
    '怎么样', '怎么办', '怎么了', '什么时候', '什么名字', '为什么', '叫什么', '八千代', '我们一起',
    '跟你说', '有没有', '是不是', '能不能', '要不要', '好不好', '给我讲', '我想听你', '我想听', '想听你',
    '今天', '昨天', '明天')))
# A few requests have a clear subject even when the shared name is missing.
_NICKNAME = ('绰号', '外号', '昵称', '小名')
_PACT = ('暗号', '接头语', '口令')
_PICKS = ('你选', '你挑', '你来挑', '你来选', '哪部', '选哪个', '选一部', '你更想看', '你想看哪',
          '分别选', '各选', '选的哪', '选了哪', '挑了哪', '各挑', '分别挑')
_MOVIE = ('电影', '哪部', '那部', '那两部', '选片', '挑片', '哪一部', '《')
_OTHER_SIDE = re.compile(r'(?:那|所以)?(?:我呢|你呢|我选的呢|你选的呢|另一个呢|另一部呢|我选了哪部|你选了哪部|'
                         r'我挑的呢|你挑的呢|我们俩呢|咱俩呢|为什么|为啥|理由呢|怎么选的|'
                         r'[我你](?:是|当|叫|负责)什么|[我你]是谁|谁是(?:会长|队长|观众)|'
                         r'(?:会长|队长|观众)是谁)[呢呀啊吗。！？!?~～\s]*')
_SHARED = _NICKNAME + _PACT + ('放映会', '俱乐部', '小分队', '协会', '研究会', '委员会')
_MY_PICK = re.compile(r'我(?:倒是?|反而|还是|其实|更|偏|就|也|最|改|决定|后来|现在|比较)*'
                      r'(?:选|挑|改选|改成|换成|想看|喜欢|想听|偏向|投|要看)')


def _movie_choice(text):
    return any(w in text for w in _PICKS) and any(w in text for w in _MOVIE)


def _choice_question(text):
    return _movie_choice(text) or (any(w in text for w in _MOVIE) and
                                  any(w in text for w in ('谁选', '谁挑', '我选的', '我挑的', '怎么选的')))


def _fragments(text):
    return {word[i:i+3] for word in _WORDS.findall(_FILLER.sub(' ', text))
            for i in range(len(word) - 2) if not word[i:i+3].isdigit()}


def _same_subject(question, earlier):
    if any(any(w in question for w in group) and any(w in earlier for w in group)
           for group in (_NICKNAME, _PACT)):
        return True
    return _choice_question(question) and _movie_choice(earlier)


def _usable(text, reply, key):
    answer = reply['content']
    return (reply['role'] == 'assistant' and not reply.get('local_reference') and not reply.get('web_search')
            and 0 < len(text) <= 240 and 0 < len(answer) <= 240
            and not memory_request(text) and not temporary_scope(text) and not personal_issue(text)
            and not original_dialogue_requested(text) and search_query(text) is None
            and all('://' not in s and not sensitive_text(s, key) for s in (text, answer)))


def _takes_back(history, index, gaps):
    """Only two consecutive, completed chat turns can form one retraction."""
    if index + 4 >= len(history) or index // 2 + 1 in gaps:
        return False
    follow = history[index + 2]
    return (follow['role'] == 'user' and active_request(follow['content']) == follow['content']
            and takes_back_taste(follow['content'], history[index]['content']))


def taste_recall_hint(history, visible, selected, *, key='', gaps=()):
    """Only qualify words already present in recent chat or in the selected exchange."""
    cutoff = len(history) - min(visible, RECENT_MESSAGES)
    indices = set(range(len(history) - 3, cutoff - 1, -2))
    indices.update((n - 1) * 2 for n, _ in selected)
    target = taste_target(history[-1]['content']) if indices else None
    unsure = False
    for i in sorted(indices, reverse=True):
        user, reply = history[i:i + 2]
        if user['role'] != 'user' or not _usable(user['content'], reply, key):
            continue
        stance = stance_for_taste(user['content'], target) if target else taste_reservation(user['content'])
        if stance is None:
            continue
        if (stance == 'withdrawn' or (i + 2 in indices and _takes_back(history, i, gaps)
                                     and _usable(history[i + 2]['content'], history[i + 3], key))):
            return '他说是玩笑、后来收回的那句，只当玩笑。别拿它认定喜恶，也别倒过来猜。其他认真说过的照常算。'
        if stance == 'uncertain':
            unsure = True
    return '听着像玩笑、拿不准的那句，别替他认定。另有认真说过的就说那一件。' if unsure else ''


def rejected_reply(history, index):
    """Only the listener's immediate, explicit correction disqualifies an answer."""
    if index < 1 or index + 1 >= len(history):
        return False
    before, answer, after = history[index-1:index+2]
    if (answer['role'] != 'assistant' or before['role'] != 'user' or after['role'] != 'user'
            or answer.get('local_reference') or answer.get('web_search')):
        return False
    text = after['content']
    if not 0 < len(text) <= 240 or active_request(text) != text:
        return False
    denial = event_denial(text)
    if denial:
        rejected = denial.rejects_reply(before['content'], answer['content'])
    else:
        # Rejecting a follow-up question doesn't invalidate a choice she made.
        rejected = correction_at(history, index + 1) not in ('', CHOICE_KEPT)
    return rejected and not wants_sources(text) and not original_dialogue_requested(text) and search_query(text) is None


def revisit_search(history, visible, question, *, key=''):
    """Reopen one explicitly requested result across a topic break, never an old transcript."""
    target = _PAST_SEARCH.match(question.strip())
    if (visible >= len(history) or not target or len(question) > 240
            or any(w in question for w in _STOP) or sensitive_text(question, key)
            or temporary_scope(question) or memory_request(question) or personal_issue(question)):
        return None
    requested = titles(question)
    # An empty subject refers to the latest result. If they do name a subject
    # without book-title marks (e.g. weather), require it in the actual query.
    subject = '' if requested else _RESULT_TAIL.sub('', target.string[target.end():]).strip().casefold()
    for index in range(len(history) - 2, max(0, len(history) - RECENT_MESSAGES), -1):
        item, reply = history[index - 1:index + 1]
        if item['role'] != 'user' or reply['role'] != 'assistant':
            continue
        text = item['content']
        if any(w in text for w in _STOP):
            break
        if (not reply.get('web_search') or reply.get('local_reference') or not requested <= titles(text)
                or subject not in text.casefold()):
            continue
        if (index >= len(history) - visible or not text or not reply['content']
                or any(sensitive_text(t, key) for t in (text, reply['content']))):
            return None
        return text, reply['content']
    return None


def _following_pick(history, index, options, key, visible_start):
    """The other person's own pick may be in the next pair, never infer it."""
    if len(options) < 2 or index >= visible_start:
        return None
    user, reply = history[index:index + 2]
    text = user['content']
    mentioned = titles(text)
    if (user['role'] != 'user' or not _usable(text, reply, key) or rejected_reply(history, index + 1)
            or active_request(text) != text or wants_sources(text)
            or not _MY_PICK.search(text) or not mentioned or not mentioned.issubset(options)):
        return None
    return {'对方随后说': text, '你随后回': reply['content']}


def credits_in_chat(history, question, adjacent, *, key='', visible=RECENT_MESSAGES, gaps=(), selected=None):
    """Return a direction, never the wording of the old reply or an action."""
    current = credit_turn(question)
    if not current:
        return ''
    if current.explicit and current.event in ('her', 'listener', 'release'):
        return credit_reply(current.event)
    if not adjacent:
        return ''
    def resolve(turns):
        # An implicit "who stops whom?" needs an uninterrupted exchange. A
        # question about the credits can refer to an earlier conversation.
        followup = None
        for offset, (number, line) in enumerate(turns):
            if offset >= 9 and not current.explicit:
                break
            part = credit_turn(line)
            if part and part.event in ('her', 'listener', 'release'):
                if part.explicit:
                    role = followup[1] if followup else part.event
                    if cue := credit_reply(current.event, role):
                        sources = (number, followup[0]) if followup else (number,)
                        return sources, cue
                    break
                # "Actually, don't stop me" must refer to this screening.
                followup = followup or (number, part.event)
            elif (no_longer_applies(line) or breaks_watch_plan(line)
                  or (not offset and about_the_scene(line))
                  or ((followup or not current.explicit) and not (part or credit_bridge(line) or rescheduling(line)))):
                break
        return None

    return _user_fact(history, question, resolve, key, visible, gaps, selected)


def guest_in_chat(history, question, *, key='', visible=RECENT_MESSAGES, gaps=(), selected=None):
    if ask := guest_question(question):
        return _user_fact(history, question, lambda turns: guest_fact(ask, question, turns),
                          key, visible, gaps, selected) or ('', {})
    return '', {}


def screening_hint(history, question, visible, selected, *, key='', gaps=()):
    """Narrow an answer using only selected old turns and visible evidence."""
    cutoff = len(history) - min(visible, RECENT_MESSAGES)
    positions = {(n - 1) * 2 for n, _ in selected}
    matches = plan_indices(history, question, max(0, len(history) - _SCAN_MESSAGES), _STOP, gaps)
    if not matches:
        nearby = [row['content'] for row in history[max(0, cutoff):-1] if row['role'] == 'user']
        if other_screening_change(question, nearby):
            return '没听到这部片的改期。只说你不知道。用“这我”开头，几个字。'
        return ''
    exchanges = []
    for index in matches:
        if index < cutoff and index not in positions:
            return ''
        text, answer = history[index]['content'], history[index + 1]
        if (not _usable(text, answer, key) or active_request(text) != text or wants_sources(text)
                or rejected_reply(history, index + 1)):
            return ''
        # The chat reference for the episode limit is user-only. A joke in
        # the assistant's omitted reply cannot confirm or reject a date.
        reply = answer['content'] if not exchanges or rescheduling(text) else ''
        exchanges.append((text, reply))
    return screening_answer(question, exchanges)


def _invitation(history, question, key, visible, gaps, selected):
    indexes = plan_indices(history, question, max(0, len(history) - _SCAN_MESSAGES), _STOP, gaps)
    cutoff = len(history) - visible
    if not indexes or indexes[0] >= cutoff:
        return None
    exchange = {}
    positions = []
    for i, index in enumerate(indexes):
        text, reply = history[index]['content'], history[index+1]
        if (not _usable(text, reply, key) or active_request(text) != text or wants_sources(text)
                or rejected_reply(history, index+1)):
            return None
        if index >= cutoff:
            break  # A more recent correction will already be in the ordinary conversation.
        both = i == 0 or rescheduling(text)
        positions.append((index // 2 + 1, both))
        if i == 0:
            exchange.update({'对方当时说': text, '你当时回': reply['content']})
        else:
            when = ('随后', '接着', '最后')[i-1]
            exchange[f'对方{when}说'] = text
            if both:
                exchange[f'你{when}回'] = reply['content']
        day = mentioned_day(history[index])
        if day:
            exchange[('当时' if i == 0 else when) + '提到的那天'] = day
    if selected is not None:
        selected.extend(positions)
    return exchange


def outing_in_chat(history, question, adjacent, *, key='', visible=RECENT_MESSAGES, gaps=(), selected=None):
    """Use only the listener's own statements about an outing with someone else."""
    ask = outing_question(question, adjacent)
    if not ask:
        return unclear_companion(question, adjacent)
    return _user_fact(history, question, lambda turns: outing_fact(ask, reversed(turns)), key, visible, gaps, selected)


def snack_in_chat(history, question, adjacent, *, key='', visible=RECENT_MESSAGES, gaps=(), selected=None):
    ask = remaining_question(question, adjacent)
    if not ask:
        return ''
    cue = _user_fact(history, question, lambda turns: remaining_flavour(ask, turns), key, visible, gaps, selected)
    return cue or '还不确定剩下的口味。你也拿不准。只说自己还不知道，陈述句。'


def authorship_in_chat(history, question, adjacent, *, key='', visible=RECENT_MESSAGES, gaps=(), selected=None):
    kind = authorship_question(question)
    if not kind or not adjacent:
        return ''

    def resolve(turns):
        return author_fact(kind, turns, answer_at=lambda n: history[2 * n - 1]['content'])

    return _user_fact(history, question, resolve, key, visible, gaps, selected)


def earlier_cinema(history, question, recent, *, key, visible, gaps, selected, can_ask):
    """Continue one uninterrupted scene, without extending the outgoing chat window."""
    if len(recent) != (RECENT_MESSAGES - 1) // 2 or visible <= RECENT_MESSAGES:
        return '', {}

    def resolve(turns):
        if tuple(line for _, line in reversed(turns[:len(recent)])) != recent:
            return None
        # Try the closest setting first. A scene only survives when every
        # intervening line is understood in that same setting.
        for i in range(len(recent), min(len(turns), CINEMA_TURNS, (visible - 1) // 2)):
            if not cinema_setting(turns[i][1]):
                continue
            if i + 1 < len(turns) and in_script((turns[i + 1][1],)):
                break
            numbers, lines = zip(*reversed(turns[:i + 1]))
            answers = [history[n * 2 - 1]['content'] for n in numbers]
            cue, data = cinema_turn(question, lines, answers, can_ask=can_ask)
            if cue:
                return numbers, (cue, data)
        return None

    earlier = []
    result = _user_fact(history, question, resolve, key, visible, gaps, earlier)
    if not result:
        return '', {}
    for n, _ in earlier:
        user, reply = history[2 * n - 2:2 * n]
        selected.append((n, poster_reply_used(addressed_question(user['content']), reply['content'])))
    return result


def _user_fact(history, question, resolve, key, visible, gaps, selected):
    """Validate all sources before returning even a closed-vocabulary fact."""
    if not history or len(history) % 2 == 0 or history[-1]['role'] != 'user' or sensitive_text(question, key):
        return ''
    turns = []
    for i in range(len(history) - 3, max(-1, len(history) - _SCAN_MESSAGES - 1), -2):
        user, reply = history[i:i + 2]
        text = user['content']
        number = i // 2 + 1
        if (number in gaps or user['role'] != 'user' or reply['role'] != 'assistant'
                or reply.get('web_search') or reply.get('local_reference')
                or any(w in text for w in _STOP) or memory_request(text) or temporary_scope(text)):
            break
        turns.append((number, addressed_question(text)))
    found = resolve(turns)
    if not found:
        return ''
    positions, cue = found
    older = []
    for number in positions:
        i = 2 * (number - 1)
        user, reply = history[i:i + 2]
        text = user['content']
        if (not _usable(text, reply, key) or active_request(text) != text or wants_sources(text)
                or rejected_reply(history, i + 1)):
            return ''
        if i < len(history) - min(visible, RECENT_MESSAGES):
            older.append((number, False))
    if selected is not None:
        selected.extend(older)
    return cue


def recall_exchange(history, question, *, key='', visible=RECENT_MESSAGES, plan='', gaps=(), selected=None):
    """Find evidence in the user's words, never a model's guesses about the user."""
    visible = min(visible, RECENT_MESSAGES)
    if len(history) <= visible or visible < 3 or not question or len(question) > 240:
        return None
    q = question.casefold()
    if (memory_request(question) or temporary_scope(question) or another_speaker(question)
            or describes_someone_remembering(question) or original_dialogue_requested(question)
            or wants_sources(question) or search_query(question) is not None
            or any(w in q for w in _STOP) or sensitive_text(question, key)):
        return None
    if unrelated_plan(question):
        return None
    invitation = plan or plan_question(question)
    if invitation:
        return _invitation(history, invitation, key, visible, gaps, selected)
    # A short follow-up can refer to the other speaker in the very same
    # decision. Re-find the original evidence, not the model's recap of it.
    start = len(history) - 3
    if _OTHER_SIDE.fullmatch(q.strip()):
        user, reply = history[start:start + 2]
        text = user['content']
        if (user['role'] != 'user' or not _usable(text, reply, key) or active_request(text) != text
                or any(w in text for w in _STOP) or wants_sources(text)
                or not (_choice_question(text) or any(w in text for w in _SHARED))):
            return None
        q = text.casefold()
        start -= 2
    pick = _choice_question(q)
    returning = any(w in q for w in _RETURN) or (pick and any(w in q for w in ('来着', '刚才', '那两部')))
    quoted = _QUOTE.findall(q)
    target = taste_target(q)
    if not returning and not quoted and not target:
        return None
    fragments = _fragments(q) if returning else set()
    requested = titles(q) if returning and pick else set()
    # Walk newest first. A recent match is already in the prompt, and takes
    # precedence over an older version even when the older wording is closer.
    for i in range(start, max(-1, len(history) - _SCAN_MESSAGES - 1), -1):
        user, reply = history[i], history[i+1]
        if user['role'] != 'user' or reply['role'] != 'assistant':
            continue
        text, answer = user['content'], reply['content']
        if any(w in text for w in _STOP):
            break
        if len(text) > 240:
            continue
        earlier = active_request(text).casefold()
        if any(word in q for word in _PACT + _NICKNAME) and story_moments(earlier):
            # Her old nickname or signal with Iroha isn't a pact with this user.
            continue
        if target:
            # Shared wording like 我最喜欢 is not evidence that two objects match.
            matched = stance_for_taste(earlier, target) is not None
        elif requested:
            # Shared wording such as "你选哪部" is weaker than an explicit title.
            matched = _movie_choice(earlier) and requested.issubset(titles(earlier))
        else:
            matched = (any(name in earlier for name in quoted)
                       or (returning and _same_subject(q, earlier))
                       or (fragments and not fragments.isdisjoint(_fragments(earlier))))
        if not matched:
            continue
        if (i >= len(history) - visible or not _usable(text, reply, key)
                or rejected_reply(history, i + 1)):
            return None
        exchange = {'对方当时说': text, '你当时回': answer}
        if _takes_back(history, i, gaps):
            # Do not revive a claim alone if its immediate correction cannot
            # safely accompany it. The newer pair may still be on screen.
            follow = history[i + 2]['content']
            if not _usable(follow, history[i + 3], key):
                return None
            if i + 2 < len(history) - visible:
                exchange['对方随后说'] = follow
        elif returning and pick and _movie_choice(earlier):
            other = _following_pick(history, i + 2, titles(earlier), key, len(history) - visible)
            if other:
                exchange.update(other)
        if selected is not None:
            selected.append((i // 2 + 1, True))
            if '对方随后说' in exchange:
                selected.append((i // 2 + 2, '你随后回' in exchange))
        return exchange
    return None
