"""Refresh the gallery: pull new posts from the source gallery, make small
preview clips and poster frames for any video that lacks them, and rebuild
index.html. Runs in GitHub Actions every 6 hours (see .github/workflows)."""
import concurrent.futures as cf
import json
import os
import subprocess
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = 'https://gpt6-3-library.vercel.app/data.json'
VBASE = 'https://video.twimg.com/'
ITEMS = os.path.join(ROOT, 'data', 'items.json')
OVERRIDES = os.path.join(ROOT, 'data', 'overrides.json')
PDIR = os.path.join(ROOT, 'media', 'p')
TDIR = os.path.join(ROOT, 'media', 't')
CLIP = 8.0


def load(path, default):
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    return default


def fetch_source():
    req = urllib.request.Request(SOURCE, headers={'User-Agent': 'astra-gallery-updater'})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
    if not isinstance(d, dict) or not isinstance(d.get('items'), list):
        raise ValueError('unexpected data shape')
    for it in d['items']:
        for key in ('id', 'h', 'src', 'du', 'v'):
            if key not in it:
                raise ValueError('item without ' + key)
    return d


def merge(data, src):
    have = {it['id']: it for it in data['items']}
    order = []
    added = 0
    for it in src['items']:
        if it['id'] not in have:
            added += 1
            have[it['id']] = {}
        have[it['id']].update(it)
        order.append(it['id'])
    seen = set(order)
    order += [it['id'] for it in data['items'] if it['id'] not in seen]
    meta = dict(data.get('meta') or {})
    if src.get('meta', {}).get('updated'):
        meta['updated'] = src['meta']['updated']
    items = [have[i] for i in order]
    meta['count'] = len(items)
    print('source items:', len(src['items']), 'new:', added, 'total:', len(items))
    return {'meta': meta, 'items': items}


def key_of(it):
    if it.get('k'):
        return str(it['k'])
    parts = it['src'].split('/')
    return parts[4] if len(parts) > 4 else None


def start_of(it):
    du = float(it.get('du') or 0)
    vc = it.get('vc') or []
    s = float(vc[1]) if len(vc) > 1 and vc[1] is not None else 0.0
    if du and s + 1 > du:
        s = max(0.0, du - CLIP)
    return s


def make_preview(k, url, start):
    out = os.path.join(PDIR, k + '.mp4')
    jpg = os.path.join(TDIR, k + '.jpg')
    tmp = out + '.tmp.mp4'
    try:
        if not os.path.exists(out):
            # try the chosen window first, then the start of the video
            for s in ([start, 0.0] if start > 0 else [0.0]):
                r = subprocess.run(
                    ['ffmpeg', '-nostdin', '-loglevel', 'error', '-y', '-ss', str(s), '-t', str(CLIP),
                     '-i', url, '-an', '-vf', "scale='min(480,iw)':-2,fps=30", '-c:v', 'libx264',
                     '-preset', 'veryfast', '-crf', '30', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', tmp],
                    timeout=180)
                if r.returncode == 0 and os.path.exists(tmp) and os.path.getsize(tmp) >= 1500:
                    break
            else:
                raise RuntimeError('clip too small')
            os.replace(tmp, out)
        if not os.path.exists(jpg):
            subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-y', '-i', out,
                            '-frames:v', '1', '-q:v', '5', jpg], check=True, timeout=60)
        return k, True
    except Exception as e:  # leave it for the next run
        for p in (tmp,):
            if os.path.exists(p):
                os.remove(p)
        print('preview failed', k, e, file=sys.stderr)
        return k, False


def previews(items):
    os.makedirs(PDIR, exist_ok=True)
    os.makedirs(TDIR, exist_ok=True)
    todo = {}
    for it in items:
        k = key_of(it)
        if not k or not it.get('src'):
            continue
        if os.path.exists(os.path.join(PDIR, k + '.mp4')) and os.path.exists(os.path.join(TDIR, k + '.jpg')):
            continue
        todo.setdefault(k, (it['src'], start_of(it)))
    print('previews to make:', len(todo))
    ok = 0
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for _, good in ex.map(lambda kv: make_preview(kv[0], *kv[1]), todo.items()):
            ok += good
    print('previews made:', ok, 'failed:', len(todo) - ok)


def build(data, overrides):
    out = []
    for it in data['items']:
        it = dict(it)
        it.update(overrides.get(it['id'], {}))
        src = it.get('src', '')
        if not src.startswith(VBASE):
            continue
        k = key_of(it)
        row = {f: it[f] for f in ('id', 'h', 'n', 'd', 'c', 's', 'ti', 'de', 'pr', 'ps', 'du', 'v', 'l', 'tools')
               if f in it}
        row['tg'] = it.get('tg') or []
        row.setdefault('pr', '')
        row.setdefault('ps', 'none')
        row['u'] = src[len(VBASE):]
        row['p'] = start_of(it)
        if k and os.path.exists(os.path.join(PDIR, k + '.mp4')) and os.path.exists(os.path.join(TDIR, k + '.jpg')):
            row['pk'] = k
        out.append(row)
    meta = dict(data['meta'])
    meta['count'] = len(out)
    blob = json.dumps({'meta': meta, 'items': out}, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    with open(os.path.join(ROOT, 'template.html'), encoding='utf-8') as f:
        tpl = f.read()
    if tpl.count('/*__DATA__*/null') != 1:
        raise ValueError('template marker missing')
    with open(os.path.join(ROOT, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(tpl.replace('/*__DATA__*/null', blob))
    print('built index.html with', len(out), 'items,', sum('pk' in r for r in out), 'with previews')


def main():
    data = load(ITEMS, {'meta': {}, 'items': []})
    overrides = load(OVERRIDES, {})
    failed = False
    if '--offline' not in sys.argv:
        try:
            data = merge(data, fetch_source())
            with open(ITEMS, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=0)
        except Exception as e:
            print('could not read the source gallery, keeping current data:', e, file=sys.stderr)
            failed = True
        previews(data['items'])
    build(data, overrides)
    if failed:
        sys.exit(1)


if __name__ == '__main__':
    main()
