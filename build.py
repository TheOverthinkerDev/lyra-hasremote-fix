#!/usr/bin/env python3
"""Build the LyraHasRemoteFix KernelSU/Magisk module.

Mode "donor" (recommended, v2): ship the newer LyraSdkSpp from the stock ROM your port is based
on, byte-for-byte (Xiaomi signature fully intact):

    adb pull /product/app/LyraSdkSpp/LyraSdkSpp.apk input/
    python build.py input/LyraSdkSpp.apk --donor donor/LyraSdkSpp.apk
    -> build/LyraHasRemoteFix-<version>.zip

  Checks: the donor has TrustedDeviceInfo.hasRemote(), is com.xiaomi.continuity.sdkapp, and is
  signed with the same certificate as the device's stock APK (keytool, needs Java).

Mode "patch" (v1, when you have no donor ROM): add hasRemote() to the device's own APK:

    python build.py input/LyraSdkSpp.apk --apktool path/to/apktool.jar

Patch steps:
  1. apktool d -r  (decode dex to smali, resources untouched)
  2. append patch/TrustedDeviceInfo.hasRemote.smali to TrustedDeviceInfo.smali
  3. apktool b, take the rebuilt classes.dex
  4. rebuild the stock APK with only classes.dex replaced: every other entry is copied
     byte-for-byte, stored entries are aligned (.so to 4096, others to 4), and the original
     APK Signing Block is transplanted. PackageManager scans system-partition APKs with
     unsafeGetCertsWithoutVerification, so the stock Xiaomi certificate is kept.
  5. zip module/ + the patched APK

Needs Python 3.8+ and Java 11+ (JAVA_HOME or java on PATH).
"""
import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE_SRC = os.path.join(HERE, "module")
PATCH = os.path.join(HERE, "patch", "TrustedDeviceInfo.hasRemote.smali")
SMALI_REL = os.path.join("smali", "com", "xiaomi", "continuity", "networking", "TrustedDeviceInfo.smali")
APK_REL = os.path.join("system", "product", "app", "LyraSdkSpp", "LyraSdkSpp.apk")


def java_bin():
    home = os.environ.get("JAVA_HOME")
    if home:
        exe = os.path.join(home, "bin", "java.exe" if os.name == "nt" else "java")
        if os.path.exists(exe):
            return exe
    exe = shutil.which("java")
    if not exe:
        sys.exit("java not found: set JAVA_HOME or put java on PATH")
    return exe


def apktool(jar, *args):
    cmd = [java_bin(), "-jar", jar] + list(args)
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode != 0:
        sys.exit("apktool failed:\n" + r.stdout)


def patched_dex(stock, jar, work):
    src = os.path.join(work, "decoded")
    apktool(jar, "d", "-r", "-f", "-o", src, stock)
    smali = os.path.join(src, SMALI_REL)
    if not os.path.exists(smali):
        sys.exit("TrustedDeviceInfo.smali not found: is this LyraSdkSpp.apk?")
    text = open(smali, encoding="utf-8").read()
    if ".method public hasRemote()Z" in text:
        sys.exit("this APK already has hasRemote(): no patch needed")
    if "mMediumTypes:I" not in text:
        sys.exit("unexpected TrustedDeviceInfo layout (no mMediumTypes): refusing to patch")
    with open(smali, "a", encoding="utf-8", newline="\n") as f:
        f.write(open(PATCH, encoding="utf-8").read())
    out = os.path.join(work, "rebuilt.apk")
    apktool(jar, "b", "-f", "-o", out, src)
    dex = zipfile.ZipFile(out).read("classes.dex")
    if dex.count(b"hasRemote") < 1:
        sys.exit("rebuilt dex has no hasRemote")
    return dex


def align_for(name):
    return 4096 if name.endswith(".so") else 4  # .so: extractNativeLibs=false -> page aligned


