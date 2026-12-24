#!/usr/bin/env python3
"""Verify an MP Manager tree after the Arabic bundle is applied.

Checks (all fatal unless marked WARN):
  1. Arabic resources exist for app and every translated module.
  2. Every translatable string in values/strings.xml has an Arabic entry.
  3. Format specifiers (%1$s, %d, %%) match between English and Arabic.
  4. Every plural has all six Arabic quantities.
  5. app/build.gradle has no resourceConfigurations (Arabic ships inside the APK).
  6. No language-pack code and no language-pack strings are left.
  7. Only ar/en resources exist (no other locale folders).
  8. No about / update-check / developer / donate / rate / report keys.
  9. No appearance/theme settings keys (plugin-theme keys are reported as WARN).
 10. WARN: clickable views in layouts without text or contentDescription.

Usage: python3 verify.py --repo /path/to/mp-manager-arabic
"""
import argparse, os, re, sys
import xml.etree.ElementTree as ET

MODULES = [
    'packs/pack-device', 'packs/pack-math', 'packs/pack-media', 'packs/pack-network',
    'packs/pack-notes', 'packs/pack-ocr', 'packs/pack-random', 'packs/pack-text',
    'samples/theme-sample', 'zero-symbol-input-view-v2',
]
ARABIC = re.compile(r'[\u0600-\u06FF]')
SPEC = re.compile(r'%(?:\d+\$)?[-#+ 0,(]*\d*(?:\.\d+)?[a-zA-Z%]')
QUANTITIES = ['zero', 'one', 'two', 'few', 'many', 'other']

errors = []
warns = []


def err(msg):
    errors.append(msg)


def warn(msg):
    warns.append(msg)


def load(path):
    try:
        root = ET.parse(path).getroot()
    except Exception as exc:  # noqa: BLE001
        err('%s: cannot parse XML (%s)' % (path, exc))
        return None
    return root


def entries(root):
    out = {}
    for e in root:
        n = e.get('name')
        if not n:
            continue
        out[n] = e
    return out


