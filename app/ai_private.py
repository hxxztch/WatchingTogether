"""Keep hand-written AI settings separate from API profiles and automatic learning."""
import json
from uuid import uuid4

from app import ai_providers


FIELDS = ('user_name', 'persona', 'memory')
_SLOTS = {True: 'ai_private_author', False: 'ai_private_personal'}


def merge_edits(original, edited, current):
    """Compare only fields on this form. Never merge the contents of a deleted note back in."""
    merged, conflicts = {}, []
    for field in (*FIELDS, 'style'):
        if field not in edited:
            continue
        local, remote = edited[field], current[field]
        if local == original[field]:
            merged[field] = remote
        elif remote == original[field] or remote == local:
            merged[field] = local
        else:
            conflicts.append(field)
    return merged, conflicts


def _blank():
    return {field: '' for field in FIELDS}


def read_profile(data, author):
    """Only accept a verified profile for this environment. Reading never migrates it."""
    slot = _SLOTS[author]
    if slot not in data:
        if _SLOTS[not author] in data:
            return _blank(), False, ''
        legacy = {k: data.get('ai_' + k) for k in FIELDS}
        return {k: value if isinstance(value, str) else '' for k, value in legacy.items()}, False, ''
    try:
        sealed = bytes.fromhex(data[slot])
        payload = json.loads(ai_providers._dpapi(sealed).decode('utf-8'))
        if (not isinstance(payload, dict) or payload.get('version') != 1 or payload.get('scope') != slot
                or not isinstance(payload.get('fields'), dict) or set(payload['fields']) != set(FIELDS)
                or not all(isinstance(value, str) for value in payload['fields'].values())):
            return _blank(), True, ''
        revision = payload.get('name_revision', '')
        if not isinstance(revision, str) or (revision and len(revision) != 32):
            return _blank(), True, ''
        return payload['fields'], False, revision
    except (OSError, ValueError, TypeError, RecursionError):
        return _blank(), True, ''


def read_private(data, author):
    fields, locked, _ = read_profile(data, author)
    return fields, locked


def private_changes(data, values, author):
    """Return one config update only after round-tripping the new encrypted copy."""
    current, locked, revision = read_profile(data, author)
    if locked:
        raise OSError('Cannot read the saved AI profile')
    requested = {field: values[field] for field in FIELDS if field in values}
    if not all(isinstance(value, str) for value in requested.values()):
        raise ValueError('称呼、相处偏好和手写记忆应为文字。')
    merged = {**current, **requested}
    slot = _SLOTS[author]
    if merged == current and (slot in data or not any(merged.values())):
        return {}
    # A newer explicit chat preference can supersede this particular setting.
    # Never duplicate the configured name, or derive an identifier from it.
    if merged['user_name'] != current['user_name']:
        revision = uuid4().hex if merged['user_name'] else ''
    payload = {'version': 1, 'scope': slot, 'fields': merged}
    if revision:
        payload['name_revision'] = revision
    raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    protected = ai_providers._dpapi(raw, encrypt=True)
    if ai_providers._dpapi(protected) != raw:
        raise OSError('AI profile verification failed')
    changes = {slot: protected.hex()}
    if not any(name in data for name in _SLOTS.values()):
        changes.update({'ai_' + k: '' for k in FIELDS if 'ai_' + k in data})
    return changes
