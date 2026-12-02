#!/usr/bin/env python3
"""Standalone host preflight for a census take. No compiler or row runs here."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess


def refuse(reason):
    print('REFUSED ' + reason, flush=True)
    raise SystemExit(75)


for name in ['CENSUS_ROOT', 'CENSUS_OUT', 'CENSUS_CPUS', 'CENSUS_ENGINE', 'CENSUS_IMAGE', 'CENSUS_TASKSET_LOGDIR']:
    if not os.environ.get(name):
        refuse('missing-' + name.lower())
root = Path(os.environ['CENSUS_ROOT'])
logdir = Path(os.environ['CENSUS_TASKSET_LOGDIR'])
if logdir.is_symlink() or not logdir.is_dir() or logdir.stat().st_uid != os.geteuid():
    refuse('translator-log-directory-not-owned')
if not logdir.resolve().is_relative_to(Path(os.environ['CENSUS_OUT']).resolve()):
    refuse('translator-log-directory-outside-record')
if shutil.disk_usage(root).free < 35 * 1024**3:
    refuse('disk-floor')
mem = {line.split(':')[0]: int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines()}
if mem['MemAvailable'] < 8 * 1024**2:
    refuse('memory-floor')
if subprocess.check_output(['git', '-C', str(root), 'status', '--porcelain']):
    refuse('dirty-snapshot')
state = json.loads((root / '.wolf-bin/toolchain.json').read_text())
std = Path(state['std']).parent
if subprocess.check_output(['git', '-C', str(std), 'rev-parse', 'HEAD'], text=True).strip() != 'd58f9e1ce3af39b65a1502db21c7e6656b9f2b64':
    refuse('std-head-drift')
if subprocess.check_output(['git', '-C', str(std), 'rev-parse', 'HEAD^{tree}'], text=True).strip() != '547c2e59f78c1687def8c68a40e8f8bcc509637b':
    refuse('std-tree-drift')
if subprocess.check_output(['git', '-C', str(std), 'status', '--porcelain']):
    refuse('dirty-std')
if hashlib.sha256((root / 'wolf-toolchain.toml').read_bytes()).hexdigest() != state['pins_sha256']:
    refuse('pin-metadata-drift')
for name, path in [('wolf', Path(state['wolf'])), ('lupin', Path(state['lupin'])), ('runtime', Path(state['wolf']).parent / 'libwolf_rt.a')]:
    if hashlib.sha256(path.read_bytes()).hexdigest() != state[name + '_sha256']:
        refuse('toolchain-drift-' + name)
image = subprocess.check_output([os.environ['CENSUS_ENGINE'], 'image', 'inspect', os.environ['CENSUS_IMAGE'], '--format', '{{.Id}}'], text=True).strip()
print('PASS census preflight image=%s head=%s' % (image, subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip()), flush=True)
