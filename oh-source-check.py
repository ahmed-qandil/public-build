#!/usr/bin/env python3
"""Source checks for the OpenHub 3.19.0-ar6 tree."""
import sys, os, re, glob
import xml.etree.ElementTree as ET
root = sys.argv[1]
fails = []
def check(n, ok):
    print(('PASS  ' if ok else 'FAIL  ') + n)
    if not ok: fails.append(n)
def read(p): return open(os.path.join(root, p), encoding='utf-8').read()

g = read('gradle.properties')
check('versionName is 3.19.0-ar6', 'VERSION_NAME = 3.19.0-ar6' in g)
check('versionCode is above 324', int(re.search(r'VERSION_CODE = (\d+)', g).group(1)) > 324)
b = read('app/build.gradle')
check('lint fails the build on an error', 'abortOnError = true' in b and 'checkReleaseBuilds = true' in b)

vals = glob.glob(os.path.join(root, 'app/src/main/res/values*/strings*.xml'))
blob = '\n'.join(open(p, encoding='utf-8', errors='replace').read() for p in vals)
check('settings_delete_scope_help is gone', 'settings_delete_scope_help' not in blob)
check('settings_delete_needs_scope is gone', 'settings_delete_needs_scope' not in blob)
code = '\n'.join(open(p, encoding='utf-8', errors='replace').read()
                 for p in glob.glob(os.path.join(root, 'app/src/main/java/**/*.java'), recursive=True))
check('explainDeleteScope is gone', 'explainDeleteScope' not in code)
check('ToastAbleImageButton names itself', 'setContentDescription(toastText)' in read('app/src/main/java/com/thirtydegreesray/openhub/ui/widget/ToastAbleImageButton.java'))
v = read('app/src/main/res/layout/fragment_viewer.xml')
check('the viewer problem container is not a focus stop',
      'android:focusable="false"' in v and 'android:importantForAccessibility="no"' in v)

layouts = glob.glob(os.path.join(root, 'app/src/main/res/layout*/*.xml'))
bad = []
for p in layouts:
    try: ET.parse(p)
    except Exception as e: bad.append('%s: %s' % (p, e))
check('XML parse: %d layout files' % len(layouts), not bad)
for x in bad[:4]: print('   ', x)

# Design-time sample text in adapter item layouts: the adapter replaces every one of
# these at bind time, and the approved change list says to leave them alone.
PLACEHOLDER = {'OpenHub', 'OpenHub description', 'An android client for GitHub.',
               'CommitFilesFragment.java', 'Rays yu', 'ThirtyDegreesRay', 'owner',
               '3 hours ago'}
lit = re.compile(r'android:(text|hint)="(?![@?])([^"]*[A-Za-z]{2,})"')
left = []
for p in layouts:
    for i, l in enumerate(open(p, encoding='utf-8'), 1):
        m = lit.search(l)
        if m and m.group(2) not in PLACEHOLDER:
            left.append('%s:%d %s' % (os.path.basename(p), i, m.group(2)[:40]))
check('no English UI copy written inside layouts (%d design-time placeholders allowed)' % len(PLACEHOLDER), not left)
if left: print('   left:', ', '.join(left[:8]))

dirs = {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(root, 'app/src/main/res/values*/strings*.xml'))}
check('UI translations are values + values-ar only (%s)' % ', '.join(sorted(dirs)), dirs == {'values', 'values-ar'})

allow = set()
ap = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ar-gate-widgets-allow.txt')
if os.path.exists(ap):
    for line in open(ap, encoding='utf-8'):
        if line.strip() and not line.lstrip().startswith('#'):
            allow.add(line.split('#')[0].strip())
A = '{http://schemas.android.com/apk/res/android}'
LIB = re.compile(r'^(android\.|androidx\.|com\.google\.|com\.android\.|org\.vlc\.|io\.github\.|org\.videolan\.)', re.I)
unnamed = []
for p in layouts:
    try: t = ET.parse(p).getroot()
    except Exception: continue
    for el in t.iter():
        tag = el.tag.split('}')[-1]
        if '.' not in tag or LIB.match(tag): continue
        simple = tag.split('.')[-1]
        if simple in allow: continue
        if el.get(A+'contentDescription') is None and el.get(A+'text') is None and el.get(A+'importantForAccessibility') != 'no':
            unnamed.append('%s#%s' % (os.path.basename(p), (el.get(A+'id') or simple)))
check('every custom widget is named, decorative or allow-listed', not unnamed)
if unnamed: print('   unnamed:', ', '.join(unnamed[:8]))

print('\n%d failed' % len(fails))
if fails:
    print('SOURCE CHECK FAILED'); sys.exit(1)
print('SOURCE CHECK PASSED')
