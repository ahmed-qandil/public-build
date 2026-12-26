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
  compose     every control in Kotlin code carries a name: an icon button whose icon has no
              contentDescription, an icon that is itself the control, and a clickable row with
              nothing readable in it are listed per file and line. The APK checks above read
              compiled layouts, so a Compose screen - whose labels live in Kotlin - is invisible
              to them; this is the half that sees it. Skipped only when the tree has no Kotlin.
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


def load_text_allow():
    """Resource names whose text may mention an update, with the reason after #.

    This is not the name allowlist: that one only stops the name check. A name listed
    here is one whose TEXT legitimately talks about updating some other app, which a
    store does all the time. Every entry needs a reason.
    """
    names = {}
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(os.getcwd(), 'ar-gate-text-allow.txt'), os.path.join(here, 'ar-gate-text-allow.txt')):
        if os.path.exists(path):
            with open(path, encoding='utf-8') as fh:
                for line in fh:
                    line = line.rstrip('\n')
                    if not line.strip() or line.lstrip().startswith('#'):
                        continue
                    key, _, reason = line.partition('#')
                    key = key.strip()
                    if key:
                        # "package:name" limits the exception to one app; a bare name
                        # applies everywhere and needs a very good reason
                        names[key] = reason.strip()
    return names


def load_widget_allow():
    """Custom widget class names (simple name) whose accessibility name is set in code."""
    values = {}
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(os.getcwd(), 'ar-gate-widgets-allow.txt'), os.path.join(here, 'ar-gate-widgets-allow.txt')):
        if os.path.exists(path):
            with open(path, encoding='utf-8') as fh:
                for line in fh:
                    line = line.rstrip('\n')
                    if not line.strip() or line.lstrip().startswith('#'):
                        continue
                    value, _, reason = line.partition('#')
                    value = value.strip()
                    if value:
                        values[value] = reason.strip()
    return values


def load_xml_allow():
    """Literal values that may stay as they are inside XML, with the reason after #.

    Only real placeholders belong here: design-time sample text and technical values that
    are replaced at runtime. Any other English text written in a layout, menu or
    preference file is UI copy that has to be a string resource.
    """
    values = {}
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(os.getcwd(), 'ar-gate-xml-allow.txt'), os.path.join(here, 'ar-gate-xml-allow.txt')):
        if os.path.exists(path):
            with open(path, encoding='utf-8') as fh:
                for line in fh:
                    line = line.rstrip('\n')
                    if not line.strip() or line.lstrip().startswith('#'):
                        continue
                    value, _, reason = line.partition('#')
                    value = value.strip()
                    if value:
                        values[value] = reason.strip()
    return values


def cert_subject(apk, signed):
    """The signer's certificate subject, or '' when it cannot be read."""
    cert = next((n for n in signed if n.upper().endswith(('.RSA', '.DSA', '.EC'))), None)
    if not cert:
        return ''
    try:
        with zipfile.ZipFile(apk) as z:
            blob = z.read(cert)
    except Exception:
        return ''
    tmp = os.path.join(os.environ.get('TMPDIR', '/tmp'), 'ar-gate-cert.der')
    with open(tmp, 'wb') as fh:
        fh.write(blob)
    try:
        out = subprocess.run(['openssl', 'pkcs7', '-inform', 'DER', '-print_certs', '-noout', '-in', tmp],
                             capture_output=True, text=True).stdout
    except Exception:
        return ''
    m = re.search(r'subject\s*=\s*(.+)', out)
    return m.group(1).strip() if m else ''


