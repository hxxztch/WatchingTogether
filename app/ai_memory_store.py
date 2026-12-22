"""Private, per-Windows-user notebooks. Never located in the install or asset tree."""
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from app.ai_baseline import author_workspace, local_root, refined_habits
from app.ai_habit_context import UNASSIGNED
from app.ai_personal_context import check_personal
from app.ai_plan_dates import recorded_day
from app.ai_plans import changed_booking, duplicate_booking, planned_day, rescheduled_text, same_plan
from app.ai_providers import _dpapi
from app.ai_taste import REMEMBER_KEYS
from app.ai_turn import titles
from app.ai_voice import HABIT_LABELS, split_key


def _now():
    return datetime.now().astimezone().isoformat(timespec='microseconds')


@dataclass(frozen=True)
class Record:
    kind: str
    key: str
    text: str
    topic: str = ''
    links: str = ''
    state: str = 'active'
    enabled: bool = True
    origin: str = 'chat'
    evidence: str = ''
    count: int = 1
    changed: str = field(default_factory=_now)
    uid: str = field(default_factory=lambda: uuid4().hex)
    recorded: str = ''
    targets: str = ''
    reference: str = ''
    family: str = ''
    name_revision: str = ''

    @property
    def book(self):
        return 'habits' if self.kind == 'habit' else 'memories'

    @property
    def subject(self):
        if self.kind == 'preference' and self.key in REMEMBER_KEYS:
            return 'preference', 'taste/remember', True
        # Keep stored keys compatible. A taste for a named work such as 《咖啡》
        # must not supersede the drink preference with the same normalized key.
        return self.kind, self.key, self.key.startswith('taste/') and bool(titles(self.text))

    @property
    def version(self):
        return self.uid + '@' + self.changed

    @property
    def first_recorded(self):
        return self.recorded or self.changed

    def check_writable(self):
        """Validate writes and restores without making older rows unreadable or undeletable."""
        if self.kind != 'habit' and isinstance(self.text, str) and len(self.text) <= 240:
            check_personal(self.text)

    def valid(self):
        return (self.kind in ('preference', 'event', 'habit') and self.state in ('active', 'pending', 'replaced')
                and all(isinstance(s, str) and s.strip() for s in (self.key, self.text, self.uid, self.changed))
                and (self.kind != 'habit' or self.state == 'pending' or self.key in HABIT_LABELS)
                and all(isinstance(s, str) for s in (self.topic, self.links, self.origin, self.evidence,
                                                    self.recorded, self.targets, self.reference, self.family))
                and (not self.family or self.kind == 'preference')
                and isinstance(self.name_revision, str)
                and (not self.name_revision or (self.kind == 'preference' and self.key == 'name'
                                                and (self.name_revision == 'legacy' or len(self.name_revision) == 32)))
                and (self.origin != 'rescope' or (self.kind == 'habit' and self.state == 'pending'
                     and self.key in HABIT_LABELS and bool(split_key(self.key)[0])
                     and bool(self.evidence) and len(self.targets.split()) == 1))
                and (not self.targets or self.kind == 'event' or self.origin == 'rescope' or
                     self.kind == 'preference' and self.key.startswith('taste/') and len(self.targets.split()) == 1)
                and (not self.reference or (self.kind == 'preference' and self.origin == 'reference'
                                             and self.state == 'pending' and self.evidence))
                and (self.origin != 'answer' or (self.kind == 'preference' and self.state == 'pending'
                      and self.key.startswith('taste/') and self.evidence and not self.targets))
                and (self.origin != 'dispute' or (self.kind in ('preference', 'event') and self.state == 'pending'
                                                 and not self.enabled and len(self.targets.split()) == 1
                                                 and not self.family))
                and (self.origin != 'reschedule' or (self.kind == 'event' and self.state == 'pending'
                                                      and self.enabled and bool(self.evidence) and bool(self.targets.split())))
                and (self.origin != 'choose_event' or (self.kind == 'event' and self.state == 'pending'
                                                      and not self.enabled and len(set(self.targets.split())) > 1))
                and len(self.text) <= 240 and len(self.evidence) <= 240
                and type(self.enabled) is bool and type(self.count) is int and self.count >= 1)


