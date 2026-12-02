#!/usr/bin/env python3
"""Census and compare rows: the real command against generated trees, judged by tests/census/model.py.

Every fixture is generated under the workspace. Rows print PASS, FAIL or NOT-RUN at column 0; a NOT-RUN
row is never counted as a pass. Rows that need root or a GNU tool say so; on Linux a missing GNU tool is
a failure, and with --require-root a row that needs root fails rather than being skipped.
"""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import runpy
import shutil
import socket
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
MODEL = runpy.run_path(str(ROOT / 'tests/census/model.py'))
CensusError = MODEL['CensusError']
T0 = 1700000000
LINUX = platform.system() == 'Linux'


class Ctx:
    def __init__(self, program, work, require_root):
        self.program = program
        self.work = work
        self.root = os.geteuid() == 0
        self.require_root = require_root
        home = work / 'home'
        scratch = work / 'scratch'
        home.mkdir(parents=True, exist_ok=True)
        scratch.mkdir(parents=True, exist_ok=True)
        self.env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'HOME': str(home), 'TMPDIR': str(scratch),
                    'LC_ALL': 'C', 'TZ': 'UTC', 'SHELL': '/bin/sh'}


class Result(Exception):
    def __init__(self, status, detail=''):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def fail(detail):
    raise Result('FAIL', detail)


def not_run(reason):
    raise Result('NOT-RUN', 'reason=' + reason)


def need_root(ctx, why):
    if not ctx.root:
        if ctx.require_root:
            fail('needs-root-but-not-root')
        not_run(why)


def quote(path):
    return json.dumps(path, ensure_ascii=False)


