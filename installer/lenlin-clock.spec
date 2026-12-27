# PyInstaller: one folder with the program, for the computer it is built on.
# mtkclient, the unlock script and the images are downloaded when it runs, never bundled.
# Build in this folder: pyinstaller --noconfirm lenlin-clock.spec
from PyInstaller.utils.hooks import collect_dynamic_libs

a = Analysis(
    ["lenlin_clock/__main__.py"],
    pathex=["."],
    datas=[("lenlin_clock/data", "lenlin_clock/data"), ("LICENSE", ".")],
    # libusb (LGPL-2.1, loaded when it runs), so the clock is seen on Windows and macOS.
    binaries=collect_dynamic_libs("libusb_package"),
    hiddenimports=["libusb_package", "usb.backend.libusb1", "usb.backend.libusb0", "usb.backend.openusb"],
    excludes=["tkinter", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="lenlin-clock", console=True)
coll = COLLECT(exe, a.binaries, a.datas, name="lenlin-clock")
