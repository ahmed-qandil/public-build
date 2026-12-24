#!/usr/bin/env python3
"""Verify the OpenHub 3.19.0-ar4 changes (token-only sign-in) in a source tree and in the built APK.

    python3 verify.py --source /path/to/tree
    python3 verify.py --source /path/to/tree --apk /path/to/app.apk [--aapt aapt] [--aapt2 aapt2]

Source checks run always; APK checks run when --apk is given. Exit code 0 = all pass.
"""
import argparse, glob, os, re, subprocess, sys, zipfile
import xml.etree.ElementTree as ET

FAIL, PASS = [], []
def ok(msg): PASS.append(msg); print('  PASS  ' + msg)
def bad(msg): FAIL.append(msg); print('  FAIL  ' + msg)
def head(msg): print('\n== ' + msg)

REMOVED_KEYS = [
 'login_in_browser','login_in_browser_desc','login_in_browser_token','oauth_tip','oauth_tip_no_app',
 'oauth_no_code','oauth_state_mismatch','device_login_title','device_login_message','device_open_with_code',
 'device_open_plain','device_open_plain_desc','device_open_browser_desc','device_open_failed','device_expired',
 'device_denied','device_copy_code','device_copy_code_desc','device_copied','device_copy_failed',
 'device_status_requesting','device_status_waiting','device_status_approved','device_status_network']

REMOVED_SYMBOLS = [
 'DeviceLoginStatus','DeviceCode','OAuthSession','OPENHUB_CLIENT_ID','OPENHUB_CLIENT_SECRET',
 'startDeviceLogin','cancelDeviceLogin','getOAuth2Url','handleOauth','onDeviceCode','onDeviceStatus',
 'setLoginHint','deviceVerificationUri','deviceUserCode','login_bn','oauth_tip','oauth_state_mismatch',
 'oauth_no_code','login_in_browser','device_login_title','device_open_with_code','device_copy_code',
 'OAUTH2_URL','OAUTH_REDIRECT_SCHEME','OAUTH2_EXPIRING_SCOPE','REDIRECT_URL','OPENHUB_HOME']

def read(path):
    with open(path, encoding='utf-8', errors='replace') as f:
        return f.read()

def java_files(root):
    for dirpath, _dirs, files in os.walk(root):
        if os.sep + 'build' + os.sep in dirpath:
            continue
        for name in files:
            if name.endswith('.java'):
                yield os.path.join(dirpath, name)

def string_names(path):
    out = {}
    root = ET.parse(path).getroot()
    for node in root:
        tag = node.tag.split('}')[-1]
        if tag in ('string', 'plurals', 'string-array') and node.get('name'):
            out[node.get('name')] = (node.get('translatable'), ''.join(node.itertext()))
    return out

