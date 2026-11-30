# USB Eject for OpenWrt

Safely remove a USB drive from **System → USB Eject** in LuCI. The page shows
each attached USB disk and its volumes, mount points, and available space.
It matches running Docker containers to the selected drive using their live
mounts and device mappings. Samba4 shares are detected from OpenWrt’s Samba
configuration.

## Install on OpenWrt 25.12

Download the APK and `SHA256SUMS` from the
[GitHub release](https://github.com/andotsy/luci-app-usb-eject/releases/latest).
Verify the checksum with `sha256sum -c SHA256SUMS`, then copy the verified APK
to the router. Install it over SSH as root.

```sh
apk add --allow-untrusted /tmp/luci-app-usb-eject-0.1.0-r1.apk
```

The release APK is unsigned. Use the option only for the local copy you
verified. The package is architecture-independent and uses the standard
OpenWrt feeds for its dependencies. Docker and Samba4 integration is optional.

## Eject and reconnect

1. Select **Eject USB disk** on the drive you intend to unplug. Close any
   transfers the page reports.
2. Wait for **Safe to unplug** before disconnecting the drive.
3. Reconnect the drive and let OpenWrt mount its volumes at their original
   paths. Select **Restart stopped services** to restore the saved containers
   and Samba state.

Configure automount in LuCI’s **System → Mount Points** or mount the volumes
manually when they return. The app completes one eject and restore session at
a time because a container or Samba may use several drives. It leaves
system mounts and mapped volumes such as LVM alone. Drives need a stable
disk or filesystem ID and a USB driver that supports software removal.

## Build

The repository is an OpenWrt package feed. Add it as a `src-git` or
`src-link` feed to an OpenWrt 25.12 SDK with the default LuCI feed enabled,
then run the following, replacing `usb_eject` with the feed name you chose.

```sh
./scripts/feeds update -a
./scripts/feeds install -p usb_eject luci-app-usb-eject
make defconfig
make package/luci-app-usb-eject/compile V=s
```

The [build workflow](.github/workflows/build.yml) verifies the OpenWrt 25.12.6
SDK download and uses its APK package builder to bundle the LuCI and Python
files. Rebuild a tagged release on Linux with:

```sh
sudo ./scripts/build-apk.sh /path/to/sdk/staging_dir/host/bin/apk dist
```

Release tags identify the source used for the APK. Run local tests with
`python3 -m unittest discover -s tests -v`.
