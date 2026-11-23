SKIPUNZIP=0
ui_print "- Lyra hasRemote Fix"

STOCK=/product/app/LyraSdkSpp/LyraSdkSpp.apk
CUR_VER=$(dumpsys package com.xiaomi.continuity.sdkapp | grep -m1 versionName= | cut -d= -f2)
ui_print "- LyraSdkSpp on device: ${CUR_VER:-not found}"

if [ -f "$MODPATH/build.info" ] && [ -f "$STOCK" ]; then
  WANT=$(grep '^stock_sha256=' "$MODPATH/build.info" | cut -d= -f2)
  DONE=$(grep '^patched_sha256=' "$MODPATH/build.info" | cut -d= -f2)
  HAVE=$(sha256sum "$STOCK" | cut -d' ' -f1)
  if [ "$HAVE" = "$WANT" ]; then
    ui_print "- Stock APK matches this build"
  elif [ "$HAVE" = "$DONE" ]; then
    ui_print "- Patched APK already active (updating module)"
  else
    abort "! $STOCK differs from the APK this module was built from. Rebuild it from your own device (see README)."
  fi
fi

set_perm_recursive $MODPATH 0 0 0755 0644
ui_print "- Reboot to apply"
