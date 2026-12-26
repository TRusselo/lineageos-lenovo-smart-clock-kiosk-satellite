# PyInstaller: one folder with the program, for the computer it is built on.
# edl, the unlock script and the images are downloaded when it runs, never bundled.
# Build in this folder: pyinstaller --noconfirm lenlin.spec
from PyInstaller.utils.hooks import collect_dynamic_libs

a = Analysis(
    ["lenlin/__main__.py"],
    pathex=["."],
    datas=[("lenlin/data", "lenlin/data"), ("LICENSE", ".")],
    # libusb (LGPL-2.1, loaded when it runs), so EDL mode is seen on Windows and macOS.
    binaries=collect_dynamic_libs("libusb_package"),
    hiddenimports=["libusb_package", "usb.backend.libusb1", "usb.backend.libusb0", "usb.backend.openusb"],
    excludes=["tkinter", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="lenlin", console=True)
coll = COLLECT(exe, a.binaries, a.datas, name="lenlin")
