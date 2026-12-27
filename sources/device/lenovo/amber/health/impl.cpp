/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

#include <memory>
#include <string_view>

#include <health/utils.h>
#include <health2impl/Health.h>

using ::android::hardware::health::InitHealthdConfig;
using ::android::hardware::health::V2_1::HealthInfo;
using ::android::hardware::health::V2_1::IHealth;
using ::android::hardware::health::V2_1::implementation::Health;

using namespace std::literals;

namespace {

// Android's own implementation without the battery. The display has none, but
// the driver of its charger chip (qpnp-smbcharger) always reports one, at 50
// percent and 20 degrees.
class MainsHealth : public Health {
  public:
    using Health::Health;

  protected:
    // Without a battery the level would be 0. Android takes a device below 90
    // percent for one that may be losing power, and holds back the jobs that
    // wait for a charger.
    void UpdateHealthInfo(HealthInfo* info) override {
        info->legacy.legacy.batteryLevel = 100;
    }
};

}  // namespace

extern "C" IHealth* HIDL_FETCH_IHealth(const char* instance) {
    if (instance != "default"sv) {
        return nullptr;
    }
    auto config = std::make_unique<healthd_config>();
    InitHealthdConfig(config.get());
    config->ignorePowerSupplyNames.push_back(android::String8("battery"));
    return new MainsHealth(std::move(config));
}
