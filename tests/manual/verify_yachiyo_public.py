"""Run an offline client from an isolated copy. No build, Git operations or real profile needed."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch


def probe():
    """Run inside the disposable client only. Never look for a base in the source checkout."""
    home = Path.cwd()
    assert Path(__file__).parent.resolve() == home and (home / 'app/ai_assistant.py').is_file()
    assert Path(os.environ['LOCALAPPDATA']).parent == home.parent
    sys.frozen = True
    sys._MEIPASS = str(home)
    from app import config
    config.CONFIG_PATH = str(home / 'config.json')
    from app.ai_assistant import complete, messages_for, preferences, save_preferences
    from app.ai_assets import PUBLIC_AI_FILES
    from app.ai_author import AuthorLibrary
    from app.ai_baseline import author_workspace, baseline, local_root
    from app.ai_dialogue_examples import load_dialogue_examples
    from app.ai_edition import Preview
    from app.ai_knowledge import load_knowledge
    from app.ai_memory_store import MemoryStore, StoreError
    from app.ai_providers import _dpapi
    from app.ai_voice import voice_hint
    from app.ui.ai_assistant import AIAssistantDialog, ChatWorker
    from PySide6.QtWidgets import QApplication

    def digest():
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (home / 'assets/ai').rglob('*') if p.is_file()}

    assets = digest()
    assert set(assets) == set(PUBLIC_AI_FILES)
    assert baseline()['version'] and load_knowledge()['entries']
    # Even a valid developer registration on this account must stay inactive.
    owner = local_root() / 'author'
    owner.mkdir(parents=True)
    (owner / 'workspace.dat').write_bytes(_dpapi(bytes(home), encrypt=True))
    assert not author_workspace() and not load_dialogue_examples()['scenes']
    try:
        AuthorLibrary()
    except StoreError:
        pass
    else:
        raise AssertionError('A distributed client opened the author library')
    app = QApplication([])
    dialog = AIAssistantDialog()
    dialog.show()
    app.processEvents()
    assert dialog.rules_page.section.findText('小说原句') == -1
    assert not dialog.grab().isNull()
    dialog.close()
    app.processEvents()

    def turn(text):
        return [dict(role='user', content=text)]

    def offline(provider, text):
        prefs = dict(preferences(provider), api_key='offline-probe')
        response = io.BytesIO(b'{"choices":[{"message":{"content":"OK"}}]}')
        with patch('app.ai_assistant._open_chat', return_value=response) as request:
            complete(turn(text), prefs)
            request.assert_called_once()
            return json.loads(request.call_args.args[0].data)['messages']

    fresh = preferences('deepseek')
    assert not fresh['author_notes'] and fresh['learning_mode'] == 'off' and not MemoryStore().records()
    assert '没有可核对' in complete(turn('讲到捕鱼的原话是什么？'), fresh)
    public = Preview.current().preferences(fresh)
    prompts = ('在吗', '可以给我讲讲《Remember》吗？', '月读的地图是什么形状的？', '你最喜欢吃什么？',
               '我喜欢吃什么？你呢？', '松饼为什么对你这么重要？', '我最喜欢你唱的哪首歌？',
               '这次别参考我的喜好，挑部电影吧。', '我们上次一起看了哪部电影？', '你就是辉夜吗？')
    for text in prompts:
        assert messages_for(turn(text), public) == messages_for(turn(text), fresh)
    print('Public dialog, read-only sources and preview parity passed.')

    assert save_preferences(learning_mode='auto', user_name='测试称呼', persona='随口聊聊')
    offline('deepseek', '我最喜欢吃草莓松饼。')
    offline('deepseek', '我们昨天一起看完了《雨夜》。')
    offline('deepseek', '以后别每次都反问我。')
    offline('deepseek', '我喜欢它。')
    store = MemoryStore()
    records = store.records()
    assert {(r.kind, r.state, r.book) for r in records} == {
        ('preference', 'active', 'memories'), ('event', 'active', 'memories'),
        ('habit', 'active', 'habits'), ('preference', 'pending', 'memories')}
    food = offline('qwen', '你记得我最喜欢吃什么吗？')
    event = offline('qwen', '上次我们一起看了什么电影？')
    assert '草莓松饼' in food[1]['content'] and '草莓松饼' not in food[0]['content']
    assert '雨夜' in event[1]['content'] and '雨夜' not in event[0]['content']
    assert '测试称呼' in food[1]['content'] and '我喜欢它' not in str(food)
    casual = offline('qwen', '在吗')
    assert voice_hint({'no_questions'}) in casual[-1]['content']
    assert '以后别每次都反问我' not in str(casual)
    assert set(p.name for p in owner.iterdir()) == {'workspace.dat'}
    assert store.path.parent.name == 'personal' and digest() == assets
    assert not any(raw.encode() in store.path.read_bytes() for raw in ('草莓松饼', '雨夜', '以后别每次都反问我'))
    print('DeepSeek to Qwen mock requests passed. Personal memories and habits stayed separate.')
    # With the same spontaneous topic selection, the one-off chat must send
    # exactly the same messages as a clean install, even for an existing user.
    for text in (*prompts, '你想聊点什么？'):
        old = turn('私人备注') + [dict(role='assistant', content='旧回答')]
        selected = dict(preferences('qwen'), api_key='offline-probe')
        worker = ChatWorker(old + turn(text), Preview.current().preferences(selected), base_once=True)
        response = io.BytesIO(b'{"choices":[{"message":{"content":"OK"}}]}')
        with patch('app.ai_assistant._open_chat', return_value=response) as req, \
                patch('app.ai_persona.random.choice', side_effect=lambda choices: choices[-1]):
            worker.run()
            assert worker.error is None and worker.growth.references.omit == 'base'
            assert worker.growth.commit() == [] and worker.history == turn(text)
            assert json.loads(req.call_args.args[0].data)['messages'] == messages_for(turn(text), fresh)
    assert store.records() == records and digest() == assets
    print('One-message public chat matched a fresh client for 11 questions.')
    assert save_preferences(learning_mode='off', user_name='', persona='')
    assert '草莓松饼' not in str(offline('qwen', '你记得我最喜欢吃什么吗？'))
    assert len(store.records()) == len(records) and digest() == assets
    print('Pause preserved personal records and public assets.')


def main():
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root))
    from app.ai_assets import check_client_tree, client_assets
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary).resolve()
        client, profile = folder / 'client', folder / 'profile'
        profile.mkdir()
        for src in (root / 'app').rglob('*.py'):
            if src.is_symlink() or root not in src.resolve().parents:
                raise ValueError('Unexpected link in client code')
            dest = client / src.relative_to(root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
        for name, directory in client_assets(root):
            src = Path(name)
            dest = client / directory
            if src.is_dir():
                shutil.copytree(src, dest)
            else:
                dest.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest / src.name)
        check_client_tree(client, root)
        shutil.copyfile(__file__, client / '_probe.py')
        env = dict(os.environ, APPDATA=str(profile), LOCALAPPDATA=str(profile), QT_QPA_PLATFORM='offscreen')
        code = ("import sys; sys.path.insert(0, '.'); from _probe import probe, patch\n"
                "with patch('socket.socket.connect', side_effect=AssertionError('offline check')):\n"
                "    probe()\n")
        subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', code], cwd=client, env=env,
                       stdin=subprocess.DEVNULL, timeout=90, check=True)


if __name__ == '__main__':
    main()
