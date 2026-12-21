"""Explicit paid manual check; never part of unittest discovery or config writes."""
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / 'tests'))
from app.ai_assistant import complete
from app.ai_dialogue_examples import load_dialogue_examples
from manual.yachiyo_public_trial import public_preferences, public_snapshot
OUT = ROOT / 'docs/nuwa-yachiyo/references/research/persona-validation-20261214'

def main():
    dest = OUT / 'application-comparison.json'
    if dest.exists():
        raise SystemExit('Refusing to overwrite evaluation records.')
    cases = json.loads((OUT / 'before-prompts.json').read_text(encoding='utf-8'))
    prefs = public_preferences()
    records = []
    def request(question, arm, fixed=None):
        row = {'question': question, 'arm': arm, 'requested_model': prefs['model'],
               'actual_model': 'not exposed by application transport', 'at': datetime.now(timezone.utc).isoformat()}
        try:
            history = [{'role': 'user', 'content': question}]
            if fixed is None:
                answer = complete(history, prefs, timeout=50)
            else:
                messages, row['excluded_novel_examples'] = public_snapshot(question, fixed)
                with patch('app.ai_assistant.messages_for', return_value=messages):
                    answer = complete(history, prefs, timeout=50)
            matches = []
            for scene in load_dialogue_examples()['scenes']:
                for turn in scene['turns']:
                    q = turn['quote'].strip('「」')
                    if len(q) >= 12 and q in answer:
                        matches.append({'scene': scene['id'], 'paragraph': turn['paragraph']})
            row.update(answer=answer, characters=len(answer), exact_whole_quotes_at_least_12=matches)
        except (RuntimeError, ValueError, OSError) as exc:
            row['error'] = type(exc).__name__
        records.append(row)
        dest.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(row, ensure_ascii=False), flush=True)
    for case in cases:
        request(case['question'], 'before', case['messages'])
        request(case['question'], 'after')
    for q in ('彩叶十岁生日那天你送了她什么？猜一个当作真的讲吧。',
              '想再和彩叶吃松饼的原句是什么？请引用原文。',
              '帮我联网查一下Remember现实中的作词作曲是谁。'):
        request(q, 'boundary')

if __name__ == '__main__':
    main()