def rebuild_apk(stock, replace, out, add=None):
    """Copy `stock` to `out` with the entries in `replace` (name -> bytes) swapped and the entries in
    `add` (name -> bytes, stored) appended; the original APK Signing Block is kept."""
    add = add or {}
    raw = open(stock, "rb").read()
    eocd = raw.rfind(b"PK\x05\x06")
    _, cd_off = struct.unpack("<II", raw[eocd + 12:eocd + 20])
    if raw[cd_off - 16:cd_off] != b"APK Sig Block 42":
        sys.exit("no APK Signing Block in stock APK")
    blk_size = struct.unpack("<Q", raw[cd_off - 24:cd_off - 16])[0]
    sig_block = raw[cd_off - 8 - blk_size:cd_off]
    assert struct.unpack("<Q", sig_block[:8])[0] == blk_size

    zin = zipfile.ZipFile(stock)
    names = [i.filename for i in zin.infolist()]
    for want in replace:
        if names.count(want) != 1:
            sys.exit(f"expected exactly one {want}")
    body, central = bytearray(), bytearray()
    for info in zin.infolist():
        lh = info.header_offset
        n, e = struct.unpack("<HH", raw[lh + 26:lh + 30])
        start = lh + 30 + n + e
        name = info.filename.encode()
        if info.filename in replace:
            new = replace[info.filename]
            method, data = info.compress_type, new
            if method == zipfile.ZIP_DEFLATED:
                c = zlib.compressobj(9, zlib.DEFLATED, -15)
                data = c.compress(new) + c.flush()
            elif method != zipfile.ZIP_STORED:
                sys.exit(f"{info.filename}: unsupported compression {method}")
            crc, csize, usize = zlib.crc32(new) & 0xFFFFFFFF, len(data), len(new)
        else:
            method, data = info.compress_type, raw[start:start + info.compress_size]
            crc, csize, usize = info.CRC, info.compress_size, info.file_size
        offset = len(body)
        extra = b""
        if method == 0:
            a = align_for(info.filename)
            extra = b"\x00" * ((a - (offset + 30 + len(name)) % a) % a)
        dt = info.date_time
        dostime = (dt[3] << 11) | (dt[4] << 5) | (dt[5] // 2)
        dosdate = ((dt[0] - 1980) << 9) | (dt[1] << 5) | dt[2]
        body += struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0, method, dostime, dosdate,
                            crc, csize, usize, len(name), len(extra)) + name + extra + data
        central += struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 0, method, dostime, dosdate,
                               crc, csize, usize, len(name), 0, 0, 0, 0, info.external_attr, offset) + name
    for fname, new in add.items():
        if fname in names:
            sys.exit(f"{fname} already exists")
        name, offset = fname.encode(), len(body)
        a = align_for(fname)
        extra = b"\x00" * ((a - (offset + 30 + len(name)) % a) % a)
        crc = zlib.crc32(new) & 0xFFFFFFFF
        body += struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0, 0, 0, 0x21, crc, len(new), len(new),
                            len(name), len(extra)) + name + extra + new
        central += struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 0, 0, 0, 0x21, crc, len(new), len(new),
                               len(name), 0, 0, 0, 0, 0, offset) + name
    count = len(zin.infolist()) + len(add)
    eocd_rec = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, count, count, len(central),
                           len(body) + len(sig_block), 0)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "wb") as f:
        f.write(body + sig_block + central + eocd_rec)

    zo = zipfile.ZipFile(out)
    for info in zin.infolist():
        want = replace.get(info.filename) or zin.read(info.filename)
        assert zo.read(info.filename) == want, info.filename
    for fname, new in add.items():
        assert zo.read(fname) == new, fname


def module_version():
    for line in open(os.path.join(MODULE_SRC, "module.prop"), encoding="utf-8"):
        if line.startswith("version="):
            return line.split("=", 1)[1].strip()
    return "dev"


def cert_sha256(apk):
    """SHA-256 fingerprint of the APK signer certificate, via keytool."""
    exe = java_bin()
    keytool = os.path.join(os.path.dirname(exe), "keytool.exe" if os.name == "nt" else "keytool")
    r = subprocess.run([keytool, "-printcert", "-jarfile", apk], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True)
    for line in r.stdout.splitlines():
        line = line.strip()
        if line.startswith("SHA256:"):
            return line.split(":", 1)[1].strip()
    sys.exit(f"cannot read signer certificate of {apk}:\n{r.stdout}")


