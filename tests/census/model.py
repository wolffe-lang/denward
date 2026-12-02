"""Independent census model: a no-follow Python walker and a strict checker.

Neither reads the command's source. The walker asks `os.lstat` relative to
held directory descriptors, never follows a link, and computes what a census
of the tree must say. The checker parses a census, re-encodes every record and
checks the census-v1 grammar and relations on its own.
"""
import hashlib
import json
import os
import stat

FILE_KEYS = ['record', 'path', 'type', 'mode', 'uid', 'gid', 'user', 'group', 'length', 'sha256', 'object',
             'link_group', 'target', 'atime_sec', 'atime_nsec', 'mtime_sec', 'mtime_nsec', 'ctime_sec', 'ctime_nsec',
             'birthtime_present', 'birthtime_sec', 'birthtime_nsec', 'sparse', 'extent_count']
HEADER_KEYS = ['record', 'schema', 'tool_version', 'root', 'root_dev', 'answered']
EXCLUSION_KEYS = ['record', 'path', 'reason', 'explicit']
END_KEYS = ['record', 'file_count', 'logical_bytes', 'sparse_candidates']
# Words a census requires: kind, size, mode, nlink, uid, gid, blocks, dev, ino, and atime, mtime, ctime seconds.
REQUIRED_BITS = [0, 1, 4, 5, 6, 7, 8, 9, 10, 12, 14, 16]
TIME_BITS = [12, 13, 14, 15, 16, 17]
# The fields the model knows independently. Birthtime is not visible to Python on Linux.
COMPARED = ['path', 'type', 'mode', 'uid', 'gid', 'user', 'group', 'length', 'sha256', 'object', 'link_group',
            'target', 'atime_sec', 'atime_nsec', 'mtime_sec', 'mtime_nsec', 'ctime_sec', 'ctime_nsec', 'sparse',
            'extent_count']


class CensusError(Exception):
    pass


def encode(obj):
    """The census canonical encoding, as census-v1 states it."""
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8') + b'\n'


def digest_fd(fd):
    h = hashlib.sha256()
    n = 0
    while True:
        block = os.read(fd, 131072)
        if not block:
            return h.hexdigest(), n
        h.update(block)
        n += len(block)


def split_time(ns):
    return ns // 1000000000, ns % 1000000000


def lstat_paths(root):
    """Every relative path under root (bytes), found by listing held directories."""
    out = []
    stack = [(os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW), b'')]
    while stack:
        fd, prefix = stack.pop()
        try:
            for name in os.listdir(fd):
                raw = os.fsencode(name)
                rel = prefix + b'/' + raw if prefix else raw
                out.append(rel)
                st = os.lstat(raw, dir_fd=fd)
                if stat.S_ISDIR(st.st_mode):
                    stack.append((os.open(raw, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd), rel))
        finally:
            os.close(fd)
    return sorted(out)


def _parent_fd(root, rel):
    parts = rel.split(b'/')
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    for part in parts[:-1]:
        nfd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
        os.close(fd)
        fd = nfd
    return fd, parts[-1]


def stat_rel(root, rel):
    fd, name = _parent_fd(root, rel)
    try:
        return os.lstat(name, dir_fd=fd)
    finally:
        os.close(fd)


def observe(root, excludes=()):
    """List, then stat, every path; content is read last so no read moves a recorded time."""
    excluded = [os.fsencode(e) for e in excludes]

    def outside(rel):
        return any(rel == e or rel.startswith(e + b'/') for e in excluded)

    paths = lstat_paths(root)
    stats = {rel: stat_rel(root, rel) for rel in paths}
    return [p for p in paths if not outside(p)], stats, [p for p in paths if outside(p)]


def expected(root, excludes=()):
    """What a census of root must say, as a list of dicts in census order, and the sparse candidates."""
    return expected_from(root, observe(root, excludes))


