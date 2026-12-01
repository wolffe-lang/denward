#!/usr/bin/env python3
"""Run std's selected primitive rows and report each cell by std's ledger.

std's runner for these rows (docs/dw03-witness/run-selected.py) knows one
ledger posture besides a verdict: `unsupported`. std's ledger also writes
`slow` for a lupin cell whose semantics reach the program but whose
tree-walk exceeds the per-test ceiling; std's own runner skips that cell by
name. Here such a cell, answered `unsupported` (the interpreter's step-budget
refusal) with no warnings, prints NOT-MEASURED and does not fail the step.
It is never a pass. Every other FAIL stays a FAIL.

    python3 -I tools/age-witness/postures.py             run (AGE_ROOT, AGE_OUT set)
    python3 -I tools/age-witness/postures.py --self-test  the classifier's cases
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib

FAIL_LINE = re.compile(r'FAIL (\S+)/lupin unsupported expected=(?:exit\(\d+\)|trap\([a-z_-]+\)) warnings=\[\]')


def classify(line, ledger):
    """The printed line, whether it fails the step, whether it was a slow cell."""
    text = line.rstrip('\n')
    slow = FAIL_LINE.fullmatch(text)
    if slow and ledger.get(slow[1], {}).get('lupin') == 'slow':
        return 'NOT-MEASURED %s/lupin unsupported (ledger slow posture; std skips this cell)' % slow[1], False, True
    if text.startswith('PASS ') and ' unsupported' in text:
        return 'UNSUPPORTED ' + text[5:], False, False
    return text, text.startswith('FAIL '), False


def verdict(code, fails, slow):
    """The step's exit: any remaining FAIL fails; a runner failure explained only by slow cells passes."""
    if fails:
        return 1
    if code == 0 or (code == 1 and slow):
        return 0
    return code if code > 0 else 1


def self_test():
    ledger = {'a/slow.lu': {'lupin': 'slow', 'native': 'run'}, 'a/run.lu': {'lupin': 'run'}}
    cases = [
        ('FAIL a/slow.lu/lupin unsupported expected=exit(0) warnings=[]', 'NOT-MEASURED', False, True),
        ('FAIL a/slow.lu/lupin exit(1) expected=exit(0) warnings=[]', 'FAIL', True, False),
        ("FAIL a/slow.lu/lupin unsupported expected=exit(0) warnings=['W0601']", 'FAIL', True, False),
        ('FAIL a/slow.lu/native unsupported expected=exit(0) warnings=[]', 'FAIL', True, False),
        ('FAIL a/run.lu/lupin unsupported expected=exit(0) warnings=[]', 'FAIL', True, False),
        ('FAIL a/unknown.lu/lupin unsupported expected=exit(0) warnings=[]', 'FAIL', True, False),
        ('PASS a/run.lu/checked unsupported (not measured: ledger budget posture)', 'UNSUPPORTED', False, False),
        ('PASS a/run.lu/native exit(0)', 'PASS', False, False),
    ]
    bad = []
    for line, prefix, fails, slow in cases:
        text, got_fails, got_slow = classify(line, ledger)
        if not text.startswith(prefix) or got_fails != fails or got_slow != slow:
            bad.append(line)
    for code, fails, slow, want in [(0, False, False, 0), (1, False, True, 0), (1, False, False, 1),
                                    (1, True, True, 1), (2, False, True, 2), (-9, False, True, 1)]:
        if verdict(code, fails, slow) != want:
            bad.append('verdict %d %s %s' % (code, fails, slow))
    for case in bad:
        print('FAIL postures-self-test ' + case, flush=True)
    if not bad:
        print('PASS postures-self-test cases=%d' % (len(cases) + 6), flush=True)
    return 1 if bad else 0


def main():
    if sys.argv[1:] == ['--self-test']:
        return self_test()
    root = Path(os.environ['AGE_ROOT'])
    out = Path(os.environ['AGE_OUT'])
    state = json.loads((root / '.wolf-bin/toolchain.json').read_text())
    std = Path(state['std']).parent
    ledger = tomllib.loads((std / 'tests/ledger.toml').read_text())['tests']
    command = [sys.executable, '-I', str(std / 'docs/dw03-witness/run-selected.py'), str(std), str(out / 'primitive-postures'),
               '--wolf', state['wolf'], '--lupin', state['lupin'], '--all-selected', '--tiers', 'checked,native,lupin,release']
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    fails = slow = False
    for line in process.stdout:
        text, failed, was_slow = classify(line, ledger)
        fails |= failed
        slow |= was_slow
        print(text, flush=True)
    return verdict(process.wait(), fails, slow)


if __name__ == '__main__':
    raise SystemExit(main())
