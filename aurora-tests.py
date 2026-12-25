#!/usr/bin/env python3
"""Read the Aurora Store unit-test results; any failure fails the build."""
import glob
import sys
import xml.etree.ElementTree as ET

files = glob.glob('app/build/test-results/testVanillaReleaseUnitTest/*.xml')
if not files:
    sys.exit('no test results: the test task did not run')
total = failed = skipped = 0
bad = []
for f in files:
    for case in ET.parse(f).getroot().iter('testcase'):
        total += 1
        if case.find('skipped') is not None:
            skipped += 1
            continue
        if case.find('failure') is not None or case.find('error') is not None:
            failed += 1
            bad.append('%s.%s' % (case.get('classname'), case.get('name')))
print('tests: %d, failed: %d, skipped: %d' % (total, failed, skipped))
for b in bad[:20]:
    print('  FAILED: ' + b)
sys.exit('unit tests failed' if failed else 0)