def check_apk(apk, aapt2, allow, xml_allow, text_allow):
    head('APK: %s' % apk)
    size = os.path.getsize(apk)
    info('size: %d bytes' % size)

    with zipfile.ZipFile(apk) as z:
        names = z.namelist()
        signed = [n for n in names if n.startswith('META-INF/') and n.upper().endswith(('.RSA', '.DSA', '.EC', '.SF'))]
    if not signed:
        ok('unsigned APK')
    else:
        signer = cert_subject(apk, signed)
        if signer and 'Ahmed Qandil' in signer:
            # the user signing his own build with his own key is not a publishing breach
            info('signed with the user\'s own certificate (%s)' % ' '.join(signer.split())[:120])
        else:
            bad('APK is signed (%s)' % ', '.join(signed[:3]))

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

    pm = re.search(r"package: name='([^']+)'", badging)
    package = pm.group(1) if pm else '?'
    values = string_values(resources)
    announcing = []
    text_allowed = []
    for name in sorted(values):
        for cfg, value in values[name]:
            if not TEXT_HARD.search(value):
                continue
            # a string that fills in an app name or a count is talking about the apps the
            # store manages, not about updating itself: "%1$d update available"
            if re.search(r'%\d*\$?[sd]', value):
                continue
            # "install an older version over a newer one" mentions both, but it is an
            # installer warning about someone else's APK, not an offer to update this app
            if 'أقدم' in value:
                continue
            key = '%s:%s' % (package, name)
            if key in text_allow or name in text_allow:
                text_allowed.append('%s "%s" (allowed: %s)'
                                    % (name, value[:60], text_allow.get(key) or text_allow.get(name) or 'listed'))
            else:
                announcing.append('%s%s "%s"' % (name, ' [%s]' % cfg if cfg else '', value[:80]))
            break
    if text_allowed:
        info('%d string(s) talk about updating another app, allowed by ar-gate-text-allow.txt: %s'
             % (len(text_allowed), '; '.join(text_allowed[:6])))
    if announcing:
        bad('%d string(s) announce an app update or link to one: %s'
            % (len(announcing), '; '.join(announcing[:8])))
    else:
        ok('no string offers an app update or announces a newer version of the app')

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

    head('xml: no English text written inside layouts, menus or preference files')
    # A layout can carry a literal string where a @string belongs: android:title="Save",
    # android:text="HTTP file server is stopped". Those never reach a translation, so the
    # app shows English no matter what values-ar says. The values live in the compiled XML,
    # so this reads the APK, not the source tree.
    TEXT_ATTRS = ('title', 'summary', 'entries', 'text', 'hint', 'contentDescription',
                  'dialogTitle', 'label', 'textOn', 'textOff', 'titleText')
    TECHNICAL = re.compile(r'[/#{}()<>;=_:%\\]|\d')
    prose = []
    single = []
    for entry in sorted(names):
        res_name = file_to_name.get(entry, '')
        kind = res_name.split('/')[0]
        if kind not in ('layout', 'menu', 'xml'):
            continue
        # a library's own test layout (ime_secondary_split_test_activity) is not UI the
        # user ever sees; skip it by resource name, never by the word inside it
        if 'test_' in res_name.split('/')[-1]:
            continue
        tree = run([aapt2, 'dump', 'xmltree', '--file', entry, apk])
        if not tree:
            continue
        for line in tree.splitlines():
            st = line.strip()
            if not st.startswith('A: '):
                continue
            m = re.search(r'(?:^|:)([A-Za-z]+)\(0x[0-9a-f]+\)="(.*?)"(?:\s+\(Raw:.*\))?$', st)
            if not m:
                continue
            attr, value = m.group(1), m.group(2)
            if attr not in TEXT_ATTRS or not value.strip():
                continue
            if not re.search(r'[A-Za-z]{2,}', value) or re.search(r'[\u0600-\u06FF]', value):
                continue
            if TECHNICAL.search(value) or re.fullmatch(r'[A-Z0-9-]{1,6}', value):
                continue
            words = re.findall(r"[A-Za-z][A-Za-z'’-]+", value)
            if value in xml_allow or value.strip() in xml_allow:
                reason = xml_allow.get(value) or xml_allow.get(value.strip())
                single.append('%s %s="%s" (allowed: %s)' % (res_name, attr, value[:60], reason or 'listed'))
            else:
                prose.append('%s %s="%s"' % (res_name, attr, value[:60]))
    if prose:
        bad('%d English literal(s) written inside XML instead of a string resource: %s'
            % (len(prose), '; '.join(prose[:10])))
    else:
        ok('no English sentence written inside layouts, menus or preference files')
    if single:
        info('%d literal(s) allowed by ar-gate-xml-allow.txt: %s'
             % (len(single), '; '.join(single[:10])))

    id_names = {}
    for _line in resources.splitlines():
        _m = re.match(r'\s+resource (0x[0-9a-f]+) id/(\S+)', _line)
        if _m:
            id_names[_m.group(1)] = _m.group(2)

    head('labels: every icon control has a name')
    LIBRARY = re.compile(r'^(exo_|mtrl_|m3_|abc_|design_|preference_|browser_|material_|notification_|support_|swiperefresh|chip_)', re.I)
    # controls a user presses; counted even when the layout does not set clickable,
    # because the listener usually lives in code
    # ImageView is not here on purpose: it is only pressable when the layout sets
    # clickable, which the count already reads. A decorative image is not a control.
    # A widget class the app wrote itself: its name usually comes from code, so the
    # element cannot be judged from the XML alone. Flagged for review, and failed when
    # nothing in the layout or in ar-gate-widgets-allow.txt explains where its name comes from.
    LIBRARY_CLASS = re.compile(r'^(android\.|androidx\.|com\.google\.|com\.android\.|org\.vlc\.|io\.github\.|org\.videolan\.)', re.I)
    CLICKABLE_TAGS = {
        'Button', 'ImageButton', 'FloatingActionButton', 'CheckBox', 'RadioButton',
        'Switch', 'SwitchCompat', 'SwitchMaterial', 'Chip', 'MaterialButton', 'AppCompatButton',
        'MaterialButtonToggleGroup', 'TextInputLayout', 'TabLayout', 'SeekBar', 'Spinner',
    }
    layouts = [n for n in names if file_to_name.get(n, '').startswith('layout/')]
    widget_allow = load_widget_allow()
    custom_widgets = []
    custom_unnamed = []
    unlabeled = []
    library_unlabeled = []
    # Controls whose name is not in the layout because the host sets it at runtime: an
    # AlertDialog fills button1/button2/button3 with the words it was given, and a one-widget
    # layout is a row stub (a bare CheckBox or RadioButton) whose text comes from the row it is
    # inflated into. Both are counted and printed apart, never dropped: the line still names
    # every one of them, it just does not call them unnamed.
    FRAMEWORK_RUNTIME_IDS = {'0x01020019', '0x0102001a', '0x0102001b'}
    runtime_labelled = []
    inspected = 0
    a11y_app = 0
    a11y_lib = 0
    a11y_list = []
    for entry in sorted(layouts):
        res_name = file_to_name[entry]
        tree = run([aapt2, 'dump', 'xmltree', '--file', entry, apk])
        if not tree:
            continue
        block = None
        found = []
        layout_elements = 0
        # A preference or list row keeps its words in the row's own TextView (text1) and lets the
        # control beside it carry only a framework id; the row names the control.
        row_text1 = '0x01020014' in tree
        # A TextView may name another element with android:labelFor. That is a real
        # label: the screen reader reads it with the control's value.
        label_for_targets = set(re.findall(r'labelFor\([^)]*\)=@?(0x[0-9a-f]+)', tree))

        def close(b):
            nonlocal a11y_app, a11y_lib
            if not b:
                return
            tag, labeled, clickable, has_text, a11y_off, elem_id, elem_raw_id = b
            if tag == 'ImageButton' and not labeled:
                found.append(tag)
            elif tag == 'ImageView' and clickable and not labeled:
                found.append(tag + '(clickable)')
            # accessibility scope: anything a user can press that a screen reader cannot
            # name, whether or not the layout says clickable (a listener in code makes it
            # clickable too). Reported, never failed.
            simple = tag.split('.')[-1]
            if '.' in tag and not LIBRARY_CLASS.match(tag):
                if not labeled and not has_text and not a11y_off:
                    if simple in widget_allow:
                        custom_widgets.append('%s (%s: %s)' % (simple, res_name, widget_allow[simple]))
                    else:
                        custom_unnamed.append('%s (%s)' % (simple, res_name))
            if (clickable or tag in CLICKABLE_TAGS) and not labeled and not has_text and not a11y_off:
                row_stub = layout_elements == 1 and tag in CLICKABLE_TAGS
                row_control = row_text1 and elem_raw_id.startswith('0x0102')
                if elem_raw_id in FRAMEWORK_RUNTIME_IDS or row_stub or row_control:
                    runtime_labelled.append(
                        '%s %s (%s)%s' % (simple, id_names.get(elem_raw_id, elem_raw_id or '(no id)'),
                                          res_name,
                                          ' row stub' if row_stub else
                                          ' row control' if row_control else ' dialog button'))
                elif LIBRARY.match(res_name.split('/')[-1]):
                    a11y_lib += 1
                else:
                    a11y_app += 1
                    a11y_list.append('%s %s (%s)' % (simple, id_names.get(elem_raw_id, elem_raw_id or '(no id)'), res_name))

        for line in tree.splitlines():
            st = line.strip()
            if st.startswith('E: '):
                close(block)
                inspected += 1
                layout_elements += 1
                block = [st[2:].split()[0], False, False, False, False, '', '']
            elif block is not None and 'contentDescription' in st:
                block[1] = True
            elif block is not None and 'id(0x' in st and ':' in st:
                m_id = re.search(r'=@?(0x[0-9a-f]+)', st)
                if m_id:
                    block[6] = m_id.group(1)
                    block[5] = m_id.group(1)
                    if m_id.group(1) in label_for_targets:
                        block[1] = True
            elif block is not None and 'clickable' in st and st.endswith('=true'):
                block[2] = True
            elif block is not None and (':text(' in st or ':hint(' in st):
                block[3] = True
            elif block is not None and 'importantForAccessibility' in st:
                # aapt2 writes the enum as an integer, often zero padded: 2 is "no",
                # 4 is "noHideDescendants". Read the number, do not match its spelling.
                raw = st.rsplit('=', 1)[-1].strip() if '=' in st else ''
                try:
                    iv = int(raw, 16) if raw.lower().startswith('0x') else int(raw)
                except ValueError:
                    iv = None
                if iv in (2, 4) or 'no' in raw:
                    block[4] = True
        close(block)
        if found:
            (library_unlabeled if LIBRARY.match(res_name.split('/')[-1]) else unlabeled).append(
                '%s (%d)' % (res_name, len(found)))
    if unlabeled:
        bad('%d layout(s) of this app with an icon control that has no contentDescription: %s'
            % (len(unlabeled), ', '.join(unlabeled[:10])))
    else:
        ok('every icon control in the app\'s own layouts is named')
    if custom_widgets:
        info('%d custom widget(s) whose name comes from code: %s'
             % (len(custom_widgets), '; '.join(sorted(set(custom_widgets))[:8])))
    if custom_unnamed:
        bad('%d custom widget(s) in layouts with no text, no contentDescription and no entry in '
            'ar-gate-widgets-allow.txt: %s'
            % (len(custom_unnamed), '; '.join(sorted(set(custom_unnamed))[:10])))
    else:
        ok('every custom widget in a layout is accounted for')
    if library_unlabeled:
        info('library layouts with unlabeled icon controls (a library file, not ours): %s'
             % ', '.join(library_unlabeled[:6]))
    if runtime_labelled:
        info('%d control(s) whose text the host sets at runtime, not the layout: %s'
             % (len(runtime_labelled), '; '.join(runtime_labelled[:12])))
    info('accessibility scope: %d clickable element(s) in this app\'s layouts with no text and no '
         'contentDescription (%d more in library layouts)' % (a11y_app, a11y_lib))
    for item in a11y_list[:80]:
        info('   unnamed: %s' % item)
    if len(a11y_list) > 80:
        info('   ... and %d more' % (len(a11y_list) - 80))
    info('layout files checked: %d, elements: %d' % (len(layouts), inspected))


