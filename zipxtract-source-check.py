#!/usr/bin/env python3
"""Source checks for the ZipXtract 7.2-ar3 tree."""
import sys, os, re, glob
root = sys.argv[1]
fails = []
def check(n, ok):
    print(('PASS  ' if ok else 'FAIL  ') + n)
    if not ok: fails.append(n)
def read(p): return open(os.path.join(root, p), encoding='utf-8').read()

g = read('app/build.gradle')
check('versionName is 7.2-ar3', 'versionName "7.2-ar3"' in g)
check('versionCode is above 32', int(re.search(r'versionCode (\d+)', g).group(1)) > 32)

xml = '\n'.join(open(p, encoding='utf-8', errors='replace').read()
                for p in glob.glob(os.path.join(root, 'app/src/main/res/**/*.xml'), recursive=True))
code = '\n'.join(open(p, encoding='utf-8', errors='replace').read()
                 for p in glob.glob(os.path.join(root, 'app/src/**/*.kt'), recursive=True))
v = read('app/src/main/res/values/strings.xml'); va = read('app/src/main/res/values-ar/strings.xml')
names = set(re.findall(r'<string name="([^"]+)"', v))

check('the tar formats are string resources now',
      all(('name="%s"' % k) in v for k in ('tar_format_gz', 'tar_format_lzma', 'tar_format_xz', 'tar_format_zst')))
check('no tar format is written inside the layout',
      not re.search(r'android:text="tar\.(gz|lzma|xz|zst)"', xml))
check('the four shimmer skeletons are marked not-read',
      len(re.findall(r'ShimmerFrameLayout\n\s+android:importantForAccessibility="no"', xml)) == 4)
check('the three create cards are named',
      all(('contentDescription="@string/%s"' % k) in xml for k in ('create_zip', 'create_7z', 'create_tar')))
check('the update-mode card and the storage card are named',
      'contentDescription="@string/update_mode"' in xml and 'cardView.contentDescription = title' in code)
check('every advanced-settings toggle is named',
      xml.count('contentDescription="@string/advanced_settings"') >= 2)
check('the file row and the storage card are marked in the layout',
      'importantForAccessibility="no"' in read('app/src/main/res/layout/list_item_file.xml')
      and 'contentDescription="@string/storage_location"' in read('app/src/main/res/layout/item_storage_selection.xml'))
check('the delete sheet has no English sample text', 'android:text="3 items' not in xml)
check('the dead strings are gone', not ({'rar', 'zip', '_7z', 'change_unc'} & names))
check('the locale list is Arabic and English only',
      {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(root, 'app/src/main/res/values*/strings.xml'))} == {'values', 'values-ar'})

k = set(re.findall(r'<string name="([^"]+)"', v)); ka = set(re.findall(r'<string name="([^"]+)"', va))
nt = set(re.findall(r'<string name="([^"]+)"[^>]*translatable="false"', v))
missing = sorted(k - ka - nt)
print('      %d keys, %d not translatable, missing Arabic: %s' % (len(k), len(nt), missing or 'none'))
check('every translatable string has an Arabic one', not missing)
print('\n%d failed' % len(fails))
sys.exit(1 if fails else 0)