def expected_from(root, observation):
    """The census of an observation. Link text and content are read here, after every time was taken,
    so a caller can run the command between observe() and this call without either moving a recorded time."""
    paths, stats, hidden = observation
    records = []
    groups = {}
    sparse = []
    for rel in paths:
        st = stats[rel]
        at, mt, ct = split_time(st.st_atime_ns), split_time(st.st_mtime_ns), split_time(st.st_ctime_ns)
        r = {'record': 'file', 'path': rel.decode('utf-8'), 'type': '', 'mode': stat.S_IMODE(st.st_mode),
             'uid': st.st_uid, 'gid': st.st_gid, 'user': '', 'group': '', 'length': 0, 'sha256': '', 'object': '',
             'link_group': '', 'target': '', 'atime_sec': at[0], 'atime_nsec': at[1], 'mtime_sec': mt[0],
             'mtime_nsec': mt[1], 'ctime_sec': ct[0], 'ctime_nsec': ct[1], 'sparse': False, 'extent_count': 0}
        if stat.S_ISDIR(st.st_mode):
            r['type'] = 'dir'
        elif stat.S_ISLNK(st.st_mode):
            fd, name = _parent_fd(root, rel)
            try:
                text = os.fsencode(os.readlink(name, dir_fd=fd))
            finally:
                os.close(fd)
            r.update(type='symlink', target=text.decode('utf-8'), length=len(text),
                     sha256=hashlib.sha256(text).hexdigest())
            r['object'] = r['sha256']
        elif stat.S_ISREG(st.st_mode):
            key = (st.st_dev, st.st_ino)
            if st.st_nlink > 1 and key in groups:
                leader = groups[key]
                r = dict(leader)
                r.update(path=rel.decode('utf-8'), type='hardlink', object='', target=leader['path'])
            else:
                r['type'] = 'file'
                r['length'] = st.st_size
                if st.st_nlink > 1:
                    r['link_group'] = r['path']
                    groups[key] = r
                if st.st_blocks * 512 < st.st_size:
                    sparse.append(r['path'])
        else:
            r['type'] = 'special'
        records.append(r)
    # Content last: reading moves access times, and every time above is already taken.
    for r in records:
        if r['type'] == 'file':
            fd, name = _parent_fd(root, r['path'].encode('utf-8'))
            try:
                f = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            finally:
                os.close(fd)
            try:
                r['sha256'], _ = digest_fd(f)
            finally:
                os.close(f)
            r['object'] = r['sha256']
    for r in records:
        if r['type'] == 'hardlink':
            r['sha256'] = next(x for x in records if x['path'] == r['target'])['sha256']
    return records, sparse, hidden


