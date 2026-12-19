#!/usr/bin/env python3
"""Randomly rotates the OG/Twitter cover between og/cover-*.png files."""
import glob
import os
import random
import re
import sys

BASE = 'https://dadpayne.github.io/dadprint/og/'
FILES = ['index.html', 'charity.html']
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

covers = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ROOT, 'og', 'cover-*.png')))
if not covers:
    sys.exit('No og/cover-*.png files found')
urls = [BASE + c for c in covers]

paths = [os.path.join(ROOT, f) for f in FILES if os.path.exists(os.path.join(ROOT, f))]
if not paths:
    sys.exit('No HTML files found')

texts = {}
current = set()
for p in paths:
    with open(p, encoding='utf-8', newline='') as f:
        s = f.read()
    texts[p] = s
    m = re.search(r'<meta property="og:image" content="([^"]+)"', s)
    if m:
        current.add(m.group(1))

choices = [u for u in urls if u not in current] or urls
new = random.choice(choices)
print('New OG cover:', new)

changed = False
for p, s in texts.items():
    s2 = re.sub(r'(<meta property="og:image" content=")[^"]+(")',
                lambda m: m.group(1) + new + m.group(2), s)
    s2 = re.sub(r'(<meta name="twitter:image" content=")[^"]+(")',
                lambda m: m.group(1) + new + m.group(2), s2)
    if s2 != s:
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(s2)
        print('Updated', os.path.relpath(p, ROOT))
        changed = True

if not changed:
    print('No changes')
