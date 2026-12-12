# Lyra hasRemote Fix

Module KernelSU / Magisk sửa lỗi `com.android.phone` crash liên tục trên các ROM port HyperOS 4 (Android 17). Đã thử trên Redmi K40S / POCO F4 (`munch`), ROM port `OS4.0.24.0.XKKCNXM` (dựng từ ROM gốc hongkong `OS4.0.29.0.XFRCNXM`), ReSukiSU.

*A KernelSU/Magisk module that stops `com.android.phone` from crash-looping on HyperOS 4 ports whose TeleService is newer than their `LyraSdkSpp` (continuity SDK). Every crash drops both SIMs for several seconds. v2 swaps in the donor ROM's untouched LyraSdkSpp; v1 patches the missing method into the old one.*

## Triệu chứng

- SIM, nhất là SIM sóng yếu, hay mất sóng vài giây đến vài chục giây.
- `logcat -b crash` có dòng:

```
FATAL EXCEPTION: main
Process: com.android.phone
java.lang.NoSuchMethodError: No virtual method hasRemote()Z in class
    Lcom/xiaomi/continuity/networking/TrustedDeviceInfo; ...
  at com.android.services.telephony.relay.phonecall.PhoneContinuityController.updateRelayService
```

Lỗi này xuất hiện mỗi khi một thiết bị Xiaomi liên thông (cùng tài khoản, ở gần) báo online. Trên máy thử, nó xảy ra 17 lần một ngày.

## Nguyên nhân

ROM port cập nhật TeleService và `mi_connect_service` lên bản của HyperOS 4 (`mi_connect_service` 6.0.434), nhưng vẫn giữ thư viện `LyraSdkSpp` (`com.xiaomi.continuity.sdkapp`) bản cũ 5.0.136. TeleService gọi `TrustedDeviceInfo.hasRemote()`, mà bản 5.0.136 không có hàm này.

Trên máy thử có 13 app gọi vào `com.xiaomi.continuity.*`. 10 app tự đóng gói SDK riêng nên không phụ thuộc vào Lyra. Chỉ 3 app dùng thư viện Lyra dùng chung (`continuity_sdk_app`): TeleService, BluetoothExtension, MiuiAudioMonitor. Trong cả 3, `hasRemote()` là hàm **duy nhất** bị thiếu.

## Hai cách sửa

| | v2: `donor` (khuyên dùng) | v1: `patch` |
|---|---|---|
| Làm gì | Thay bằng `LyraSdkSpp.apk` **nguyên bản** của ROM gốc (trên máy thử là 6.0.434.10, trùng phiên bản với `mi_connect_service`) | Thêm `hasRemote()` vào `LyraSdkSpp.apk` 5.0.136 của chính máy |
| Cần | APK Lyra của ROM gốc mà ROM port dựng từ đó | Chỉ cần máy của bạn, cộng apktool |
| Chữ ký | Donor có đủ ABI: không sửa byte nào, chữ ký Xiaomi hợp lệ hoàn toàn. Donor chỉ có arm64: thêm thư viện 32-bit, chữ ký gốc được giữ như chế độ patch | Chữ ký gốc được giữ, nhưng dex đã đổi (PackageManager không kiểm tra nội dung APK hệ thống) |
| Đồng bộ | Thư viện khớp phiên bản với phía dịch vụ, có đủ 549 API mới của bản 6.x | Chỉ thêm đúng một hàm |

Bản vá v1:

```java
public boolean hasRemote() { return (mMediumTypes & 0x40000) == 0x40000; }  // MediumType.REMOTE
```

viết theo đúng kiểu `hasWlan()`/`hasBle()`/`hasP2p()`. Smali nằm ở [`patch/TrustedDeviceInfo.hasRemote.smali`](patch/TrustedDeviceInfo.hasRemote.smali). `build.py` chỉ thay `classes.dex`, giữ nguyên mọi entry khác (`.so` căn lề 4096) và ghép lại APK Signing Block gốc.

