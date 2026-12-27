# The build takes the kernel as a finished image, but some of
# LineageOS needs its headers, which LineageOS gets with `make headers_install`. This
# stands in for the kernel's Makefile and hands out the packaged ones.
VERSION = 4
PATCHLEVEL = 4
SUBLEVEL = 95

.PHONY: headers_install
headers_install:
	mkdir -p $(O)/usr
	cp -R $(CURDIR)/include $(O)/usr/
