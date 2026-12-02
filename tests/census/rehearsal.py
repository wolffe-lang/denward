#!/usr/bin/env python3
"""The reinstall route on one host, as a control for the PAX guests: census, tar, restore, compare, plants.

A generated home with whole-second times is censused, archived with GNU tar 1.35 in its default format,
restored into a fresh directory and compared against the census by its digest. Then each plant is applied
to its own fresh restore and must be red with exactly its predicted set of reasons. The plants change
names as the guests' tools would, so a removed file or a replaced link also moves its directory's mtime.
Two transfers one byte short are measured: at the archive's end, where the byte is padding and the tree
is whole, and inside the last member's content, where the restore or compare must be red.

Rows print PASS, FAIL or NOT-RUN at column 0. On Linux a missing GNU tar 1.35 is a failure; with
--require-root, so is a row that needs root and cannot have it.
"""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import runpy
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[2]
CHECK = runpy.run_path(str(ROOT / 'tests/census/check.py'))
MODEL = CHECK['MODEL']
LINUX = platform.system() == 'Linux'
T = 1700000000


class Skip(Exception):
    pass


def whole_seconds(top):
    """Set every time under top, the root included, to whole seconds, deepest first."""
    paths = sorted(MODEL['lstat_paths'](str(top)), key=lambda p: (-p.count(b'/'), p))
    for i, rel in enumerate(paths):
        fd, name = MODEL['_parent_fd'](str(top), rel)
        try:
            os.utime(name, ns=((T - 86400 + i) * 10**9, (T + i) * 10**9), dir_fd=fd, follow_symlinks=False)
        finally:
            os.close(fd)
    os.utime(top, ns=((T - 86400) * 10**9, (T - 1) * 10**9))


class Route:
    def __init__(self, program, work, tar, root):
        self.program = program
        self.work = work
        self.tar = tar
        self.root = root
        self.env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'HOME': str(work / 'home-env'),
                    'TMPDIR': str(work / 'tmp'), 'LC_ALL': 'C', 'TZ': 'UTC', 'SHELL': '/bin/sh'}
        for d in ['home-env', 'tmp']:
            (work / d).mkdir(exist_ok=True)
        self.restores = 0

    def run(self, args):
        r = subprocess.run([str(self.program), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, env=self.env, cwd=self.work, timeout=600)
        return r.returncode, r.stdout, r.stderr.decode('utf-8', 'replace')

    def prepare(self):
        top = CHECK['build_home'](self.work / 'source')
        if self.root:
            os.lchown(top / 'shared' / 'f', 4242, 4343)
        whole_seconds(top)
        code, out, err = self.run(['census', '--source', str(top)])
        if code != 0:
            raise AssertionError('census exit=%d err=%r' % (code, err[:160]))
        self.census = self.work / 'home.census'
        self.census.write_bytes(out)
        self.digest = hashlib.sha256(out).hexdigest()
        if err.split('sha256=', 1)[-1][:64] != self.digest:
            raise AssertionError('census-line-digest')
        self.archive = self.work / 'home.tar'
        subprocess.run([self.tar, '-C', str(top), '-cf', str(self.archive), '.'], check=True, env=self.env)

    def restore(self, archive=None):
        self.restores += 1
        dst = self.work / ('restore-%02d' % self.restores)
        dst.mkdir()
        args = [self.tar, '-C', str(dst), '-xpf', str(archive or self.archive)]
        if self.root:
            args.insert(1, '--numeric-owner')
        r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.env)
        return dst, r.returncode, r.stderr.decode('utf-8', 'replace')

    def compare(self, dst):
        code, out, err = self.run(['compare', '--census', str(self.census), '--expect-sha256', self.digest,
                                   '--target', str(dst)])
        if err:
            raise AssertionError('compare err=%r' % err[:160])
        found, _, last = CHECK['findings'](out)
        return code, sorted(found), last


def identical(route):
    dst, tar_code, tar_err = route.restore()
    if tar_code != 0:
        raise AssertionError('restore exit=%d %r' % (tar_code, tar_err[:160]))
    code, found, last = route.compare(dst)
    if code != 0 or found or not last.startswith('COMPARE ok entries=') or not last.endswith(' precision=ns'):
        raise AssertionError('exit=%d found=%r last=%r' % (code, found[:4], last))
    return last


def plant(route, change, want):
    dst, tar_code, tar_err = route.restore()
    if tar_code != 0:
        raise AssertionError('restore exit=%d %r' % (tar_code, tar_err[:160]))
    change(dst)
    code, found, last = route.compare(dst)
    if code != 1 or found != sorted(want) or last != 'COMPARE failed mismatches=%d' % len(want):
        raise AssertionError('exit=%d found=%r want=%r' % (code, found[:6], sorted(want)))
    return 'found=%r' % found


def plant_missing(route):
    return plant(route, lambda d: (d / 'Documents' / 'empty').unlink(),
                 [('missing', 'Documents/empty'), ('mtime', 'Documents')])


def plant_mode(route):
    return plant(route, lambda d: (d / '.bashrc').chmod(0o600), [('mode', '.bashrc')])