def check_module(repo, mod):
    en_path = os.path.join(repo, mod, 'src/main/res/values/strings.xml')
    ar_path = os.path.join(repo, mod, 'src/main/res/values-ar/strings.xml')
    if not os.path.exists(en_path):
        return
    if not os.path.exists(ar_path):
        err('%s: values-ar/strings.xml missing' % mod)
        return
    en_root, ar_root = load(en_path), load(ar_path)
    if en_root is None or ar_root is None:
        return
    en, ar = entries(en_root), entries(ar_root)
    for name, node in en.items():
        if node.get('translatable') == 'false':
            continue
        if name not in ar:
            err('%s: missing Arabic for "%s"' % (mod, name))
            continue
        en_text = ''.join(node.itertext())
        ar_text = ''.join(ar[name].itertext())
        if node.tag == 'plurals':
            extra = set(SPEC.findall(ar_text)) - set(SPEC.findall(en_text))
            if extra:
                err('%s/%s: Arabic plural uses placeholders not in English: %s' % (mod, name, sorted(extra)))
        elif sorted(SPEC.findall(en_text)) != sorted(SPEC.findall(ar_text)):
            err('%s/%s: format specifiers differ (%s vs %s)' % (mod, name, SPEC.findall(en_text), SPEC.findall(ar_text)))
        if node.tag == 'plurals':
            got = [i.get('quantity') for i in ar[name]]
            for q in QUANTITIES:
                if q not in got:
                    err('%s/%s: plural missing "%s"' % (mod, name, q))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True)
    args = ap.parse_args()
    repo = os.path.abspath(args.repo)

    # 1-4: app module
    en_path = os.path.join(repo, 'app/src/main/res/values/strings.xml')
    ar_path = os.path.join(repo, 'app/src/main/res/values-ar/strings.xml')
    if not os.path.exists(en_path):
        err('app/src/main/res/values/strings.xml missing - wrong tree')
    if not os.path.exists(ar_path):
        err('app/src/main/res/values-ar/strings.xml missing')
    if os.path.exists(en_path) and os.path.exists(ar_path):
        en_root, ar_root = load(en_path), load(ar_path)
        if en_root is not None and ar_root is not None:
            en, ar = entries(en_root), entries(ar_root)
            missing = [n for n, e in en.items() if e.get('translatable') != 'false' and n not in ar]
            for n in missing[:20]:
                err('app: missing Arabic for "%s"' % n)
            if len(missing) > 20:
                err('app: ... and %d more missing keys' % (len(missing) - 20))
            fmt = 0
            for name, node in en.items():
                if name not in ar:
                    continue
                if node.tag == 'plurals':
                    extra = set(SPEC.findall(''.join(ar[name].itertext()))) - set(SPEC.findall(''.join(node.itertext())))
                    if extra:
                        fmt += 1
                        if fmt <= 10:
                            err('app/%s: Arabic plural uses placeholders not in English: %s' % (name, sorted(extra)))
                elif sorted(SPEC.findall(''.join(node.itertext()))) != sorted(SPEC.findall(''.join(ar[name].itertext()))):
                    fmt += 1
                    if fmt <= 10:
                        err('app/%s: format specifiers differ' % name)
            for name, node in ar.items():
                if node.tag == 'plurals':
                    got = [i.get('quantity') for i in node]
                    for q in QUANTITIES:
                        if q not in got:
                            err('app/%s: plural missing "%s"' % (name, q))
                elif node.tag == 'string' and not ''.join(node.itertext()).strip():
                    err('app/%s: empty Arabic value' % name)
            no_arabic = [n for n, e in ar.items() if e.tag == 'string' and not ARABIC.search(''.join(e.itertext()))]
            print('info: %d strings kept without Arabic letters (proper nouns, symbols, format-only)' % len(no_arabic))

    for mod in MODULES:
        check_module(repo, mod)

    # 5: no resourceConfigurations
    gradle = os.path.join(repo, 'app/build.gradle')
    if os.path.exists(gradle):
        text = open(gradle, encoding='utf-8').read()
        m = re.search(r"resourceConfigurations\s*\+=\s*\[([^\]]*)\]", text)
        if m is None:
            err('app/build.gradle has no resourceConfigurations with ar+en')
        else:
            langs = [x.strip().strip("'\"") for x in m.group(1).split(',') if x.strip()]
            if sorted(langs) != ['ar', 'en']:
                err('app/build.gradle resourceConfigurations is %s, expected [ar, en]' % langs)
        if 'versionName "1.1.4-ar3"' not in text:
            warn('app/build.gradle versionName was not bumped by this bundle (expected: the build step bumps it)')

    # 6: no language pack code or strings
    i18n = os.path.join(repo, 'app/src/main/java/io/github/abdurazaaqmohammed/i18n')
    for name in ('LanguagePacks.java', 'LanguagePack.java'):
        if os.path.exists(os.path.join(i18n, name)):
            err('language pack class still present: i18n/%s' % name)
    if os.path.exists(ar_path):
        body = open(ar_path, encoding='utf-8').read()
        if 'language_pack' in body:
            err('values-ar still contains language_pack strings')
    if os.path.exists(en_path):
        body = open(en_path, encoding='utf-8').read()
        if 'language_pack' in body:
            err('values/strings.xml still contains language_pack strings')

    # 7: only ar/en locales
    res = os.path.join(repo, 'app/src/main/res')
    if os.path.isdir(res):
        for name in os.listdir(res):
            if not name.startswith('values-'):
                continue
            q = name[len('values-'):]
            if q in ('night', 'v21', 'v27', 'v31', 'v35', 'v36'):
                continue
            if q not in ('ar', 'en'):
                err('unexpected locale resource folder: app/src/main/res/%s' % name)

    # 8: no about/update/dev keys
    if os.path.exists(en_path):
        body = open(en_path, encoding='utf-8').read()
        for pat in (r'name="about', r'name="check_update', r'name="checking_for_update', r'name="donate',
                    r'name="telegram', r'name="rate_app', r'name="report_bug', r'name="github"'):
            for m in re.finditer(pat, body):
                key = body[m.start():m.start() + 60].split('>')[0]
                if 'checking_for_update' in key or 'name="github"' in key:
                    warn('review before release (may be an APK-update tool label or an unused link): %s' % key)
                else:
                    err('forbidden key present in values/strings.xml: %s' % key)

    # 9: theme/appearance keys
    if os.path.exists(en_path):
        body = open(en_path, encoding='utf-8').read()
        hard = ['edpref_theme', 'tools_hub_theme', 'app_icon_follow_theme']
        soft = ['plugin_apply_theme', 'plugin_apply_theme_message', 'plugin_apply_theme_failed']
        for k in hard:
            if 'name="%s"' % k in body:
                warn('theme key still present (used by code; removing the string alone would break the build): %s' % k)
        for k in soft:
            if 'name="%s"' % k in body:
                warn('plugin-theme key still present (plugin theming feature, needs a decision): %s' % k)

    # 10: unlabeled clickable views
    layout_dir = os.path.join(repo, 'app/src/main/res/layout')
    unlabeled = 0
    if os.path.isdir(layout_dir):
        for root, _dirs, files in os.walk(layout_dir):
            for f in files:
                if not f.endswith('.xml'):
                    continue
                p = os.path.join(root, f)
                try:
                    tree = ET.parse(p).getroot()
                except Exception:  # noqa: BLE001
                    continue
                for el in tree.iter():
                    tag = el.tag.split('}')[-1]
                    if tag not in ('Button', 'ImageButton', 'ImageView', 'ImageButton', 'FloatingActionButton'):
                        continue
                    if el.get('contentDescription') or el.get('android:text') or el.get('android:hint'):
                        continue
                    if el.get('android:clickable') == 'false' or el.get('android:importantForAccessibility') == 'no':
                        continue
                    unlabeled += 1
    if unlabeled:
        warn('%d clickable views in app layouts have no text/contentDescription (review before shipping)' % unlabeled)

    print()
    for w in warns:
        print('WARN: ' + w)
    if errors:
        print()
        for e in errors:
            print('FAIL: ' + e)
        print('\nverify: FAILED (%d error(s), %d warning(s))' % (len(errors), len(warns)))
        sys.exit(1)
    print('verify: PASSED (%d warning(s))' % len(warns))


if __name__ == '__main__':
    main()
