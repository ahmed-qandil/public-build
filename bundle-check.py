#!/usr/bin/env python3
"""Checks to run on ANY change bundle before it is applied, on top of the bundle's own verify.py.

    python3 bundle-check.py /path/to/tree

Fails when
  1. a string in values/*.xml (the default, English file) holds Arabic text: the English UI
     would show Arabic to anyone using the app in English;
  2. a key defined in values/*.xml is referenced nowhere in app/src (dead weight shipped to
     every user) — the project's own StringGovernanceTest enforces the same rule;
  3. the same key is defined twice in values/*.xml (the last one silently wins).
"""
import os
import re
import sys
import xml.etree.ElementTree as ET

ARABIC = re.compile(r'[\u0600-\u06FF]')
JAVA_REF = re.compile(r'R\.(?:string|plurals|array)\.([A-Za-z0-9_]+)')
XML_REF = re.compile(r'@(?:string|array|plurals)/([A-Za-z0-9_]+)')
DEFS = ('string', 'plurals', 'string-array')


def defs_in(values_dir):
    out = {}
    dups = []
    for name in sorted(os.listdir(values_dir)):
        if not name.endswith('.xml'):
            continue
        path = os.path.join(values_dir, name)
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as err:
            print('  ! %s does not parse (%s)' % (name, err))
            continue
        for node in root:
            if node.tag not in DEFS or not node.get('name'):
                continue
            key = node.get('name')
            if key in out:
                dups.append('%s (%s and %s)' % (key, out[key][0], name))
            out[key] = (name, ''.join(node.itertext()))
    return out, dups


def references(src_dir):
    refs = set()
    for root, _dirs, files in os.walk(src_dir):
        if '/build' in root:
            continue
        for fn in files:
            if not fn.endswith(('.java', '.kt', '.xml')):
                continue
            try:
                text = open(os.path.join(root, fn), encoding='utf-8', errors='ignore').read()
            except OSError:
                continue
            refs.update(JAVA_REF.findall(text))
            refs.update(XML_REF.findall(text))
    return refs


def main():
    tree = sys.argv[1] if len(sys.argv) > 1 else '.'
    values = os.path.join(tree, 'app/src/main/res/values')
    src = os.path.join(tree, 'app/src')
    if not os.path.isdir(values):
        sys.exit('no app/src/main/res/values in %s' % tree)

    keys, dups = defs_in(values)
    arabic = sorted('%s (%s)' % (k, f) for k, (f, v) in keys.items() if ARABIC.search(v))
    refs = references(src)
    dead = sorted(k for k in keys if k not in refs)

    print('default keys: %d | referenced: %d' % (len(keys), len(keys) - len(dead)))
    if arabic:
        print('FAIL %d default string(s) hold Arabic text in the English file: %s'
              % (len(arabic), ', '.join(arabic[:12])))
    if dead:
        print('FAIL %d key(s) are referenced nowhere: %s' % (len(dead), ', '.join(dead[:12])))
    if dups:
        print('FAIL %d duplicate definition(s): %s' % (len(dups), ', '.join(dups[:8])))
    if arabic or dead or dups:
        return 1
    print('PASS: no Arabic in the default strings, no dead keys, no duplicates')
    return 0


if __name__ == '__main__':
    sys.exit(main())
