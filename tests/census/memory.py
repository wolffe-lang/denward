#!/usr/bin/env python3
"""census_bounded_memory: the census's peak resident size against its two ceilings, Linux only.

Each census runs under `prlimit --as` as a child of this process, and its peak comes from `wait4`. A
forked child's peak includes this process's resident size before the exec, so the floor is measured the
same way with `denward version` and recorded beside every point. Trees are generated under the workspace,
which a take puts on a memory-backed filesystem.

Points: one directory of N entries with 100-byte names, then N hard-link groups of two names spread over
directories of 1,000 entries. One past each ceiling must be refused by name.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess

DIRECTORY_CEILING = 300000
GROUP_CEILING = 300000


def peak(program, args, cap, out):
    with open(out, 'wb') as sink:
        p = subprocess.Popen(['prlimit', '--as=%d' % cap, str(program), *args], stdin=subprocess.DEVNULL,
                             stdout=sink, stderr=subprocess.PIPE, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})
        err = p.stderr.read().decode('utf-8', 'replace')
        _, status, usage = os.wait4(p.pid, 0)
        p.returncode = os.waitstatus_to_exitcode(status)
    return p.returncode, err, usage.ru_maxrss


def fill_directory(top, start, stop):
    for i in range(start, stop):
        name = '%010d' % i + 'n' * 90
        os.close(os.open(top / name, os.O_CREAT | os.O_WRONLY, 0o644))


def fill_groups(top, start, stop):
    for i in range(start, stop):
        d = top / ('g%06d' % (i // 500))
        d.mkdir(exist_ok=True)
        first = d / ('%010d-a' % i)
        os.close(os.open(first, os.O_CREAT | os.O_WRONLY, 0o644))
        os.link(first, d / ('%010d-b' % i))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--program', type=Path, required=True)
    ap.add_argument('--workspace', type=Path, required=True)
    ap.add_argument('--cap-bytes', type=int, default=268435456)
    ap.add_argument('--limit-kib', type=int, default=131072)
    ap.add_argument('--sizes', default='0,1000,10000,100000,300000')
    ap.add_argument('--groups', default='1000,100000,300000')
    a = ap.parse_args()
    if platform.system() != 'Linux':
        print('FAIL census_bounded_memory reason=linux-only-take')
        return 1
    program = a.program.resolve()
    work = a.workspace.resolve()
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    sink = os.devnull  # a census of 600,000 names is hundreds of megabytes; it is not kept
    failures = []
    code, err, floor = peak(program, ['version'], a.cap_bytes, sink)
    print('MEMORY floor kib=%d exit=%d' % (floor, code), flush=True)
    if code != 0:
        failures.append('floor-exit')
    top = work / 'directory'
    top.mkdir()
    made = 0
    worst = 0
    for n in [int(x) for x in a.sizes.split(',')]:
        fill_directory(top, made, n)
        made = n
        code, err, kib = peak(program, ['census', '--source', str(top)], a.cap_bytes, sink)
        per = (kib - floor) * 1024 / n if n else 0
        print('MEMORY directory entries=%d peak_kib=%d floor_kib=%d bytes_per_entry=%.1f exit=%d' % (
            n, kib, floor, per, code), flush=True)
        if code != 0 or not err.startswith('CENSUS sha256=') or ' entries=%d ' % n not in err:
            failures.append('directory-%d' % n)
        worst = max(worst, kib)
    if made < DIRECTORY_CEILING + 1:
        fill_directory(top, made, DIRECTORY_CEILING + 1)
    code, err, kib = peak(program, ['census', '--source', str(top)], a.cap_bytes, sink)
    print('MEMORY directory entries=%d peak_kib=%d exit=%d refusal=%s' % (
        DIRECTORY_CEILING + 1, kib, code, json.dumps(err.strip())), flush=True)
    if code != 1 or err != 'denward: refused: directory_budget path=""\n':
        failures.append('directory-one-past')
    shutil.rmtree(top)
    top = work / 'groups'
    top.mkdir()
    made = 0
    for n in [int(x) for x in a.groups.split(',')]:
        fill_groups(top, made, n)
        made = n
        code, err, kib = peak(program, ['census', '--source', str(top)], a.cap_bytes, sink)
        print('MEMORY groups groups=%d peak_kib=%d floor_kib=%d bytes_per_group=%.1f exit=%d' % (
            n, kib, floor, (kib - floor) * 1024 / n, code), flush=True)
        if code != 0 or not err.startswith('CENSUS sha256='):
            failures.append('groups-%d' % n)
        worst = max(worst, kib)
    if made < GROUP_CEILING + 1:
        fill_groups(top, made, GROUP_CEILING + 1)
    code, err, kib = peak(program, ['census', '--source', str(top)], a.cap_bytes, sink)
    print('MEMORY groups groups=%d peak_kib=%d exit=%d refusal=%s' % (
        GROUP_CEILING + 1, kib, code, json.dumps(err.strip())), flush=True)
    if code != 1 or err != 'denward: refused: census_budget\n':
        failures.append('groups-one-past')
    shutil.rmtree(top)
    if worst >= a.limit_kib:
        failures.append('peak-%d-kib-over-%d' % (worst, a.limit_kib))
    print(('FAIL census_bounded_memory ' + ' '.join(failures)) if failures else
          'PASS census_bounded_memory worst_kib=%d limit_kib=%d cap_bytes=%d' % (worst, a.limit_kib, a.cap_bytes))
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
