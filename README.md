# Lyra hasRemote Fix

Module KernelSU / Magisk sửa lỗi `com.android.phone` crash liên tục trên các ROM port HyperOS 4 (Android 17). Đã thử trên Redmi K40S / POCO F4 (`munch`), ROM `OS4.0.24.0.XKKCNXM`, ReSukiSU.

*A KernelSU/Magisk module that stops `com.android.phone` from crash-looping on HyperOS 4 ports whose TeleService is newer than their `LyraSdkSpp` (continuity SDK). Every crash drops both SIMs for several seconds.*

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

TeleService của HyperOS 4 gọi `TrustedDeviceInfo.hasRemote()`. Hàm này nằm trong `LyraSdkSpp` (`com.xiaomi.continuity.sdkapp`), nhưng bản 5.0.136 đi kèm ROM port lại không có. Trong toàn bộ TeleService, đây là API **duy nhất** bị thiếu: tôi đã đối chiếu từng lệnh gọi tới `com.xiaomi.continuity.*` với các hàm thư viện có.

## Bản vá

Thêm một method vào `TrustedDeviceInfo`, viết theo đúng kiểu `hasWlan()`/`hasBle()`/`hasP2p()` có sẵn, với `MediumType.REMOTE = 0x40000`:

```java
public boolean hasRemote() { return (mMediumTypes & 0x40000) == 0x40000; }
```

Smali nằm ở [`patch/TrustedDeviceInfo.hasRemote.smali`](patch/TrustedDeviceInfo.hasRemote.smali).

`build.py` chỉ thay `classes.dex` trong APK gốc. Mọi entry khác giữ nguyên từng byte; `.so` được căn lề 4096 vì `extractNativeLibs=false`; APK Signing Block gốc được ghép lại nguyên vẹn. PackageManager đọc chứng chỉ của APK trên phân vùng hệ thống mà không kiểm tra nội dung, nên **chữ ký Xiaomi gốc vẫn được giữ**. Thư mục `oat/` cũ bị thay bằng `.replace` vì odex không còn khớp với dex mới.

`com.android.phone` chạy bằng uid 1001 (không phải uid app), nên KernelSU không gỡ mount module khỏi nó.

## Build

Repo **không chứa APK của Xiaomi**. Bạn lấy APK từ chính máy của mình:

```sh
adb pull /product/app/LyraSdkSpp/LyraSdkSpp.apk input/
python build.py input/LyraSdkSpp.apk --apktool path/to/apktool.jar
# -> build/LyraHasRemoteFix-v1.0.zip
```

Cần Python 3.8+, Java 11+ và [apktool](https://apktool.org/) (jar). `build.py` sẽ dừng nếu APK đã có sẵn `hasRemote()` (ROM của bạn không cần bản vá này) hoặc nếu cấu trúc class không như mong đợi.

## Cài đặt

1. Trên máy, kiểm tra crash đúng là lỗi ở trên: `adb shell logcat -b crash -d | grep hasRemote`.
2. KernelSU / Magisk → Module → Cài đặt từ bộ nhớ → chọn zip → khởi động lại.
3. Kiểm tra:
   ```sh
   adb shell "unzip -p /product/app/LyraSdkSpp/LyraSdkSpp.apk classes.dex | grep -c hasRemote"   # 1
   adb shell dumpsys package com.xiaomi.continuity.sdkapp | grep signatures                      # chữ ký giữ nguyên
   adb shell logcat -d | grep "hasRemote ="                                                       # code chạy, không crash
   ```

Khi cài, `customize.sh` so SHA-256 của `LyraSdkSpp.apk` trên máy với APK đã dùng để build, và sẽ dừng nếu hai file khác nhau.

## Gỡ

Tắt hoặc gỡ module rồi khởi động lại. Nếu máy không khởi động được, vào safe mode của KernelSU (bấm giảm âm lượng nhiều lần khi khởi động).

## Lưu ý

- LyraSdkSpp và TeleService là phần mềm của Xiaomi. Repo này chỉ chứa script, smali của bản vá và khung module.
- Chỉ dùng khi ROM của bạn đúng là bị lỗi này. ROM HyperOS 4 gốc có bản LyraSdkSpp mới hơn, không cần bản vá.