Cả hai cách đều thay thư mục `oat/` cũ bằng `.replace`. `com.android.phone` chạy bằng uid 1001 (không phải uid app), nên KernelSU không gỡ mount module khỏi nó.

## Build

Repo **không chứa APK nào của Xiaomi**.

```sh
adb pull /product/app/LyraSdkSpp/LyraSdkSpp.apk input/

# v2: donor. Lấy LyraSdkSpp.apk từ /product/app/LyraSdkSpp/ trong product.img của ROM gốc
python build.py input/LyraSdkSpp.apk --donor donor/LyraSdkSpp.apk

# v1: patch
python build.py input/LyraSdkSpp.apk --apktool path/to/apktool.jar

# -> build/LyraHasRemoteFix-v2.0.zip
```

Cần Python 3.8+ và Java 11+; chế độ patch cần thêm [apktool](https://apktool.org/).
- Từ v2.1, nếu APK donor chỉ có thư viện arm64 (ROM gốc là máy 64-bit thuần) còn máy bạn có cả ABI 32-bit, `build.py` chép thêm `lib/armeabi-v7a/*.so` từ APK của máy vào APK donor (`mode=donor+lib32`, giữ nguyên APK Signing Block). Thiếu bước này, PackageManager loại gói mỗi khi phải xác định lại ABI (lần boot đầu, đổi build fingerprint, mất thiết lập gói): `Failed to scan /product/app/LyraSdkSpp: The multiArch app's native libs don't support all the natively supported ABIs of the device`. Khi đó `continuity_sdk_app` biến mất và `com.android.phone` crash với `NoClassDefFoundError: com.qti.extphone.ExtTelephonyManager`. Tắt `multiArch` trong manifest không dùng được: `Shared library with native libs must be multiarch`.
- Chế độ `donor` dừng nếu APK donor không có `hasRemote()`, không có thư viện arm64, hoặc **không cùng chứng chỉ ký** với APK trên máy.
- Chế độ `patch` dừng nếu APK đã có sẵn `hasRemote()` hoặc cấu trúc class không như mong đợi.

Lấy `product.img` từ OTA (`payload.bin`): dùng một trình giải `payload.bin` bất kỳ. Image là EROFS; nếu kernel không mount được thì giải nén ngay trên máy bằng `fsck.erofs --extract=DIR product.img`.

## Cài đặt

1. Trên máy, kiểm tra crash đúng là lỗi ở trên: `adb shell logcat -b crash -d | grep hasRemote`.
2. KernelSU / Magisk → Module → Cài đặt từ bộ nhớ → chọn zip → khởi động lại.
3. Kiểm tra:
   ```sh
   adb shell dumpsys package com.xiaomi.continuity.sdkapp | grep -E "versionName|signatures"
   adb shell logcat -d | grep "hasRemote"      # code của phone chạy qua, không crash
   ```

Khi cài, `customize.sh`:
- so SHA-256 của `LyraSdkSpp.apk` trên máy với APK đã dùng để build, và dừng nếu hai file khác nhau (vẫn cho nâng cấp từ v1 lên v2);
- xoá mục `LyraSdkSpp` trong `/data/system/package_cache`. File trong module hiện ra với mtime năm 1970, nên nếu không xoá, PackageManager sẽ tiếp tục dùng bản đệm cũ và báo sai phiên bản. `uninstall.sh` cũng xoá mục này khi gỡ module.

## Gỡ

Tắt hoặc gỡ module rồi khởi động lại. Nếu máy không khởi động được, vào safe mode của KernelSU (bấm giảm âm lượng nhiều lần khi khởi động).

## Lưu ý

- LyraSdkSpp, TeleService và mi_connect_service là phần mềm của Xiaomi. Repo này chỉ chứa script, smali của bản vá và khung module.
- Chỉ dùng khi ROM của bạn đúng là bị lỗi này. ROM HyperOS 4 gốc đã có LyraSdkSpp 6.x, không cần module.
