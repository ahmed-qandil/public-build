#!/usr/bin/env python3
"""Source checks for the Privacy Browser 3.20.1-ar3 tree."""
import sys, os, re, glob
root = sys.argv[1]
fails = []
def check(n, ok):
    print(('PASS  ' if ok else 'FAIL  ') + n)
    if not ok: fails.append(n)
def read(p): return open(os.path.join(root, p), encoding='utf-8').read()

g = read('app/build.gradle')
check('versionName is 3.20.1-ar4', 'versionName "3.20.1-ar4"' in g)
check('versionCode is above 83', int(re.search(r'versionCode (\d+)', g).group(1)) > 83)

code = '\n'.join(open(p, encoding='utf-8', errors='replace').read()
                 for p in glob.glob(os.path.join(root, 'app/src/**/*.kt'), recursive=True))
xml = '\n'.join(open(p, encoding='utf-8', errors='replace').read()
                for p in glob.glob(os.path.join(root, 'app/src/main/res/**/*.xml'), recursive=True))
names = set(re.findall(r'<string name="([^"]+)"', read('app/src/main/res/values/strings.xml')))
check('no string is named about', 'about' not in names)
check('the view-headers resources carry the new prefix',
      {'view_headers_about', 'view_headers_about_title', 'view_headers_about_message'} <= names)
check('nothing references the old about names',
      not re.search(r'R\.string\.about\b|@string/about"', code + xml))
check('the Guide screen is gone', not re.search(r'GuideActivity|GuideWebViewFragment|GuideStateAdapter', code))
check('the guide assets are gone', not glob.glob(os.path.join(root, 'app/src/main/assets/*/guide_*.html')))
check('no guide entry in the navigation menus', not re.search(r'@\+id/guide"', xml))
check('the per-domain WebView theme row is gone',
      'webview_theme_linearlayout' not in xml and 'webViewThemeSpinner' not in code)
check('the dead about coroutine is gone',
      not glob.glob(os.path.join(root, 'app/src/main/java/**/SaveAboutVersionImageCoroutine.kt'), recursive=True))
check('the example domain is example.com', '*.example.com' in read('app/src/main/res/values/strings.xml')
      and '*.stoutner.com' not in read('app/src/main/res/values/strings.xml').split('domain_name_instructions')[1].split('</string>')[0])
check('the font size setting is still there (it must not be touched)', 'font_size_spinner' in xml)
check('the logcat store and clear-everything are still there (they must not be touched)',
      {'clear_logcat', 'clear_everything', 'incognito_mode'} <= names)

v = read('app/src/main/res/values/strings.xml'); va = read('app/src/main/res/values-ar/strings.xml')
k = set(re.findall(r'<string name="([^"]+)"', v)); ka = set(re.findall(r'<string name="([^"]+)"', va))
# Strings upstream marks as not translatable (preference keys, format helpers) stay English on purpose.
nontranslatable = set(re.findall(r'<string name="([^"]+)"[^>]*translatable="false"', v))
missing = sorted(k - ka)
new_missing = [x for x in missing if x not in nontranslatable]
print('      %d string(s) are not translatable by upstream design' % len(nontranslatable))
print('      not translated and not marked: %s' % (', '.join(new_missing) if new_missing else 'none'))
check('every other string has an Arabic one (%d keys)' % len(k), not new_missing)
dirs = {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(root, 'app/src/main/res/values*/strings.xml'))}
check('UI translations are values + values-ar only (%s)' % ', '.join(sorted(dirs)), dirs == {'values', 'values-ar'})
labelled = len(re.findall(r'android:contentDescription="@string/', xml)) + len(re.findall(r'android:labelFor=', xml))
check('the forty unnamed controls are labelled (%d label attributes in layouts)' % labelled, labelled >= 40)
check('the two list pickers have their own labels',
      'list_selector' in names and 'sublist_selector' in names)
print('\n%d failed' % len(fails))
sys.exit(1 if fails else 0)