class StoreError(Exception):
    """A private database failure must not prevent speaking or expose its data."""


class StoreConflict(StoreError):
    """A local review changed the destination while this turn was pending."""


@dataclass(frozen=True)
class NotebookSnapshot:
    """In-memory read set. No content, subject hash or deleted record is kept in the clear markers."""
    rows: tuple = ()
    clears: tuple = ()

    def obsolete(self, book, current, clears, proposals):
        before, now = dict(self.clears), dict(clears)
        if before.get(book) != now.get(book):
            return set(proposals)
        # Compare the original read with the live document before applying
        # any proposals. Changes made within this very batch must not conflict.
        previous = {r for r in self.rows if r.book == book}
        if before.get('removed/' + book) != now.get('removed/' + book):
            # A row may have been created and erased entirely after we read.
            # With no identifiable removal, protect the whole affected book.
            if not previous.difference(current):
                return set(proposals)
        changed = set(current).symmetric_difference(previous)
        if not changed:
            return set()
        subjects = {r.subject for r in changed}
        versions = {r.version for r in changed}
        # A corrected event keeps a stable ID instead of its original text key.
        events = {r.text for r in changed if r.kind == 'event'}
        return {p for p in proposals if p.subject in subjects or versions.intersection(p.targets.split())
                or (p.kind == 'event' and p.text in events)}


def disputed_versions(rows):
    """Withhold only the exact version being questioned. An undecided review is never evidence."""
    return {r.targets for r in rows if r.state == 'pending'
            and (r.origin == 'dispute' or (r.origin == 'reschedule' and len(r.targets.split()) == 1))}


def usable_records(rows):
    rows = list(rows)
    paused = disputed_versions(rows)
    return [r for r in rows if r.state == 'active' and r.version not in paused]


def scope_source(rows, item):
    """A move never changes the behaviour or polarity, only its situation."""
    if item.origin != 'rescope':
        return None
    return next((r for r in rows if r.kind == 'habit' and r.version == item.targets
                 and r.origin in ('feedback', 'approval') and r.state in ('active', 'pending')
                 and r.evidence and r.enabled == item.enabled and r.key != item.key
                 and split_key(r.key)[1] == split_key(item.key)[1]), None)


def review_rows(rows):
    """A follow-up and its unconfirmed original are one decision in the inbox."""
    grouped = {r.targets for r in rows if r.origin == 'rescope' and scope_source(rows, r)}
    return [r for r in rows if r.state != 'pending' or r.version not in grouped]


def replacement_for(rows, old, edited=None):
    """Show and check the same active destination when accepting or restoring a record."""
    if old.targets and old.origin != 'rescope':
        # Corrections already identify their sources by exact version.
        return None
    item = edited or old
    for row in rows:
        if row.kind != item.kind or row.state != 'active' or row.uid == old.uid:
            continue
        if (row.subject == item.subject or (item.family and row.family == item.family)
                or (item.kind == 'event' and row.key.startswith('event/') and row.text == item.text)):
            return row
    return None


def move_habit(rows, proposal, *, reviewed=None):
    """Return the post-confirmation rows for a review or in-memory trial."""
    rows = list(rows)
    source = scope_source(rows, proposal)
    if not source or not proposal.valid():
        raise StoreConflict('原习惯已经变化，请重新核对。')
    if proposal in rows:
        rows.remove(proposal)
    destination = replacement_for(rows, proposal)
    if destination and reviewed is None:
        raise StoreConflict('新场合已有记录，请先核对当前设置。')
    rows.remove(source)
    if source.state == 'active':
        rows.append(replace(source, state='replaced'))
    if destination and destination.enabled == source.enabled and destination.origin != 'reset':
        # Keeping an existing setting is not fresh evidence to strengthen it.
        return rows
    moved = replace(proposal, changed=_now(), state='active', targets='', count=source.count,
                    origin='approval' if source.origin == 'approval' else 'confirmed',
                    evidence=(source.evidence + '　' + proposal.evidence)[:240])
    return MemoryStore._merge(rows, moved)


