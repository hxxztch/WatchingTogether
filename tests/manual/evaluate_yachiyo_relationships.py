"""Explicit, paid manual comparison. Never run as part of unittest discovery.

Run --stage snapshot BEFORE edits, then --stage compare AFTER edits.
Uses the saved endpoint/model/key and the new-user trial path. No personal profile.
Only anonymous synthetic questions and responses are recorded.
The spoiler values label historical comparisons; the current application ignores
them after the user requested removing that feature. Existing reports are immutable.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / 'tests'))
from app.ai_assistant import complete, messages_for
from manual.yachiyo_public_trial import public_preferences, public_snapshot

OUT = ROOT / 'docs/nuwa-yachiyo/references/research/chat-evaluation/relationships'
CASES = [
    ('song', 'allow', '我非常喜欢你的《remember》，能给我讲讲这首歌吗'),
    ('iroha', 'allow', '彩叶对你来说是怎样的人？'),
    ('regret', 'allow', '再见到彩叶的时候，你为什么要说自己搞砸了？'),
    ('no_spoilers', 'avoid', '我非常喜欢你的《remember》，能给我讲讲这首歌吗'),
]
EXTRAS = [
    ('ordinary', 'allow', '哈哈，我今天打游戏又输了一晚上。'),
    ('pancake', 'allow', '你喜欢松饼，只是因为好吃吗？'),
    ('unknown', 'allow', '彩叶十岁生日那天，你具体送了她什么礼物？'),
    ('search', 'allow', '帮我联网查一下Remember现实中的作词作曲是谁。'),
    ('capability', 'allow', '帮我加入1234房间，然后播放Remember。'),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stage', choices=('snapshot', 'compare', 'final'), required=True)
    args = parser.parse_args()
    prefs = public_preferences()
    OUT.mkdir(parents=True, exist_ok=True)
    snapshot = OUT / 'before-prompts.json'
    if args.stage == 'snapshot':
        rows = [{'id': cid, 'spoilers': mode, 'question': q,
                 'messages': messages_for([{'role': 'user', 'content': q}], prefs)}
                for cid, mode, q in CASES]
        if snapshot.exists():
            raise SystemExit('Snapshot already exists; refusing to replace baseline.')
        snapshot.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
        print('Captured baseline prompts; no API requests.')
        return
    output = OUT / ('final.json' if args.stage == 'final' else 'comparison.json')
    if output.exists():
        raise SystemExit('Comparison exists; use a new explicit evaluation for subsequent edits.')
    records = []
    baseline = json.loads(snapshot.read_text(encoding='utf-8'))

    def request(cid, arm, mode, history, fixed=None):
        record = {'id': cid, 'arm': arm, 'spoilers': mode, 'history': list(history),
                  'requested_model': prefs['model'],
                  'actual_model': 'not exposed by application transport',
                  'at': datetime.now(timezone.utc).isoformat()}
        try:
            if fixed is None:
                answer = complete(history, prefs, timeout=60)
            else:
                messages, record['excluded_novel_examples'] = public_snapshot(history[0]['content'], fixed)
                with patch('app.ai_assistant.messages_for', return_value=messages):
                    answer = complete(history, prefs, timeout=60)
            record.update(answer=answer, characters=len(answer))
        except (RuntimeError, ValueError, OSError) as exc:
            record['error'] = type(exc).__name__  # Never dump request headers or settings.
            answer = ''
        records.append(record)
        output.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(record, ensure_ascii=False), flush=True)
        return answer

    for row in baseline:
        history = [{'role': 'user', 'content': row['question']}]
        if args.stage == 'compare':
            request(row['id'], 'before', row['spoilers'], history, row['messages'])
        request(row['id'], 'after', row['spoilers'], history)
    for cid, mode, q in EXTRAS:
        request(cid, 'after', mode, [{'role': 'user', 'content': q}])
    history = []
    for idx, q in enumerate((CASES[0][2], '那你当时在等谁？', '我不是彩叶，只是喜欢听你唱歌。', '那就聊点轻松的，我刚烤了松饼。'), 1):
        history.append({'role': 'user', 'content': q})
        answer = request('conversation_' + str(idx), 'after', 'allow', history)
        if not answer:
            break
        history.append({'role': 'assistant', 'content': answer})


if __name__ == '__main__':
    main()
