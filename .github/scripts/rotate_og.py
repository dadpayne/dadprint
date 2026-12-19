#!/usr/bin/env python3
"""Pick a random product photo that is visible on the site (from products.json)
and render a 1200x630 OG/Twitter cover from og/template.html.

Updates og:image / twitter:image / og:image:type in index.html and charity.html
to point at the generated cover in og/.
"""
import argparse
import hashlib
import html
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BASE_URL = 'https://dadpayne.github.io/dadprint/og/'
HTML_FILES = ['index.html', 'charity.html']
WIDTH, HEIGHT = 1200, 630
DEFAULT_ROOT = Path(__file__).resolve().parents[2]
IMAGE_EXT = ('.jpg', '.jpeg', '.png', '.webp')

try:
    from PIL import Image
except Exception:
    Image = None


def find_browser():
    env = os.environ.get('OG_BROWSER')
    if env and Path(env).exists():
        return env
    for name in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'chrome', 'msedge', 'microsoft-edge'):
        p = shutil.which(name)
        if p:
            return p
    candidates = [
        r'C:\Program Files\Google\Chrome\Application\chrome.exe',
        r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
        r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
        r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
        '/usr/bin/google-chrome',
        '/usr/bin/google-chrome-stable',
        '/usr/bin/chromium',
        '/usr/bin/chromium-browser',
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    raise SystemExit('No Chrome/Chromium/Edge browser found; set OG_BROWSER')


def file_hash(path, rel):
    h = hashlib.sha256()
    h.update(rel.encode('utf-8'))
    h.update(b'\0')
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()[:8]


def load_visible_photos(root):
    """Only primary photos of products from products.json (what cards show on the site)."""
    path = root / 'products.json'
    if not path.is_file():
        raise SystemExit('products.json not found in %s' % root)
    try:
        with open(path, encoding='utf-8-sig') as f:
            data = json.load(f)
    except Exception as e:
        raise SystemExit('Cannot parse products.json: %s' % e)
    if not isinstance(data, list):
        raise SystemExit('products.json must contain a JSON array')

    photos, seen = [], set()
    for p in data:
        if not isinstance(p, dict):
            continue
        # The site hides archived products: PRODUCTS = data.filter(p => !p.archived)
        if p.get('archived'):
            continue
        imgs = [x.strip() for x in (p.get('images') or []) if isinstance(x, str) and x.strip()]
        primary = imgs[0] if imgs else p.get('img')
        if not isinstance(primary, str) or not primary.strip():
            continue
        rel = primary.strip().replace('\\', '/').lstrip('/')
        if rel in seen:
            continue
        if rel.startswith('photos/thumbs/') or not rel.lower().endswith(IMAGE_EXT):
            continue
        if any(part == '..' for part in rel.split('/')):
            continue
        full = root / rel
        if not full.is_file():
            print('Skip missing image:', rel, file=sys.stderr)
            continue
        seen.add(rel)
        photos.append({
            'id': p.get('id'),
            'name': str(p.get('name') or '').strip(),
            'cat': str(p.get('cat') or '').strip(),
            'rel': rel,
            'path': full,
            'photohash': file_hash(full, rel),
        })
    if not photos:
        raise SystemExit('No visible product photos found in products.json')
    return photos


def current_cover_info(html_text):
    m = re.search(r'<meta property="og:image" content="([^"]+)"', html_text)
    url = m.group(1) if m else ''
    base = url.rsplit('/', 1)[-1].split('?', 1)[0]
    h = re.match(r'cover-([0-9a-f]{8})-', base)
    return url, (h.group(1) if h else None)


def pick_photo(photos, current_hash, forced_rel):
    if forced_rel:
        rel = forced_rel.replace('\\', '/').lstrip('/')
        for p in photos:
            if p['rel'] == rel:
                return p
        raise SystemExit('Photo %r is not a visible primary product photo' % rel)
    choices = [p for p in photos if p['photohash'] != current_hash] or photos
    return random.choice(choices)


def render_cover(root, browser, photo, badge, template, out_tmp):
    logo_uri = (root / 'logo.png').resolve().as_uri()
    photo_uri = photo['path'].resolve().as_uri()
    doc = (template
           .replace('{{LOGO}}', html.escape(logo_uri, quote=True))
           .replace('{{PHOTO}}', html.escape(photo_uri, quote=True))
           .replace('{{BADGE}}', html.escape(badge, quote=True)))
    with tempfile.TemporaryDirectory(prefix='og-render-') as tmp:
        tmp = Path(tmp)
        page = tmp / 'cover.html'
        page.write_text(doc, encoding='utf-8')
        png = tmp / 'shot.png'
        profile = tmp / 'profile'
        args = [
            browser,
            '--headless=new',
            '--disable-gpu',
            '--hide-scrollbars',
            '--no-first-run',
            '--no-default-browser-check',
            '--force-device-scale-factor=1',
            '--window-size=%d,%d' % (WIDTH, HEIGHT),
            '--virtual-time-budget=3000',
            '--user-data-dir=' + str(profile),
            '--screenshot=' + str(png),
        ]
        if sys.platform.startswith('linux'):
            args += ['--no-sandbox', '--disable-dev-shm-usage']
        args.append(page.resolve().as_uri())
        res = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
        if not png.is_file() or png.stat().st_size == 0:
            err = (res.stderr or b'').decode('utf-8', 'replace')[-1200:]
            raise SystemExit('Browser did not produce a screenshot (exit %s):\n%s' % (res.returncode, err))
        if Image is not None:
            with Image.open(png) as im:
                if im.size != (WIDTH, HEIGHT):
                    raise SystemExit('Unexpected screenshot size: %r' % (im.size,))
                im.convert('RGB').save(out_tmp, 'JPEG', quality=88, optimize=True, progressive=True)
        else:
            shutil.copyfile(png, out_tmp)
    if not out_tmp.is_file() or out_tmp.stat().st_size == 0:
        raise SystemExit('Cover file was not created: %s' % out_tmp)


COVER_RE = re.compile(r'^cover-[A-Za-z0-9._-]+\.(?:png|jpe?g|webp)$', re.I)


def prune_covers(og_dir, keep):
    """Delete obsolete covers (legacy cover-N.png and older generated ones), keep the new/previous."""
    removed = []
    for p in sorted(og_dir.iterdir()):
        if p.is_file() and COVER_RE.match(p.name) and p.name not in keep:
            p.unlink()
            removed.append(p.name)
    return removed


def replace_meta(text, attr, name, value):
    pat = r'(<meta ' + attr + r'="' + re.escape(name) + r'" content=")[^"]*(")'
    return re.subn(pat, lambda m: m.group(1) + value + m.group(2), text)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', help='Site root (default: repository root)')
    ap.add_argument('--photo', help='Force a primary photo path, e.g. p07.jpg (for testing)')
    args = ap.parse_args()

    root = Path(args.root).resolve() if args.root else DEFAULT_ROOT
    og_dir = root / 'og'
    template_path = og_dir / 'template.html'
    if not template_path.is_file():
        raise SystemExit('Template not found: %s' % template_path)
    template = template_path.read_text(encoding='utf-8')

    photos = load_visible_photos(root)

    # Current cover URL/hash from index.html (fallback to charity.html)
    current_url, current_hash = '', None
    for name in HTML_FILES:
        p = root / name
        if p.is_file():
            with open(p, encoding='utf-8', newline='') as f:
                current_url, current_hash = current_cover_info(f.read())
            if current_url:
                break

    photo = pick_photo(photos, current_hash, args.photo)
    badge = ' · '.join(x for x in (photo['cat'], photo['name']) if x) or 'Каталог фигурок'

    ext, mime = ('jpg', 'image/jpeg') if Image is not None else ('png', 'image/png')
    key_src = '\0'.join([template, badge, photo['photohash'], ext])
    taghash = hashlib.sha256(key_src.encode('utf-8')).hexdigest()[:6]
    filename = 'cover-%s-%s.%s' % (photo['photohash'], taghash, ext)
    out_path = og_dir / filename
    new_url = BASE_URL + filename

    browser = find_browser()
    tmp_out = out_path.with_name(out_path.name + '.tmp')
    try:
        render_cover(root, browser, photo, badge, template, tmp_out)
        os.replace(tmp_out, out_path)
    finally:
        if tmp_out.exists():
            tmp_out.unlink()

    # Keep the fresh cover plus the previous one (cached previews), drop old/legacy files
    keep = {filename}
    old_name = current_url.rsplit('/', 1)[-1].split('?', 1)[0] if current_url else ''
    if old_name:
        keep.add(old_name)
    removed = prune_covers(og_dir, keep)

    updated = []
    for name in HTML_FILES:
        p = root / name
        if not p.is_file():
            continue
        with open(p, encoding='utf-8', newline='') as f:
            s = f.read()
        s2, n1 = replace_meta(s, 'property', 'og:image', new_url)
        s2, n2 = replace_meta(s2, 'name', 'twitter:image', new_url)
        s2, n3 = replace_meta(s2, 'property', 'og:image:type', mime)
        if n3 == 0:
            s2 = re.sub(r'(<meta property="og:image" content="[^"]*">)',
                        lambda m: m.group(1) + '\n<meta property="og:image:type" content="' + mime + '">',
                        s2, count=1)
        if s2 != s:
            with open(p, 'w', encoding='utf-8', newline='') as f:
                f.write(s2)
            updated.append(name + ' (og+tw %d/%d)' % (n1, n2))

    print('Visible product photos:', len(photos))
    print('Picked:', photo['name'] or '(no name)', '|', photo['rel'], '|', badge)
    print('Cover:', out_path.relative_to(root).as_posix(), '(%d bytes)' % out_path.stat().st_size)
    print('URL:', new_url)
    print('Removed old covers:', ', '.join(removed) if removed else 'none')
    print('Updated:', ', '.join(updated) if updated else 'nothing')


if __name__ == '__main__':
    main()