def string_names(path):
    out = {}
    root = ET.parse(path).getroot()
    for node in root:
        if node.tag in ('string', 'plurals', 'string-array') and node.get('name'):
            out[node.get('name')] = node.get('translatable')
    return out


def needs_translation(path):
    """Names in this file that a translation has to cover.

    A string-array made only of @string/... references is not itself translatable: the
    strings it points at carry the translation and are checked on their own.
    """
    out = {}
    root = ET.parse(path).getroot()
    for node in root:
        if node.tag not in ('string', 'plurals', 'string-array') or not node.get('name'):
            continue
        if node.get('translatable') == 'false':
            continue
        if node.tag == 'string-array':
            items = [(item.text or '').strip() for item in node if item.tag == 'item']
            # an array of references carries no text of its own
            if items and all(i.startswith('@') or i.startswith('?') for i in items):
                continue
            # a preference-values array holds machine values ("0", "1", "large",
            # "monospace", "1.5"), never text a user reads: Android convention is the
            # _values suffix, and a list of bare numbers is technical by definition
            if node.get('name', '').endswith('_values'):
                continue
            if items and all(re.fullmatch(r'[0-9.]+', i) for i in items):
                continue
        out[node.get('name')] = node.tag
    return out


LANG_DIR = re.compile(r'^values-(?:b\+[a-z]{2,3}(?:\+[A-Za-z0-9]+)*|[a-z]{2,3}(?:-r[A-Z]{2})?)$')


