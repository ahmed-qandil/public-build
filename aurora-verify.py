#!/usr/bin/env python3
"""فحص الشجرة بعد تطبيق الحزمة: لغات، تحديث ذاتي، عربي، تسميات، وحاجات ممنوعة.

الاستخدام:
    python3 verify.py --tree /path/to/aurora-store-arabic
"""
import argparse
import os
import re
import sys

FAILS = []
PASSES = []


def ok(message):
    PASSES.append(message)


def bad(message):
    FAILS.append(message)


def read(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def kotlin_files(root):
    for base, _, files in os.walk(os.path.join(root, "app")):
        for name in files:
            if name.endswith(".kt"):
                yield os.path.join(base, name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tree", default=".")
    args = parser.parse_args()
    root = os.path.abspath(args.tree)
    main_res = os.path.join(root, "app/src/main/res")

    # 1. languages: Arabic and English only
    allowed = {"values", "values-ar", "values-night"}
    if not os.path.isdir(main_res):
        bad("app/src/main/res is missing")
    else:
        extra = sorted(d for d in os.listdir(main_res)
                       if d.startswith("values") and d not in allowed)
        if extra:
            bad("extra locale directories in app/src/main/res: " + ", ".join(extra))
        else:
            ok("app resources carry Arabic and English only (values, values-ar)")
    for base, dirs, _ in os.walk(os.path.join(root, "app/src")):
        for d in list(dirs):
            if d.startswith("values-") and d not in ("values-ar", "values-night"):
                bad("extra locale directory outside main: " + os.path.join(base, d))
    build = os.path.join(root, "app/build.gradle.kts")
    if os.path.isfile(build):
        text = read(build)
        if "localeFilters" in text and '"ar"' in text and '"en"' in text:
            ok("build.gradle.kts filters locales to ar + en (library locales are dropped)")
        else:
            bad("build.gradle.kts has no locale filter for ar + en")
    else:
        bad("app/build.gradle.kts is missing")

    # 2. no trace of self-update
    pattern = re.compile(r"(?i)(self[\s_-]?update|updates_self|deleteSelfUpdate|finalizeStaleSelfUpdate)")
    hits = []
    for path in list(kotlin_files(root)):
        for number, line in enumerate(read(path).splitlines(), 1):
            if pattern.search(line):
                hits.append("%s:%d" % (os.path.relpath(path, root), number))
    for base, _, files in os.walk(main_res):
        for name in files:
            if not name.endswith(".xml"):
                continue
            path = os.path.join(base, name)
            for number, line in enumerate(read(path).splitlines(), 1):
                if pattern.search(line):
                    hits.append("%s:%d" % (os.path.relpath(path, root), number))
    if hits:
        bad("self-update references remain: " + ", ".join(hits[:10]))
    else:
        ok("no self-update code, strings or comments remain")

    # 3. Arabic completeness across every values file
    def parse_strings(path):
        text = read(path)
        strings = {}
        for match in re.finditer(r"<string\s+([^>]*)>(.*?)</string>", text, re.S):
            name = re.search(r'name="([^"]+)"', match.group(1))
            if name:
                strings[name.group(1)] = ("translatable=\"false\"" in match.group(1), match.group(2))
        plurals = {}
        for match in re.finditer(r"<plurals\s+([^>]*)>(.*?)</plurals>", text, re.S):
            name = re.search(r'name="([^"]+)"', match.group(1))
            if name:
                items = dict(re.findall(r'<item quantity="([^"]+)"[^>]*>(.*?)</item>', match.group(2), re.S))
                plurals[name.group(1)] = ("translatable=\"false\"" in match.group(1), items)
        arrays = {}
        for match in re.finditer(r"<string-array\s+([^>]*)>(.*?)</string-array>", text, re.S):
            name = re.search(r'name="([^"]+)"', match.group(1))
            if name:
                arrays[name.group(1)] = ("translatable=\"false\"" in match.group(1),
                                          re.findall(r"<item[^>]*>(.*?)</item>", match.group(2), re.S))
        return strings, plurals, arrays

    values_dir = os.path.join(main_res, "values")
    arabic_dir = os.path.join(main_res, "values-ar")
    checked_files = 0
    missing_total = []
    placeholder_total = []
    for name in sorted(os.listdir(values_dir)):
        if not name.endswith(".xml"):
            continue
        en_path = os.path.join(values_dir, name)
        ar_path = os.path.join(arabic_dir, name)
        en_s, en_p, en_a = parse_strings(en_path)
        translatable_here = any(not flag for flag, _ in en_s.values()) or \
            any(not flag for flag, _ in en_p.values()) or \
            any(not flag and not (items and all(i.strip().startswith("@string/") for i in items))
                for flag, items in en_a.values())
        if not translatable_here:
            continue
        if not os.path.isfile(ar_path):
            bad("values-ar/%s is missing (whole resource file not translated)" % name)
            continue
        checked_files += 1
        ar_s, ar_p, ar_a = parse_strings(ar_path)
        for key, (not_translatable, body) in en_s.items():
            if not_translatable:
                continue
            if key not in ar_s:
                missing_total.append("%s:%s" % (name, key))
            else:
                if sorted(re.findall(r"%\d+\$[sd]", body)) != sorted(re.findall(r"%\d+\$[sd]", ar_s[key][1])):
                    placeholder_total.append("%s:%s" % (name, key))
        for key, (not_translatable, items) in en_p.items():
            if not_translatable:
                continue
            if key not in ar_p:
                missing_total.append("%s:plurals/%s" % (name, key))
            else:
                for quantity in items:
                    if quantity not in ar_p[key][1]:
                        missing_total.append("%s:plurals/%s[%s]" % (name, key, quantity))
        for key, (not_translatable, items) in en_a.items():
            if not_translatable:
                continue
            # an array of @string references is translated through the strings themselves
            if items and all(item.strip().startswith("@string/") for item in items):
                continue
            if key not in ar_a or len(ar_a[key][1]) != len(items):
                missing_total.append("%s:array/%s" % (name, key))
    if missing_total:
        bad("Arabic is incomplete: " + ", ".join(missing_total[:12]))
    else:
        ok("Arabic covers every translatable string, plural and array in all %d values files" % checked_files)
    if placeholder_total:
        bad("placeholder mismatch between Arabic and English: " + ", ".join(placeholder_total[:12]))
    else:
        ok("no placeholder mismatch between the two languages")

    # 4. every interactive element carries a label
    unlabelled = []
    hardcoded = []
    for path in kotlin_files(root):
        lines = read(path).splitlines()
        for index, line in enumerate(lines):
            if "IconButton(" in line:
                block = "\n".join(lines[index:index + 14])
                if "contentDescription = null" in block and block.count("contentDescription") == 1:
                    unlabelled.append("%s:%d" % (os.path.relpath(path, root), index + 1))
            if re.search(r'contentDescription\s*=\s*"', line):
                hardcoded.append("%s:%d" % (os.path.relpath(path, root), index + 1))
    if unlabelled:
        bad("icon buttons without a label: " + ", ".join(unlabelled[:10]))
    else:
        ok("every icon button has a screen-reader label")
    if hardcoded:
        bad("hardcoded English contentDescription: " + ", ".join(hardcoded[:10]))
    else:
        ok("no hardcoded contentDescription text left in the code")

    # 5. nothing about / developer info / logs / reports / telemetry / outbound links
    about_files = [os.path.relpath(p, root) for p in kotlin_files(root)
                   if re.search(r"(?i)(AboutScreen|AboutDialog|AboutActivity)", os.path.basename(p))]
    if about_files:
        bad("about screen files present: " + ", ".join(about_files))
    else:
        ok("no about screen or about dialog in the source")

    forbidden_strings = re.compile(
        r"(?i)(bug report|crash report|send logs|report a problem|rate this app|"
        r"follow us|join us on telegram|donate|liberapay|paypal\.me|patreon|xda-developers)")
    found = []
    for base, _, files in os.walk(main_res):
        for name in files:
            if not name.endswith(".xml"):
                continue
            path = os.path.join(base, name)
            for number, line in enumerate(read(path).splitlines(), 1):
                if forbidden_strings.search(line):
                    found.append("%s:%d" % (os.path.relpath(path, root), number))
    if found:
        bad("forbidden strings (report / donate / community links): " + ", ".join(found[:10]))
    else:
        ok("no bug-report, donation or community links in the resources")

    link_hosts = re.compile(
        r"(?i)https?://[^\s\"]*(gitlab\.com|t\.me/|telegram\.org|xda-developers|paypal|liberapay|patreon)")
    link_hits = []
    for path in kotlin_files(root):
        relative = os.path.relpath(path, root)
        if "/preview/" in relative.replace(os.sep, "/"):
            continue  # design-time sample data, never shown in the app
        for number, line in enumerate(read(path).splitlines(), 1):
            if link_hosts.search(line):
                link_hits.append("%s:%d" % (relative, number))
    if link_hits:
        bad("outbound community/donation links in the code: " + ", ".join(link_hits[:10]))
    else:
        ok("no outbound community or donation links in the code")

    telemetry = re.compile(r"(?i)(firebase|crashlytics|sentry|play-services-analytics|datadog|amplitude|mixpanel)")
    telemetry_hits = []
    for name in ("app/build.gradle.kts", "gradle/libs.versions.toml", "build.gradle.kts"):
        path = os.path.join(root, name)
        if os.path.isfile(path):
            for number, line in enumerate(read(path).splitlines(), 1):
                if telemetry.search(line):
                    telemetry_hits.append("%s:%d" % (name, number))
    if telemetry_hits:
        bad("telemetry or crash-reporting dependencies: " + ", ".join(telemetry_hits))
    else:
        ok("no telemetry or crash-reporting dependency")

    log_screens = [os.path.relpath(p, root) for p in kotlin_files(root)
                   if re.search(r"(?i)(Logs?Screen|Logs?Activity)\.kt$", os.path.basename(p))]
    if log_screens:
        bad("log screen files present: " + ", ".join(log_screens))
    else:
        ok("no log screen in the source")

    # 6. the two removed strings and the new label
    en = read(os.path.join(values_dir, "strings.xml"))
    ar = read(os.path.join(arabic_dir, "strings.xml"))
    if "updates_self_header" in en or "updates_self_header" in ar:
        bad("updates_self_header is still in the strings")
    else:
        ok("the self-update strings are gone from both languages")
    if 'name="scroll_hint"' in en and 'name="scroll_hint"' in ar:
        ok("the scroll hint label exists in both languages")
    else:
        bad("scroll_hint string is missing in one of the two languages")

    print("PASS")
    for message in PASSES:
        print("  [ok]   " + message)
    if FAILS:
        print("\nFAIL")
        for message in FAILS:
            print("  [FAIL] " + message)
        sys.exit(1)
    print("\nall checks passed")


if __name__ == "__main__":
    main()
