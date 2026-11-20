# cue-picture-count: read-only count of the picture files in qBittorrent's torrents (GET only), plus Lidarr's
# metadata writers and extra-file import. Written 2026-10-31 for Dan's "no pictures" (windows/progress.md).
# Runs inside the cue_pipeline container (its config holds the addresses and credentials; nothing secret here):
#   scp tools/cue-picture-count.py park:/tmp/c.py && ssh park 'docker exec -i cue_pipeline python3 - < /tmp/c.py; rm -f /tmp/c.py'
# Prints: totals (torrents with pictures, picture files, selected, still to download) and the torrents with pictures
# still to download (category | state | % | added | pictures | selected | pending | MB pending | name).
import sys, os, time
sys.path.insert(0, '/app')
from pathlib import Path
import logging; logging.disable(logging.CRITICAL)
import main, qbittorrent_client, requests
cfg = main.apply_env_overrides(main.load_config(Path('/config/config.yaml')))
q = cfg.get('qbittorrent', {})
qbt = qbittorrent_client.QbtClient(q.get('base_url', ''), q.get('username', ''), q.get('password', ''))
qbt.login()
IMG = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.tif', '.tiff', '.webp'}
r = qbt.s.get(qbt.base + '/api/v2/app/version', timeout=30); print('qbt version', r.text)
p = qbt.s.get(qbt.base + '/api/v2/app/preferences', timeout=30).json()
print('qbt excluded_file_names_enabled', p.get('excluded_file_names_enabled'), '| excluded_file_names', repr(p.get('excluded_file_names')))
ts = qbt.torrents()
from collections import Counter
print('torrents', len(ts), dict(Counter(t.get('category') or '(none)' for t in ts)))
rows = []
tot = Counter()
for t in ts:
    fs = qbt.files(t['hash'])
    img = [f for f in fs if os.path.splitext(f.get('name', ''))[1].lower() in IMG]
    if not img:
        continue
    sel = [f for f in img if (f.get('priority') or 0) > 0]
    pend = [f for f in sel if (f.get('progress') or 0) < 1]
    tot['torrents_with_images'] += 1
    tot['image_files'] += len(img); tot['selected'] += len(sel); tot['pending'] += len(pend)
    if pend:
        rows.append((t.get('category') or '(none)', t.get('state'), round((t.get('progress') or 0) * 100, 1),
                     time.strftime('%m-%d %H:%M', time.localtime(t.get('added_on') or 0)),
                     len(img), len(sel), len(pend), round(sum(f.get('size', 0) for f in pend) / 1e6, 1),
                     (t.get('name') or '')[:70]))
print('image totals', dict(tot))
print('torrents with selected images still to download:', len(rows))
for row in sorted(rows, key=lambda x: x[3], reverse=True)[:40]:
    print(' | '.join(str(x) for x in row))
lc = cfg.get('lidarr', {})
base = lc.get('base_url') or lc.get('url'); key = lc.get('api_key')
H = {'X-Api-Key': key}
for m in requests.get(base + '/api/v1/metadata', headers=H, timeout=30).json():
    print('lidarr metadata', m.get('name'), 'enable=', m.get('enable'), [(f['name'], f.get('value')) for f in m.get('fields', [])])
mm = requests.get(base + '/api/v1/config/mediamanagement', headers=H, timeout=30).json()
print('lidarr mediamanagement', {k: mm.get(k) for k in ('importExtraFiles', 'extraFileExtensions')})
