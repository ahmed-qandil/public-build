#!/usr/bin/env python3
"""Count the unit test results the build actually produced."""
import glob, sys, xml.etree.ElementTree as ET
t = f = e = s = 0
files = glob.glob('app/build/test-results/testDebugUnitTest/*.xml')
for p in files:
    r = ET.parse(p).getroot()
    t += int(r.get('tests', 0)); f += int(r.get('failures', 0))
    e += int(r.get('errors', 0)); s += int(r.get('skipped', 0))
print('TESTS: %d run, %d failed, %d errors, %d skipped, in %d suites' % (t, f, e, s, len(files)))
sys.exit(1 if (f or e) else 0)
