# SPDX-License-Identifier: MIT
include $(TOPDIR)/rules.mk

PKG_VERSION:=0.1.0
PKG_RELEASE:=1
PKG_LICENSE:=MIT

LUCI_TITLE:=LuCI safe eject for USB storage
LUCI_DESCRIPTION:=Safely remove USB disks and restore their Docker containers and Samba shares.
LUCI_DEPENDS:=+luci-base +luci-mod-system +lsblk +python3-light
LUCI_PKGARCH:=all
LUCI_MAINTAINER:=andotsy
LUCI_URL:=https://github.com/andotsy/luci-app-usb-eject

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
