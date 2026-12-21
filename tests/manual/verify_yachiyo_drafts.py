"""Check author previews against fresh-client messages. No writes, live accounts or API requests."""
import argparse
from dataclasses import asdict
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.ai_assistant import messages_for
from app.ai_author import AuthorLibrary
from app.ai_baseline import author_workspace, baseline, local_root
from app.ai_edition import (Preview, checked_base, read_candidate, review_options, select_writing,
                            setting_signature, writing_session)
from app.ai_knowledge import load_knowledge
from app.ai_memory_store import StoreError
from app.ai_research import SERIES, research_openings
from app.ai_scenarios import ScenarioStore
from app.ai_trial import inspect_opening, shared_history


def plans(current, session, all_drafts):
    notes, _, selected = session
    chosen = notes if all_drafts else select_writing(current.notes, notes, selected)
    directory = local_root() / 'author'
    version = current.habits['version'] + 1
    habits = [current.habits] + [read_candidate(p) for p in sorted(directory.glob('yachiyo-baseline-v%d-*.json' % version))]
    return {setting_signature(p): p for h in habits for _, p in review_options(current, Preview(h, chosen))}


def questions(current):
    """The same allowlist and ordinary first-turn check as the author's batch preview."""
    library = AuthorLibrary()
    pool = {}
    for key in SERIES:
        for item in research_openings(library, key):
            if item.turn == 1:
                pool.setdefault(item.question, item)
    eligible = [item.question for item in pool.values()
                if inspect_opening(current, current, item).state == 'equal']
    if not eligible:
        raise StoreError('作者库中没有可独立使用的调研问题。')
    return eligible


def compare(history, prefs, expected):
    """Verify every possible interest, with only the topic itself allowed to vary."""
    with patch('app.ai_persona.random.choice', side_effect=lambda options: options[0]) as choose:
        actual = messages_for(history, prefs)
    if not choose.called:
        if actual != expected:
            raise AssertionError('新用户请求与试聊不一致')
        return 0
    if choose.call_count != 1:
        raise AssertionError('出现未核对的随机选项')
    available = choose.call_args.args[0]
    selected = [entry for _, entry in available if entry in expected[-1]['content']]
    if len(selected) != 1:
        raise AssertionError('试聊话题不在新用户可选范围中')
    for option in available:
        with patch('app.ai_persona.random.choice', return_value=option):
            live = messages_for(history, prefs)
        last = dict(expected[-1], content=expected[-1]['content'].replace(selected[0], option[1], 1))
        if live != [*expected[:-1], last]:
            raise AssertionError('除了话题以外，还有其他差异')
    return len(available)


def verify(all_drafts=False, *, scenarios=False):
    original = checked_base()
    current = original[0]
    session = writing_session()
    settings = plans(current, session, all_drafts)
    # Never read saved conversations or reviews. Test an author's hand-written
    # scenarios only when requested and keep the original first-turn mode independent.
    if scenarios:
        store = ScenarioStore(AuthorLibrary())
        selected = store.all()
        if not selected:
            raise StoreError('作者库中还没有试聊情境。请先手写并保存一份。')
        prompts = [(item.pairs, item.question) for item in selected]
    else:
        prompts = [((), question) for question in questions(current)]
    public, habits = load_knowledge(), baseline()
    total = invitations = alternatives = 0
    for index, (stamp, preview) in enumerate(settings.items(), 1):
        expected = []
        for provider in ('deepseek', 'qwen'):
            prefs = dict(provider=provider, model='offline', endpoint='', api_key='')
            for number, (pairs, question) in enumerate(prompts, 1):
                history = shared_history(pairs) + [dict(role='user', content=question)]
                expected.append((number, history, prefs, messages_for(history, preview.preferences(prefs))))
        # Stand in for the two public files inside this process only. A source
        # checkout and a packaged client use the same validated loaders.
        knowledge = dict(version=public['version'] + 1, public_notes=[asdict(note) for note in preview.notes])
        defaults = dict(preview.habits, version=habits['version'] + 1)
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCALAPPDATA=temp), \
                patch.object(sys, 'frozen', True, create=True), patch.dict(public, knowledge), \
                patch.dict(habits, defaults, clear=True):
            if author_workspace() or setting_signature(Preview.current()) != stamp:
                raise AssertionError('本机模拟未能恢复相同的公开设定')
            for number, history, prefs, trial in expected:
                try:
                    extra = compare(history, dict(prefs, style='balanced', learning_mode='off', author_notes=False), trial)
                except AssertionError as error:
                    # No chat text, drafts, requests or answers in logs.
                    raise AssertionError('第 %d 组，第 %d 题，%s。%s' % (index, number, prefs['provider'], error)) from None
                total += 1
                invitations += int(bool(extra))
                alternatives += extra
    if original != checked_base() or session != writing_session() or settings != plans(current, session, all_drafts):
        raise StoreError('检查期间设定或草稿发生变化。请重新核对。')
    if scenarios and store.all() != selected:
        raise StoreError('检查期间试聊情境有变化。请重新核对。')
    label = '手写情境 %d 份' if scenarios else '独立问题 %d 句'
    print('设定 %d 组，%s，两类接口，共核对 %d 次。' % (len(settings), label % len(prompts), total))
    print('其中 %d 次为主动选题，已核对 %d 种可选结果。没有请求外部模型。' % (invitations, alternatives))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all-drafts', action='store_true', help='在内存中检查包含全部文稿的组合，不改变勾选。')
    parser.add_argument('--scenarios', action='store_true', help='只核对作者库里手写的前文和追问，不读取调研题。')
    args = parser.parse_args()
    try:
        with patch('app.config.load', side_effect=AssertionError('不应读取接口配置')), \
                patch('app.ai_assistant._open_chat', side_effect=AssertionError('不应联网')), \
                patch('app.ai_assistant.trial_notes', side_effect=AssertionError('不应读取作者笔记')), \
                patch('app.ai_growth.MemoryStore', side_effect=AssertionError('不应读取个人记忆')):
            verify(args.all_drafts, scenarios=args.scenarios)
    except (StoreError, ValueError, OSError) as exc:
        raise SystemExit(str(exc) if isinstance(exc, StoreError) else '无法核对当前作者资料。请检查本机文件。')
