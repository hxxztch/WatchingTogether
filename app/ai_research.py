"""Allow-listed questions from the local research archive. Old outputs are never trial inputs."""
import json

from app.ai_learning import safe_to_keep
from app.ai_memory_store import StoreError
from app.ai_trial import Opening, trial_route


# Each source has an explicit reader, even when two archives use the same filename.
SERIES = {
    'daily': ('日常闲聊', (
        ('人格盲评', 'app-blind-input.json', 'question'),
        ('历史试聊', 'after.json', 'prompt'))),
    'story': ('彩叶与八千代', (
        ('人物关系评测', 'source-boundary-check.json', 'history'),
        ('人物关系评测', 'chronology-check.json', 'question'))),
    'follow': ('《Remember》与改口', (
        ('历史试聊', 'question-ownership-final.json', 'prompt'),
        ('人格盲评', 'final-conversation.json', 'sequence'))),
    'moments': ('日常反应对照', (('调研题', 'conversation-openings.json', 'question'),)),
    'phrasing': ('同一情境换个说法', (('调研题', 'phrasing-openings.json', 'question'),)),
    'song': ('聊《Remember》的不同问法', (('调研题', 'song-openings.json', 'question'),)),
}


def _questions(raw, field):
    data = json.loads(raw)
    if field == 'prompt':
        data = data['cases']
    if not isinstance(data, list) or len(data) > 200:
        raise ValueError()
    for index, row in enumerate(data):
        if not isinstance(row, dict):
            raise ValueError()
        turn = 1
        if field == 'history':
            history = row['history']
            if not isinstance(history, list) or len(history) % 2 != 1:
                raise ValueError()
            for i, message in enumerate(history):
                if not isinstance(message, dict) or message.get('role') != ('assistant' if i % 2 else 'user'):
                    raise ValueError()
            text = history[-1]['content']
            turn = len(history) // 2 + 1
        elif field == 'prompt':
            text = row['prompt']
            if row.get('id') in ('old_long_history', 'correction'):
                turn = 2
        else:
            text = row['question']
            if field == 'sequence':
                turn = index + 1
        if safe_to_keep(text, limit=600) and trial_route(text, [], False, '').kind == 'chat':
            yield Opening(text.strip(), turn=turn)


def research_openings(library, series):
    """Read the newest copy of each selected source. Do not search other documents for prompts."""
    if series not in SERIES:
        raise ValueError('请选择调研题组。')
    sources = library.materials()
    questions = {}
    for category, name, field in SERIES[series][1]:
        item = next((m for m in sources if m.category == category and m.name == name), None)
        if item is None:
            continue
        try:
            if not 0 < item.size <= 128 * 1024:
                raise ValueError()
            for opening in _questions(library.preview(item), field):
                questions.setdefault(opening.question, opening)
        except (ValueError, KeyError, TypeError, RecursionError) as exc:
            raise StoreError('调研题的资料格式不符，请先在作者库里核对原件。') from exc
    return tuple(questions.values())
