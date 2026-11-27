SKIPUNZIP=0
ui_print "- Lyra hasRemote Fix"

STOCK=/product/app/LyraSdkSpp/LyraSdkSpp.apk
OLD_INFO=/data/adb/modules/lyra_hasremote_fix/build.info
info() { grep "^$1=" "$2" 2>/dev/null | cut -d= -f2; }

CUR_VER=$(dumpsys package com.xiaomi.continuity.sdkapp | grep -m1 versionName= | cut -d= -f2)
SVC_VER=$(dumpsys package com.xiaomi.mi_connect_service | grep -m1 versionName= | cut -d= -f2)
ui_print "- LyraSdkSpp now:        ${CUR_VER:-not found}"
ui_print "- mi_connect_service:    ${SVC_VER:-not found}"
ui_print "- Build mode:            $(info mode "$MODPATH/build.info")"

if [ -f "$MODPATH/build.info" ] && [ -f "$STOCK" ]; then
  WANT=$(info stock_sha256 "$MODPATH/build.info")
  DONE=$(info patched_sha256 "$MODPATH/build.info")
  HAVE=$(sha256sum "$STOCK" | cut -d' ' -f1)
  if [ "$HAVE" = "$WANT" ]; then
    ui_print "- Stock APK matches this build"
  elif [ "$HAVE" = "$DONE" ]; then
    ui_print "- This APK is already active (reinstall)"
  elif [ "$(info stock_sha256 "$OLD_INFO")" = "$WANT" ]; then
    ui_print "- Upgrading an earlier build made from the same stock APK"
  else
    abort "! $STOCK differs from the APK this module was built from. Rebuild it from your own device (see README)."
  fi
fi

# Module files appear with a 1970 mtime, so PackageManager keeps its cached parse of the old
# APK (wrong version, old metadata). Drop the cache entry; it is rebuilt on boot.
rm -f /data/system/package_cache/*/LyraSdkSpp-*

set_perm_recursive $MODPATH 0 0 0755 0644
ui_print "- Reboot to apply"
