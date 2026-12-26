#!/usr/bin/env python3
"""Small stopping gate. A required missing dependency is a failure, never a skip."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time
import tomllib

ROOT = Path(__file__).resolve().parents[1]


def step(name, args, env=None):
    print('START ' + name, flush=True)
    started = time.monotonic()
    try:
        r = subprocess.run(args, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        for line in r.stdout.decode('utf-8', 'replace').splitlines():
            print('  ' + line, flush=True)
        code = r.returncode
    except (OSError, subprocess.TimeoutExpired):
        print('  FAIL execution-prerequisite', flush=True)
        code = 1
    print('END ' + name + ' exit=' + str(code) + ' secs=' + str(round(time.monotonic() - started, 3)), flush=True)
    if code:
        raise SystemExit(code if code > 0 else 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--suite', choices=['core', 'native'], required=True)
    a = ap.parse_args()
    work = Path(os.environ.get('DENWARD_WORKSPACE', str(ROOT / '.work/gate'))).resolve()
    work.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env['TMPDIR'] = str(work)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    step('contracts', [sys.executable, '-I', str(ROOT / 'tools/check-contracts.py')], env)
    step('archive-pin', [sys.executable, '-I', str(ROOT / 'tools/check-archive-pin.py')], env)
    step('archive-pin-mutations', [sys.executable, '-I', str(ROOT / 'tests/archive-pin.py')], env)
    step('age-vector-fetch-test', [sys.executable, '-IB', str(ROOT / 'tests/age/vector-fetch.py')], env)
    step('storage-judge-replay', [sys.executable, '-I', str(ROOT / 'tests/qemu/assertions.py'), str(ROOT / 'tests/qemu/observed-v1.json'), '--mode', 'judge-replay'], env)
    step('public-text-self-test', [sys.executable, '-I', str(ROOT / 'tools/check-public-text'), '--self-test'], env)
    step('public-text', [sys.executable, '-I', str(ROOT / 'tools/check-public-text')], env)
    step('postures-self-test', [sys.executable, '-I', str(ROOT / 'tools/age-witness/postures.py'), '--self-test'], env)
    step('boundary-self-test', [sys.executable, '-I', str(ROOT / 'tools/check-boundary.py'), '--self-test'], env)
    if a.suite == 'core':
        return
    machine = platform.machine().lower()
    actual = 'macos-arm64' if platform.system() == 'Darwin' and machine in ('arm64', 'aarch64') else 'linux-x86_64' if platform.system() == 'Linux' and machine in ('x86_64', 'amd64') else 'unsupported'
    if actual == 'unsupported' or os.environ.get('DENWARD_EXPECT_PLATFORM', actual) != actual:
        raise RuntimeError('native platform mismatch')
    state = json.loads((ROOT / '.wolf-bin/toolchain.json').read_text())
    if state['pins_sha256'] != hashlib.sha256((ROOT / 'wolf-toolchain.toml').read_bytes()).hexdigest():
        raise RuntimeError('staged pins mismatch')
    wolf = Path(state['wolf'])
    std = Path(state['std'])
    if not wolf.is_file() or not (wolf.parent / 'libwolf_rt.a').is_file() or not std.is_dir():
        raise RuntimeError('staged toolchain missing')
    if subprocess.check_output(['git', '-C', str(std.parent), 'status', '--porcelain'], text=True):
        raise RuntimeError('standard library checkout modified')
    pins = tomllib.loads((ROOT / 'wolf-toolchain.toml').read_text())
    for rev, expected in [('HEAD', pins['std']['rev']), ('HEAD^{tree}', pins['std']['tree'])]:
        if subprocess.check_output(['git', '-C', str(std.parent), 'rev-parse', rev], text=True).strip() != expected:
            raise RuntimeError('standard library identity mismatch')
    for path, key in [(wolf, 'wolf_sha256'), (Path(state['lupin']), 'lupin_sha256'), (wolf.parent / 'libwolf_rt.a', 'runtime_sha256')]:
        h = hashlib.sha256()
        with path.open('rb') as f:
            while block := f.read(131072):
                h.update(block)
        if h.hexdigest() != state[key]:
            raise RuntimeError('staged executable/runtime digest mismatch')
    # Outputs and caches are ignored; tracked source must be the committed take.
    if subprocess.check_output(['git', 'diff', '--name-only', 'HEAD'], cwd=ROOT, text=True):
        raise RuntimeError('build requires committed tracked source')
    env['WOLF_STD'] = str(std)
    env['LUPIN_STD'] = str(std)
    if actual == 'linux-x86_64':
        cc = shutil.which('cc')
        if not cc:
            raise RuntimeError('native compiler driver missing')
        linker = work / 'linker'
        linker.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / 'tools/link-static', linker / 'cc')
        (linker / 'cc').chmod(0o700)
        env['DENWARD_REAL_CC'] = cc
        env['PATH'] = str(linker) + os.pathsep + env['PATH']
        env['WOLF_LD'] = 'cc'
    for path in sorted((ROOT / 'src').rglob('*.lu')):
        step('fmt-' + path.stem, [str(wolf), 'fmt', '--check', str(path)], env)
    step('fmt-archive-probe', [str(wolf), 'fmt', '--check', str(ROOT / 'tests/archive-probe/main.lu')], env)
    out = ROOT / 'target/bin'
    out.mkdir(parents=True, exist_ok=True)
    step('build-command', [str(wolf), 'build', '--release', '--deny-warnings', 'src/denward.lu', '-o', str(out / 'denward')], env)
    step('build-command-default', [str(wolf), 'build', '--deny-warnings', 'src/denward.lu', '-o', str(out / 'denward-default')], env)
    step('build-unit', [str(wolf), 'build', '--deny-warnings', 'src/unit/main.lu', '-o', str(out / 'cli-unit')], env)
    if actual == 'linux-x86_64':
        headers = subprocess.check_output(['readelf', '-l', str(out / 'denward')], text=True)
        if 'INTERP' in headers:
            raise RuntimeError('Linux command is not static')
        print('PASS static-linux-command', flush=True)
    step('cli-unit', [str(out / 'cli-unit')], env)
    step('cli-e2e', [sys.executable, '-I', str(ROOT / 'tests/cli/check.py'), '--program', str(out / 'denward'), '--workspace', str(work)], env)
    # Census and compare rows on both builds; the seam copy is built here and never installed.
    root_rows = ['--require-root'] if os.environ.get('DENWARD_REQUIRE_ROOT') == '1' else []
    for mode, program in [('release', out / 'denward'), ('default', out / 'denward-default')]:
        step('census-compare-' + mode, [sys.executable, '-I', str(ROOT / 'tests/census/check.py'), '--program', str(program), '--workspace', str(work / ('census-' + mode)), *root_rows], env)
    step('census-seam', [sys.executable, '-I', str(ROOT / 'tests/census/seam.py'), '--wolf', str(wolf), '--workspace', str(work / 'census-seam')], env)
    # The PAX guest rows: two censuses equal but for named words; census, GNU tar, restore and
    # compare on this host with each plant; the guest step's three moments (as root only).
    step('census-equal-self-test', [sys.executable, '-I', str(ROOT / 'tests/census/equal.py'), '--self-test'], env)
    step('census-rehearsal', [sys.executable, '-I', str(ROOT / 'tests/census/rehearsal.py'), '--program', str(out / 'denward'), '--workspace', str(work / 'census-rehearsal'), *root_rows], env)
    step('census-guest-step', [sys.executable, '-I', str(ROOT / 'tests/census/guest.py'), '--program', str(out / 'denward'), '--workspace', str(work / 'census-guest'), *root_rows], env)
    step('manifest-default-and-release', [sys.executable, '-I', str(ROOT / 'tools/manifest-gate.py'), '--workspace', str(work / 'manifest')], env)
    step('age-vector-data', [sys.executable, '-I', str(ROOT / 'tools/fetch-age-vectors.py')], env)
    step('age-default-and-release', [sys.executable, '-I', str(ROOT / 'tools/age-gate.py'), '--workspace', str(work / 'age'), '--data', str(ROOT / '.work/age-vectors')], env)
    # The release division gate on the codec's generated code, on each hosted target.
    step('age-generated-code', [sys.executable, '-I', str(ROOT / 'tools/capture-age-code.py'), '--workspace', str(work / 'generated-code')], env)
    if actual == 'linux-x86_64':
        for mode in ['default', 'release']:
            stage = work / 'age' / mode
            command = [sys.executable, '-I', str(ROOT / 'tests/age/boundaries.py'), '--program', str(stage / 'driver'), '--parser', str(stage / 'parser'), '--data', str(ROOT / '.work/age-vectors'), '--workspace', str(work / ('admission-' + mode))]
            if mode == 'release':
                command.append('--release')
            step('age-admission-' + mode, command, env)
            step('age-parser-fuzz-' + mode, [sys.executable, '-I', str(ROOT / 'tests/age/fuzz.py'), '--program', str(stage / 'parser'), '--data', str(ROOT / '.work/age-vectors'), '--workspace', str(work / ('fuzz-' + mode))], env)
    step('archive-contracts', [sys.executable, '-I', str(ROOT / 'tools/check-archive.py')], env)
    if actual == 'linux-x86_64':
        step('archive-growth-smoke', ['prlimit', '--as=2147483648', sys.executable, '-I', str(ROOT / 'tools/check-archive-large.py'), '--sizes', 'smoke'], env)
    else:
        print('SKIP archive-growth reason=capped Linux-only generated stream; never on the Mac', flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print('FAIL gate ' + type(e).__name__ + ' ' + str(e), flush=True)
        raise SystemExit(1)