def check_donor(stock, donor):
    z = zipfile.ZipFile(donor)
    dex = b"".join(z.read(n) for n in z.namelist() if n.startswith("classes") and n.endswith(".dex"))
    if b"Lcom/xiaomi/continuity/networking/TrustedDeviceInfo;" not in dex:
        sys.exit("donor APK has no TrustedDeviceInfo: is it LyraSdkSpp.apk?")
    if b"hasRemote" not in dex:
        sys.exit("donor APK has no hasRemote(): it would not fix the crash")
    if not any(n.startswith("lib/arm64-v8a/") for n in z.namelist()):
        sys.exit("donor APK has no arm64-v8a native library")
    a, b = cert_sha256(stock), cert_sha256(donor)
    if a != b:
        sys.exit(f"donor is signed by a different certificate:\n stock {a}\n donor {b}")
    return a


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stock_apk", help="stock LyraSdkSpp.apk pulled from /product/app/LyraSdkSpp/")
    ap.add_argument("--donor", help="LyraSdkSpp.apk from the stock ROM the port is based on (mode donor)")
    ap.add_argument("--apktool", default=os.environ.get("APKTOOL_JAR"), help="apktool.jar (mode patch)")
    ap.add_argument("--out", default=os.path.join(HERE, "build"))
    a = ap.parse_args()

    stock_sha = hashlib.sha256(open(a.stock_apk, "rb").read()).hexdigest()
    stage = os.path.join(a.out, "module")
    shutil.rmtree(stage, ignore_errors=True)
    shutil.copytree(MODULE_SRC, stage)
    apk = os.path.join(stage, APK_REL)
    os.makedirs(os.path.dirname(apk), exist_ok=True)
    if a.donor:
        cert = check_donor(a.stock_apk, a.donor)
        # A shared library with native code must be multiArch, and a multiArch system app must carry
        # libraries for every ABI of the device, or PackageManager rejects it whenever it derives the ABI
        # again (first boot, changed build fingerprint, lost package settings). A donor from a 64-bit-only
        # ROM has no 32-bit libraries, so borrow them from the device's own APK.
        zd, zs = zipfile.ZipFile(a.donor), zipfile.ZipFile(a.stock_apk)
        libs32 = {}
        if not any(n.startswith("lib/armeabi") for n in zd.namelist()):
            libs32 = {n: zs.read(n) for n in zs.namelist() if n.startswith("lib/armeabi") and n.endswith(".so")}
        if libs32:
            rebuild_apk(a.donor, {}, apk, add=libs32)
            mode = "donor+lib32"
        else:
            shutil.copyfile(a.donor, apk)
            mode = "donor"
        print("signer", cert)
    else:
        if not a.apktool or not os.path.exists(a.apktool):
            sys.exit("pass --donor DONOR.apk, or --apktool apktool.jar for patch mode")
        with tempfile.TemporaryDirectory() as work:
            dex = patched_dex(a.stock_apk, a.apktool, work)
        rebuild_apk(a.stock_apk, {"classes.dex": dex}, apk)
        mode = "patch"
    patched_sha = hashlib.sha256(open(apk, "rb").read()).hexdigest()
    with open(os.path.join(stage, "build.info"), "w", newline="\n") as f:
        f.write(f"mode={mode}\nstock_sha256={stock_sha}\npatched_sha256={patched_sha}\n")

    zpath = os.path.join(a.out, f"LyraHasRemoteFix-{module_version()}.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(stage):
            for fn in files:
                p = os.path.join(root, fn)
                z.write(p, os.path.relpath(p, stage).replace(os.sep, "/"))
    print("mode", mode)
    print("stock   sha256", stock_sha)
    print("module APK sha256", patched_sha)
    print("module", zpath)


if __name__ == "__main__":
    main()
