#!/usr/bin/env python3
"""Seam rows for the census: a test-only copy of the command whose two metadata reads can be perturbed.

The copy replaces two small functions of src/census/census.lu, each found exactly once, with versions that
read DENWARD_SEAM from the environment. Nothing under src/ is changed; the copy lives in the workspace and
is never installed. The rows check that a size or mtime moving between the record taken before a read and
the open handle's record after it refuses `source_changed`, and that an unanswered required word refuses
`metadata_capability_unavailable`.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]

OBSERVE = '''fn observe(mut w: tree.Walker) -> fs.Info ! tree.Errors {
    tree.look(mut w)?
}
'''
OBSERVE_SEAM = '''fn observe(mut w: tree.Walker) -> fs.Info ! tree.Errors {
    var info = tree.look(mut w)?
    let seam = env_get("DENWARD_SEAM") else ""
    if seam == "unanswered" && info.kind == 0 && fs.answered(info, 6) { info.have = info.have - 64 }
    info
}
'''
HELD = '''fn held(mut f: fs.File) -> fs.Info ! {io} {
    fs.fstat_record(mut f)?
}
'''
HELD_SEAM = '''fn held(mut f: fs.File) -> fs.Info ! {io} {
    var info = fs.fstat_record(mut f)?
    let seam = env_get("DENWARD_SEAM") else ""
    if seam == "size" { info.size = info.size + 1 }
    if seam == "mtime" { info.mtime_ns = (info.mtime_ns + 1) % 1000000000 }
    info
}
'''


def build(wolf, work, release):
    copy = work / 'src'
    if copy.exists():
        shutil.rmtree(copy)
    shutil.copytree(ROOT / 'src', copy)
    source = copy / 'census' / 'census.lu'
    package = copy / 'census' / 'wolf.pkg'
    if not source.is_file() or not package.is_file():
        return 'seam-source-missing'
    text = source.read_text()
    for old, new in [(OBSERVE, OBSERVE_SEAM), (HELD, HELD_SEAM)]:
        if text.count(old) != 1:
            return 'seam-anchor-missing'
        text = text.replace(old, new)
    source.write_text(text)
    pkg = package.read_text()
    if pkg.count('capabilities: [fs]') != 1:
        return 'seam-capability-anchor-missing'
    package.write_text(pkg.replace('capabilities: [fs]', 'capabilities: [env, fs]'))
    args = [wolf, 'build', '--deny-warnings', str(copy / 'denward.lu'), '-o', str(work / 'seam-denward')]
    if release:
        args.insert(2, '--release')
    r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=ROOT)
    for line in r.stdout.decode('utf-8', 'replace').splitlines()[-20:]:
        print('  ' + line)
    return '' if r.returncode == 0 else 'seam-build-exit-%d' % r.returncode


def census(program, top, seam, work):
    env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'HOME': str(work), 'TMPDIR': str(work),
           'LC_ALL': 'C', 'SHELL': '/bin/sh'}
    if seam:
        env['DENWARD_SEAM'] = seam
    r = subprocess.run([str(program), 'census', '--source', str(top)], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=120)
    return r.returncode, r.stderr.decode('utf-8', 'replace')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--wolf', required=True)
    ap.add_argument('--workspace', type=Path, required=True)
    ap.add_argument('--release', action='store_true')
    a = ap.parse_args()
    work = a.workspace.resolve()
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    top = work / 'tree'
    top.mkdir()
    (top / 'f').write_bytes(b'first regular file\n')
    (top / 'g').write_bytes(b'second regular file\n')
    error = build(a.wolf, work, a.release)
    rows = [('census_seam_control', '', 0, None),
            ('census_source_changed', 'size', 1, 'source_changed'),
            ('census_source_changed_mtime', 'mtime', 1, 'source_changed'),
            ('census_unanswered_word', 'unanswered', 1, 'metadata_capability_unavailable')]
    failures = 0
    for row, seam, code, name in rows:
        detail = error
        if not detail:
            got, err = census(work / 'seam-denward', top, seam, work)
            if name is None:
                ok = got == 0 and err.startswith('CENSUS sha256=')
            else:
                ok = got == code and err == 'denward: refused: %s path=%s\n' % (name, json.dumps('f'))
            detail = '' if ok else 'exit=%d err=%r' % (got, err[:200])
        print(('FAIL ' if detail else 'PASS ') + row + ((' ' + detail) if detail else ''), flush=True)
        failures += bool(detail)
    print('SEAM-RESULT rows=%d failures=%d' % (len(rows), failures))
    return int(failures != 0)


if __name__ == '__main__':
    raise SystemExit(main())
