#!/usr/bin/env python3
"""Shared gate for every app we build: Ahmed's rules, checked on the APK before anything ships.

    python3 ar-gate.py --apk <app.apk> --aapt2 <path/to/aapt2> [--source <tree>] [--allow a,b]

Runs in every build workflow, right after the APK is built. Exit 0 = the APK may ship.

What it fails on
  languages   a locale in the APK other than Arabic and English (library translations
              included: the whole point is that the APK carries ar + en only)
  signing     a signed APK (we publish unsigned APKs)
  forbidden   a string resource that is an About / theme-chooser / update / logs /
              developer link / donate / rate entry. Dark-mode and colour resources
              named "theme..." are reported, not failed: a dark theme is kept.
              A legitimate name can be allowed with --allow NAME or in ar-gate-allow.txt
              (one name per line, next to this script or in the working directory,
              with the reason on the same line after #).
  self-update a string whose text offers an update link for the app itself or says a
              newer version of the app is available. Checked on the text, so allowing a
              name does not silence it.
  labels      an ImageButton, or a clickable ImageView, with no android:contentDescription
              in a compiled layout (a control a screen reader cannot name)

With --source it also checks the tree:
  arabic      only values-ar next to values (no other language folder)
  parity      every translatable string in values/strings*.xml has an Arabic entry
"""

import argparse
import glob
import os
import re
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET

FAILS = []
PASSES = []
INFOS = []


def ok(msg):
    PASSES.append(msg)
    print('  PASS  ' + msg)


def bad(msg):
    FAILS.append(msg)
    print('  FAIL  ' + msg)


def info(msg):
    INFOS.append(msg)
    print('  INFO  ' + msg)


def head(msg):
    print('\n== ' + msg)


# A name that is an About / update / logs / developer entry of the app itself. Feature
# strings that merely mention an update or a log (a GitHub client's workflow run log, a
# fork's "update branch") are not an About screen: those are reported, not failed.
HARD = re.compile(
    r'^(about|about_(title|screen|app|us)|changelog|whats_new'
    r'|check_?for_?updates?|app_?update|updates?_?(title|screen|settings)'
    r'|logs?|logs?_?(title|screen|settings)|event_log|log_?(title|screen)'
    r'|developer|dev_?link|donate|rate_?us|rate_?app|feedback|bug_?report)$'
    r'|^(pref|settings|menu)_(about|theme|themes|update|updates|logs|log|developer|changelog)$'
    r'|(choose|select|pick|change)_theme|theme_(settings|picker|chooser)',
    re.I)
ADVISORY = re.compile(r'about|changelog|update|logs?|developer|theme', re.I)


# The name check above is about entries and settings. This one is about the words a
# user reads: a string that offers an update link for the app itself, or tells the user
# a newer version of this app is out. A store's counter of updates for OTHER apps
# ("%d updates available") is not that, which is why the Arabic pattern wants the
# singular "تحديث" and not "تحديثات", and why an allow-listed name still gets its text
# checked.
TEXT_HARD = re.compile(
    r'new(er)? (version|release) (of|is)'
    r'|(a )?new version (is )?(now )?available'
    r'|update (is )?(now )?available'
    r'|latest version (is )?available'
    r'|(download|install|get) the (latest |new )?update'
    r'|update (now|the app|this app)\b'
    r'|upgrade to (the )?(latest|new) version'
    r'|(إصدار|نسخة)\s*(أحدث|جديدة|جديد)'
    r'|تحديث\s*(جديد\s*)?(متاح|متوفر)'
    r'|يتوفر\s*(إصدار|تحديث|نسخة)'
    r'|(?:^|[^\w])تحديث\s*(الآن|التطبيق\s+الآن|البرنامج\s+الآن)'
    r'|(?:^|[^\w])تحديث\s*(التطبيق|البرنامج)\s*$'
    r'|(?:^|[^\w])قم\s*بـ?\s*تحديث'
    r'|(?:^|[^\w])حدّ?ث\s*(التطبيق|البرنامج)'
    r'|(?:^|[^\w])(حمّل|حمل|نزّل|نزل)\s*التحديث'
    r'|رابط\s*التحديث',
    re.I)


def string_values(resources):
    """name -> [(config, value)] from `aapt2 dump resources`."""
    out = {}
    cur = None
    for line in resources.splitlines():
        m = re.match(r'\s*resource 0x[0-9a-f]+ (\S+)', line)
        if m:
            cur = m.group(1)[len('string/'):] if m.group(1).startswith('string/') else None
            if cur is not None:
                out.setdefault(cur, [])
            continue
        m = re.match(r'\s*\(([^)]*)\)\s+"(.*)"\s*$', line)
        if m and cur is not None:
            out[cur].append((m.group(1), m.group(2)))
    return out


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True).stdout


