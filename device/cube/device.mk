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

# What Kiosk Satellite calls this image and links as its source, and what it
# has to know of the clock: no battery, a graphics driver Flutter's Impeller
# crashes on, and a mute switch that silences the microphone
# (https://kiosksatellite.com/docs/custom-roms/).
PRODUCT_COPY_FILES += \
    device/kiosk-satellite/cube/rom.json:$(TARGET_COPY_OUT_SYSTEM)/etc/kiosk-satellite/rom.json
