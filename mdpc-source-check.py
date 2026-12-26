#!/usr/bin/env python3
"""Source checks for the MDPC 7.3.0-ar4 tree (Compose app)."""
import sys, os, re, glob
import xml.etree.ElementTree as ET
root = sys.argv[1]
fails = []
def check(n, ok):
    print(('PASS  ' if ok else 'FAIL  ') + n)
    if not ok: fails.append(n)
def read(p): return open(os.path.join(root, p), encoding='utf-8').read()

g = read('app/build.gradle.kts')
check('versionName is 7.3.0-ar4', 'versionName = "7.3.0-ar4"' in g)
check('versionCode is above 4302', int(re.search(r'versionCode = (\d+)', g).group(1)) > 4302)

main = read('app/src/main/java/dev/mr2/dpc/MainActivity.kt')
check('no POST_NOTIFICATIONS request on launch', 'POST_NOTIFICATIONS' not in main)
code = '\n'.join(open(p, encoding='utf-8', errors='replace').read()
                 for p in glob.glob(os.path.join(root, 'app/src/main/java/**/*.kt'), recursive=True))
check('the Key Pairs screen is gone from the source', 'KeyPairs' not in code)
v = read('app/src/main/res/values/strings.xml'); va = read('app/src/main/res/values-ar/strings.xml')
check('the key-pairs strings are gone', 'key_pairs' not in v and 'key_pairs' not in va)
check('the notification hash line is a resource', 'bugreport_shared_hash' in v and 'bugreport_shared_hash' in va)
check('the notification hash has Arabic', re.search(r'bugreport_shared_hash">[^<]*[\u0600-\u06FF]', va) is not None)
check('the bug-report row is still there (device-owner feature)', 'bug_report' in v)

keys = set(re.findall(r'<string name="([^"]+)"', v)); keys_ar = set(re.findall(r'<string name="([^"]+)"', va))
# Technical names that stay identical in Arabic (app name, protocol acronyms, OS ids).
KEEP_AS_IS = {'app_name', 'place_holder', 'api', 'dhizuku', 'shizuku', 'wifi', 'wifi_security_psk',
              'wifi_mode_dhcp', 'http', 'uid', 'vpn', 'nfc', 'user_id'}
missing = sorted(keys - keys_ar)
new_missing = [k for k in missing if k not in KEEP_AS_IS]
print('      not translated, kept as-is on purpose: %s' % ', '.join(missing) if missing else '      all keys translated')
check('every other string has an Arabic one (%d keys)' % len(keys), not new_missing)
dirs = {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(root, 'app/src/main/res/values*/strings.xml'))}
check('UI translations are values + values-ar only (%s)' % ', '.join(sorted(dirs)), dirs == {'values', 'values-ar'})

layouts = glob.glob(os.path.join(root, 'app/src/main/res/layout*/*.xml'))
bad = []
for p in layouts:
    try: ET.parse(p)
    except Exception as e: bad.append('%s: %s' % (p, e))
check('XML parse: %d layout files' % len(layouts), not bad)
lit = re.compile(r'android:(text|hint)="(?![@?])[^"]*[A-Za-z]{2,}')
left = ['%s:%d' % (os.path.basename(p), i) for p in layouts
        for i, l in enumerate(open(p, encoding='utf-8'), 1) if lit.search(l)]
check('no English text written inside layouts', not left)
print('NOTE: this app is Jetpack Compose. Its screens are Kotlin composables, not XML layouts,')
print('      so the shared gate cannot see or label-check them; the checks above cover the XML')
print('      resources and the source only.')

print('\n%d failed' % len(fails))
if fails:
    print('SOURCE CHECK FAILED'); sys.exit(1)
print('SOURCE CHECK PASSED')
