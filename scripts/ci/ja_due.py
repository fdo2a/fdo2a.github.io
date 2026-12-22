"""Check published inputs before starting the translation worker."""
from pathlib import Path

from scripts.ja import runner as r


def due(root):
    cfg = r.load_config(root)
    if not cfg.enabled or cfg.executor != 'cloud':
        return False
    ledger, error = r.state.load_ledger(root)
    if error:
        return True
    pages = ledger['pages']
    tree = r.scope_tree(root)
    if pages.keys() - tree.keys():
        return True
    live = {p for p, e in pages.items() if e['status'] in r.LIVE and (root/'ja'/p).is_file()}
    live |= r.native_owner.paths(root)
    gloss = r.glossary_version()
    for path in tree:
        entry = pages.get(path)
        if not entry:
            if r.eligible(path, cfg.start):
                return True
            continue
        frozen = entry['status'] == 'held' and (entry.get('reason') or '').startswith('확인 안 된 인명: ')
        if not frozen and (entry['status'] != 'published' or path not in live):
            return True
        inp = r.inputs(root, path, gloss, live=live)
        if r.state.classify(entry, inp.source_blob, inp.deps, inp.text_hash, inp.renderer) != 'fresh':
            return True
    return False


if __name__ == '__main__':
    print('due=' + str(due(Path.cwd())).lower())