def check_source(root):
    head('removed files')
    for rel in ['app/src/main/java/com/thirtydegreesray/openhub/mvp/contract/DeviceLoginStatus.java',
                'app/src/main/java/com/thirtydegreesray/openhub/mvp/model/DeviceCode.java',
                'app/src/main/java/com/thirtydegreesray/openhub/util/OAuthSession.java']:
        p = os.path.join(root, rel)
        (bad if os.path.exists(p) else ok)('gone: ' + rel)

    head('no reference to the browser sign-in anywhere in the code')
    hits = []
    for p in java_files(root):
        text = read(p)
        for sym in REMOVED_SYMBOLS:
            if re.search(r'\b' + re.escape(sym) + r'\b', text) or ('R.string.' + sym) in text or ('R.id.' + sym) in text:
                hits.append('%s: %s' % (os.path.relpath(p, root), sym))
    (bad if hits else ok)('no removed symbol is referenced' + ('' if not hits else ' -> ' + '; '.join(hits[:12])))

    head('manifest')
    man = read(os.path.join(root, 'app/src/main/AndroidManifest.xml'))
    (bad if 'android:scheme="openhub"' in man else ok)('no openhub:// deep link')
    (bad if 'scheme="openhub"' in man else ok)('no openhub scheme at all')
    m = re.search(r'<activity[^>]*\.ui\.activity\.LoginActivity[^>]*>', man, re.S)
    if not m:
        bad('LoginActivity not found in the manifest')
    else:
        tag = m.group(0)
        ok('LoginActivity exported=false') if 'android:exported="false"' in tag else bad('LoginActivity is still exported')
        ok('LoginActivity has no launchMode') if 'launchMode' not in tag else bad('LoginActivity still has launchMode')
    ok('queries block for the token page kept') if '<queries>' in man else bad('queries block is missing (the token page cannot open)')

    head('login layout')
    lay = read(os.path.join(root, 'app/src/main/res/layout/activity_login_new.xml'))
    (bad if '@+id/login_bn' in lay else ok)('no browser button in the layout')
    ok('token button present') if '@+id/token_login_bn' in lay else bad('token button is missing')
    (bad if 'oauth_tip' in lay else ok)('no oauth_tip view')
    ok('token tip present') if '@+id/login_token_tip' in lay else bad('login_token_tip view is missing')

    head('strings')
    en = os.path.join(root, 'app/src/main/res/values/strings.xml')
    ar = os.path.join(root, 'app/src/main/res/values-ar/strings.xml')
    en_s, ar_s = read(en), read(ar)
    left = [k for k in REMOVED_KEYS if ('name="%s"' % k) in en_s or ('name="%s"' % k) in ar_s]
    (bad if left else ok)('none of the 24 browser sign-in strings is left' + ('' if not left else ' -> ' + ', '.join(left)))
    ok('login_token_tip in English') if 'name="login_token_tip"' in en_s else bad('login_token_tip missing in values')
    ok('login_token_tip in Arabic') if 'name="login_token_tip"' in ar_s else bad('login_token_tip missing in values-ar')
    for phrase, label in [('update your application', 'English'), ('حدّث التطبيق', 'Arabic')]:
        target = en_s if label == 'English' else ar_s
        (bad if phrase in target else ok)('the parse-error message no longer asks for an update (%s)' % label)
    ok('no developer link (nikakvo) in the strings') if 'nikakvo' not in en_s + ar_s else bad('nikakvo still in the strings')

    head('AppConfig / build')
    cfg = read(os.path.join(root, 'app/src/main/java/com/thirtydegreesray/openhub/AppConfig.java'))
    for token in ['OPENHUB_CLIENT_ID', 'OPENHUB_CLIENT_SECRET', 'OAUTH2_URL', 'OPENHUB_HOME', 'nikakvo']:
        (bad if token in cfg else ok)('AppConfig has no ' + token)
    gradle = read(os.path.join(root, 'app/build.gradle'))
    (bad if 'OPENHUB_CLIENT' in gradle else ok)('build.gradle has no client id field')
    props = read(os.path.join(root, 'public.properties'))
    (bad if 'openhub_client_id' in props else ok)('public.properties has no client id')

    head('languages')
    res = os.path.join(root, 'app/src/main/res')
    locales = sorted(os.path.basename(d) for d in glob.glob(os.path.join(res, 'values-*')) if os.path.isdir(d))
    (ok if locales == ['values-ar'] else bad)('only Arabic on top of English: %s' % (locales or 'none'))

    head('translation parity')
    for path in sorted(glob.glob(os.path.join(res, 'values', '*.xml'))):
        name = os.path.basename(path)
        try:
            e = string_names(path)
        except ET.ParseError as err:
            bad('XML does not parse: %s (%s)' % (name, err)); continue
        # a file with no translatable string (only translatable="false" entries, arrays of
        # @string/@color references, colours) needs no Arabic copy: nothing to translate
        need = {k: v for k, v in e.items() if v[0] != 'false'}
        if not need:
            ok('%s: nothing to translate (no translatable string)' % name)
            continue
        if not os.path.exists(os.path.join(res, 'values-ar', name)):
            bad('no Arabic file for values/' + name)
            continue
        try:
            a = string_names(os.path.join(res, 'values-ar', name))
        except ET.ParseError as err:
            bad('XML does not parse: values-ar/%s (%s)' % (name, err)); continue
        missing = [k for k in need if k not in a]
        extra = [k for k in a if k not in e]
        if missing or extra:
            bad('%s: missing %d, extra %d (%s)' % (name, len(missing), len(extra), ', '.join((missing + extra)[:6])))
        else:
            ok('%s: %d strings, English = Arabic' % (name, len(need)))

