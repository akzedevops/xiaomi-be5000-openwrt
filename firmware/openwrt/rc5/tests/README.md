# RC5 AmneziaWG and LuCI regression checks

The AmneziaWG fixture compiles the actual batching functions from the prepared OpenWrt package source with deterministic kernel stubs. It exercises the default-on and disabled paths, IPv4 and IPv6 handling, aggregate UDP length and per-packet checksums, DSCP and size boundaries, preservation of existing fragment lists, outer MTU fallback, route reference handling, and failure and keepalive accounting.

The LuCI fixture runs the BE5000 board script with stubbed hardware access, invokes the shipped Ethernet ports RPC method in native ucode, and renders the shipped status widget with Node. It checks physical order, precedence of RPC ranks, and fallback for unavailable RPC, legacy RPC, and missing ranks. Fixtures for generic boards exercise natural sorting.

The artifact check reads both sysupgrades and both initramfs FITs. It verifies the APK with the public key embedded in the images, rejects the APK with an empty keyring, checks its kernel dependency and its ARM module's default-on parameter, and compares its module byte for byte with both Full images. The Plain images omit the module. The artifact check also prepares the LuCI render fixtures directly from each image.

## Run the checks

Run on a Linux build host with a C compiler, Python with pyelftools, unsquashfs, Node, the OpenWrt host APK and ucode executables, and the capsule's `verify-initramfs.py`.

```sh
set -e
python3 check-awg.py "$AWG_PREPARED_SRC"
python3 check-artifacts.py "$IMAGES" "$AWG_APK" "$APK_TOOL" "$UCODE_TOOL" \
    "$CAPSULE/verify-initramfs.py" > luci-fixtures.json
node luci-ports.cjs < luci-fixtures.json
```

The C fixtures model the kernel boundary. The firmware artifacts and the router's Ethernet driver need hardware testing to establish BE5000 boot, forwarding, and performance.

The [two-peer Linux integration test](uml/) exercised the same AWG sources with real IPv4 traffic in both directions and checked the UDP error counters.