def run(ctx, args, timeout=600):
    r = subprocess.run([str(ctx.program), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, cwd=ctx.work, env=ctx.env, timeout=timeout)
    return r.returncode, r.stdout, r.stderr.decode('utf-8', 'replace')


def census(ctx, top, excludes=()):
    args = ['census', '--source', str(top)]
    for e in excludes:
        args += ['--exclude', e]
    return run(ctx, args)


def compare(ctx, data, target, extra=(), digest=None, name='census.jsonl'):
    path = Path(target).parent / name
    path.write_bytes(data)
    digest = digest or hashlib.sha256(data).hexdigest()
    return run(ctx, ['compare', '--census', str(path), '--expect-sha256', digest, '--target', str(target), *extra])


def findings(out):
    """MISMATCH lines as a set of (reason, path); NOTE lines separately; the final line."""
    lines = out.decode('utf-8').splitlines()
    found, notes = [], []
    for line in lines[:-1]:
        word, reason, rest = line.split(' ', 2)
        if word == 'MISMATCH':
            found.append((reason, json.loads(rest)))
        elif word == 'NOTE':
            notes.append((reason, json.loads(rest)))
        else:
            fail('unknown-line ' + line[:80])
    return found, notes, lines[-1] if lines else ''


def ns(sec, nsec=0):
    return sec * 1000000000 + nsec


def touch(path, atime, mtime):
    os.utime(path, ns=(atime, mtime), follow_symlinks=False)


def seal(top):
    """Give every entry distinct times with nonzero nanoseconds, deepest first; atime before mtime.
    Each time is set relative to a held parent, so paths longer than the host's path limit work."""
    paths = sorted(MODEL['lstat_paths'](str(top)), key=lambda p: (-p.count(b'/'), p))
    for i, rel in enumerate(paths):
        fd, name = MODEL['_parent_fd'](str(top), rel)
        try:
            os.utime(name, ns=(ns(T0 - 86400 * 30 + i, 100 + i), ns(T0 + i, 123456789 - i)), dir_fd=fd,
                     follow_symlinks=False)
        finally:
            os.close(fd)
    touch(top, ns(T0 - 86400 * 30, 7), ns(T0 - 1, 999999999))


class Keep:
    """Hold the times of the named paths so a mutation changes only what it means to."""
    def __init__(self, *paths):
        self.saved = [(p, os.lstat(p)) for p in paths]

    def restore(self):
        for p, st in self.saved:
            touch(p, st.st_atime_ns, st.st_mtime_ns)


def build_home(top):
    """A home-shaped tree: dotfiles, private modes, a repository, names that sort unlike a walk, links."""
    rnd = random.Random(1201)
    top.mkdir()
    (top / '.profile').write_bytes(b'export EDITOR=vi\n')
    (top / '.bashrc').write_bytes(b'alias ll="ls -l"\n')
    ssh = top / '.ssh'
    ssh.mkdir(mode=0o700)
    (ssh / 'id_ed25519').write_bytes(b'fixture key, not a key\n')
    (ssh / 'id_ed25519').chmod(0o600)
    (ssh / 'authorized_keys').write_bytes(b'')
    # No two names differ only by case: macOS volumes fold case by default.
    for name in ['a', 'a-b', 'a.c', 'a b', 'a0', 'B', 'zé', 'été', 'quote"d', 'semi;colon']:
        if name == 'a':
            (top / name).mkdir()
            (top / name / 'x').write_bytes(b'under a\n')
        else:
            (top / name).write_bytes(name.encode() + b'\n')
    proj = top / 'src' / 'proj'
    (proj / '.git' / 'objects' / 'ab').mkdir(parents=True)
    (proj / '.git' / 'objects' / 'ab' / 'cdef0123').write_bytes(rnd.randbytes(300))
    (proj / 'main.lu').write_bytes(b'fn main() {}\n')
    os.symlink('proj', top / 'src' / 'current')
    docs = top / 'Documents'
    docs.mkdir()
    (docs / 'notes é.txt').write_bytes(b'notes\n')
    (docs / 'empty').write_bytes(b'')
    (top / 'Pictures').mkdir()
    (top / 'Pictures' / 'big.bin').write_bytes(rnd.randbytes(200003))
    (top / 'bin').mkdir()
    (top / 'bin' / 'tool').write_bytes(b'#!/bin/sh\nexit 0\n')
    (top / 'bin' / 'tool').chmod(0o755)
    (top / 'bin' / 'suid').write_bytes(b'#!/bin/sh\nexit 0\n')
    (top / 'bin' / 'suid').chmod(0o4755)
    (top / 'shared').mkdir()
    (top / 'shared').chmod(0o2775)
    (top / 'shared' / 'f').write_bytes(b'shared\n')
    (top / 'tmp').mkdir()
    (top / 'tmp').chmod(0o1777)
    music = top / 'Music'
    music.mkdir()
    (music / 'a.flac').write_bytes(rnd.randbytes(5000))
    (top / 'backup').mkdir()
    os.link(music / 'a.flac', music / 'b.flac')
    os.link(music / 'a.flac', top / 'backup' / 'a.flac')
    os.symlink('/nonexistent/target', top / 'absolute')
    os.symlink('missing', top / 'dangling')
    os.symlink('../..', top / 'up')
    os.symlink('Documents', top / 'docs')
    os.symlink('line\nbreak', top / 'odd-link')
    deep = top / 'd1' / 'd2' / 'd3' / 'd4'
    deep.mkdir(parents=True)
    (deep / 'file').write_bytes(b'deep\n')
    seal(top)
    return top


def agree(ctx, top, excludes=(), sparse_expected=None):
    observation = MODEL['observe'](str(top), excludes)
    code, out, err = census(ctx, top, excludes)
    want, sparse, _ = MODEL['expected_from'](str(top), observation)
    if code != 0:
        fail('exit=%d err=%r' % (code, err[:200]))
    try:
        header, exclusions, files, end = MODEL['parse'](out)
    except CensusError as e:
        fail('checker-' + str(e))
    diffs = MODEL['differences'](want, files)
    if diffs:
        fail(' '.join(diffs[:6]))
    if exclusions != sorted(set(excludes), key=lambda s: s.encode()):
        fail('exclusions')
    if header['root'] != str(top) or header['root_dev'] != os.lstat(top).st_dev:
        fail('header-root')
    digest = hashlib.sha256(out).hexdigest()
    total = sum(f['length'] for f in files)
    tail = ''.join('SPARSE ' + quote(p) + '\n' for p in sparse)
    tail += 'CENSUS sha256=%s entries=%d bytes=%d sparse_candidates=%d\n' % (digest, len(files), total, len(sparse))
    if err != tail or end['sparse_candidates'] != len(sparse):
        fail('stderr-or-end')
    if sparse_expected is not None and sparse != sparse_expected:
        fail('sparse-set')
    return out, files


def refused(ctx, top, name, path=None, excludes=()):
    code, _, err = census(ctx, top, excludes)
    want = 'denward: refused: ' + name + ('' if path is None else ' path=' + quote(path)) + '\n'
    if code != 1 or err != want:
        fail('exit=%d err=%r want=%r' % (code, err[:300], want[:300]))


# ------------------------------------------------------------------ census rows

def census_regular_digest(ctx, d):
    top = d / 'tree'
    top.mkdir()
    rnd = random.Random(7)
    for n in [0, 1, 4095, 65535, 65536, 65537, 131072, 200003]:
        (top / ('f%06d' % n)).write_bytes(rnd.randbytes(n))
    seal(top)
    agree(ctx, top)


def census_modes_full(ctx, d):
    top = d / 'tree'
    top.mkdir()
    for name, mode in [('m600', 0o600), ('m640', 0o640), ('m700', 0o700), ('m755', 0o755), ('suid', 0o4755)]:
        (top / name).write_bytes(name.encode())
        (top / name).chmod(mode)
    for name, mode in [('setgid', 0o2775), ('sticky', 0o1777), ('private', 0o700)]:
        (top / name).mkdir()
        (top / name).chmod(mode)
    seal(top)
    want = {'m600': 0o600, 'm640': 0o640, 'm700': 0o700, 'm755': 0o755, 'suid': 0o4755, 'setgid': 0o2775,
            'sticky': 0o1777, 'private': 0o700}
    for name, mode in want.items():
        if stat.S_IMODE(os.lstat(top / name).st_mode) != mode:
            fail('fixture-mode-not-kept ' + name)
    _, files = agree(ctx, top)
    if {f['path']: f['mode'] for f in files} != want:
        fail('modes')


def census_mode_zero(ctx, d):
    need_root(ctx, 'needs-root')
    top = d / 'tree'
    top.mkdir()
    (top / 'none').write_bytes(b'unreadable to others\n')
    (top / 'none').chmod(0)
    (top / 'closed').mkdir()
    (top / 'closed' / 'inside').write_bytes(b'x')
    (top / 'closed').chmod(0)
    seal(top)
    _, files = agree(ctx, top)
    if [f['mode'] for f in files if f['path'] in ('none', 'closed')] != [0, 0]:
        fail('mode-zero')


def census_unreadable(ctx, d):
    if ctx.root:
        not_run('root-reads-every-file')
    top = d / 'tree'
    top.mkdir()
    (top / 'a').write_bytes(b'readable\n')
    (top / 'b').write_bytes(b'not readable\n')
    (top / 'b').chmod(0)
    try:
        refused(ctx, top, 'source_denied', 'b')
    finally:
        (top / 'b').chmod(0o600)


def census_owner_numeric(ctx, d):
    top = d / 'tree'
    top.mkdir()
    (top / 'mine').write_bytes(b'x')
    (top / 'dir').mkdir()
    if ctx.root:
        (top / 'other').write_bytes(b'y')
        os.lchown(top / 'other', 4242, 4343)
    seal(top)
    _, files = agree(ctx, top)
    for f in files:
        st = os.lstat(top / f['path'])
        if (f['uid'], f['gid'], f['user'], f['group']) != (st.st_uid, st.st_gid, '', ''):
            fail('owner ' + f['path'])


def census_times_ns(ctx, d):
    top = d / 'tree'
    top.mkdir()
    (top / 'f').write_bytes(b'times\n')
    (top / 'g').mkdir()
    os.symlink('f', top / 'l')
    touch(top / 'f', ns(1600000000, 987654321), ns(1700000000, 123456789))
    touch(top / 'l', ns(1600000001, 1), ns(1700000001, 999999999))
    touch(top / 'g', ns(1600000002, 500), ns(1700000002, 600))
    out, files = agree(ctx, top)
    got = {f['path']: (f['atime_sec'], f['atime_nsec'], f['mtime_sec'], f['mtime_nsec']) for f in files}
    if got['f'] != (1600000000, 987654321, 1700000000, 123456789):
        fail('file-times')
    if got['l'] != (1600000001, 1, 1700000001, 999999999):
        fail('link-times')
    if got['g'][2:] != (1700000002, 600):
        fail('dir-times')
    mask = MODEL['parse'](out)[0]['answered']
    if any(not mask >> b & 1 for b in MODEL['TIME_BITS']):
        fail('nanoseconds-not-answered mask=%d' % mask)


def census_symlink_text(ctx, d):
    top = d / 'tree'
    top.mkdir()
    (top / 'sub').mkdir()
    (top / 'sub' / 'inside').write_bytes(b'must not be listed through the link\n')
    texts = {'absolute': '/nonexistent/abs', 'dangling': 'missing', 'parent': '../..', 'dirlink': 'sub',
             'control': 'a\nb\tc\x7f', 'utf8': 'café'}
    for name, text in texts.items():
        os.symlink(text, top / name)
    longest = None
    for n in (4095, 1023):
        try:
            os.symlink('x' * (n - 1) + 'y', top / 'long')
            longest = n
            break
        except OSError as e:
            if e.errno != errno.ENAMETOOLONG:
                raise
    texts['long'] = 'x' * (longest - 1) + 'y'
    seal(top)
    _, files = agree(ctx, top)
    got = {f['path']: f['target'] for f in files if f['type'] == 'symlink'}
    if got != texts:
        fail('link-text')
    if any(f['path'].startswith('dirlink/') for f in files):
        fail('followed')
    print('NOTE census_symlink_text longest=%d' % longest)


def census_hardlink_groups(ctx, d):
    top = d / 'tree'
    top.mkdir()
    (top / 'm').mkdir()
    (top / 'b').write_bytes(b'group of three\n')
    os.link(top / 'b', top / 'm' / 'c')
    os.link(top / 'b', top / 'a')
    (top / 'p').write_bytes(b'pair\n')
    os.link(top / 'p', top / 'q')
    (top / 'single').write_bytes(b'one name\n')
    seal(top)
    _, files = agree(ctx, top)
    got = {f['path']: (f['type'], f['link_group'], f['target']) for f in files if f['type'] != 'dir'}
    want = {'a': ('file', 'a', ''), 'b': ('hardlink', 'a', 'a'), 'm/c': ('hardlink', 'a', 'a'),
            'p': ('file', 'p', ''), 'q': ('hardlink', 'p', 'p'), 'single': ('file', '', '')}
    if got != want:
        fail('groups')


def census_hardlink_outside(ctx, d):
    top = d / 'tree'
    sel = top / 'sel'
    (top / 'out').mkdir(parents=True)
    sel.mkdir()
    (sel / 'f').write_bytes(b'linked outside\n')
    os.link(sel / 'f', top / 'out' / 'g')
    (sel / 'x').write_bytes(b'linked inside\n')
    os.link(sel / 'x', sel / 'y')
    seal(top)
    refused(ctx, sel, 'hardlink_outside_selection', 'f')
    _, files = agree(ctx, sel, excludes=['f'])
    got = {f['path']: (f['type'], f['link_group']) for f in files}
    if got != {'x': ('file', 'x'), 'y': ('hardlink', 'x')}:
        fail('inside-group')
    _, files = agree(ctx, sel, excludes=['f', 'y'])
    got = {f['path']: (f['type'], f['link_group']) for f in files}
    if got != {'x': ('file', 'x')}:
        fail('excluded-alias')


def census_exclude(ctx, d):
    top = d / 'tree'
    (top / 'cache' / 'deep').mkdir(parents=True)
    (top / 'cache' / 'deep' / 'blob').write_bytes(b'excluded\n')
    (top / 'keep').write_bytes(b'kept\n')
    (top / 'skip').write_bytes(b'skipped\n')
    seal(top)
    out, files = agree(ctx, top, excludes=['skip', 'cache', 'absent/name'])
    if [f['path'] for f in files] != ['keep']:
        fail('excluded-entries')


def census_path_order(ctx, d):
    top = d / 'tree'
    top.mkdir()
    (top / 'a').mkdir()
    (top / 'a' / 'x').write_bytes(b'x')
    for name in ['a-b', 'a.c', 'a b', 'a0', 'B', 'é', 'zé', 'z', '~']:
        (top / name).write_bytes(b'.')
    seal(top)
    _, files = agree(ctx, top)
    order = [f['path'] for f in files]
    if order[:5] != ['B', 'a', 'a b', 'a-b', 'a.c'] or order.index('a/x') != order.index('a.c') + 1:
        fail('order ' + repr(order))


def census_long_names(ctx, d):
    top = d / 'tree'
    top.mkdir()
    fd = os.open(top, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.mkdir('c' * 255, dir_fd=fd)
        cur = os.open('c' * 255, os.O_RDONLY | os.O_DIRECTORY, dir_fd=fd)
        os.close(os.open('in-long-component', os.O_CREAT | os.O_WRONLY, 0o644, dir_fd=cur))
        os.close(cur)
        cur = os.dup(fd)
        os.mkdir('deep', dir_fd=cur)
        nxt = os.open('deep', os.O_RDONLY | os.O_DIRECTORY, dir_fd=cur)
        os.close(cur)
        cur = nxt
        # 'deep/' is 5 bytes and fifteen 254-byte components with their slashes 3825; one more component of
        # 249 bytes and its slash reach 4080, and a 16-byte name ends the path at exactly 4096 bytes.
        last = 4096 - 5 - 15 * 255 - 1 - 16
        for i in range(16):
            name = chr(ord('a') + i) * (254 if i < 15 else last)
            os.mkdir(name, dir_fd=cur)
            nxt = os.open(name, os.O_RDONLY | os.O_DIRECTORY, dir_fd=cur)
            os.close(cur)
            cur = nxt
        os.close(os.open('f' * 16, os.O_CREAT | os.O_WRONLY, 0o644, dir_fd=cur))
        os.close(cur)
    finally:
        os.close(fd)
    seal(top)
    _, files = agree(ctx, top)
    longest = max(len(f['path'].encode()) for f in files)
    if longest != 4096:
        fail('longest=%d' % longest)
    leaf_dir = max((f['path'] for f in files if f['type'] == 'dir'), key=len)
    fd, _ = MODEL['_parent_fd'](str(top), (leaf_dir + '/x').encode())
    try:
        os.close(os.open('g' * 17, os.O_CREAT | os.O_WRONLY, 0o644, dir_fd=fd))
    finally:
        os.close(fd)
    refused(ctx, top, 'source_path_unsupported', leaf_dir + '/' + 'g' * 17)
    print('NOTE census_long_names component-over-255 reason=no-host-makes-one')


def census_name_rules(ctx, d):
    for name in ['tab\tname', 'back\\slash', 'del\x7fete']:
        top = d / ('tree-%d' % len(name.encode()) + name[:3])
        (top / 'd').mkdir(parents=True)
        (top / 'd' / name).write_bytes(b'x')
        refused(ctx, top, 'source_path_unsupported', 'd/' + name)


def census_name_not_utf8(ctx, d):
    top = d / 'tree'
    (top / 'd').mkdir(parents=True)
    try:
        fd = os.open(top / 'd', os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.close(os.open(b'bad\xff', os.O_CREAT | os.O_WRONLY, 0o644, dir_fd=fd))
        finally:
            os.close(fd)
    except OSError as e:
        if LINUX:
            raise
        not_run('host-refuses-name errno=%d' % e.errno)
    refused(ctx, top, 'source_name_utf8', 'd')


def census_special(ctx, d):
    top = d / 'fifo'
    top.mkdir()
    (top / 'a').write_bytes(b'before\n')
    os.mkfifo(top / 'p', 0o600)
    refused(ctx, top, 'unsupported_fifo', 'p')
    agree(ctx, top, excludes=['p'])
    top = d / 'sock'
    top.mkdir()
    (top / 'a').write_bytes(b'before\n')
    here = os.getcwd()
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        os.chdir(top)
        s.bind('s')
    finally:
        os.chdir(here)
    try:
        refused(ctx, top, 'unsupported_socket', 's')
        agree(ctx, top, excludes=['s'])
    finally:
        s.close()
    print('NOTE census_special devices reason=no-device-node-is-made')


def census_sparse_candidate(ctx, d):
    top = d / 'tree'
    top.mkdir()
    with open(top / 'holes', 'wb') as f:
        f.write(b'data at the start\n')
        f.truncate(8 * 1048576)
    (top / 'dense').write_bytes(b'z' * 70000)
    seal(top)
    st = os.lstat(top / 'holes')
    if st.st_blocks * 512 >= st.st_size:
        if LINUX:
            fail('fixture-not-sparse')
        not_run('host-wrote-no-holes')
    _, files = agree(ctx, top, sparse_expected=['holes'])
    f = next(x for x in files if x['path'] == 'holes')
    zeros = hashlib.sha256(b'data at the start\n' + bytes(8 * 1048576 - 18)).hexdigest()
    if f['sha256'] != zeros or f['sparse'] is not False or f['length'] != 8 * 1048576:
        fail('sparse-record')


def census_roundtrip(ctx, d):
    top = build_home(d / 'home')
    out, files = agree(ctx, top)
    for f in files:
        if MODEL['encode'](f) not in out:
            fail('record-not-canonical ' + f['path'])
    code, cmp_out, err = compare(ctx, out, top)
    if code != 0 or err or not cmp_out.decode().splitlines()[-1].startswith('COMPARE ok entries=%d ' % len(files)):
        fail('compare-own-tree exit=%d err=%r' % (code, err[:200]))
    found, _, _ = findings(cmp_out)
    if found:
        fail('mismatch-on-own-tree ' + repr(found[:3]))


# ------------------------------------------------------------------ compare rows

def base_tree(d):
    top = d / 'target'
    top.mkdir()
    (top / 'd').mkdir()
    (top / 'd' / 'inner').write_bytes(b'inner\n')
    (top / 'd' / 'sub').mkdir()
    (top / 'd' / 'sub' / 'leaf').write_bytes(b'leaf\n')
    (top / 'f').write_bytes(b'content one\n')
    (top / 'g').write_bytes(b'content two\n')
    (top / 's').write_bytes(b'#!/bin/sh\n')
    (top / 's').chmod(0o4755)
    (top / 'h1').write_bytes(b'linked\n')
    os.link(top / 'h1', top / 'h2')
    os.link(top / 'h1', top / 'h3')
    (top / 'x').write_bytes(b'same\n')
    (top / 'y').write_bytes(b'same\n')
    os.symlink('f', top / 'l')
    seal(top)
    touch(top / 'y', os.lstat(top / 'x').st_atime_ns, os.lstat(top / 'x').st_mtime_ns)
    touch(top / 'x', os.lstat(top / 'x').st_atime_ns, os.lstat(top / 'x').st_mtime_ns)
    touch(top, os.lstat(top).st_atime_ns, os.lstat(top).st_mtime_ns)
    return top


def take(ctx, top):
    code, out, err = census(ctx, top)
    if code != 0:
        fail('census exit=%d err=%r' % (code, err[:200]))
    return out


def expect(ctx, data, top, want, extra=(), code=1):
    got_code, out, err = compare(ctx, data, top, extra)
    if got_code != code or err:
        fail('exit=%d err=%r' % (got_code, err[:200]))
    found, notes, last = findings(out)
    if sorted(found) != sorted(want):
        fail('found=%r want=%r' % (sorted(found)[:6], sorted(want)))
    if code == 1 and last != 'COMPARE failed mismatches=%d' % len(want):
        fail('summary ' + last)
    if code == 0 and not last.startswith('COMPARE ok entries='):
        fail('summary ' + last)
    return notes, last


def mutated(ctx, d, mutate, want):
    top = base_tree(d)
    data = take(ctx, top)
    mutate(top)
    expect(ctx, data, top, want)


def gnu_tool(names, version_line):
    for name in names:
        path = shutil.which(name)
        if not path:
            continue
        line = subprocess.run([path, '--version'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              text=True).stdout.splitlines()[:1]
        if line and line[0].startswith(version_line):
            with open(os.path.realpath(path), 'rb') as f:
                digest = hashlib.sha256(f.read()).hexdigest()
            return path, line[0], digest
    return None


def compare_identical_cp(ctx, d):
    tool = gnu_tool([os.environ.get('DENWARD_GNU_CP', ''), 'gcp', 'cp'], 'cp (GNU coreutils)')
    if not tool:
        if LINUX:
            fail('gnu-cp-missing')
        not_run('no-gnu-cp')
    print('NOTE compare_identical_cp tool=%r sha256=%s' % (tool[1], tool[2]))
    top = build_home(d / 'home')
    data = take(ctx, top)
    copy = d / 'copy'
    subprocess.run([tool[0], '-a', str(top), str(copy)], check=True, env=ctx.env)
    expect(ctx, data, copy, [], code=0)


def compare_identical_tar(ctx, d):
    tool = gnu_tool([os.environ.get('DENWARD_GNU_TAR', ''), 'gtar', 'tar'], 'tar (GNU tar) 1.35')
    if not tool:
        if LINUX:
            fail('gnu-tar-1.35-missing')
        not_run('no-gnu-tar-1.35')
    print('NOTE compare_identical_tar tool=%r sha256=%s' % (tool[1], tool[2]))
    top = build_home(d / 'home')
    data = take(ctx, top)
    archive = d / 'home.tar'
    subprocess.run([tool[0], '--format=posix', '-C', str(top), '-cf', str(archive), '.'], check=True, env=ctx.env)
    copy = d / 'copy'
    copy.mkdir()
    subprocess.run([tool[0], '--numeric-owner', '-p', '-C', str(copy), '-xf', str(archive)], check=True, env=ctx.env)
    expect(ctx, data, copy, [], code=0)


def compare_missing_entry(ctx, d):
    def m(top):
        k = Keep(top / 'd')
        (top / 'd' / 'inner').unlink()
        k.restore()
    mutated(ctx, d, m, [('missing', 'd/inner')])


def compare_extra_entry(ctx, d):
    def m(top):
        k = Keep(top / 'd')
        (top / 'd' / 'new').write_bytes(b'not in the census\n')
        (top / 'd' / 'newdir').mkdir()
        (top / 'd' / 'newdir' / 'below').write_bytes(b'reported once, at its directory\n')
        k.restore()
    mutated(ctx, d, m, [('extra', 'd/new'), ('extra', 'd/newdir')])


def compare_content_same_length(ctx, d):
    def m(top):
        k = Keep(top / 'f')
        (top / 'f').write_bytes(b'content One\n')
        k.restore()
    mutated(ctx, d, m, [('content', 'f')])


def compare_mode(ctx, d):
    def m(top):
        (top / 'f').chmod(0o640)
        (top / 's').chmod(0o755)
    mutated(ctx, d, m, [('mode', 'f'), ('mode', 's')])


def compare_owner(ctx, d):
    need_root(ctx, 'needs-root')

    def m(top):
        os.lchown(top / 'f', 4242, -1)
        os.lchown(top / 'g', -1, 4343)
    mutated(ctx, d, m, [('owner', 'f'), ('group', 'g')])


def rewrite(data, change):
    out = []
    for line in data.decode().splitlines():
        obj = json.loads(line)
        change(obj)
        out.append(MODEL['encode'](obj))
    return b''.join(out)


def compare_owner_map(ctx, d):
    top = base_tree(d)
    data = take(ctx, top)
    uid, gid = os.lstat(top / 'f').st_uid, os.lstat(top / 'f').st_gid

    def edit(obj):
        if obj.get('path') == 'f':
            obj['uid'] = 4242
        if obj.get('path') == 'g':
            obj['uid'] = 4343
        if obj.get('path') == 'd':
            obj['gid'] = 4444
    data = rewrite(data, edit)
    expect(ctx, data, top, [('owner', 'f'), ('owner', 'g'), ('group', 'd')])
    expect(ctx, data, top, [('owner', 'g')],
           extra=['--map-owner', '4242:%d' % uid, '--map-group', '4444:%d' % gid])
    expect(ctx, data, top, [], code=0, extra=['--map-owner', '4242:%d' % uid, '--map-owner', '4343:%d' % uid,
                                             '--map-group', '4444:%d' % gid])


def compare_mtime_s(ctx, d):
    def m(top):
        st = os.lstat(top / 'f')
        touch(top / 'f', st.st_atime_ns, st.st_mtime_ns + 1000000000)
    mutated(ctx, d, m, [('mtime', 'f')])


def compare_mtime_ns(ctx, d):
    def m(top):
        st = os.lstat(top / 'f')
        touch(top / 'f', st.st_atime_ns, st.st_mtime_ns + 1)
    mutated(ctx, d, m, [('mtime', 'f')])


def compare_precision_s(ctx, d):
    top = base_tree(d)
    data = take(ctx, top)

    def seconds(obj):
        if obj['record'] == 'census':
            obj['answered'] &= ~((1 << 13) | (1 << 15) | (1 << 17))
        for k in ['atime_nsec', 'mtime_nsec', 'ctime_nsec']:
            if k in obj:
                obj[k] = 0
    data = rewrite(data, seconds)
    _, last = expect(ctx, data, top, [], code=0)
    if not last.endswith(' precision=s'):
        fail('precision ' + last)
    st = os.lstat(top / 'f')
    touch(top / 'f', st.st_atime_ns, st.st_mtime_ns + 1)
    expect(ctx, data, top, [], code=0)
    touch(top / 'f', st.st_atime_ns, st.st_mtime_ns + 1000000000)
    expect(ctx, data, top, [('mtime', 'f')])


def compare_dir_mtime(ctx, d):
    def m(top):
        st = os.lstat(top / 'd')
        touch(top / 'd', st.st_atime_ns, st.st_mtime_ns + 5000000000)
    mutated(ctx, d, m, [('mtime', 'd')])


def compare_link_text(ctx, d):
    def m(top):
        k = Keep(top, top / 'l')
        (top / 'l').unlink()
        os.symlink('g', top / 'l')
        k.restore()
    mutated(ctx, d, m, [('link_text', 'l')])


def compare_type(ctx, d):
    def m(top):
        k = Keep(top, top / 'l')
        (top / 'l').unlink()
        (top / 'l').write_bytes(b'f')
        (top / 'l').chmod(stat.S_IMODE(k.saved[1][1].st_mode))
        k.restore()
    mutated(ctx, d, m, [('type', 'l')])


def compare_symlinked_ancestor(ctx, d):
    def m(top):
        elsewhere = d / 'elsewhere'
        elsewhere.mkdir()
        k = Keep(top)
        os.rename(top / 'd', elsewhere / 'd')
        (elsewhere / 'd' / 'sentinel').write_bytes(b'seen only if the link were followed\n')
        (elsewhere / 'd' / 'inner').write_bytes(b'changed only if the link were followed\n')
        os.symlink(str(elsewhere / 'd'), top / 'd')
        k.restore()
    mutated(ctx, d, m, [('type', 'd')])


def compare_link_broken(ctx, d):
    def m(top):
        k = Keep(top, top / 'h2')
        (top / 'h2').unlink()
        (top / 'h2').write_bytes(b'linked\n')
        st = k.saved[1][1]
        (top / 'h2').chmod(stat.S_IMODE(st.st_mode))
        k.restore()
    mutated(ctx, d, m, [('link_split', 'h2')])


def compare_link_invented(ctx, d):
    def m(top):
        k = Keep(top)
        (top / 'y').unlink()
        os.link(top / 'x', top / 'y')
        k.restore()
    mutated(ctx, d, m, [('link_joined', 'x'), ('link_joined', 'y')])


def compare_atime_reported(ctx, d):
    top = base_tree(d)
    data = take(ctx, top)
    st = os.lstat(top / 'g')
    touch(top / 'g', st.st_atime_ns - 86400 * 1000000000, st.st_mtime_ns)
    notes, _ = expect(ctx, data, top, [], code=0)
    if ('atime', 'g') not in notes:
        fail('no-atime-note')


def target_view(top, atime):
    """Everything compare must not change, and the access times, of every entry."""
    paths = MODEL['lstat_paths'](str(top))
    rows = {}
    for rel in [b''] + paths:
        st = os.lstat(top / os.fsdecode(rel)) if rel else os.lstat(top)
        view = (st.st_mode, st.st_uid, st.st_gid, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink,
                st.st_ino, st.st_dev)
        if stat.S_ISREG(st.st_mode):
            with open(top / os.fsdecode(rel), 'rb') as f:
                view += (hashlib.sha256(f.read()).hexdigest(),)
        elif stat.S_ISLNK(st.st_mode):
            view += (os.readlink(top / os.fsdecode(rel)),)
        rows[rel] = (view, st.st_atime_ns) if atime else view
    return rows


def compare_census_digest(ctx, d):
    top = base_tree(d)
    data = take(ctx, top)
    paths = MODEL['lstat_paths'](str(top))
    for rel in [b''] + paths:
        p = top / os.fsdecode(rel) if rel else top
        st = os.lstat(p)
        touch(p, ns(T0 - 86400 * 400), st.st_mtime_ns)
    before = {rel: os.lstat(top / os.fsdecode(rel)).st_atime_ns for rel in paths}
    before[b''] = os.lstat(top).st_atime_ns
    bad = bytearray(data)
    bad[len(bad) // 2] ^= 1
    code, out, err = compare(ctx, bytes(bad), top, digest=hashlib.sha256(data).hexdigest())
    if code != 1 or out or err != 'denward: refused: census_digest\n':
        fail('exit=%d err=%r' % (code, err[:200]))
    after = {rel: os.lstat(top / os.fsdecode(rel)).st_atime_ns for rel in paths}
    after[b''] = os.lstat(top).st_atime_ns
    if after != before:
        fail('target-read-before-digest')


def compare_census_truncated(ctx, d):
    top = base_tree(d)
    data = take(ctx, top)
    lines = data.splitlines(keepends=True)
    for cut in [b''.join(lines[:-1]), data[:-1], b''.join(lines[:1])]:
        code, out, err = compare(ctx, cut, top)
        if code != 1 or err != 'denward: refused: manifest_truncated\n' or b'COMPARE' in out:
            fail('exit=%d err=%r' % (code, err[:200]))


def compare_census_order(ctx, d):
    top = base_tree(d)
    data = take(ctx, top)
    lines = data.splitlines(keepends=True)
    i, j = [n for n, line in enumerate(lines) if line.startswith((b'{"record":"file","path":"f"',
                                                                   b'{"record":"file","path":"g"'))]
    lines[i], lines[j] = lines[j], lines[i]
    code, out, err = compare(ctx, b''.join(lines), top)
    if code != 1 or err != 'denward: refused: manifest_order\n' or b'COMPARE' in out:
        fail('exit=%d err=%r' % (code, err[:200]))


def compare_never_writes(ctx, d):
    top = build_home(d / 'home')
    data = take(ctx, top)
    # One changed mode, so compare also walks a failing tree; it is not an extra name, which the plant
    # of this change stops reporting.
    (top / '.profile').chmod(0o600)
    before = target_view(top, False)
    code, out, err = compare(ctx, data, top)
    if code != 1 or err:
        fail('failing-compare exit=%d' % code)
    if target_view(top, False) != before:
        fail('target-changed-by-failing-compare')
    (top / '.profile').chmod(0o644)
    before = target_view(top, False)
    code, out, err = compare(ctx, data, top)
    if code != 0 or err:
        fail('passing-compare exit=%d err=%r' % (code, err[:200]))
    if target_view(top, False) != before:
        fail('target-changed-by-passing-compare')


def remove_tree(top):
    """Remove a workspace through held directories, so paths past the host's path limit and
    mode-0 directories left by root rows go too."""
    def clear(fd):
        for name in os.listdir(fd):
            st = os.lstat(name, dir_fd=fd)
            if stat.S_ISDIR(st.st_mode):
                os.chmod(name, 0o700, dir_fd=fd)
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                try:
                    clear(child)
                finally:
                    os.close(child)
                os.rmdir(name, dir_fd=fd)
            else:
                os.unlink(name, dir_fd=fd)
    fd = os.open(top, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        clear(fd)
    finally:
        os.close(fd)
    os.rmdir(top)


ROWS = [census_regular_digest, census_modes_full, census_mode_zero, census_unreadable, census_owner_numeric,
        census_times_ns, census_symlink_text, census_hardlink_groups, census_hardlink_outside, census_exclude,
        census_path_order, census_long_names, census_name_rules, census_name_not_utf8, census_special, census_sparse_candidate,
        census_roundtrip, compare_identical_cp, compare_identical_tar, compare_missing_entry, compare_extra_entry,
        compare_content_same_length, compare_mode, compare_owner, compare_owner_map, compare_mtime_s,
        compare_mtime_ns, compare_precision_s, compare_dir_mtime, compare_link_text, compare_type,
        compare_symlinked_ancestor, compare_link_broken, compare_link_invented, compare_atime_reported,
        compare_census_digest, compare_census_truncated, compare_census_order, compare_never_writes]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--program', type=Path, required=True)
    ap.add_argument('--workspace', type=Path, required=True)
    ap.add_argument('--require-root', action='store_true')
    ap.add_argument('--only', action='append', default=[])
    a = ap.parse_args()
    os.umask(0o022)
    program = a.program.resolve()
    work = a.workspace.resolve()
    if work.exists():
        remove_tree(work)
    work.mkdir(parents=True)
    ctx = Ctx(program, work, a.require_root)
    counts = {'PASS': 0, 'FAIL': 0, 'NOT-RUN': 0}
    rows = [r for r in ROWS if not a.only or r.__name__ in a.only]
    for row in rows:
        d = work / 'rows' / row.__name__
        d.mkdir(parents=True)
        try:
            if not program.is_file():
                fail('program-missing')
            row(ctx, d)
            status, detail = 'PASS', ''
        except Result as r:
            status, detail = r.status, r.detail
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, StopIteration) as e:
            status, detail = 'FAIL', 'exception ' + type(e).__name__ + ' ' + str(e)[:200]
        counts[status] += 1
        print(status + ' ' + row.__name__ + ((' ' + detail) if detail else ''), flush=True)
    print('CENSUS-ROWS-RESULT rows=%d pass=%d fail=%d not_run=%d root=%s platform=%s' % (
        len(rows), counts['PASS'], counts['FAIL'], counts['NOT-RUN'], ctx.root, platform.system()))
    return int(counts['FAIL'] != 0)


if __name__ == '__main__':
    raise SystemExit(main())