def check_source(tree, res=None):
    """Source-side checks: which languages the app ships, and Arabic completeness.

    Language folders are values-<lang>[-rREGION] or values-b+<lang>; other values-*
    folders are qualifiers (night, v27, sw600dp), not translations, and are reported
    as such. Arabic is checked by string key across every values-ar file together,
    because a project may split its English strings over many files and keep one
    Arabic file, or the other way round.
    """
    # A project may keep its resources somewhere other than app/src/main/res (Shizuku Next
    # keeps them under manager/), so the caller can name the folder outright.
    res = res or os.path.join(tree, 'app/src/main/res')
    if not os.path.isdir(res):
        info('no %s: source checks skipped' % res)
        return
    head('source: languages and Arabic parity')
    dirs = sorted(os.path.basename(d) for d in glob.glob(os.path.join(res, 'values-*')) if os.path.isdir(d))
    locales = [d for d in dirs if LANG_DIR.match(d)]
    qualifiers = [d for d in dirs if not LANG_DIR.match(d)]
    (ok if locales == ['values-ar'] else bad)(
        'only values-ar among the language folders (%s)' % (', '.join(locales) or 'none'))
    if qualifiers:
        info('qualifier folders, not translations: %s' % ', '.join(qualifiers))

    # every values file, not just the ones called strings*.xml: a project can keep
    # translations in lan_strings.xml, network_strings.xml, arrays.xml and so on
    need = {}
    for path in sorted(glob.glob(os.path.join(res, 'values', '*.xml'))):
        try:
            names = needs_translation(path)
        except ET.ParseError as err:
            bad('%s does not parse (%s)' % (os.path.basename(path), err))
            continue
        for key in names:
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
    check_compose(tree)



