#!/usr/bin/env python3
"""Source checks for the Buge App Manager 14.106.173-ar1 tree."""
import sys, os, re, glob
import xml.etree.ElementTree as ET
root = sys.argv[1]
fails = []
def check(name, ok):
    print(('PASS  ' if ok else 'FAIL  ') + name)
    if not ok: fails.append(name)
def read(p): return open(os.path.join(root, p), encoding='utf-8').read()

g = read('app/build.gradle.kts')
check('versionName is 14.106.173-ar1', 'versionName = "14.106.173-ar1"' in g)
check('versionCode is above the published 277', int(re.search(r'versionCode = (\d+)', g).group(1)) > 277)
check('lint fails the build on an error', 'abortOnError = true' in g and 'checkReleaseBuilds = true' in g)

kt = [p for p in glob.glob(os.path.join(root, 'app/src/main/java/**/*.kt'), recursive=True)]
blob = '\n'.join(open(p, encoding='utf-8', errors='replace').read() for p in kt)
check('LogManager is gone', 'LogManager' not in blob)
check('no android.util.Log call left', not re.search(r'(?<![\w.])Log\.[dviwe]\(', blob))
check('no browser hand-off to the Shizuku site', 'shizuku.rikka.app' not in blob)
check('the app row checkbox is not its own focus target',
      'android:focusable="false"' in read('app/src/main/res/layout/item_app.xml'))
check('the settings switch is not its own focus target',
      'android:focusable="false"' in read('app/src/main/res/layout/item_setting_switch.xml'))

layouts = glob.glob(os.path.join(root, 'app/src/main/res/layout*/*.xml'))
bad = []
for p in layouts:
    try: ET.parse(p)
    except Exception as e: bad.append('%s: %s' % (p, e))
check('XML parse: %d layout files' % len(layouts), not bad)
for b in bad[:5]: print('   ', b)

literal = re.compile(r'android:(text|hint)="(?![@?])[^"]*[A-Za-z]{2,}')
left = []
for p in layouts:
    for i, line in enumerate(open(p, encoding='utf-8'), 1):
        if literal.search(line): left.append('%s:%d' % (os.path.basename(p), i))
check('no English text written inside layouts', not left)
if left: print('   left:', ', '.join(left[:8]))

v = read('app/src/main/res/values/strings.xml'); va = read('app/src/main/res/values-ar/strings.xml')
keys = set(re.findall(r'<string name="([^"]+)"', v))
keys_ar = set(re.findall(r'<string name="([^"]+)"', va))
check('every default string has an Arabic one (%d keys)' % len(keys), not (keys - keys_ar))
dirs = {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(root, 'app/src/main/res/values*/strings.xml'))}
check('UI translations are values + values-ar only (%s)' % ', '.join(sorted(dirs)), dirs == {'values', 'values-ar'})

imgs = 0; unmarked = []
for p in layouts:
    try: t = ET.parse(p).getroot()
    except Exception: continue
    A = '{http://schemas.android.com/apk/res/android}'
    for el in t.iter():
        if el.tag.split('}')[-1] not in ('ImageView', 'AppCompatImageView', 'ShapeableImageView'): continue
        imgs += 1
        if el.get(A+'contentDescription') is None and el.get(A+'importantForAccessibility') != 'no':
            unmarked.append('%s#%s' % (os.path.basename(p), (el.get(A+'id') or '?')))
check('%d images, each named or marked decorative' % imgs, not unmarked)
if unmarked: print('   unmarked:', ', '.join(unmarked[:8]))

print('\n%d failed' % len(fails))
if fails:
    print('SOURCE CHECK FAILED'); sys.exit(1)
print('SOURCE CHECK PASSED')