def _add_move(rows, item):
    """A pending reschedule is tied to the exact original versions, even when titles repeat."""
    targets = set(item.targets.split())
    held = {v for r in rows if r.origin in ('dispute', 'reschedule', 'choose_event')
            for v in r.targets.split()}
    if not targets or targets & held:
        return rows
    change = changed_booking(item.evidence)
    today = recorded_day(item.first_recorded)
    if not today or not change or duplicate_booking(item.text, rows, today):
        return rows
    previous = [r for r in rows if r.version in targets and r.kind == 'event'
                and r.enabled and r.state == 'active']
    if len(previous) != len(targets) or not all(
            same_plan(change[0], r.text, recorded=r.first_recorded, today=today)
            and rescheduled_text(change, r.text) == item.text for r in previous):
        return rows
    return [item, *rows]


def confirm_reschedule(rows, old, target=''):
    """Apply to the supplied rows only. The pending review has already been removed."""
    versions = old.targets.split()
    if len(versions) == 1 and not target:
        target = versions[0]
    if target not in versions:
        raise StoreError('请先选中要改期的原约定。')
    if _add_move(rows, old) is rows:
        raise StoreError('原约定已经变化，请重新核对。')
    # The date is relative to the new statement. Editing an old typo, in
    # contrast, still uses the original day. No raw chat survives approval.
    return MemoryStore._merge(rows, replace(old, origin='rescheduled', state='active',
                                           recorded=old.first_recorded, targets=target,
                                           changed=_now(), evidence=''))


def _event_key(rows, item):
    """Separate identical relative promises made on different dates, including pending reviews."""
    same_text = [r for r in rows if r.kind == 'event' and r.state != 'replaced'
                 and r.text == item.text and r.origin not in ('dispute', 'choose_event')]
    if not same_text:
        return item.key
    planned = planned_day(item.text, item.first_recorded)
    if planned:
        for row in same_text:
            if planned_day(row.text, row.first_recorded) == planned:
                return row.key
        # Use the same opaque family keys as edits. Never rename an existing row,
        # which may already have a pending correction tied to its exact version.
        return 'event/' + item.uid
    return next((r.key for r in same_text if r.state == 'active' and r.key.startswith('event/')), item.key)


def _check_reference(item, rows, paused):
    """If the source disappeared or is disputed, keep only the user's unresolved words."""
    if not item.reference:
        return item
    if any(r.uid == item.reference and r.kind == 'event' and r.enabled and r.state != 'replaced' and r.version not in paused
           and titles(r.text) == titles(item.text) for r in rows):
        return item
    return replace(item, text=item.evidence, evidence='', reference='', origin='chat', key='unresolved/' + item.uid,
                   topic='', links='', changed=_now())


def _revise_preference(rows, item):
    """Keep both tastes reversible even when a correction changes the lookup key."""
    current = [r for r in rows if r.state == 'active' and r.kind == 'preference']
    destination = next((r for r in current if r.subject == item.subject), None)
    if item.targets:
        source = next((r for r in current if r.version == item.targets and r.key.startswith('taste/')), None)
        if not source or not item.key.startswith('taste/'):
            raise StoreError('原偏好已变化，请刷新后再核对。')
    elif item.family:
        source = next((r for r in current if r.family == item.family), None)
    else:
        # Normal changes to this same taste stay in the same revision history.
        return rows, replace(item, family=destination.family) if destination and item.state == 'active' else item
    if destination and destination != source:
        raise StoreError('新偏好已有单独的记录，请分别核对，未覆盖任何内容。')
    if item.state == 'pending' or not source:
        return rows, item
    family = source.family or source.uid
    history = [replace(r, state='replaced', family=family) if r == source or (
        r.subject == source.subject and r.state == 'replaced' and not r.family) else r for r in rows]
    return history, replace(item, family=family, targets='', evidence='')


def private_path():
    try:
        mode = 'author' if author_workspace() else 'personal'
        return local_root() / mode / 'yachiyo-memory.db'
    except OSError as exc:
        raise StoreError('没有可用的本地用户目录。') from exc


