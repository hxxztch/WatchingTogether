"""Verify development excerpts against a supplied or locally archived translation."""
import argparse
import hashlib
import io
from pathlib import Path
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.ai_dialogue_examples import load_dialogue_examples


def verify(epub):
    data = load_dialogue_examples()
    if not data['scenes']:
        raise ValueError('No valid dialogue archive')
    blob = epub.read_bytes() if isinstance(epub, Path) else epub.getvalue()
    if hashlib.sha256(blob).hexdigest() != data['source_sha256']:
        raise ValueError('Different EPUB edition, cannot verify paragraph numbers')

    paragraphs = {}
    checked = set()
    with ZipFile(io.BytesIO(blob)) as book:
        for scene in data['scenes']:
            member = scene['member']
            if member not in paragraphs:
                root = ElementTree.fromstring(book.read(member))
                texts = (''.join(e.itertext()).strip() for e in root.iter()
                         if e.tag.split('}')[-1] in ('p', 'h1', 'h2', 'h3'))
                paragraphs[member] = [text for text in texts if text]
            last = 0
            for turn in scene['turns']:
                number = turn['paragraph']
                if (member, number) in checked or number <= last:
                    raise ValueError(f'Duplicate or out-of-order passage at {member} #{number}')
                if number > len(paragraphs[member]) or paragraphs[member][number - 1] != turn['quote']:
                    raise ValueError(f'Text mismatch at {member} #{number}')
                if scene.get('form', '对白') == '对白' and not turn['quote'].startswith('「'):
                    raise ValueError(f'Expected quoted dialogue at {member} #{number}')
                checked.add((member, number))
                last = number
    print(f"EPUB SHA-256 matched. Verified {len(checked)} passages in {len(data['scenes'])} scenes.")


def verify_archived():
    from app.ai_author import AuthorLibrary
    from app.ai_reading import epub_sections
    library = AuthorLibrary()
    data = load_dialogue_examples()
    if not data['scenes']:
        raise ValueError('No verified novel index in the registered author library')
    digest = data['source_sha256']
    item = next((s for s in library.materials() if s.sha256 == digest), None)
    if not item:
        raise ValueError('Matching translation was not found in the local author library')
    with library.connect() as db, io.BytesIO() as reader:
        library.stream(db, item, reader)
        verify(reader)
        reader.seek(0)
        chapters = {s.member: s.lines for s in epub_sections(reader)}
        for scene in data['scenes']:
            lines = chapters.get(scene['member'], ())
            for turn in scene['turns']:
                n = turn['paragraph']
                if not 1 <= n <= len(lines) or lines[n - 1] != ' '.join(turn['quote'].split()):
                    raise ValueError(f"Author reader location mismatch in {scene['member']} #{n}")
        print('Author reader locations matched every verified passage.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('epub', type=Path, nargs='?')
    source.add_argument('--archive', action='store_true', help='Verify the local encrypted copy in memory')
    parser.add_argument('--check-public', action='store_true',
                        help='Also compare the verified passages to public knowledge and chat cues')
    args = parser.parse_args()
    if args.archive:
        verify_archived()
    else:
        verify(args.epub)
    if args.check_public:
        from app.ai_knowledge import load_knowledge
        from tools.yachiyo_audit import dialogue_matches
        matches = list(dialogue_matches(load_dialogue_examples(), load_knowledge()))
        for section, position, key, chapter, paragraph in matches:
            print(f'Check {section} #{position} {key} against {chapter} #{paragraph}.')
        if matches:
            parser.exit(1, f'{len(matches)} potential text overlaps. Review in the author workspace.\n')
        print('No complete lines of 6+ characters or fragments of 12+ characters matched the public wording.')