def load_allow(explicit):
    names = set(n.strip() for n in (explicit or '').split(',') if n.strip())
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(os.getcwd(), 'ar-gate-allow.txt'), os.path.join(here, 'ar-gate-allow.txt')):
        if os.path.exists(path):
            with open(path, encoding='utf-8') as fh:
                for line in fh:
                    line = line.split('#')[0].strip()
                    if line:
                        names.add(line)
    return names


def check_apk(apk, aapt2, allow):
    head('APK: %s' % apk)
    size = os.path.getsize(apk)
    info('size: %d bytes' % size)

    with zipfile.ZipFile(apk) as z:
        names = z.namelist()
        signed = [n for n in names if n.startswith('META-INF/') and n.upper().endswith(('.RSA', '.DSA', '.EC', '.SF'))]
    (bad if signed else ok)('unsigned APK' if not signed else 'APK is signed (%s)' % ', '.join(signed[:3]))

    badging = run([aapt2, 'dump', 'badging', apk])
    resources = run([aapt2, 'dump', 'resources', apk])
    m = re.search(r"^locales:(.*)$", badging, re.M)
    locales = set(t.strip("'") for t in (m.group(1).split() if m else []))
    locales.discard('--_--')
    extra = sorted(l for l in locales if l != 'ar' and not l.startswith('en'))
    default_arabic = 0
    if 'ar' not in locales:
        # an app may keep Arabic as its default language (values/, no values-ar):
        # then there is nothing to translate and no other language in the APK
        cur = None
        for line in resources.splitlines():
            mm = re.match(r'\s*resource 0x[0-9a-f]+ (\S+)', line)
            if mm:
                cur = mm.group(1)
                continue
            if cur and cur.startswith('string/') and re.match(r'\s*\(\)', line):
                if re.search(r'[\u0600-\u06FF]', line):
                    default_arabic += 1
    if 'ar' not in locales and default_arabic:
        ok('Arabic is the default language (%d Arabic strings in values/), no other locale' % default_arabic)
    elif 'ar' not in locales:
        bad('no Arabic in the APK: no values-ar and no Arabic text in the default strings (locales: %s)'
            % (' '.join(sorted(locales)) or 'none'))
    elif extra:
        bad('locales that are not Arabic or English: %s' % ' '.join(extra))
    else:
        ok('languages: Arabic and English only (%s)' % ' '.join(sorted(locales)))
    m = re.search(r"package: name='([^']+)'", badging)
    vc = re.search(r"versionCode='([^']+)'", badging)
    vn = re.search(r"versionName='([^']+)'", badging)
    info('package %s versionCode %s versionName %s'
         % (m.group(1) if m else '?', vc.group(1) if vc else '?', vn.group(1) if vn else '?'))

    head('resources: no About / update / logs / developer / donate / rate entry')
    string_names = re.findall(r'^\s*resource 0x[0-9a-f]+ string/(\S+)', resources, re.M)
    hits = []
    advisory = []
    for name in sorted(set(string_names)):
        if name in allow:
            continue
        if HARD.search(name):
            hits.append(name)
        elif ADVISORY.search(name):
            advisory.append(name)
    if hits:
        bad('%d unwanted string resource(s): %s' % (len(hits), ', '.join(hits[:12])))
    else:
        ok('no About, update, logs, developer, donate or rate entry')
    if advisory:
        info('%d name(s) mention about/update/log/theme but are features, not entries: %s'
             % (len(advisory), ', '.join(advisory[:10])))

    values = string_values(resources)
    announcing = []
    for name in sorted(values):
        for cfg, value in values[name]:
            if TEXT_HARD.search(value):
                announcing.append('%s%s "%s"' % (name, ' [%s]' % cfg if cfg else '', value[:80]))
                break
    if announcing:
        bad('%d string(s) announce an app update or link to one: %s'
            % (len(announcing), '; '.join(announcing[:8])))
    else:
        ok('no string offers an app update or announces a newer version of the app')

    head('labels: every icon control has a name')
    # map the (possibly obfuscated) file back to its resource name, so a finding reads
    # "layout/exo_player_control_view", not "res/PN.xml"
    file_to_name = {}
    current = None
    for line in resources.splitlines():
        m = re.match(r'\s*resource 0x[0-9a-f]+ (\S+)', line)
        if m:
            current = m.group(1)
            continue
        m = re.search(r'\(file\) (res/\S+)', line)
        if m and current:
            file_to_name[m.group(1)] = current
    LIBRARY = re.compile(r'^(exo_|mtrl_|abc_|design_|preference_|browser_|material_|notification_|support_|swiperefresh)', re.I)
    layouts = [n for n in names if file_to_name.get(n, '').startswith('layout/')]
    unlabeled = []
    library_unlabeled = []
    inspected = 0
    for entry in sorted(layouts):
        res_name = file_to_name[entry]
        tree = run([aapt2, 'dump', 'xmltree', '--file', entry, apk])
        if not tree:
            continue
        block = None
        found = []

        def close(b):
            if not b:
                return
            tag, labeled, clickable = b
            if tag == 'ImageButton' and not labeled:
                found.append(tag)
            elif tag == 'ImageView' and clickable and not labeled:
                found.append(tag + '(clickable)')

        for line in tree.splitlines():
            st = line.strip()
            if st.startswith('E: '):
                close(block)
                inspected += 1
                block = [st[2:].split()[0], False, False]
            elif block is not None and 'contentDescription' in st:
                block[1] = True
            elif block is not None and 'clickable' in st and 'true' in st:
                block[2] = True
        close(block)
        if found:
            (library_unlabeled if LIBRARY.match(res_name.split('/')[-1]) else unlabeled).append(
                '%s (%d)' % (res_name, len(found)))
    if unlabeled:
        bad('%d layout(s) of this app with an icon control that has no contentDescription: %s'
            % (len(unlabeled), ', '.join(unlabeled[:10])))
    else:
        ok('every icon control in the app\'s own layouts is named')
    if library_unlabeled:
        info('library layouts with unlabeled icon controls (a library file, not ours): %s'
             % ', '.join(library_unlabeled[:6]))
    info('layout files checked: %d, elements: %d' % (len(layouts), inspected))


