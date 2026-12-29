DEVICES := crown cronos checkers athena biscuit donut radar cannoli lidar cube

.PHONY: sync docker stage test check $(DEVICES)

sync:
	./scripts/sync.sh

docker:
	docker build -t lineage-18.1-ubuntu20:latest -f docker/lineage-18.1.Dockerfile docker/

stage:
	DEVICE=$(DEVICE) ./scripts/stage-tree.sh

$(DEVICES):
	DEVICE=$@ ./scripts/build.sh

check:
	DEVICE=$(DEVICE) ./scripts/check-image.sh

test:
	bash tests/test-stage-tree.sh
	bash tests/test-biscuit-system-update.sh
	bash tests/test-echo-system-update.sh
	bash tests/test-device-layers.sh
	python3 tests/test_lidar_kernel.py
	python3 tests/test_ci_release.py
	python3 tests/test_release_order.py
	python3 tests/test_cube_image.py
	python3 tests/test_cube_manifest.py
	python3 tests/test_cube_shim.py
	python3 tests/test_cube_mic.py
	python3 tests/test_cube_pack.py
	python3 tests/test_cube_update.py
	python3 tests/test_cube_touchd.py
	bash tests/test-cube-btmac.sh
	bash tests/test-cube-setup.sh
	bash tests/test-ks-install.sh
	mkdir -p out-test && $(CC) -Wall -Werror -Isources/device/lenovo/cube/sensors -o out-test/cube_sensors_test \
	  tests/cube_sensors_test.c sources/device/lenovo/cube/sensors/convert.c -lm && out-test/cube_sensors_test
	$(CC) -Wall -Werror -Isources/device/lenovo/cube/touch -o out-test/cube_touch_test \
	  tests/cube_touch_test.c sources/device/lenovo/cube/touch/touch.c && out-test/cube_touch_test
	bash tests/test-pryond.sh