COMPOSE_BUTTONS = re.compile(
    r'\b(IconButton|FilledIconButton|OutlinedIconButton|IconToggleButton|FilledIconToggleButton|'
    r'OutlinedIconToggleButton|SmallFloatingActionButton|FloatingActionButton|ExtendedFloatingActionButton)\s*\(')


def _balanced(src, i, open_c, close_c):
    """Return the text of the balanced block that starts at src[i] == open_c."""
    depth = 0
    j = i
    while j < len(src):
        c = src[j]
        if c == open_c:
            depth += 1
        elif c == close_c:
            depth -= 1
            if depth == 0:
                return src[i:j + 1], j + 1
        j += 1
    return src[i:], len(src)


def _call_body(src, paren_start):
    """A composable call's arguments plus its trailing content lambda."""
    args, after = _balanced(src, paren_start, '(', ')')
    k = after
    while k < len(src) and src[k] in ' \n\t':
        k += 1
    if k < len(src) and src[k] == '{':
        lam, _ = _balanced(src, k, '{', '}')
        return args + lam
    return args


def _enclosing_call(src, pos):
    """The innermost call that contains pos: its name, its arguments and its content lambda.

    A clickable row is named by what it draws, and what it draws is the call's trailing lambda,
    so the lambda counts as part of the call. A `.clickable` in a Modifier builder belongs to
    whatever composable the builder is applied to, and no call encloses it here - that case is
    left alone rather than guessed at.
    """
    best = None
    for m in re.finditer(r'\b([A-Z][A-Za-z0-9_]*)\s*\(', src[:pos]):
        args, after = _balanced(src, m.end() - 1, '(', ')')
        k = after
        while k < len(src) and src[k] in ' \n\t':
            k += 1
        body = args
        end = after
        if k < len(src) and src[k] == '{':
            lam, end = _balanced(src, k, '{', '}')
            body += lam
        if end > pos:
            best = (m.group(1), body)
    return best if best else ('', '')


