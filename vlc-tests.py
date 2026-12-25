#!/usr/bin/env python3
import glob, xml.etree.ElementTree as ET, sys
files = glob.glob('verification/position/build/test-results/test/*.xml')
t = f = s = 0
for p in files:
    r = ET.parse(p).getroot()
    t += int(r.get('tests', 0)); f += int(r.get('failures', 0)) + int(r.get('errors', 0)); s += int(r.get('skipped', 0))
print('tests: %d, failed: %d, skipped: %d' % (t, f, s))
if t == 0 or f != 0:
    print('TEST GATE FAILED'); sys.exit(1)
print('TEST GATE PASSED')
