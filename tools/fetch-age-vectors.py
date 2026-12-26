#!/usr/bin/env python3
"""Fetch published vector files as data only, verified against the inventory."""
import hashlib
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
RETRYABLE_HTTP = {429, 500, 502, 503, 504}
RETRY_DELAYS = (1, 2)


def download(request, name):
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read(1048577)
        except urllib.error.HTTPError as error:
            code = error.code
            error.close()
            if code not in RETRYABLE_HTTP:
                raise
            if attempt == len(RETRY_DELAYS):
                raise RuntimeError(f'vector {name}: HTTP {code} after {attempt + 1} attempts') from None
            time.sleep(RETRY_DELAYS[attempt])


def main():
    inventory = json.loads((ROOT / 'tests/age/inventory.json').read_text())
    out = ROOT / '.work/age-vectors'
    out.mkdir(parents=True, exist_ok=True)
    for case in inventory['cases']:
        name = case['name']
        if not name.replace('_', '').isalnum():
            raise ValueError('vector path refused')
        path = out / name
        if path.exists():
            data = path.read_bytes()
        else:
            url = 'https://raw.githubusercontent.com/' + inventory['repository'] + '/' + inventory['revision'] + '/' + inventory['path'] + '/' + name
            request = urllib.request.Request(url, headers={'User-Agent': 'published-vector-fetch'})
            data = download(request, name)
        if len(data) > 1048576 or hashlib.sha256(data).hexdigest() != case['sha256']:
            raise ValueError('vector digest mismatch')
        if not path.exists():
            path.write_bytes(data)
    print('PASS pinned-vector-data count=' + str(len(inventory['cases'])))


if __name__ == '__main__':
    main()