def check_apk(path, aapt, aapt2):
    head('APK: %s' % path)
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        signed = [n for n in names if n.startswith('META-INF/') and n.upper().endswith(('.RSA', '.DSA', '.EC'))]
        (bad if signed else ok)('unsigned (no signature block)')
        libs = sorted({n.split('/')[1] for n in names if n.startswith('lib/') and n.count('/') > 1})
        ok('no native libraries: one APK for every device') if not libs else print('  INFO  native libs: %s' % libs)
        # decompressed payloads: the raw zip bytes never contain a string
        res = b''.join(z.read(n) for n in names if n == 'resources.arsc' or n.startswith('res/'))
        dex = b''.join(z.read(n) for n in names if n.endswith('.dex'))
    for key in REMOVED_KEYS:
        (bad if key.encode() in res or key.encode() in dex else ok)('APK has no "%s"' % key)
    for marker, should_exist in [('openhub://login', False), ('login/device/code', False),
                                 ('login/oauth/authorize', False), ('OPENHUB_CLIENT', False),
                                 ('settings/tokens/new', True)]:
        found = marker.encode() in dex or marker.encode() in res
        if should_exist:
            ok('APK still has %s' % marker) if found else bad('APK is missing %s (token page)' % marker)
        else:
            bad('APK still contains %s' % marker) if found else ok('APK has no %s' % marker)
    # the developer link is UI text: look for it in the resources only. Internal intent
    # action names still start with the upstream package id (io.github.nikakvo.openhub)
    # and are not shown anywhere.
    bad('APK resources still contain nikakvo') if b'nikakvo' in res else ok('APK resources have no nikakvo (developer link)')
    tool = aapt or aapt2
    if not tool:
        print('  INFO  aapt not found: version/locales/permissions not read')
        return
    cmd = [tool, 'dump', 'badging', path]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=120).stdout
    except Exception as err:
        bad('aapt failed: %s' % err); return
    for label, pattern in [('package', r"package: name='([^']+)'"),
                           ('versionCode', r"versionCode='([^']+)'"),
                           ('versionName', r"versionName='([^']+)'"),
                           ('minSdk', r"sdkVersion:'([^']+)'"),
                           ('targetSdk', r"targetSdkVersion:'([^']+)'")]:
        m = re.search(pattern, out)
        print('  INFO  %s: %s' % (label, m.group(1) if m else '?'))
    m = re.search(r"versionCode='([^']+)'", out)
    (ok if m and m.group(1) == '323' else bad)('versionCode is 323')
    m = re.search(r"versionName='([^']+)'", out)
    (ok if m and m.group(1) == '3.19.0-ar4' else bad)('versionName is 3.19.0-ar4')
    m = re.search(r"locales: (.*)", out)
    locales = set((m.group(1) if m else '').replace("'", ' ').split())
    # English is the default resources (aapt lists it as --_--), Arabic as a locale
    (ok if 'ar' in locales and ({'en', '--_--'} & locales) else bad)('Arabic and English are in the APK')
    print('  INFO  locales in the APK: %s' % (' '.join(sorted(locales)) or '?'))
    perms = re.findall(r"uses-permission: name='([^']+)'", out)
    print('  INFO  permissions: %s' % ', '.join(sorted(perms)))
    (bad if any('INSTALL_PACKAGES' in p or 'WRITE_EXTERNAL' in p or 'MANAGE_EXTERNAL' in p for p in perms)
     else ok('no install-packages and no storage permission'))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', required=True)
    ap.add_argument('--apk')
    ap.add_argument('--aapt')
    ap.add_argument('--aapt2')
    args = ap.parse_args()
    root = os.path.abspath(args.source)
    check_source(root)
    if args.apk:
        check_apk(args.apk, args.aapt, args.aapt2)
    print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
    sys.exit(1 if FAIL else 0)

if __name__ == '__main__':
    main()
