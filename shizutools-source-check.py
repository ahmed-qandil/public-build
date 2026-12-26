#!/usr/bin/env python3
"""Source checks for the ShizuTools 1.4.6-ar5 tree."""
import sys, os, re, glob
root = sys.argv[1]
fails = []
def check(n, ok):
    print(('PASS  ' if ok else 'FAIL  ') + n)
    if not ok: fails.append(n)
def read(p): return open(os.path.join(root, p), encoding='utf-8').read()

g = read('app/build.gradle')
check('versionName is 1.4.6-ar5', 'versionName "1.4.6-ar5"' in g)
check('versionCode is above 5', int(re.search(r'versionCode (\d+)', g).group(1)) > 5)
check('resources are limited to Arabic and English', 'resourceConfigurations' in g and '"ar", "en"' in g)

xml = '\n'.join(open(p, encoding='utf-8', errors='replace').read()
                for p in glob.glob(os.path.join(root, 'app/src/main/res/**/*.xml'), recursive=True))
v = read('app/src/main/res/values/strings.xml'); va = read('app/src/main/res/values-ar/strings.xml')
names = set(re.findall(r'<string name="([^"]+)"', v))

check('the app ships its own custom_dialog layout', os.path.exists(os.path.join(root, 'app/src/main/res/layout/custom_dialog.xml')))
check('the custom_dialog button reads from a string resource',
      'android:text="@string/ok"' in read('app/src/main/res/layout/custom_dialog.xml'))
check('no English " Ok " is written inside any layout', not re.search(r'android:text="\s*Ok\s*"', xml))
check('the two cards are out of the accessibility focus',
      read('app/src/main/res/layout/activity_pip_starter.xml').count('importantForAccessibility="no"') >= 1
      and read('app/src/main/res/layout/activity_sound_master.xml').count('importantForAccessibility="no"') >= 1)
check('the ten dead strings are gone',
      not ({'_100','command_getevent','first_fragment_label','next','percentage_sign','previous',
            'second_fragment_label','shizuku','shizuku_error','trial_item_detected_generating_patch'} & names))
check('the Arabic string exists for the dialog button', 'name="ok"' in va)
check('the locale list is Arabic and English only',
      {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(root, 'app/src/main/res/values*/strings.xml'))} == {'values', 'values-ar'})

k = set(re.findall(r'<string name="([^"]+)"', v)); ka = set(re.findall(r'<string name="([^"]+)"', va))
nt = set(re.findall(r'<string name="([^"]+)"[^>]*translatable="false"', v))
missing = sorted(k - ka - nt)
print('      %d keys, %d not translatable, missing Arabic: %s' % (len(k), len(nt), missing or 'none'))
check('every translatable string has an Arabic one', not missing)
print('\n%d failed' % len(fails))
sys.exit(1 if fails else 0)
