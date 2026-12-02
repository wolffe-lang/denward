#!/usr/bin/env python3
"""census_bounded_memory: the census's and compare's peak resident size at every ceiling, Linux only.

Each point runs the command under `prlimit --as` as the child of a fresh, small Python helper, and takes
the child's peak from `wait4`. A forked child's peak includes its parent's resident size before the exec
(it survives the exec), so the helper is started fresh for every point, never forked from this process,
whose own size grows while it makes trees. The floor is the same measurement of `denward version`.

Trees are generated under the workspace, which a take puts on a memory-backed filesystem. Every bounded
point must exit 0 under the limit; one past each ceiling must be refused by name; and the floor plus the
growth measured at every ceiling, added together, must stay under the address-space cap. A point that
ends any other way prints the start of its standard error, so an abort shows its cause.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

DIRECTORY_CEILING = 65536
PATH_CEILING = 131072
GROUP_CEILING = 65536
GROUP_BYTES = 8388608

HELPER = r'''
import json, os, subprocess, sys
out, cmd = sys.argv[1], sys.argv[2:]
with open(out, 'wb') as sink:
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=sink, stderr=subprocess.PIPE,
                         env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})
    err = p.stderr.read()
    _, status, usage = os.wait4(p.pid, 0)
print(json.dumps({'code': os.waitstatus_to_exitcode(status), 'kib': usage.ru_maxrss,
                  'err': err.decode('utf-8', 'replace')}))
'''


class Run:
    def __init__(self, program, cap):
        self.program = program
        self.cap = cap
        self.failures = []
        self.deltas = {}
        self.floor = 0

    def measure(self, args, out=os.devnull):
        r = subprocess.run([sys.executable, '-I', '-c', HELPER, str(out), 'prlimit', '--as=%d' % self.cap,
                            str(self.program), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=1800)
        if r.returncode != 0:
            return {'code': -999, 'kib': 0, 'err': r.stderr.decode('utf-8', 'replace')}
        return json.loads(r.stdout)

    def bounded(self, label, args, limit_kib, out=os.devnull):
        m = self.measure(args, out)
        growth = m['kib'] - self.floor
        line = 'MEMORY %s peak_kib=%d floor_kib=%d growth_kib=%d exit=%d' % (
            label, m['kib'], self.floor, growth, m['code'])
        if m['code'] != 0:
            line += ' err=' + json.dumps(m['err'][:240])
        print(line, flush=True)
        if m['code'] != 0 or m['kib'] >= limit_kib:
            self.failures.append(label.replace(' ', ':'))
        return growth

    def refused(self, label, args, want):
        m = self.measure(args)
        print('MEMORY %s peak_kib=%d exit=%d refusal=%s' % (
            label, m['kib'], m['code'], json.dumps(m['err'].strip()[:240])), flush=True)
        if m['code'] != 1 or m['err'] != want:
            self.failures.append(label.replace(' ', ':'))


def touch(dir_fd, name):
    os.close(os.open(name, os.O_CREAT | os.O_WRONLY, 0o644, dir_fd=dir_fd))


def fill(top, start, stop, width=100):
    fd = os.open(top, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for i in range(start, stop):
            touch(fd, ('%010d' % i).ljust(width, 'n'))
    finally:
        os.close(fd)


def fill_groups(top, start, stop):
    for i in range(start, stop):
        d = top / ('g%06d' % (i // 500))
        d.mkdir(exist_ok=True)
        first = d / ('%010d-a' % i)
        os.close(os.open(first, os.O_CREAT | os.O_WRONLY, 0o644))
        os.link(first, d / ('%010d-b' % i))


def deep_dir(top, length):
    """Make a directory whose path under top is exactly `length` bytes, through held parents."""
    parts, left = [], length
    while left > 255:
        parts.append('p' * 254)
        left -= 255
    parts.append('q' * left)
    assert len('/'.join(parts)) == length
    fd = os.open(top, os.O_RDONLY | os.O_DIRECTORY)
    for part in parts:
        os.mkdir(part, dir_fd=fd)
        nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY, dir_fd=fd)
        os.close(fd)
        fd = nxt
    return fd, '/'.join(parts)


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while block := f.read(1048576):
            h.update(block)
    return h.hexdigest()


def compare_point(run, label, top, work, limit):
    out = work / (top.name + '.census')
    run.bounded(label + ' census-to-file', ['census', '--source', str(top)], limit, out)
    growth = run.bounded('compare ' + label, ['compare', '--census', str(out), '--expect-sha256', digest(out),
                                              '--target', str(top)], limit)
    out.unlink()
    return growth


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--program', type=Path, required=True)
    ap.add_argument('--workspace', type=Path, required=True)
    ap.add_argument('--cap-bytes', type=int, default=268435456)
    ap.add_argument('--limit-kib', type=int, default=131072)
    a = ap.parse_args()
    if platform.system() != 'Linux':
        print('FAIL census_bounded_memory reason=linux-only-take')
        return 1
    run = Run(a.program.resolve(), a.cap_bytes)
    work = a.workspace.resolve()
    work.mkdir(parents=True, exist_ok=False)
    m = run.measure(['version'])
    run.floor = m['kib']
    print('MEMORY floor kib=%d exit=%d' % (run.floor, m['code']), flush=True)
    if m['code'] != 0:
        run.failures.append('floor')
    limit = a.limit_kib
    census = lambda top: ['census', '--source', str(top)]

    # One directory of 100-byte names up to its ceiling; compare on it; then one past.
    top = work / 'directory'
    top.mkdir()
    made = 0
    for n in [0, 1000, 10000, DIRECTORY_CEILING]:
        fill(top, made, n)
        made = n
        run.deltas['directory'] = run.bounded('directory entries=%d names=100' % n, census(top), limit)
    run.deltas['compare-directory'] = compare_point(run, 'directory entries=%d' % made, top, work, limit)
    fill(top, made, made + 1)
    run.refused('directory entries=%d' % (made + 1), census(top), 'denward: refused: directory_budget path=""\n')

    # The same ceiling with names of the longest component a host makes.
    top = work / 'long-names'
    top.mkdir()
    fill(top, 0, DIRECTORY_CEILING, 255)
    run.deltas['long-names'] = run.bounded('directory entries=%d names=255' % DIRECTORY_CEILING, census(top), limit)

    # Three directories on one path listing the path ceiling together (each within its own), then one past.
    top = work / 'stack'
    (top / 's' / 't').mkdir(parents=True)
    fill(top, 0, DIRECTORY_CEILING - 1)
    fill(top / 's', 0, DIRECTORY_CEILING - 1)
    run.deltas['stack'] = run.bounded('stack entries=%d' % PATH_CEILING, census(top), limit)
    fill(top / 's' / 't', 0, 1)
    run.refused('stack entries=%d' % (PATH_CEILING + 1), census(top), 'denward: refused: directory_budget path="s/t"\n')

    # Link groups of two names, 500 groups to a directory; compare on them; then one past the ceiling.
    top = work / 'groups'
    top.mkdir()
    made = 0
    for n in [1000, 10000, GROUP_CEILING]:
        fill_groups(top, made, n)
        made = n
        run.deltas['groups'] = run.bounded('groups groups=%d' % n, census(top), limit)
    run.deltas['compare-groups'] = compare_point(run, 'groups groups=%d' % made, top, work, limit)
    fill_groups(top, made, made + 1)
    run.refused('groups groups=%d' % (made + 1), census(top), 'denward: refused: census_budget\n')

    # Groups whose first paths are 4096 bytes each, filling the path-byte ceiling exactly, then one past.
    top = work / 'group-bytes'
    top.mkdir()
    fd, deep = deep_dir(top, 4096 - 1 - 12)
    count = GROUP_BYTES // 4096
    try:
        for i in range(count + 1):
            if i == count:
                run.deltas['group-bytes'] = run.bounded('group-bytes groups=%d first_path_bytes=%d' % (
                    count, count * len((deep + '/%010d-a' % 0).encode())), census(top), limit)
            touch(fd, '%010d-a' % i)
            os.link('%010d-a' % i, '%010d-b' % i, src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        os.close(fd)
    run.refused('group-bytes groups=%d' % (count + 1), census(top), 'denward: refused: census_budget\n')

    walk = max(run.deltas[k] for k in ['directory', 'long-names', 'stack', 'compare-directory'])
    combined = run.floor + walk + run.deltas['groups'] + run.deltas['group-bytes']
    print('MEMORY combined-estimate kib=%d (floor %d + largest walk growth %d + groups %d + group-bytes %d) cap_kib=%d'
          % (combined, run.floor, walk, run.deltas['groups'], run.deltas['group-bytes'], a.cap_bytes // 1024))
    if combined >= a.cap_bytes // 1024:
        run.failures.append('combined-estimate-over-cap')
    print(('FAIL census_bounded_memory ' + ' '.join(run.failures)) if run.failures else
          'PASS census_bounded_memory limit_kib=%d cap_bytes=%d' % (limit, a.cap_bytes))
    return int(bool(run.failures))


if __name__ == '__main__':
    raise SystemExit(main())
