"""Check source/bench coverage and links in the published Markdown guides."""
import json
from pathlib import Path
import re
import runpy
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SUITES = runpy.run_path(str(ROOT / 'scripts/run_tests.py'))['SUITES']


def check_modules():
    for rtl in sorted((ROOT / 'rtl').glob('*.sv')):
        name = rtl.stem
        if name == 'circular_row_buffer_synth':  # Fixed-size synthesis wrapper only.
            continue
        top = f'tb_{name}'
        bench = ROOT / 'tests/rtl' / f'{top}.sv'
        if not any(t == top and rtl.name in src for t, src in SUITES.values()):
            raise SystemExit(f'{name}: standalone bench missing from regression')
        tb = bench.read_text(encoding='utf-8')
        if not (re.search(rf'\bmodule\s+{top}\b', tb) and
                re.search(rf'\b{name}\s*(?:#\s*\(|\w+)', tb) and '$fatal' in tb):
            raise SystemExit(f'{bench}: expected a self-checking instance of {name}')
        note = ROOT / 'docs/modules' / f'{name}.md'
        text = note.read_text(encoding='utf-8')
        snapshot = re.search(r'^```systemverilog\n(.*?)\n```', text, re.M | re.S)
        if not snapshot or snapshot[1] != rtl.read_text(encoding='utf-8').rstrip():
            raise SystemExit(f'{note}: update RTL snapshot and review its line notes')
        if f'(modules/{name}.md)' not in (ROOT / 'docs/design.md').read_text(encoding='utf-8'):
            raise SystemExit(f'{name}: no walkthrough link from the reading map')
        print(f'PASS: {name}: source, walkthrough and standalone bench')


def check_links():
    docs = [ROOT/'README.md', *sorted((ROOT/'docs').rglob('*.md')),
            ROOT/'software/README.md', ROOT/'hardware/README.md', ROOT/'tests/independent_control/README.md']
    for doc in docs:
        prose = re.sub(r'^```.*?^```', '', doc.read_text(encoding='utf-8'), flags=re.M | re.S)
        if '[[' in prose:
            raise SystemExit(f'{doc}: replace wiki link with a relative Markdown link')
        for href in re.findall(r'\]\(([^)]+)\)', prose):
            url = urlsplit(href)
            if url.scheme or url.netloc:
                continue
            target = doc.parent / unquote(url.path) if url.path else doc
            if not target.exists():
                raise SystemExit(f'{doc}: broken link {href}')
            if url.fragment and target.suffix == '.md':
                headings = re.findall(r'^#{1,6}\s+(.+)$', target.read_text(encoding='utf-8'), re.M)
                slugs = {re.sub(r'[^\w -]', '', h.lower()).replace(' ', '-') for h in headings}
                if unquote(url.fragment) not in slugs:
                    raise SystemExit(f'{doc}: no such heading {href}')
    print(f'PASS: relative links in {len(docs)} guides')


def check_diagrams():
    for name in ('paper-core', 'paper-core-blocks', 'paper-core-lane', 'avalon',
                 'strip-row-ownership', 'strip-shared-port', 'strip-frame-times'):
        path = ROOT / 'docs/diagrams' / f'{name}.excalidraw'
        scene = json.loads(path.read_text(encoding='utf-8'))
        ids = [e['id'] for e in scene['elements'] if not e.get('isDeleted')]
        if scene['type'] != 'excalidraw' or not ids or len(set(ids)) != len(ids):
            raise SystemExit(f'{path}: invalid scene or duplicate element IDs')
        if path.with_suffix('.png').read_bytes()[:8] != b'\x89PNG\r\n\x1a\n':
            raise SystemExit(f'{path}: missing PNG preview')
    print('PASS: editable scenes and GitHub previews')


if __name__ == '__main__':
    check_modules()
    check_links()
    check_diagrams()
