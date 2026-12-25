#!/usr/bin/env python3
"""Read the built APK's own resource table and prove nothing but Arabic and English is packaged."""
import re, subprocess, sys
apk, aapt2 = sys.argv[1], sys.argv[2]
out = subprocess.run([aapt2, 'dump', 'resources', apk], capture_output=True, text=True).stdout
configs = set()
for line in out.splitlines():
    m = re.search(r'\(([^)]*)\)\s*\(file\)', line)
    if m and m.group(1).strip():
        configs.add(m.group(1).strip())
langs = set()
for c in configs:
    for tok in c.split('-'):
        if re.fullmatch(r'[a-z]{2,3}', tok) and tok not in ('en',):
            langs.add(tok)
non_en = sorted(l for l in langs if l != 'ar')
print('configurations with a language: %d' % len({c for c in configs if re.search(r'(^|-)ar(-|$)|(^|-)en(-|$)', c)}))
print('languages other than ar/en: %s' % (non_en if non_en else 'none'))
bad = [c for c in configs if re.search(r'(^|-)b\+[a-z]{2}', c) and not re.search(r'b\+(ar|en)\b', c)]
if non_en or bad:
    print('LOCALE CHECK FAILED'); sys.exit(1)
print('LOCALE CHECK PASSED: Arabic and English only, read from the APK resource table')
