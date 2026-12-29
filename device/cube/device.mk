#
# What the Lenovo Smart Clock gets on top of its own device tree in
# sources/device/lenovo/cube, which inherits this file. stage-tree.sh
# copies device/cube/ to device/kiosk-satellite/cube in the tree.
#

# The network name EchoService gives the clock: lenovo-clock-ks and the end of
# its serial.
PRODUCT_SYSTEM_DEFAULT_PROPERTIES += \
    ro.echo.hostname=lenovo-clock-ks

# Media volume 8 of 15 on a fresh install, which Kiosk Satellite shows as 50%.
PRODUCT_PROPERTY_OVERRIDES += \
    ro.config.media_vol_default=8

# System updates go into the slot that is not running, by this service instead
# of TWRP (sources/device/lenovo/cube/init/cube-update.sh).
PRODUCT_PROPERTY_OVERRIDES += \
    ro.echo.ota.service=cube_update_ks

# LineageOS's own Updater, for a clock without Kiosk Satellite
# (common/init/ks-install.sh turns it on and off). It reads the list
# scripts/list-cube-update.py makes for the newest release. The address is in
# the app (patches/cube/packages/apps/Updater): too long for a property.
PRODUCT_PACKAGES += \
    KioskUpdater

# What Kiosk Satellite calls this image and links as its source, and what it
# has to know of the clock: no battery, a graphics driver Flutter's Impeller
# crashes on, and a mute switch that silences the microphone
# (https://kiosksatellite.com/docs/custom-roms/).
PRODUCT_COPY_FILES += \
    device/kiosk-satellite/cube/rom.json:$(TARGET_COPY_OUT_SYSTEM)/etc/kiosk-satellite/rom.json
