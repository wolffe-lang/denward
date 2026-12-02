#!/usr/bin/env python3
"""The read-only command boundary, and its self-test.

From src/denward.lu, follow `use` lines through the repository's own modules. The closure may import only
the modules named below, may call only the reading file-system functions named below, must open every file
with the read-only no-follow mode, and may not reach a raw host builtin. Package capabilities are fixed.
So no write, create, remove, rename, link, mode, owner or time-setting call is reachable from the command.

`--self-test` plants each forbidden shape in a copy of the sources, in memory, and requires the check to
see every one; the unplanted sources must pass first.
"""
import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
LOCAL = {'cli', 'census', 'compare', 'tree', 'manifest'}
STD = {'std.fs', 'std.str as text', 'std.x.crypto.sha2'}
CAPABILITIES = {'src/wolf.pkg': '[env, fs]', 'src/cli/wolf.pkg': '[]', 'src/census/wolf.pkg': '[fs]',
                'src/compare/wolf.pkg': '[fs]', 'src/tree/wolf.pkg': '[fs]', 'src/manifest/wolf.pkg': '[fs]'}
READING = {'File', 'Info', 'Entry', 'NOFOLLOW', 'open', 'open_dir', 'open_dir_at', 'open_at', 'lstat_at',
           'entries_at', 'fstat_record', 'read_into', 'read_link', 'close', 'answered'}
READ_MODE = '5 + fs.NOFOLLOW'
RAW = re.compile(r'\b(?:fs|net|process|os|proc)_\w+|\bextern\b')


def sources():
    files = {}
    for p in sorted((ROOT / 'src').rglob('*')):
        if p.is_file() and (p.suffix == '.lu' or p.name == 'wolf.pkg'):
            files[str(p.relative_to(ROOT))] = p.read_text()
    return files


def strip_comments(text):
    return '\n'.join(line.split('//', 1)[0] for line in text.splitlines())


def calls_of(text, name):
    """The argument text of every `fs.<name>(...)` call, parentheses balanced."""
    out = []
    for m in re.finditer(r'\bfs\.' + name + r'\(', text):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            depth += {'(': 1, ')': -1}.get(text[i], 0)
            i += 1
        out.append(text[m.end():i - 1])
    return out


def split_args(args):
    parts, depth, cur = [], 0, ''
    for c in args:
        if c == ',' and depth == 0:
            parts.append(cur.strip())
            cur = ''
            continue
        depth += {'(': 1, '[': 1, '{': 1, ')': -1, ']': -1, '}': -1}.get(c, 0)
        cur += c
    if cur.strip():
        parts.append(cur.strip())
    return parts


def check(files):
    """Every boundary violation in a {relative path: text} map, as short strings; [] is the boundary held."""
    bad = []
    for name, text in files.items():
        if name.endswith('.lu') and RAW.search(strip_comments(text)):
            bad.append('raw-builtin ' + name)
    seen, todo = set(), ['src/denward.lu']
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        if name not in files:
            bad.append('missing ' + name)
            continue
        text = strip_comments(files[name])
        for use in re.findall(r'(?m)^\s*use[ \t]+([^\n]+?)\s*$', text):
            if use in STD:
                continue
            if use in LOCAL:
                todo += sorted(n for n in files if n.startswith('src/' + use + '/') and n.endswith('.lu'))
                if not any(n.startswith('src/' + use + '/') for n in files):
                    bad.append('missing-module ' + use)
                continue
            bad.append('import ' + name + ' ' + use)
        for fn in re.findall(r'\bfs\.(\w+)', text):
            if fn not in READING:
                bad.append('call ' + name + ' fs.' + fn)
        for args in calls_of(text, 'open_at'):
            parts = split_args(args)
            if len(parts) != 4 or parts[2] != READ_MODE or parts[3] != '0':
                bad.append('open-mode ' + name)
    for module in sorted(LOCAL):
        if not any(n.startswith('src/' + module + '/') and n.endswith('.lu') for n in seen):
            bad.append('not-reached ' + module)
    for pkg, caps in CAPABILITIES.items():
        text = files.get(pkg, '')
        found = re.findall(r'capabilities:\s*(\[[^\]]*\])', text)
        if found != [caps] or not local_deps(text):
            bad.append('package ' + pkg)
    return bad


def local_deps(text):
    """A package may depend only on the command's own modules, each by its sibling directory."""
    if 'deps:' not in text:
        return True
    body = text.split('deps:', 1)[1]
    deps = re.findall(r'(\w+):\s*\{\s*path:\s*"([^"]*)"\s*\}', body)
    entries = len(re.findall(r'\w+:\s*\{', body))
    return bool(deps) and len(deps) == entries and all(n in LOCAL and path == '../' + n for n, path in deps)


MUTATIONS = [
    ('a write call', 'src/census/census.lu', lambda t: t + '\nfn planted() -> () ! {io, invalid} {\n    fs.write_chunk(mut fs.stdout(), List[byte]())?\n}\n'),
    ('a whole-file write', 'src/compare/compare.lu', lambda t: t + '\nfn planted() -> () ! {not_found, denied, io} {\n    fs.write_text("x", "y")?\n}\n'),
    ('a remove', 'src/tree/tree.lu', lambda t: t + '\nfn planted(d: fs.File) {\n    fs.remove_at(d, "x") else |_| { }\n}\n'),
    ('a time set', 'src/census/census.lu', lambda t: t + '\nfn planted() {\n    fs.set_times("x", 0, 0) else |_| { }\n}\n'),
    ('a writing open', 'src/tree/tree.lu', lambda t: t.replace(READ_MODE, '1', 1)),
    ('a raw builtin', 'src/compare/compare.lu', lambda t: t + '\nfn planted() {\n    fs_write_chunk(1, List[byte]()) else |_| { }\n}\n'),
    ('a process import', 'src/census/census.lu', lambda t: 'use std.process\n' + t),
    ('an archive import', 'src/compare/compare.lu', lambda t: 'use archive\n' + t),
    ('a network capability', 'src/census/wolf.pkg', lambda t: t.replace('capabilities: [fs]', 'capabilities: [fs, net]')),
    ('a dependency', 'src/cli/wolf.pkg', lambda t: t.replace('}', '    deps: { archive: { path: "../archive" } },\n}', 1)),
]


def self_test(files):
    failures = []
    if check(files):
        failures.append('unplanted-sources-red')
    for label, path, plant in MUTATIONS:
        changed = dict(files)
        if path not in changed:
            failures.append('plant-target-missing ' + label)
            continue
        changed[path] = plant(changed[path])
        if changed[path] == files[path] or not check(changed):
            failures.append('plant-not-seen ' + label)
    return failures


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    files = sources()
    bad = self_test(files) if a.self_test else check(files)
    for b in bad:
        print('FAIL ' + b)
    print(('FAIL ' if bad else 'PASS ') + ('boundary-self-test' if a.self_test else 'read-only-command-boundary'))
    return int(bool(bad))


if __name__ == '__main__':
    sys.exit(main())
