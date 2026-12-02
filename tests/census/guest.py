#!/usr/bin/env python3
"""The PAX guest step run on Linux as root, each moment held to its expected lines.

    guest.py --program DENWARD --workspace DIR [--require-root]

tests/census/guest/step.sh is the step a PAX guest runs as root through a staged static helper. Here a
shim stands in for the helper and runs the host's own tools by name. The moments run in order:

- `reference` builds the fixture and writes the reference census;
- `1` builds it again in a second home and compares it with the reference;
- GNU tar 1.35 carries the second home's fixture into a third home, owners by number, standing in for the
  guests' backup and restore;
- `2` compares the carried fixture with moment 1's census, then plants and reverts.

Each moment must exit 0, and its standard output without its NOTE lines must equal
tests/census/guest/expected-<moment>.txt byte for byte. Then the reference
and moment 1's census, and moments 1 and 2's, must be equal by tests/census/equal.py.

The reference census is left at WORKSPACE/reference/census-reference.census for the guest's moment 1.
Rows print PASS, FAIL or NOT-RUN at column 0. Without root every row is NOT-RUN (FAIL with
--require-root): the fixture's owners need it.
"""
import argparse
import os
from pathlib import Path
import platform
import runpy
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
GUEST = ROOT / 'tests/census/guest'
CHECK = runpy.run_path(str(ROOT / 'tests/census/check.py'))
EQUAL = runpy.run_path(str(ROOT / 'tests/census/equal.py'))
ROWS = ['guest_reference', 'guest_moment_1', 'guest_moment_2', 'guest_equal_reference_1', 'guest_equal_1_2']


def held_lines(stdout):
    lines = [l for l in stdout.decode('utf-8', 'replace').split('\n')[:-1] if not l.startswith('NOTE ')]
    return ''.join(l + '\n' for l in lines)


class Run:
    def __init__(self, program, work):
        self.program = program
        self.work = work
        self.helper = work / 'helper'
        self.helper.write_text('#!/bin/sh\nexec "$@"\n')
        self.helper.chmod(0o755)
        self.env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'LC_ALL': 'C', 'SHELL': '/bin/sh',
                    'HOME': str(work), 'TMPDIR': str(work)}

    def moment(self, moment, workdir, home, inputs=()):
        workdir.mkdir()
        home.mkdir(exist_ok=True)
        shutil.copyfile(self.program, workdir / 'denward')
        for src in inputs:
            shutil.copyfile(src, workdir / src.name)
        step = workdir / 'step.sh'
        shutil.copyfile(GUEST / 'step.sh', step)
        r = subprocess.run([str(self.helper), 'sh', str(step), str(self.helper), str(workdir), str(home), moment],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.env,
                           timeout=900)
        got = held_lines(r.stdout)
        want = (GUEST / ('expected-%s.txt' % moment)).read_text()
        if got != want or r.returncode != 0:
            g, w = got.split('\n'), want.split('\n')
            i = next((k for k in range(min(len(g), len(w))) if g[k] != w[k]), min(len(g), len(w)))
            raise AssertionError('exit=%d line %d got=%r want=%r stderr=%r' % (
                r.returncode, i + 1, g[i] if i < len(g) else None, w[i] if i < len(w) else None,
                r.stderr.decode('utf-8', 'replace')[-200:]))
        return 'lines=%d' % (len(want.split('\n')) - 1)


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
    counts = {'PASS': 0, 'FAIL': 0, 'NOT-RUN': 0}

    def say(status, row, detail):
        counts[status] += 1
        print(status + ' ' + row + ((' ' + detail) if detail else ''), flush=True)

    root = os.geteuid() == 0
    tar = CHECK['gnu_tool']([os.environ.get('DENWARD_GNU_TAR', ''), 'gtar', 'tar'], 'tar (GNU tar) 1.35')
    if not root or not tar:
        why = 'needs-root' if not root else 'no-gnu-tar-1.35'
        hard = a.require_root or (root and platform.system() == 'Linux')
        for row in ROWS:
            say('FAIL' if hard else 'NOT-RUN', row, 'reason=' + why)
    else:
        run = Run(a.program.resolve(), work)
        ref, m1, m2 = work / 'reference', work / 'm1', work / 'm2'
        rc, c1, c2 = ref / 'census-reference.census', m1 / 'census-moment-1.census', m2 / 'census-moment-2.census'
        steps = [  # row, the files it needs, the row
            ('guest_reference', [], lambda: run.moment('reference', ref, work / 'home-ref')),
            ('guest_moment_1', [rc], lambda: run.moment('1', m1, work / 'home-old', [rc])),
            ('guest_moment_2', [c1], lambda: transfer(tar[0], work) + ' ' + run.moment('2', m2, work / 'home-new', [c1])),
            ('guest_equal_reference_1', [rc, c1], lambda: equal(rc, c1)),
            ('guest_equal_1_2', [c1, c2], lambda: equal(c1, c2)),
        ]
        for row, needs, fn in steps:
            lacking = [str(n.relative_to(work)) for n in needs if not n.is_file()]
            if lacking:
                say('FAIL', row, 'missing=' + ','.join(lacking))
                continue
            try:
                say('PASS', row, fn())
            except (AssertionError, OSError, subprocess.SubprocessError) as e:
                say('FAIL', row, str(e)[:400])
    print('GUEST-RESULT rows=%d pass=%d fail=%d not_run=%d root=%s platform=%s' % (
        len(ROWS), counts['PASS'], counts['FAIL'], counts['NOT-RUN'], root, platform.system()))
    return int(counts['FAIL'] != 0)


def transfer(tar, work):
    archive = work / 'fixture.tar'
    subprocess.run([tar, '-C', str(work / 'home-old'), '-cpf', str(archive), 'census-fixture'], check=True)
    (work / 'home-new').mkdir()
    subprocess.run([tar, '--numeric-owner', '-C', str(work / 'home-new'), '-xpf', str(archive)], check=True)
    return 'tar_bytes=%d' % archive.stat().st_size


def equal(left, right):
    found = EQUAL['differences'](left.read_bytes(), right.read_bytes(), EQUAL['IGNORED'])
    if found:
        raise AssertionError(' '.join(found[:6]))
    return 'ignored=atime,ctime,birthtime'


if __name__ == '__main__':
    sys.exit(main())