def string_names(path):
    out = {}
    root = ET.parse(path).getroot()
    for node in root:
        if node.tag == 'string' and node.get('name'):
            out[node.get('name')] = node.get('translatable')
    return out


LANG_DIR = re.compile(r'^values-(?:b\+[a-z]{2,3}(?:\+[A-Za-z0-9]+)*|[a-z]{2,3}(?:-r[A-Z]{2})?)$')


def check_source(tree):
    """Source-side checks: which languages the app ships, and Arabic completeness.

    Language folders are values-<lang>[-rREGION] or values-b+<lang>; other values-*
    folders are qualifiers (night, v27, sw600dp), not translations, and are reported
    as such. Arabic is checked by string key across every values-ar file together,
    because a project may split its English strings over many files and keep one
    Arabic file, or the other way round.
    """
    res = os.path.join(tree, 'app/src/main/res')
    if not os.path.isdir(res):
        info('no app/src/main/res in %s: source checks skipped' % tree)
        return
    head('source: languages and Arabic parity')
    dirs = sorted(os.path.basename(d) for d in glob.glob(os.path.join(res, 'values-*')) if os.path.isdir(d))
    locales = [d for d in dirs if LANG_DIR.match(d)]
    qualifiers = [d for d in dirs if not LANG_DIR.match(d)]
    (ok if locales == ['values-ar'] else bad)(
        'only values-ar among the language folders (%s)' % (', '.join(locales) or 'none'))
    if qualifiers:
        info('qualifier folders, not translations: %s' % ', '.join(qualifiers))

    need = {}
    for path in sorted(glob.glob(os.path.join(res, 'values', 'strings*.xml'))):
        try:
            names = string_names(path)
        except ET.ParseError as err:
            bad('%s does not parse (%s)' % (os.path.basename(path), err))
            continue
        for key, translatable in names.items():
            if translatable != 'false':
                need[key] = os.path.basename(path)
    if not need:
        info('no translatable strings under values/: nothing to compare')
        return

    have = set()
    ar_files = sorted(glob.glob(os.path.join(res, 'values-ar', '*.xml')))
    for path in ar_files:
        try:
            have.update(string_names(path))
        except ET.ParseError as err:
            bad('values-ar/%s does not parse (%s)' % (os.path.basename(path), err))
    if not ar_files:
        bad('no values-ar folder: the app ships no Arabic strings')
        return
    missing = sorted(k for k in need if k not in have)
    if missing:
        bad('%d of %d translatable strings have no Arabic (%s%s)'
            % (len(missing), len(need), ', '.join(missing[:8]), ', ...' if len(missing) > 8 else ''))
    else:
        ok('%d translatable strings, Arabic complete across %d values-ar file(s)' % (len(need), len(ar_files)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apk', required=True)
    ap.add_argument('--aapt2', default='aapt2')
    ap.add_argument('--source')
    ap.add_argument('--allow', default='')
    args = ap.parse_args()

    allow = load_allow(args.allow)
    if allow:
        info('allowed names: %s' % ', '.join(sorted(allow)))

    check_apk(args.apk, args.aapt2, allow)
    if args.source:
        check_source(args.source)

    print('\n%d passed, %d failed' % (len(PASSES), len(FAILS)))
    if FAILS:
        print('GATE FAILED: nothing may be published from this build')
        return 1
    print('GATE PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