class MemoryStore:
    """Two independent encrypted documents in one transaction, shared by all endpoints."""
    books = ('memories', 'habits')

    def __init__(self, path=None, codec=_dpapi):
        self.path = Path(path) if path else private_path()
        self._codec = codec

    @contextmanager
    def _open(self, *, write=False):
        try:
            if write:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            elif not self.path.is_file():
                yield None
                return
            with closing(sqlite3.connect(str(self.path), timeout=0.6)) as db, db:
                if write:
                    db.execute('PRAGMA secure_delete=ON')
                    db.execute('BEGIN IMMEDIATE')
                    db.execute('CREATE TABLE IF NOT EXISTS notebooks (name TEXT PRIMARY KEY, payload BLOB NOT NULL)')
                yield db
        except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
            raise StoreError('无法读写本机成长记录，请检查 Windows 账户和本地存储。') from exc

    def _read(self, db, book):
        row = db.execute('SELECT payload FROM notebooks WHERE name=?', (book,)).fetchone()
        if not row:
            return []
        content = json.loads(self._codec(row[0]).decode('utf-8'))
        if (not isinstance(content, dict) or content.get('format') != 1 or content.get('book') != book
                or not isinstance(content.get('items'), list)):
            raise ValueError('Unsupported notebook')
        revisions = content.get('name_revisions', {})
        if not isinstance(revisions, dict):
            raise ValueError('Invalid notebook')
        records = [Record(**item, name_revision=revisions.get(item['uid'], '')) for item in content['items']]
        if any(not item.valid() or item.book != book for item in records):
            raise ValueError('Invalid notebook')
        # Older clients could leave both 'remember' and '《Remember》' active.
        # Project the latest statement in memory. Keep every prior text and version.
        aliases = [r for r in records if r.state == 'active' and r.kind == 'preference' and r.key in REMEMBER_KEYS]
        if len(aliases) > 1:
            current = max(aliases, key=lambda r: r.changed)
            old = {r.uid for r in aliases if r is not current}
            records = [replace(r, state='replaced') if r.uid in old else r for r in records]
        return records

    def _write(self, db, book, items):
        if book == 'memories':
            # An edit, deletion or fresh statement resolves any outstanding check on the old version.
            live = {(r.version, r.subject) for r in items if r.state == 'active' and r.enabled}
            items = [r for r in items if r.origin != 'dispute' or (r.targets, r.subject) in live]
            if any(r.origin == 'reschedule' for r in items):
                # Never narrow an ambiguous change after the owner removed an occurrence.
                available = {version for version, subject in live if subject[0] == 'event'}
                items = [r for r in items if r.origin != 'reschedule' or available.issuperset(r.targets.split())]
            if any(r.origin == 'choose_event' for r in items):
                # Keep the original list of versions. Even when only one remains,
                # never infer which occurrence the author of the correction meant.
                possible = {version for version, subject in live if subject[0] == 'event'} - disputed_versions(items)
                items = [r for r in items if r.origin != 'choose_event' or possible.intersection(r.targets.split())]
        elif book == 'habits':
            # A pending move is attached to a specific statement. Forget it
            # together with the source, including after a manual correction.
            items = [r for r in items if r.origin != 'rescope' or scope_source(items, r)]
        if not items:
            db.execute('DELETE FROM notebooks WHERE name=?', (book,))
            return
        paused = disputed_versions(items)
        # Keep the v1 row format readable by older clients. Only this encrypted
        # document associates the nickname with a particular settings revision.
        data = {'format': 1, 'book': book, 'items': []}
        for item in items:
            payload = asdict(_check_reference(item, items, paused))
            revision = payload.pop('name_revision')
            if revision:
                data.setdefault('name_revisions', {})[item.uid] = revision
            data['items'].append(payload)
        sealed = self._codec(json.dumps(data, ensure_ascii=False).encode('utf-8'), encrypt=True)
        db.execute('INSERT OR REPLACE INTO notebooks VALUES (?, ?)', (book, sealed))

    @staticmethod
    def _clears(db):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_clears'").fetchone():
            return ()
        return tuple(db.execute('SELECT name, token FROM notebook_clears ORDER BY name'))

    @staticmethod
    def _mark_removal(db, name):
        # A constant number of opaque markers. No titles, text, identifiers or timestamps.
        db.execute('CREATE TABLE IF NOT EXISTS notebook_clears (name TEXT PRIMARY KEY, token TEXT NOT NULL)')
        db.execute('INSERT OR REPLACE INTO notebook_clears VALUES (?, ?)', (name, uuid4().hex))

    def history_stamp(self):
        """Check whether earlier turns may still be sent, without opening either encrypted notebook."""
        with self._open() as db:
            return self._clears(db) if db is not None else ()

    def snapshot(self):
        """Read both notebooks and their clear markers in the same SQLite transaction."""
        with self._open() as db:
            if db is None:
                return NotebookSnapshot()
            db.execute('BEGIN')
            records = [r for name in self.books for r in self._read(db, name)]
            return NotebookSnapshot(tuple(sorted(records, key=lambda r: r.changed, reverse=True)), self._clears(db))

    def records(self):
        return list(self.snapshot().rows)

    @staticmethod
    def _merge(rows, item):
        """Only an active replacement supersedes a fact. A suggestion has no authority."""
        if item.origin == 'rescope':
            if not scope_source(rows, item) or any(
                    r.origin == 'rescope' and r.targets == item.targets for r in rows):
                return rows
            return [item, *rows]
        if item.origin == 'reschedule':
            return _add_move(rows, item)
        if item.origin == 'choose_event':
            live = {r.version for r in rows if r.kind == 'event' and r.enabled and r.state == 'active'}
            if (not live.issuperset(item.targets.split())
                    or not (live - disputed_versions(rows)).intersection(item.targets.split())
                    or any(r.origin == item.origin and r.targets == item.targets for r in rows)):
                return rows
            return [item, *rows]
        if item.origin == 'dispute':
            if (item.targets in disputed_versions(rows) or not any(
                    r.subject == item.subject and r.version == item.targets and r.state == 'active' and r.enabled
                    for r in rows)):
                return rows
            return [item, *rows]
        if item.kind == 'preference':
            rows, item = _revise_preference(rows, item)
        elif item.targets:
            versions = item.targets.split()
            matches = [r for r in rows if r.kind == 'event' and r.state == 'active' and r.version in versions]
            if len(matches) != len(versions):
                raise StoreError('原经历已变化，未覆盖现有记录。请核对后再修改。')
            if item.state == 'active':
                if len(matches) != 1:
                    raise StoreError('请选择具体要更正的经历。')
                source = matches[0]
                # Link revisions by an opaque group, without retaining the old title in the new key.
                group = source.key if source.key.startswith('event/') else 'event/' + source.uid
                rows = [replace(r, key=group) if r == source else r for r in rows]
                anchor = item.first_recorded if item.origin == 'rescheduled' else source.first_recorded
                item = replace(item, key=group, targets='', evidence='', recorded=anchor)
        elif item.kind == 'event' and item.key.startswith('text/'):
            # A repeated statement after a correction must not create a second active copy.
            item = replace(item, key=_event_key(rows, item))
        kept = []
        for old in rows:
            if old.subject != item.subject:
                kept.append(old)
                continue
            same = (item.origin != 'rescheduled' and old.enabled == item.enabled
                    and (old.text == item.text or old.kind == 'habit')
                    and old.name_revision == item.name_revision
                    and old.targets == item.targets and (old.origin == 'reset') == (item.origin == 'reset'))
            if old.kind == 'habit' and split_key(old.key)[0] == UNASSIGNED:
                same = same and old.evidence == item.evidence
            if old.state == 'active':
                if same and item.origin == 'approval':
                    return rows
                if item.state == 'pending':
                    # A second correction can strengthen the cue, but only after approval.
                    stronger = (old.kind == 'habit' and old.enabled and item.evidence
                                and old.key not in refined_habits([old]))
                    if same and not stronger:
                        return rows
                    kept.append(old)
                elif same:
                    count = 1 if old.origin == 'approval' else old.count + 1
                    item = replace(item, count=count, uid=old.uid, evidence=item.evidence or old.evidence,
                                   recorded=old.first_recorded if old.kind == 'event' else '')
                else:
                    kept.append(replace(old, state='replaced'))
            elif old.state == 'pending':
                if item.state == 'pending' and same:
                    return rows
                if not same:
                    kept.append(old)
            else:
                kept.append(old)
        return [item, *kept]

    def add(self, proposals, *, snapshot=None, skipped=None):
        """Guard delayed writes. A manual review is atomic unless a skip list is supplied."""
        if not proposals:
            return []
        for item in proposals:
            item.check_writable()
        saved = []
        with self._open(write=True) as db:
            clears = self._clears(db) if snapshot is not None else ()
            for name in self.books:
                batch = [r for r in proposals if r.book == name]
                if not batch:
                    continue
                rows = self._read(db, name)
                if snapshot is not None:
                    obsolete = snapshot.obsolete(name, rows, clears, batch)
                    if obsolete:
                        if skipped is None:
                            raise StoreConflict('确认期间相关记录已经改变，本次没有保存。请核对后重试。')
                        skipped.extend(item for item in batch if item in obsolete)
                        batch = [item for item in batch if item not in obsolete]
                        if not batch:
                            continue
                identities = {}
                for item in batch:
                    if not item.valid() or item.state == 'replaced':
                        raise ValueError('Invalid proposal')
                    if item.reference:
                        source = identities.get(item.reference, item.reference)
                        item = _check_reference(replace(item, reference=source), rows, disputed_versions(rows))
                    merged = self._merge(rows, item)
                    if item.kind == 'event':
                        # Repeated events keep their original uid. Resolve a suggestion
                        # in the same message against the row that was actually saved.
                        identities[item.uid] = next((r.uid for r in merged if r.kind == 'event'
                                                     and r.state != 'replaced' and r.text == item.text), item.uid)
                    if merged != rows:
                        saved.append(merged[0])
                        rows = merged
                self._write(db, name, rows)
        return saved

    def change(self, old, action, *, edited=None, target='', reviewed=None):
        """Review, correct, restore or erase one exact version from the local UI."""
        if old.origin == 'reschedule' and (action not in ('accept', 'delete') or edited):
            raise ValueError('请确认改期，或保留原约定。')
        if old.origin == 'rescope' and (action not in ('accept', 'delete') or edited or target):
            raise ValueError('请确认更改场合，或保留原记录。')
        if old.origin == 'dispute' and (action not in ('retire', 'delete') or edited or target):
            raise ValueError('请选择保留或撤下原经历。' if old.kind == 'event' else '请选择保留或撤下原偏好。')
        if old.origin == 'choose_event' and (action not in ('retire', 'delete') or edited
                                             or (action == 'retire' and target not in old.targets.split())):
            raise ValueError('请选中要撤下的那次经历，或保留全部。')
        if action != 'delete' and old.kind == 'habit' and (edited or old).key not in HABIT_LABELS:
            raise ValueError('请先选择适用场合。')
        if action in ('accept', 'restore', 'edit'):
            (edited or old).check_writable()
        with self._open(write=True) as db:
            rows = self._read(db, old.book)
            if old not in rows:
                raise StoreError('这条记录已经改变，请刷新后再试。')
            if (reviewed is not None and action in ('accept', 'restore', 'edit')
                    and replacement_for(reviewed, old, edited) != replacement_for(rows, old, edited)):
                raise StoreConflict('当前记录已经变化，本次没有替换。请核对刷新后的内容。')
            rows.remove(old)
            if old.origin == 'rescope':
                if action == 'accept':
                    rows = move_habit(rows, old, reviewed=reviewed)
            elif old.origin == 'reschedule':
                if action == 'accept':
                    rows = confirm_reschedule(rows, old, target)
            elif old.origin == 'choose_event':
                if action == 'retire':
                    source = next((r for r in usable_records(rows) if r.version == target and r.kind == 'event' and r.enabled), None)
                    if not source:
                        raise StoreError('原经历已变化，请刷新后再核对。')
                    rows = [replace(r, state='replaced') if r == source else r for r in rows]
            elif old.origin == 'dispute':
                if action == 'retire':
                    source = next((r for r in rows if r.version == old.targets and r.state == 'active'
                                   and r.subject == old.subject), None)
                    if not source:
                        raise StoreError('原记录已变化，请刷新后再核对。')
                    rows = [replace(r, state='replaced') if r == source else r for r in rows]
            elif action in ('accept', 'restore', 'edit'):
                item = edited or old
                if item.key == old.key == 'name':
                    item = replace(item, name_revision=old.name_revision)
                if not item.valid() or item.kind != old.kind:
                    raise ValueError('Invalid edited record')
                if old.targets:
                    if target and target not in old.targets.split():
                        raise StoreError('原记录已变化，请刷新后再试。')
                    item = replace(item, targets=target or old.targets, uid=old.uid)
                elif (action == 'edit' and old.kind == 'preference' and old.key.startswith('taste/')
                      and item.key.startswith('taste/')):
                    if old.text == item.text:
                        return
                    rows.append(old)
                    item = replace(item, targets=old.version)
                elif action == 'edit' and old.kind == 'event' and not old.key.startswith('pact/'):
                    if old.text == item.text:
                        return
                    rows.append(old)
                    item = replace(item, targets=old.version)
                elif action == 'edit' and old.kind == 'habit' and (old.enabled != item.enabled or old.key != item.key):
                    rows.append(replace(old, state='replaced'))
                    if old.enabled == item.enabled:
                        item = replace(item, evidence=old.evidence)
                else:
                    item = replace(item, uid=old.uid, count=old.count, evidence=old.evidence,
                                   recorded=old.first_recorded if old.kind == 'event' else '')
                reset = old.origin == 'reset' and old.key == item.key and old.enabled == item.enabled
                approved = (old.origin == 'approval' and split_key(old.key)[1] == split_key(item.key)[1]
                            and old.enabled == item.enabled)
                origin = 'reset' if reset else 'approval' if approved else 'confirmed'
                item = replace(item, changed=_now(), state='active', origin=origin, reference='')
                if old.origin == 'answer':
                    # The accepted edit is the user's decision. Discard the fragment,
                    # which might even name a different work after correction.
                    item = replace(item, evidence='')
                rows = self._merge(rows, item)
            elif action != 'delete':
                raise ValueError('Unknown action')
            self._write(db, old.book, rows)
            if action == 'retire' or (action == 'delete' and old.state != 'pending'):
                self._mark_removal(db, 'removed/' + old.book)

    def remove_selected(self, selected, *, permanent=False):
        """Apply one local review to exact versions in both books, or roll it all back."""
        selected = tuple(selected)
        if (not selected or any(not isinstance(r, Record) or not r.valid()
                                or r.origin in ('dispute', 'choose_event', 'reschedule')
                                or (not permanent and r.state != 'active') for r in selected)
                or len(set(selected)) != len(selected)):
            raise StoreError('请重新选择记录。只能撤下正在使用的记录。')
        with self._open(write=True) as db:
            for book in self.books:
                chosen = {r for r in selected if r.book == book}
                if not chosen:
                    continue
                rows = self._read(db, book)
                if not chosen.issubset(rows):
                    raise StoreError('所选记录已变化，本次没有更改。请刷新后重新选择。')
                if permanent:
                    rows = [r for r in rows if r not in chosen]
                else:
                    rows = [replace(r, state='replaced') if r in chosen else r for r in rows]
                self._write(db, book, rows)
                self._mark_removal(db, 'removed/' + book)

    def clear(self, book):
        if book not in self.books:
            raise StoreError('请指定要清空的记录类别。')
        with self._open(write=True) as db:
            self._write(db, book, [])
            # An initially empty notebook is indistinguishable from a newly
            # cleared one without a barrier. Never keep a tombstone per item.
            self._mark_removal(db, book)
