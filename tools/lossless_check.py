#!/usr/bin/env python3
"""lossless.py PRE.disk POST.disk : songs that were lossless before and have only a lossy file (or none under that name) now. Dan 2026-12-23: "this should never happen. Lossless takes precedence"."""
import re, sys
LL = {'.flac', '.ape', '.wv', '.wav', '.aiff', '.aif', '.dsf'}
def rd(f):
    ll, lossy = {}, {}
    for l in open(f, errors='replace'):
        p = l.rstrip('\n').split('\t')
        if len(p) < 2 or '/.set_aside' in p[0]: continue
        m = re.match(r'(.*)(\.\w+)$', p[0])
        if not m: continue
        stem, ext, size = m[1], m[2].lower(), int(p[1])
        (ll if ext in LL else lossy)[stem] = size
    return ll, lossy
a, b = rd(sys.argv[1]), rd(sys.argv[2])
gone = [s for s in a[0] if s not in b[0]]
names = {}
for s in b[0]: names.setdefault((s.rsplit('/', 1)[-1], b[0][s]), s)
moved = [s for s in gone if (s.rsplit('/', 1)[-1], a[0][s]) in names]
bad = [s for s in gone if s not in set(moved) and s in b[1]]
other = [s for s in gone if s not in set(moved) and s not in b[1]]
print(f'lossless files {len(a[0])} -> {len(b[0])}, moved {len(moved)}, NOW LOSSY {len(bad)}, name gone (renamed or lost, look) {len(other)}')
for s in bad[:20]: print('  LOSSY', s[-130:])
for s in other[:20]: print('  GONE ', s[-130:])
sys.exit(1 if bad else 0)
