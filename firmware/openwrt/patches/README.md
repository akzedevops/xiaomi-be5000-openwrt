# BE5000 firmware patches

These patches apply to the OpenWrt build tree after applying the upstream BE5000 release's source patch series. The repository that contains this README distributes firmware and build information. Its installer uses the published upstream images.

## WAN shaper after a BusyBox update

`0001-wan-shaper-use-ip-full.patch` makes the link monitor call the full `ip` binary directly. A BusyBox update can replace `/sbin/ip` with a symlink to its smaller implementation, which lacks `ip monitor link`. The BE5000 image already includes `ip-full` at `/usr/libexec/ip-full`.

This patch was checked against the source bundle for `be5000-openwrt-20261205-2`. From the prepared OpenWrt build tree, apply it before building:

```sh
git apply --check /path/to/0001-wan-shaper-use-ip-full.patch
git apply /path/to/0001-wan-shaper-use-ip-full.patch
```