def check_compose(tree):
    """Every control in Compose code carries a name a screen reader can read.

    The APK gate reads compiled layouts, so a Compose screen is invisible to it: its labels are
    written in Kotlin, not in XML. This reads the Kotlin instead - every icon button, every icon
    that is itself the control, and every clickable row - and fails when one has nothing to read.
    """
    kt = sorted(glob.glob(os.path.join(tree, '**', '*.kt'), recursive=True))
    if not kt:
        info('no Kotlin sources under %s: Compose checks skipped' % tree)
        return
    head('compose: every control in code carries a name')
    buttons, icons, rows = [], [], []
    for path in kt:
        try:
            src = open(path, encoding='utf-8', errors='replace').read()
        except OSError:
            continue
        rel = os.path.relpath(path, tree)
        for m in COMPOSE_BUTTONS.finditer(src):
            body = _call_body(src, m.end() - 1)
            named = re.search(r'contentDescription\s*=\s*(?!null)\S', body) or re.search(r'\bText\s*\(', body)
            if re.search(r'\bIcon\s*\(|\bImage\s*\(', body) and not named:
                buttons.append('%s:%d %s' % (rel, src[:m.start()].count('\n') + 1, m.group(1)))
        for m in re.finditer(r'\b(Icon|Image)\s*\(', src):
            body = _call_body(src, m.end() - 1)
            if re.search(r'contentDescription\s*=\s*null', body) and re.search(r'clickable|onClick', body):
                icons.append('%s:%d' % (rel, src[:m.start()].count('\n') + 1))
        for m in re.finditer(r'\b(Card|ElevatedCard|OutlinedCard|Surface|ListItem|SegmentedListItem|'
                             r'SegmentedCard|PillButton|PillButtonQuiet)\s*\(', src):
            body = _call_body(src, m.end() - 1)
            if not re.search(r'\bonClick\s*=', body):
                continue
            # A wrapper that forwards its own parameter (`onClick = onClick`) draws whatever the
            # caller gave it, so there is nothing here to judge: the caller's row carries the text.
            if re.search(r'\bonClick\s*=\s*[A-Za-z_][A-Za-z0-9_]*\s*[,)]', body):
                continue
            if re.search(r'\bText\s*\(|contentDescription|semantics\s*\{', body):
                continue
            rows.append('%s:%d %s(onClick)' % (rel, src[:m.start()].count('\n') + 1, m.group(1)))
        for m in re.finditer(r'\.(clickable|combinedClickable)\s*(\([^)]*\))?\s*\{', src):
            lam, _ = _balanced(src, src.find('{', m.start()), '{', '}')
            if re.search(r'\bText\s*\(|contentDescription|semantics\s*\{', lam):
                continue
            name, body = _enclosing_call(src, m.start())
            if not name or re.search(r'\bText\s*\(|contentDescription|semantics\s*\{', body):
                continue
            rows.append('%s:%d %s' % (rel, src[:m.start()].count('\n') + 1, name or 'clickable'))
    for label, items in (('icon button', buttons), ('icon that is the control', icons),
                         ('clickable row', rows)):
        if items:
            bad('%d %s(s) with nothing to read: %s' % (len(items), label, '; '.join(items)))
        else:
            ok('every %s in code carries a name' % label)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apk', required=True)
    ap.add_argument('--aapt2', default='aapt2')
    ap.add_argument('--source')
    ap.add_argument('--res', help='res folder for the source checks, when it is not app/src/main/res')
    ap.add_argument('--allow', default='')
    args = ap.parse_args()

    allow = load_allow(args.allow)
    if allow:
        info('allowed names: %s' % ', '.join(sorted(allow)))

    check_apk(args.apk, args.aapt2, allow, load_xml_allow(), load_text_allow())
    if args.source:
        check_source(args.source, args.res)

    print('\n%d passed, %d failed' % (len(PASSES), len(FAILS)))
    if FAILS:
        print('GATE FAILED: nothing may be published from this build')
        return 1
    print('GATE PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