def parse(data):
    """Strict census-v1 checker. Returns (header, exclusions, files, end) or raises CensusError(reason)."""
    if not data.endswith(b'\n'):
        raise CensusError('truncated')
    lines = data[:-1].split(b'\n')
    objs = []
    for raw in lines:
        if len(raw) + 1 > 1048576:
            raise CensusError('line-budget')
        try:
            text = raw.decode('utf-8')
            pairs = json.loads(text, object_pairs_hook=lambda p: p)
        except (UnicodeDecodeError, ValueError):
            raise CensusError('syntax')
        if not isinstance(pairs, list):
            raise CensusError('syntax')
        keys = [k for k, _ in pairs]
        if len(set(keys)) != len(keys):
            raise CensusError('duplicate-key')
        obj = dict(pairs)
        if encode(obj) != raw + b'\n':
            raise CensusError('not-canonical')
        objs.append((keys, obj))
    if not objs or objs[0][1].get('record') != 'census' or objs[0][0] != HEADER_KEYS:
        raise CensusError('header')
    header = objs[0][1]
    if header['schema'] != 1 or not header['tool_version'] or not isinstance(header['root'], str):
        raise CensusError('header')
    if not isinstance(header['root_dev'], int) or header['root_dev'] < 0:
        raise CensusError('header')
    mask = header['answered']
    if not isinstance(mask, int) or mask < 0 or mask >= 1 << 20 or any(not mask >> b & 1 for b in REQUIRED_BITS):
        raise CensusError('header')
    if objs[-1][1].get('record') != 'end' or objs[-1][0] != END_KEYS:
        raise CensusError('truncated')
    end = objs[-1][1]
    exclusions, files = [], []
    phase = 1
    for keys, obj in objs[1:-1]:
        kind = obj.get('record')
        if kind == 'exclusion' and phase == 1:
            if keys != EXCLUSION_KEYS or obj['reason'] != 'explicit_owner_choice' or obj['explicit'] is not True:
                raise CensusError('exclusion')
            check_path(obj['path'])
            if exclusions and obj['path'].encode() <= exclusions[-1].encode():
                raise CensusError('order')
            exclusions.append(obj['path'])
        elif kind == 'file':
            phase = 2
            if keys != FILE_KEYS:
                raise CensusError('schema')
            files.append(obj)
        else:
            raise CensusError('order')
    by_path = {}
    last = None
    total = 0
    for f in files:
        p = f['path']
        check_path(p)
        b = p.encode()
        if last is not None and b <= last:
            raise CensusError('order')
        last = b
        if any(b == e.encode() or b.startswith(e.encode() + b'/') for e in exclusions):
            raise CensusError('excluded-path')
        if '/' in p:
            parent = by_path.get(p.rsplit('/', 1)[0])
            if parent is None or parent['type'] != 'dir':
                raise CensusError('parent')
        for k in ['mode', 'uid', 'gid', 'length', 'atime_sec', 'atime_nsec', 'mtime_sec', 'mtime_nsec', 'ctime_sec',
                  'ctime_nsec', 'birthtime_sec', 'birthtime_nsec', 'extent_count']:
            if not isinstance(f[k], int) or isinstance(f[k], bool):
                raise CensusError('schema')
        if not 0 <= f['mode'] <= 4095 or not 0 <= f['uid'] <= 4294967295 or not 0 <= f['gid'] <= 4294967295:
            raise CensusError('relation')
        if any(not 0 <= f[k] <= 999999999 for k in ['atime_nsec', 'mtime_nsec', 'ctime_nsec', 'birthtime_nsec']):
            raise CensusError('relation')
        if f['birthtime_present'] is False and (f['birthtime_sec'] or f['birthtime_nsec']):
            raise CensusError('relation')
        if f['user'] != '' or f['group'] != '' or f['sparse'] is not False or f['extent_count'] != 0:
            raise CensusError('relation')
        if f['length'] < 0:
            raise CensusError('relation')
        t = f['type']
        if t == 'file':
            if not is_digest(f['sha256']) or f['object'] != f['sha256'] or f['target'] != '':
                raise CensusError('relation')
            if f['link_group'] not in ('', p):
                raise CensusError('relation')
        elif t == 'dir':
            if f['length'] or f['sha256'] or f['object'] or f['link_group'] or f['target']:
                raise CensusError('relation')
        elif t == 'symlink':
            text = f['target'].encode()
            if f['length'] != len(text) or f['sha256'] != hashlib.sha256(text).hexdigest():
                raise CensusError('relation')
            if f['object'] != f['sha256'] or f['link_group'] or b'\x00' in text:
                raise CensusError('relation')
        elif t == 'hardlink':
            leader = by_path.get(f['target'])
            if leader is None or leader['type'] != 'file' or leader['link_group'] != f['target']:
                raise CensusError('relation')
            if f['link_group'] != f['target'] or f['object'] != '':
                raise CensusError('relation')
            for k in ['length', 'sha256', 'mode', 'uid', 'gid', 'user', 'group', 'atime_sec', 'atime_nsec',
                      'mtime_sec', 'mtime_nsec', 'ctime_sec', 'ctime_nsec', 'birthtime_present', 'birthtime_sec',
                      'birthtime_nsec']:
                if f[k] != leader[k]:
                    raise CensusError('relation')
        else:
            raise CensusError('relation')
        if not mask >> 13 & 1 and f['atime_nsec'] or not mask >> 15 & 1 and f['mtime_nsec']:
            raise CensusError('relation')
        by_path[p] = f
        total += f['length']
    if end['file_count'] != len(files) or end['logical_bytes'] != total:
        raise CensusError('end')
    regular = sum(1 for f in files if f['type'] == 'file')
    if not 0 <= end['sparse_candidates'] <= regular:
        raise CensusError('end')
    return header, exclusions, files, end


def is_digest(s):
    return isinstance(s, str) and len(s) == 64 and all(c in '0123456789abcdef' for c in s)


def check_path(p):
    if not isinstance(p, str) or not p:
        raise CensusError('path')
    b = p.encode('utf-8')
    if len(b) > 4096 or '\\' in p or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in p):
        raise CensusError('path')
    for part in p.split('/'):
        if part in ('', '.', '..') or len(part.encode()) > 255:
            raise CensusError('path')


def differences(records, files):
    """Field differences between the model and a parsed census, as short strings."""
    out = []
    want = {r['path']: r for r in records}
    got = {f['path']: f for f in files}
    for p in sorted(set(want) | set(got), key=lambda s: s.encode()):
        if p not in got:
            out.append('missing ' + repr(p))
        elif p not in want:
            out.append('unexpected ' + repr(p))
        else:
            for k in COMPARED:
                if want[p][k] != got[p][k]:
                    out.append('field ' + repr(p) + ' ' + k)
    if [f['path'] for f in files] != [r['path'] for r in records]:
        out.append('order')
    return out
