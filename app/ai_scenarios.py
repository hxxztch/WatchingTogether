"""Author-written test conversations. Never infer them from a transcript or a review."""
from dataclasses import dataclass, field, replace
import re
from uuid import uuid4

from app.ai_conversation import RECENT_MESSAGES
from app.ai_memory_store import StoreError
from app.ai_trial import TrialInputError, check_trial_text, shared_history, shared_turns, trial_route

MAX_TURNS = (RECENT_MESSAGES - 1) // 2
_STALE = '这份试聊情境已修改或删除，请重新选择。'


@dataclass(frozen=True)
class Scenario:
    """An opaque id identifies one exact set of inputs, including the last question."""
    title: str
    pairs: tuple
    question: str
    uid: str = field(default_factory=lambda: uuid4().hex)

    def __post_init__(self):
        # JSON returns lists. Never interpret a two-character string as a pair.
        if (not isinstance(self.pairs, (list, tuple)) or not 1 <= len(self.pairs) <= MAX_TURNS
                or any(not isinstance(p, (tuple, list)) or len(p) != 2 for p in self.pairs)):
            raise ValueError(f'请手填 1 到 {MAX_TURNS} 轮问答。')
        object.__setattr__(self, 'pairs', tuple(tuple(p) for p in self.pairs))

    def validate(self, key=''):
        if not isinstance(self.uid, str) or not re.fullmatch('[a-f0-9]{32}', self.uid):
            raise ValueError('无法识别这份试聊情境。')
        check_trial_text(self.title, key, 'title')
        if len(self.title.splitlines()) != 1:
            raise TrialInputError('title', '请写在一行内。')
        check_trial_text(self.question, key, 'question')
        history = shared_history(self.pairs)
        shared_turns(history, key)
        if any(text != text.strip() for text in (self.title, self.question, *(m['content'] for m in history))):
            raise ValueError('请去掉首尾空白。')
        if trial_route(self.question, history, False, key).kind != 'chat':
            raise TrialInputError('question', '请用普通聊天，去掉联网查询、原句核对、记忆指令或本机操作。')

    def matches_turn(self, history, question):
        return question == self.question and history == shared_history(self.pairs)


# Both sides end on the same user line. These fictional conversations are
# only for the author's preview, never examples in the persona or saved reviews.
_CONTEXT_PAIRS = (
    ('那她是什么时候写的？',
     ('彩叶写歌', (('《Remember》最初的旋律是谁写的？', '彩叶呀。'),)),
     ('朋友来信', (('我朋友寄了封信来。', '她还用手写信呀？'),))),
    ('我现在有点紧张。',
     ('快上台了', (('明天轮到我上台了。', '这么快，明天就到了呀。'),)),
     ('调岗面谈', (('我明天要去谈调岗的事。', '是你想去的那个组吗？'),))),
    ('你觉得呢？',
     ('要不要重录', (('我把小样给朋友听了。', '这么快就给他听啦。'), ('他让我把那声笑剪掉。', '啊，那声笑。'))),
     ('谁的好结局', (('我喜欢电影的结尾。', '最后她怎么选的？'), ('他们明明都说那样她才会幸福。', '大家都这么想啊。')))),
    ('副歌那下换气我好喜欢。',
     ('听八千代唱', (('我在听你唱的《Remember》。', '听到哪儿了？'),)),
     ('听朋友翻唱', (('我在听朋友翻唱的《Remember》。', '她也唱过呀？'),))),
    ('我怕她认不出我了。',
     ('重见老同学', (('今天要见好多年没见的老同学。', '你们约在哪儿呀？'),)),
     ('换了装扮', (('刚才游戏里换了个新造型。', '打算给队友一个惊喜？'),))),
    ('就差一分。',
     ('打完游戏', (('我刚和同学打完一局游戏。', '赢了吗？'),)),
     ('考试出分', (('考试成绩出来了。', '怎么样？'),))),
    ('那她当时什么反应？',
     ('照顾彩叶', (('彩叶生病时你是不是说重了话？', '我那时说得太重了。'),)),
     ('朋友争执', (('我跟室友吵了一架。', '你们怎么啦？'), ('我觉得自己话说重了。', '是当面说的呀。')))),
    ('一翻面就掉地上了。',
     ('亲手煎松饼', (('我今天第一次自己煎松饼。', '闻着香吗？'),)),
     ('看室友下厨', (('我室友今天第一次煎松饼。', '她煎得怎么样？'),))),
)


def context_examples():
    """Return fresh, unsaved cases in pairs. A temporary id never identifies a library row."""
    return tuple(Scenario(f'{n}{side} · {title}', pairs, question)
                 for n, (question, left, right) in enumerate(_CONTEXT_PAIRS, 1)
                 for side, (title, pairs) in zip('AB', (left, right)))


class ScenarioStore:
    """Reuse the author account and encryption. Opening an older library never migrates it."""
    def __init__(self, library):
        self.library = library

    @staticmethod
    def _exists(db):
        return db is not None and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='scenarios'").fetchone()

    def _read(self, row):
        scenario = self.library._load(row, Scenario)
        scenario.validate()
        return scenario

    def all(self):
        with self.library.connect() as db:
            if not self._exists(db):
                return []
            return [self._read(row) for row in db.execute('SELECT id, value FROM scenarios ORDER BY rowid DESC')]

    def lookup(self, db, uid):
        if self._exists(db):
            row = db.execute('SELECT id, value FROM scenarios WHERE id=?', (uid,)).fetchone()
            if row:
                return self._read(row)
        raise StoreError(_STALE)

    def check(self, scenario):
        with self.library.connect() as db:
            if self.lookup(db, scenario.uid) != scenario:
                raise StoreError(_STALE)

    def save(self, draft, *, original=None, key=''):
        if type(draft) is not Scenario:
            raise ValueError('请先填写试聊情境。')
        draft.validate(key)
        # Allocate ids here, never reuse a deleted id supplied by a stale editor. A
        # rename leaves all inputs unchanged and therefore keeps the same review group.
        uid = uuid4().hex
        if original and (draft.pairs, draft.question) == (original.pairs, original.question):
            uid = original.uid
        item = replace(draft, uid=uid)
        with self.library.connect(write=True) as db:
            if original is None:
                db.execute('CREATE TABLE IF NOT EXISTS scenarios (id TEXT PRIMARY KEY, value BLOB NOT NULL)')
                db.execute('INSERT INTO scenarios VALUES (?, ?)', (item.uid, self.library.seal(item)))
            else:
                if self.lookup(db, original.uid) != original:
                    raise StoreError(_STALE)
                db.execute('UPDATE scenarios SET id=?, value=? WHERE id=?',
                           (item.uid, self.library.seal(item), original.uid))
        return item

    def remove(self, item):
        with self.library.connect(write=True) as db:
            if self.lookup(db, item.uid) != item:
                raise StoreError(_STALE)
            db.execute('DELETE FROM scenarios WHERE id=?', (item.uid,))
