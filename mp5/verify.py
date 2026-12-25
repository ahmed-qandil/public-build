#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""فحص حزمة ar5 (واختياريًا الشجرة بعد التطبيق).

    python3 verify.py                      # فحص الحزمة لوحدها
    python3 verify.py /path/to/tree        # + فحص الشجرة بعد التطبيق
"""
import json, hashlib, os, re, sys, glob
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
WARN = []; FAIL = []
OK = 0

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

man = json.load(open(os.path.join(HERE, 'manifest.json'), encoding='utf-8'))

# 1. بصمات ملفات الحزمة
for e in man['files']:
    p = os.path.join(HERE, 'files', e['path'])
    if not os.path.exists(p):
        FAIL.append('ملف ناقص في الحزمة: ' + e['path']); continue
    if sha(p) != e['sha256_after']:
        FAIL.append('بصمة مختلفة: ' + e['path']); continue
    OK += 1

# 2. كل XML بيتقرأ
xmls = glob.glob(os.path.join(HERE, 'files', '**', '*.xml'), recursive=True)
for p in xmls:
    try:
        ET.parse(p)
    except Exception as ex:
        FAIL.append('XML تالف: %s (%s)' % (os.path.relpath(p, HERE), ex))

# 3. مفاتيح مكررة في strings.xml
for rel in ('app/src/main/res/values/strings.xml', 'app/src/main/res/values-ar/strings.xml'):
    txt = open(os.path.join(HERE, 'files', rel), encoding='utf-8').read()
    keys = re.findall(r'<string name="([^"]+)"', txt)
    dup = {k for k in keys if keys.count(k) > 1}
    if dup: FAIL.append('مفاتيح مكررة في %s: %s' % (rel, sorted(dup)))
    OK += 1

# 4. كل مرجع @string في التخطيطات/القوايم المعدّلة موجود
en = open(os.path.join(HERE, 'files/app/src/main/res/values/strings.xml'), encoding='utf-8').read()
en_keys = set(re.findall(r'<string name="([^"]+)"', en))
refs = set()
for e in man['files']:
    if e['action'] == 'modify' and ('/layout' in e['path'] or '/menu' in e['path']):
        txt = open(os.path.join(HERE, 'files', e['path']), encoding='utf-8').read()
        refs |= set(re.findall(r'@string/([A-Za-z0-9_]+)', txt))
new_keys = set()
for e in man['files']:
    if e['action'] == 'new':
        txt = open(os.path.join(HERE, 'files', e['path']), encoding='utf-8').read()
        new_keys |= set(re.findall(r'<string name="([^"]+)"', txt))
missing = refs - en_keys - new_keys
if missing:
    WARN.append('مراجع @string مش في ملفات الحزمة (لازم تكون موجودة في ملفات values التانية بالريبو): %d' % len(missing))
OK += 1

# 5. لو الشجرة موجودة: قارن الأصل والبصمات النهائية
if len(sys.argv) > 1:
    root = sys.argv[1]
    for e in man['files']:
        p = os.path.join(root, e['path'])
        if not os.path.exists(p):
            FAIL.append('ناقص في الشجرة: ' + e['path']); continue
        if sha(p) != e['sha256_after']:
            FAIL.append('الشجرة مختلفة عن الحزمة: ' + e['path']); continue
        OK += 1
    # 6. كل مفتاح في ملفات values-ar الجديدة موجود في مقابلها الإنجليزي
    for e in man['files']:
        if e['action'] != 'new': continue
        arp = os.path.join(root, e['path'])
        enp = os.path.join(root, e['path'].replace('/values-ar/', '/values/'))
        if not os.path.exists(enp):
            WARN.append('مفيش مقابل إنجليزي: ' + e['path']); continue
        ark = set(re.findall(r'<string name="([^"]+)"', open(arp, encoding='utf-8').read()))
        enk = set(re.findall(r'<string name="([^"]+)"', open(enp, encoding='utf-8').read()))
        extra = ark - enk
        if extra: FAIL.append('مفاتيح عربي مش في الإنجليزي (%s): %s' % (os.path.basename(arp), sorted(extra)))
        OK += 1

print('فحص: %d بند سليم | %d تحذير | %d فشل' % (OK, len(WARN), len(FAIL)))
for w in WARN: print('  ! ', w)
for f in FAIL: print('  ✗ ', f)
print('النتيجة:', 'PASS' if not FAIL else 'FAIL')
sys.exit(1 if FAIL else 0)
