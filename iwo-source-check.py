#!/usr/bin/env python3
"""Source checks for the Install with Options 0.9.2-ar3 tree."""
import sys, os, re, glob
root = sys.argv[1]
fails = []
def check(n, ok):
    print(('PASS  ' if ok else 'FAIL  ') + n)
    if not ok: fails.append(n)
def read(p): return open(os.path.join(root, p), encoding='utf-8').read()

g = read('app/build.gradle.kts')
check('versionName is 0.9.2-ar3', 'versionName = "0.9.2-ar3"' in g)
check('versionCode is above 28', int(re.search(r'versionCode = (\d+)', g).group(1)) > 28)
check('resources are limited to Arabic and English', 'localeFilters' in g and '"ar", "en"' in g)

xml = '\n'.join(open(p, encoding='utf-8', errors='replace').read()
                for p in glob.glob(os.path.join(root, 'app/src/main/res/**/*.xml'), recursive=True))
v = read('app/src/main/res/values/strings.xml'); va = read('app/src/main/res/values-ar/strings.xml')

check('the app ships its own custom_dialog layout', os.path.exists(os.path.join(root, 'app/src/main/res/layout/custom_dialog.xml')))
check('its button reads from a string resource', 'android:text="@string/ok"' in read('app/src/main/res/layout/custom_dialog.xml'))
check('no English " Ok " is written inside any layout', not re.search(r'android:text="\s*Ok\s*"', xml))
check('the ok string exists in both languages', 'name="ok"' in v and 'name="ok"' in va)

k = set(re.findall(r'<string name="([^"]+)"', v)); ka = set(re.findall(r'<string name="([^"]+)"', va))
nt = set(re.findall(r'<string name="([^"]+)"[^>]*translatable="false"', v))
missing = sorted(k - ka - nt)
print('      %d keys, %d not translatable, missing Arabic: %s' % (len(k), len(nt), missing or 'none'))
check('every translatable string has an Arabic one', not missing)
check('the locale list is Arabic and English only',
      {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(root, 'app/src/main/res/values*/strings.xml'))} == {'values', 'values-ar'})
print('\n%d failed' % len(fails))
sys.exit(1 if fails else 0)
