"""Released defaults are inert, versioned values. Nothing is published from a chat."""
from functools import lru_cache
from datetime import datetime
from itertools import count
import json
import os
from pathlib import Path
import sys

from app.ai_providers import _dpapi
from app.ai_voice import HABIT_LABELS, HABIT_NAMES, resolve_habits, split_key


ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
BASELINE = ROOT / 'assets/ai/yachiyo_baseline.json'
MODES = {'auto': '自动记明确内容', 'review': '全部先确认', 'off': '暂停读写'}


def validated_baseline(data):
    """The release format has no free-text fields, quotes, link paths or metadata."""
    if (not isinstance(data, dict) or not {'version', 'habits'} <= set(data) <= {'version', 'habits', 'refined', 'disabled'}
            or type(data['version']) is not int or not 1 <= data['version'] < 1000000
            or any(not isinstance(keys, list) or any(not isinstance(k, str) or k not in HABIT_LABELS for k in keys)
                   or len(keys) != len(set(keys))
                   for keys in (data['habits'], data.get('refined', []), data.get('disabled', [])))
            or any(k not in data['habits'] for k in data.get('refined', []))
            or any(k in HABIT_NAMES or k in data['habits'] for k in data.get('disabled', []))):
        raise ValueError('基础版只能包含版本号和预设的交流习惯。')
    result = {'version': data['version']}
    for field in ('habits', 'refined', 'disabled'):
        if field == 'habits' or data.get(field):
            result[field] = [k for k in HABIT_LABELS if k in data[field]]
    return result


@lru_cache(maxsize=1)
def baseline():
    try:
        return validated_baseline(json.loads(BASELINE.read_text(encoding='utf-8')))
    except (OSError, ValueError):
        return {'version': 0, 'habits': []}


def local_root():
    directory = os.environ.get('LOCALAPPDATA')
    if not directory or not Path(directory).is_absolute():
        raise OSError('没有可用的本地用户目录。')
    return Path(directory) / 'WatchingTogether' / 'ai'


def author_workspace():
    """Explicit, per-account opt-in for one source checkout. Never for a shipped client."""
    if getattr(sys, 'frozen', False):
        return False
    try:
        marker = local_root() / 'author' / 'workspace.dat'
        if marker.is_file():
            return _dpapi(marker.read_bytes()) == bytes(ROOT.resolve())
    except (OSError, ValueError):
        pass
    return False


def _option_name(field, author):
    return ('ai_author_' if author else 'ai_personal_') + field


def _legacy_owner(data, author):
    # A copied config with just one encrypted profile already identifies its owner.
    # Otherwise an old unscoped file belongs to the environment opening that file.
    if ('ai_private_author' in data) != ('ai_private_personal' in data):
        return 'ai_private_author' in data
    return author


def option_for(data, field, author):
    scoped = _option_name(field, author)
    if scoped in data:
        return data[scoped]
    if _option_name(field, not author) in data or author != _legacy_owner(data, author):
        return None
    return data.get('ai_' + field)


def option_changes(data, values, author):
    changes = {}
    for field in ('style', 'learning_mode'):
        name = _option_name(field, author)
        if field in values:
            changes[name] = values[field]
        # Resolve the previous value once, before saving a second encrypted profile.
        legacy = data.get('ai_' + field)
        if legacy is not None and not any(_option_name(field, role) in data for role in (True, False)):
            changes.setdefault(_option_name(field, _legacy_owner(data, author)), legacy)
    return changes


def mode_for(data, author=None):
    if author is None:
        author = author_workspace()
    choice = option_for(data, 'learning_mode', author)
    if choice is None:
        return 'auto' if author else 'off'
    return choice if isinstance(choice, str) and choice in MODES else 'off'


def default_settings(base):
    controls = {key: True for key in base['habits']}
    controls.update({key: False for key in base.get('disabled', ())})
    return controls


def personal_settings(records):
    return {r.key: r.enabled for r in records if r.kind == 'habit' and r.state == 'active'
            and r.origin != 'reset' and r.key in HABIT_LABELS}


def habit_settings(records, *, base=None, scopes=(), changes=None):
    return resolve_habits(default_settings(base or baseline()), personal_settings(records), changes or {}, scopes)


def combined_habits(records, *, base=None, scopes=()):
    applied = habit_settings(records, base=base, scopes=scopes)
    return {name for name, (_, enabled) in applied.items() if enabled}


def refined_habits(records, *, base=None):
    """Use one more specific cue after the same correction has been made twice."""
    profile = base or baseline()
    defaults = default_settings(profile)
    refined = set(profile.get('refined', []))
    for r in records:
        if r.kind != 'habit' or r.state != 'active' or r.origin == 'reset':
            continue
        if not r.enabled:
            refined.discard(r.key)
        elif r.origin != 'approval' and (r.count > 1 or (defaults.get(r.key, defaults.get(split_key(r.key)[1])) and r.evidence)):
            refined.add(r.key)
    return refined



def customizations(records):
    """Only effective habit overrides may be proposed for a future version."""
    reinforced = refined_habits(records) - set(baseline().get('refined', []))
    defaults = default_settings(baseline())
    return [r for r in records if r.kind == 'habit' and r.state == 'active' and r.origin != 'reset'
            and r.key in HABIT_LABELS and (r.key in reinforced
                or r.enabled != defaults.get(r.key, False if r.key in HABIT_NAMES else None))]


def candidate_baseline(records, selected):
    """Build exactly the reviewed changes without persisting or activating anything."""
    if not author_workspace():
        raise ValueError('只有登记过的作者工作区能生成候选。')
    options = {r.key: r for r in customizations(records)}
    if not selected or not set(selected).issubset(options):
        raise ValueError('请勾选要加入候选的交流习惯。')
    changes = [options[k] for k in selected]
    controls = default_settings(baseline())
    controls.update(personal_settings(changes))
    return validated_baseline({'version': baseline()['version'] + 1,
                               'habits': [k for k, enabled in controls.items() if enabled],
                               'disabled': [k for k, enabled in controls.items() if not enabled and k not in HABIT_NAMES],
                               'refined': sorted(refined_habits(changes))})


def draft_baseline(records, selected):
    """Local draft only. Never edit the active defaults or hand a notebook to the release."""
    return write_candidate(candidate_baseline(records, selected))


def write_candidate(habits):
    if not author_workspace():
        raise ValueError('只有登记过的作者工作区能生成候选。')
    data = validated_baseline(habits)
    if not baseline()['version'] or data['version'] != baseline()['version'] + 1:
        raise ValueError('请核对当前基础习惯和候选版本。')
    label = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    root = local_root() / 'author'
    stem = 'yachiyo-baseline-v%d-%s' % (data['version'], label)
    # Windows can return the same time for adjacent saves. Keep exclusive
    # creation and lexical ordering, including when two windows race.
    for index in count():
        suffix = '_%06d' % index if index else ''
        path = root / (stem + suffix + '.json')
        try:
            output = path.open('x', encoding='utf-8')
        except FileExistsError:
            continue
        with output:
            output.write(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
        return path
