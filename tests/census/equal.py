#!/usr/bin/env python3
"""Two censuses agree except named words: the check between a census taken on one host and a census of
the same tree taken on another.

    equal.py LEFT RIGHT [--ignore WORD,...]
    equal.py --self-test

Both files must pass tests/census/model.py's strict checker. Records are matched by path and must come in
the same order. Every file-record word is compared except the ignored ones; by default the access, change
and birth times, which a copy between hosts cannot keep. Header words (root, its device, the answered mask,
the tool version) are never compared. Prints one PASS or FAIL line, the FAIL with the first differences.
"""
import argparse
import hashlib
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[2]
MODEL = runpy.run_path(str(ROOT / 'tests/census/model.py'))
IGNORED = ['atime_sec', 'atime_nsec', 'ctime_sec', 'ctime_nsec', 'birthtime_present', 'birthtime_sec',
           'birthtime_nsec']


def differences(left, right, ignore):
    try:
        _, lex, lfiles, _ = MODEL['parse'](left)
    except MODEL['CensusError'] as e:
        return ['left-' + str(e)]
    try:
        _, rex, rfiles, _ = MODEL['parse'](right)
    except MODEL['CensusError'] as e:
        return ['right-' + str(e)]
    out = []
    if lex != rex:
        out.append('exclusions')
    lp = [f['path'] for f in lfiles]
    rp = [f['path'] for f in rfiles]
    for p in sorted(set(lp) - set(rp), key=str.encode):
        out.append('only-left ' + repr(p))
    for p in sorted(set(rp) - set(lp), key=str.encode):
        out.append('only-right ' + repr(p))
    right_by = {f['path']: f for f in rfiles}
    for f in lfiles:
        g = right_by.get(f['path'])
        if g is None:
            continue
        for k in MODEL['FILE_KEYS']:
            if k not in ignore and f[k] != g[k]:
                out.append('word %r %s' % (f['path'], k))
    if not out and lp != rp:
        out.append('order')
    return out


def record(path, kind='file', **over):
    r = {'record': 'file', 'path': path, 'type': kind, 'mode': 0o644, 'uid': 1000, 'gid': 1000, 'user': '',
         'group': '', 'length': 0, 'sha256': '', 'object': '', 'link_group': '', 'target': '',
         'atime_sec': 1700000000, 'atime_nsec': 0, 'mtime_sec': 1700000000, 'mtime_nsec': 0,
         'ctime_sec': 1700000000, 'ctime_nsec': 0, 'birthtime_present': False, 'birthtime_sec': 0,
         'birthtime_nsec': 0, 'sparse': False, 'extent_count': 0}
    if kind == 'file':
        r['sha256'] = r['object'] = hashlib.sha256(b'').hexdigest()
    if kind == 'dir':
        r['mode'] = 0o755
    if kind == 'symlink':
        r['target'] = 'f'
        r['length'] = 1
        r['sha256'] = r['object'] = hashlib.sha256(b'f').hexdigest()
    r.update(over)
    return r


def census(records, root='/r'):
    head = {'record': 'census', 'schema': 1, 'tool_version': 'denward 0.0.0-dev', 'root': root, 'root_dev': 1,
            'answered': 0x3ffff}
    end = {'record': 'end', 'file_count': len(records), 'logical_bytes': sum(r['length'] for r in records),
           'sparse_candidates': 0}
    return b''.join(MODEL['encode'](o) for o in [head, *records, end])


def self_test():
    base = [record('d', 'dir'), record('d/f'), record('l', 'symlink')]
    left = census(base)
    cases = [
        ('equal-other-host', census([dict(r, atime_sec=1, ctime_sec=2, ctime_nsec=3) for r in base], '/elsewhere'),
         False),
        ('mode', census([base[0], dict(base[1], mode=0o600), base[2]]), True),
        ('owner', census([base[0], dict(base[1], uid=0), base[2]]), True),
        ('group', census([base[0], dict(base[1], gid=0), base[2]]), True),
        ('digest', census([base[0], dict(base[1], length=1, sha256=hashlib.sha256(b'x').hexdigest(),
                                          object=hashlib.sha256(b'x').hexdigest()), base[2]]), True),
        ('mtime-seconds', census([base[0], dict(base[1], mtime_sec=1700000001), base[2]]), True),
        ('mtime-nanoseconds', census([base[0], dict(base[1], mtime_nsec=1), base[2]]), True),
        ('link-text', census([base[0], base[1], dict(base[2], target='g', sha256=hashlib.sha256(b'g').hexdigest(),
                                                       object=hashlib.sha256(b'g').hexdigest())]), True),
        ('missing', census([base[0], base[2]]), True),
        ('extra', census([*base, record('m')]), True),
        ('order', b''.join(left.splitlines(keepends=True)[i] for i in [0, 1, 3, 2, 4]), True),
        ('truncated', left[:-1], True),
    ]
    bad = []
    if differences(left, left, IGNORED):
        bad.append('unmutated')
    for name, right, red in cases:
        found = differences(left, right, IGNORED)
        if bool(found) != red:
            bad.append(name)
    print(('FAIL equal-self-test ' + ','.join(bad)) if bad else 'PASS equal-self-test cases=%d' % (len(cases) + 1))
    return int(bool(bad))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('left', nargs='?', type=Path)
    ap.add_argument('right', nargs='?', type=Path)
    ap.add_argument('--ignore', default=','.join(IGNORED))
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.left is None or a.right is None:
        ap.error('two censuses are needed')
    ignore = [w for w in a.ignore.split(',') if w]
    found = differences(a.left.read_bytes(), a.right.read_bytes(), ignore)
    if found:
        print('FAIL census_equal ' + ' '.join(found[:8]) + (' (+%d more)' % (len(found) - 8) if len(found) > 8 else ''))
        return 1
    print('PASS census_equal ignored=' + ','.join(ignore))
    return 0


if __name__ == '__main__':
    sys.exit(main())
