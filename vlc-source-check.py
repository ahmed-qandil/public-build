#!/usr/bin/env python3
"""Source checks for the VLC 3.7.2-ar3 tree (ar2 baseline + the approved changes)."""
import sys, glob, os, re
import xml.etree.ElementTree as ET
root = sys.argv[1]
fails = []
def check(name, ok):
    print(('PASS  ' if ok else 'FAIL  ') + name)
    if not ok: fails.append(name)

def read(p): return open(os.path.join(root, p), encoding='utf-8').read()
def exists(p): return os.path.exists(os.path.join(root, p))

# 1. the removed screens are gone and nothing references them
gone = ['application/vlc-android/res/layout/about_feedback_activity.xml',
        'application/vlc-android/res/layout/about_authors_activity.xml',
        'application/vlc-android/res/layout/about_authors_item.xml',
        'application/vlc-android/src/org/videolan/vlc/gui/FeedbackActivity.kt',
        'application/vlc-android/src/org/videolan/vlc/gui/AuthorsActivity.kt']
check('feedback and authors screens deleted', not any(exists(p) for p in gone))
code = []
for p in glob.glob(os.path.join(root, 'application/**/*'), recursive=True):
    if os.path.isfile(p) and p.endswith(('.kt', '.java', '.xml', '.gradle')):
        code.append(open(p, encoding='utf-8', errors='replace').read())
blob = '\n'.join(code)
check('no reference to FeedbackActivity', 'FeedbackActivity' not in blob)
check('no reference to AuthorsActivity', 'AuthorsActivity' not in blob)

# 2. the unwanted strings are gone
vals = read('application/resources/src/main/res/values/strings.xml')
vals_ar = read('application/resources/src/main/res/values-ar/strings.xml')
for name in ('about', 'rate_us', 'authors'):
    check('string %s removed from both files' % name,
          ('name="%s"' % name) not in vals and ('name="%s"' % name) not in vals_ar)

# 3. English text inside our layouts: the two widget strings now point at resources
w = read('application/vlc-android/res/layout/widget_macro.xml')
check('widget_macro uses @string/track and @string/artist',
      '@string/track' in w and '@string/artist' in w and 'android:text="Track"' not in w and 'android:text="Author"' not in w)

# 4. the label pass: every added label is present
labels = [
 ('application/vlc-android/res/layout/audio_player.xml', 'audio_forward_10'),
 ('application/vlc-android/res/layout/audio_player.xml', 'audio_rewind_10'),
 ('application/vlc-android/res/layout/audio_player.xml', 'hinge_go_left'),
 ('application/vlc-android/res/layout/audio_player.xml', 'hinge_go_right'),
 ('application/vlc-android/res/layout-land/audio_player.xml', 'audio_forward_10'),
 ('application/vlc-android/res/layout-land/audio_player.xml', 'audio_rewind_10'),
 ('application/vlc-android/res/layout/bookmarks.xml', 'bookmark_forward_10'),
 ('application/vlc-android/res/layout/bookmarks.xml', 'bookmark_rewind_10'),
 ('application/vlc-android/res/layout/player.xml', 'hinge_go_left'),
 ('application/vlc-android/res/layout/player_hud.xml', 'player_overlay_forward'),
 ('application/vlc-android/res/layout/player_hud.xml', 'player_overlay_rewind'),
 ('application/television/src/main/res/layout/tv_audio_player.xml', 'button_play'),
 ('application/television/src/main/res/layout/tv_audio_player.xml', 'button_repeat'),
 ('application/television/src/main/res/layout/tv_audio_player.xml', 'button_shuffle'),
 ('application/television/src/main/res/layout/tv_audio_player.xml', 'playback_speed_quick_action'),
 ('application/television/src/main/res/layout/tv_audio_player.xml', 'sleep_quick_action'),
 ('application/vlc-android/res/layout/widget_content_full_player.xml', 'seek_forward'),
 ('application/vlc-android/res/layout/widget_content_full_player.xml', 'seek_rewind'),
 ('application/vlc-android/res/layout/title_list_view.xml', 'action_button'),
 ('application/vlc-android/res/layout/player_remote_control.xml', 'close_button'),
 ('application/vlc-android/res/layout/ab_repeat_controls.xml', 'ab_repeat_add_marker'),
 ('application/vlc-android/res/layout/dialog_playback_speed.xml', 'playback_speed_seek'),
 ('application/vlc-android/res/layout/audio_playlist_tips.xml', 'plTipsTimeline'),
]
missing = []
for path, eid in labels:
    s = read(path)
    m = re.search(r'android:id="@\+id/%s"[^\n]*\n((?:\s*android:[^\n]*\n)*)' % re.escape(eid), s)
    if not m or 'contentDescription' not in m.group(1):
        missing.append('%s:%s' % (path.split('/')[-1], eid))
check('%d icon controls carry a contentDescription' % len(labels), not missing)
if missing: print('   missing:', ', '.join(missing))

a11y_off = ['only_favs_checkbox', 'show_all_artist_checkbox', 'show_all_files_checkbox',
            'show_hidden_files_checkbox', 'show_track_numbers_checkbox']
s = read('application/vlc-android/res/layout/dialog_display_settings.xml')
check('the five preference checkboxes are skipped by the reader',
      all(re.search(r'android:id="@\+id/%s"[^\n]*\n((?:\s*android:[^\n]*\n)*)' % n, s) and
          'importantForAccessibility="no"' in re.search(r'android:id="@\+id/%s"[^\n]*\n((?:\s*android:[^\n]*\n)*)' % n, s).group(1)
          for n in a11y_off))

# 5. new strings exist in both files
for n in ('a11y_forward_10', 'a11y_rewind_10', 'a11y_repeat', 'a11y_shuffle', 'a11y_move_left',
          'a11y_move_right', 'a11y_ab_marker', 'a11y_sleep_timer', 'a11y_timeline', 'a11y_see_all'):
    check('string %s in values and values-ar' % n,
          ('name="%s"' % n) in vals and ('name="%s"' % n) in vals_ar)

# 6. languages: only values and values-ar carry strings
dirs = {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(root, 'application/**/res/values*/strings.xml'), recursive=True)}
check('UI translations are values + values-ar only (%s)' % ', '.join(sorted(dirs)), dirs == {'values', 'values-ar'})

# 7. every XML in the tree parses
bad = []
xmls = glob.glob(os.path.join(root, 'application/**/*.xml'), recursive=True)
for p in xmls:
    try: ET.parse(p)
    except Exception as e: bad.append('%s: %s' % (p, e))
check('XML parse: %d files' % len(xmls), not bad)
for b in bad[:5]: print('   ', b)

print('\n%d checks, %d failed' % (len(labels) + 20, len(fails)))
if fails:
    print('SOURCE CHECK FAILED'); sys.exit(1)
print('SOURCE CHECK PASSED')