def plant_owner(route):
    if not route.root:
        raise Skip('needs-root')
    return plant(route, lambda d: os.lchown(d / '.profile', 4343, -1), [('owner', '.profile')])


def plant_mtime(route):
    def later(d):
        st = os.lstat(d / 'bin' / 'tool')
        os.utime(d / 'bin' / 'tool', ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
    return plant(route, later, [('mtime', 'bin/tool')])


def plant_link_text(route):
    def retarget(d):
        (d / 'src' / 'current').unlink()
        os.symlink('proj-old', d / 'src' / 'current')
    return plant(route, retarget, [('link_text', 'src/current'), ('mtime', 'src')])


def short(route, cut, name):
    """Restore an archive cut to `cut` bytes and compare; report both exits and the findings."""
    damaged = route.work / name
    damaged.write_bytes(route.archive.read_bytes()[:cut])
    dst, tar_code, tar_err = route.restore(damaged)
    code, found, last = route.compare(dst)
    return tar_code, tar_err.strip().replace('\n', ' / ')[:160], code, found


def plant_short_padding(route):
    """One byte short at the archive's very end: that byte is end-of-archive padding. Measured: nothing in
    the tree is lost, so neither the restore nor compare can see it; the transfer's own digest is the check."""
    tar_code, tar_err, code, found = short(route, route.archive.stat().st_size - 1, 'short-padding.tar')
    if tar_code != 0 or code != 0:
        raise AssertionError('tar_exit=%d tar_err=%r compare_exit=%d found=%r' % (tar_code, tar_err, code, found[:4]))
    return 'tar_exit=0 compare_exit=0 (the lost byte is padding)'


def plant_short_content(route):
    """One byte short of the last member's content, the rest of the archive lost with it: red, by the
    restore's exit or by compare naming the member."""
    with tarfile.open(route.archive) as tar:
        last = [m for m in tar.getmembers() if m.isfile() and m.size > 0][-1]
    tar_code, tar_err, code, found = short(route, last.offset_data + last.size - 1, 'short-content.tar')
    name = last.name[2:] if last.name.startswith('./') else last.name
    if tar_code == 0 and code == 0:
        raise AssertionError('not-red member=%r' % name)
    if code == 1 and not any(path == name for _, path in found):
        raise AssertionError('member-not-named member=%r found=%r' % (name, found[:4]))
    return 'member=%r tar_exit=%d tar_err=%r compare_exit=%d found=%r' % (name, tar_code, tar_err, code, found[:4])


ROWS = [('rehearsal_identical', identical), ('rehearsal_plant_missing', plant_missing),
        ('rehearsal_plant_mode', plant_mode), ('rehearsal_plant_owner', plant_owner),
        ('rehearsal_plant_mtime', plant_mtime), ('rehearsal_plant_link_text', plant_link_text),
        ('rehearsal_short_padding', plant_short_padding), ('rehearsal_short_content', plant_short_content)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--program', type=Path, required=True)
    ap.add_argument('--workspace', type=Path, required=True)
    ap.add_argument('--require-root', action='store_true')
    a = ap.parse_args()
    os.umask(0o022)
    work = a.workspace.resolve()
    if work.exists():
        CHECK['remove_tree'](work)
    work.mkdir(parents=True)
    root = os.geteuid() == 0
    tool = CHECK['gnu_tool']([os.environ.get('DENWARD_GNU_TAR', ''), 'gtar', 'tar'], 'tar (GNU tar) 1.35')
    counts = {'PASS': 0, 'FAIL': 0, 'NOT-RUN': 0}

    def say(status, row, detail):
        counts[status] += 1
        print(status + ' ' + row + ((' ' + detail) if detail else ''), flush=True)

    if not tool:
        for row, _ in ROWS:
            say('FAIL' if LINUX else 'NOT-RUN', row, 'gnu-tar-1.35-missing' if LINUX else 'reason=no-gnu-tar-1.35')
    else:
        print('NOTE rehearsal tar=%r sha256=%s' % (tool[1], tool[2]), flush=True)
        route = Route(a.program.resolve(), work, tool[0], root)
        try:
            route.prepare()
            ready = ''
        except (AssertionError, OSError, subprocess.SubprocessError) as e:
            ready = 'prepare ' + str(e)[:200]
        for row, fn in ROWS:
            if ready:
                say('FAIL', row, ready)
                continue
            try:
                say('PASS', row, fn(route))
            except Skip as s:
                say('FAIL' if a.require_root else 'NOT-RUN', row, 'reason=' + str(s))
            except (AssertionError, OSError, subprocess.SubprocessError, ValueError) as e:
                say('FAIL', row, str(e)[:240])
    print('REHEARSAL-RESULT rows=%d pass=%d fail=%d not_run=%d root=%s platform=%s' % (
        len(ROWS), counts['PASS'], counts['FAIL'], counts['NOT-RUN'], root, platform.system()))
    return int(counts['FAIL'] != 0)


if __name__ == '__main__':
    sys.exit(main())
