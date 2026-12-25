/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * The Lenovo Smart Display 8's primary audio HAL. It drives the kernel's
 * sound card directly, with none of Lenovo's audio libraries:
 *
 *  - The speaker: the MultiMedia2 playback PCM, which the audio DSP sends
 *    over the quaternary I2S bus to the amplifier.
 *  - The microphones: the MultiMedia1 capture PCM, two digital microphones
 *    on the codec, 24-bit at 48 kHz.
 *
 * The amplifier forgets its settings without power. They are written once
 * per boot (amp.c), while silence plays, because it needs the bus's clock to
 * take them. The speaker waits for that.
 *
 * Android gets the microphones as captured, with no processing: Kiosk
 * Satellite's own echo canceller then sees the speaker's echo at a fixed
 * delay. persist.amber.mic picks the microphone of a mono capture, 0 or 1.
 */

#define LOG_TAG "audio.amber"

#include <errno.h>
#include <fcntl.h>
#include <linux/i2c-dev.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#include <cutils/properties.h>
#include <hardware/audio.h>
#include <hardware/hardware.h>
#include <log/log.h>
#include <tinyalsa/asoundlib.h>

#include "amp.h"

#define CARD 0
#define PCM_SPEAKER 1 /* MultiMedia2 */
#define PCM_MICS 0    /* MultiMedia1 */

#define OUT_RATE 48000
#define OUT_CHANNELS 2
#define OUT_PERIOD 960
#define OUT_PERIODS 4

#define IN_RATE 48000
#define IN_CHANNELS 2
#define IN_MICS 2
#define IN_BYTES 3 /* S24_3LE */
#define IN_PERIOD 960
#define IN_PERIODS 4

struct mixer_setting {
    const char* name;
    const char* text; /* for an enum, otherwise NULL */
    int value;
};

static const struct mixer_setting kMixerSettings[] = {
        {"QUAT_MI2S_RX Audio Mixer MultiMedia2", NULL, 1},
        {"MultiMedia1 Mixer TERT_MI2S_TX", NULL, 1},
        {"MI2S_TX Channels", "Two", 0},
        {"DEC1 MUX", "DMIC1", 0},
        {"DEC2 MUX", "DMIC2", 0},
        /* +24 dB. At 0 dB (84) speech is far too quiet for a wake word. */
        {"DEC1 Volume", NULL, 108},
        {"DEC2 Volume", NULL, 108},
};

/* Returns false while the card or one of its controls is not there yet. */
static bool apply_mixer_settings(const struct mixer_setting* settings, size_t count) {
    struct mixer* mixer = mixer_open(CARD);
    bool complete = true;
    size_t i;

    if (!mixer) return false;
    for (i = 0; i < count; i++) {
        const struct mixer_setting* s = &settings[i];
        struct mixer_ctl* ctl = mixer_get_ctl_by_name(mixer, s->name);
        unsigned int n;
        int ret = 0;

        if (!ctl) {
            ALOGW("no mixer control \"%s\"", s->name);
            complete = false;
            continue;
        }
        if (s->text) {
            ret = mixer_ctl_set_enum_by_string(ctl, s->text);
        } else {
            for (n = 0; n < mixer_ctl_get_num_values(ctl) && ret == 0; n++) {
                ret = mixer_ctl_set_value(ctl, n, s->value);
            }
        }
        if (ret != 0) ALOGW("cannot set \"%s\": %d", s->name, ret);
    }
    mixer_close(mixer);
    return complete;
}

#define SETTINGS(x) (x), sizeof(x) / sizeof((x)[0])

/* The amplifier --------------------------------------------------------- */

#define AMP_TABLE "/vendor/etc/amber-amp.bin"
#define AMP_BUS "/dev/i2c-1"
#define AMP_ADDRESS 0x49
/* High while the table is written, low to play. init.msm8x53.rc exports it. */
#define AMP_GPIO "/sys/class/gpio/gpio68/value"
#define CARD_TRIES 60
#define AMP_TRIES 8
/* The bus's clock runs this long before the table is written, as in Lenovo's
 * app. */
#define AMP_CLOCK_US 3000000

static const struct pcm_config kOutConfig = {
        .channels = OUT_CHANNELS,
        .rate = OUT_RATE,
        .period_size = OUT_PERIOD,
        .period_count = OUT_PERIODS,
        .format = PCM_FORMAT_S16_LE,
        .start_threshold = OUT_PERIOD * 2,
};

/* The speaker opens once the amplifier is set up. */
static pthread_mutex_t amp_lock = PTHREAD_MUTEX_INITIALIZER;
static bool amp_ready;
static volatile bool amp_silence;

static void set_amp_gpio(const char* value) {
    int fd = open(AMP_GPIO, O_WRONLY | O_CLOEXEC);

    if (fd < 0 || write(fd, value, 1) != 1) ALOGW("cannot set the amplifier's GPIO: %d", errno);
    if (fd >= 0) close(fd);
}

static int write_amp(void* cookie, uint8_t reg, uint8_t value) {
    const uint8_t message[2] = {reg, value};

    return write(*(int*)cookie, message, sizeof(message)) == sizeof(message) ? 0 : -1;
}

static void* silence_thread(void* arg) {
    static const int16_t silence[OUT_PERIOD * OUT_CHANNELS];

    while (amp_silence) {
        if (pcm_write((struct pcm*)arg, silence, sizeof(silence)) != 0) usleep(20000);
    }
    return NULL;
}

static int load_amp(void) {
    int bus = open(AMP_BUS, O_RDWR | O_CLOEXEC);
    int ret;

    if (bus < 0 || ioctl(bus, I2C_SLAVE, AMP_ADDRESS) != 0) {
        ret = -errno;
        ALOGE("cannot reach the amplifier: %d", ret);
        if (bus >= 0) close(bus);
        return ret;
    }
    set_amp_gpio("1");
    ret = amp_write_table(AMP_TABLE, write_amp, &bus);
    set_amp_gpio("0");
    close(bus);
    if (ret < 0) {
        ALOGE("cannot set up the amplifier: %d", ret);
        return ret;
    }
    ALOGI("amplifier set up with %d registers", ret);
    return 0;
}

/* Writes the whole table while silence plays. */
static int set_up_amp(void* cookie __unused) {
    struct pcm_config config = kOutConfig;
    struct pcm* pcm = pcm_open(CARD, PCM_SPEAKER, PCM_OUT | PCM_MONOTONIC, &config);
    pthread_t feeder;
    int ret = -ENODEV;

    if (pcm && pcm_is_ready(pcm)) {
        amp_silence = true;
        ret = -pthread_create(&feeder, NULL, silence_thread, pcm);
        if (ret == 0) {
            usleep(AMP_CLOCK_US);
            ret = load_amp();
            amp_silence = false;
            pthread_join(feeder, NULL);
        }
    } else {
        ALOGE("cannot open the speaker: %s", pcm ? pcm_get_error(pcm) : "no memory");
    }
    if (pcm) pcm_close(pcm);
    return ret;
}

/*
 * The sound card appears once the audio DSP runs, which can be after this
 * service starts.
 */
static void* setup_thread(void* arg __unused) {
    int i;

    for (i = 0; i < CARD_TRIES && !apply_mixer_settings(SETTINGS(kMixerSettings)); i++) {
        usleep(500000);
    }
    if (amp_set_up(AMP_TRIES, 500000, set_up_amp, NULL) != 0) {
        ALOGE("the amplifier is not set up, the speaker may stay silent");
    }

    pthread_mutex_lock(&amp_lock);
    amp_ready = true;
    pthread_mutex_unlock(&amp_lock);
    return NULL;
}

static bool is_amp_ready(void) {
    bool ready;

    pthread_mutex_lock(&amp_lock);
    ready = amp_ready;
    pthread_mutex_unlock(&amp_lock);
    return ready;
}

struct amber_device {
    struct audio_hw_device device;
    pthread_mutex_t lock;
    bool mic_muted;
};

/* The speaker ------------------------------------------------------------ */

struct amber_stream_out {
    struct audio_stream_out stream;
    pthread_mutex_t lock;
    struct pcm* pcm;
    uint64_t frames_written;
};

#define OUT(s) ((struct amber_stream_out*)(s))

static uint32_t out_get_sample_rate(const struct audio_stream* stream __unused) {
    return OUT_RATE;
}

static int out_set_sample_rate(struct audio_stream* stream __unused, uint32_t rate __unused) {
    return -ENOSYS;
}

static size_t out_get_buffer_size(const struct audio_stream* stream __unused) {
    return OUT_PERIOD * OUT_CHANNELS * sizeof(int16_t);
}

static audio_channel_mask_t out_get_channels(const struct audio_stream* stream __unused) {
    return AUDIO_CHANNEL_OUT_STEREO;
}

static audio_format_t out_get_format(const struct audio_stream* stream __unused) {
    return AUDIO_FORMAT_PCM_16_BIT;
}

static int out_set_format(struct audio_stream* stream __unused, audio_format_t format __unused) {
    return -ENOSYS;
}

static int out_standby(struct audio_stream* stream) {
    struct amber_stream_out* out = OUT(stream);

    pthread_mutex_lock(&out->lock);
    if (out->pcm) {
        pcm_close(out->pcm);
        out->pcm = NULL;
    }
    pthread_mutex_unlock(&out->lock);
    return 0;
}

static int out_dump(const struct audio_stream* stream __unused, int fd __unused) {
    return 0;
}

static audio_devices_t out_get_device(const struct audio_stream* stream __unused) {
    return AUDIO_DEVICE_OUT_SPEAKER;
}

static int out_set_device(struct audio_stream* stream __unused, audio_devices_t device __unused) {
    return 0;
}

static int out_set_parameters(struct audio_stream* stream __unused, const char* kv __unused) {
    return 0;
}

static char* out_get_parameters(const struct audio_stream* stream __unused,
                                const char* keys __unused) {
    return strdup("");
}

static int out_add_audio_effect(const struct audio_stream* stream __unused,
                                effect_handle_t effect __unused) {
    return 0;
}

static int out_remove_audio_effect(const struct audio_stream* stream __unused,
                                   effect_handle_t effect __unused) {
    return 0;
}

static uint32_t out_get_latency(const struct audio_stream_out* stream __unused) {
    return OUT_PERIOD * OUT_PERIODS * 1000 / OUT_RATE;
}

static ssize_t out_write(struct audio_stream_out* stream, const void* buffer, size_t bytes) {
    struct amber_stream_out* out = OUT(stream);
    size_t frames = bytes / (OUT_CHANNELS * sizeof(int16_t));
    int ret = 0;

    pthread_mutex_lock(&out->lock);
    if (!is_amp_ready()) {
        ret = -EAGAIN;
    } else if (!out->pcm) {
        /* tinyalsa writes the period it got back into the config. */
        struct pcm_config config = kOutConfig;

        out->pcm = pcm_open(CARD, PCM_SPEAKER, PCM_OUT | PCM_MONOTONIC, &config);
        if (!out->pcm || !pcm_is_ready(out->pcm)) {
            ALOGE("cannot open the speaker: %s", out->pcm ? pcm_get_error(out->pcm) : "no memory");
            if (out->pcm) pcm_close(out->pcm);
            out->pcm = NULL;
            ret = -ENODEV;
        }
    }
    if (out->pcm) {
        ret = pcm_write(out->pcm, buffer, bytes);
        if (ret != 0) ALOGW("speaker write failed: %s", pcm_get_error(out->pcm));
    }
    if (ret == 0) out->frames_written += frames;
    pthread_mutex_unlock(&out->lock);

    /* Keep AudioFlinger's pace when the card does not take the audio. */
    if (ret != 0) usleep(frames * 1000000ULL / OUT_RATE);
    return bytes;
}

static int out_get_render_position(const struct audio_stream_out* stream __unused,
                                   uint32_t* dsp_frames __unused) {
    return -ENOSYS;
}

static int out_get_presentation_position(const struct audio_stream_out* stream, uint64_t* frames,
                                         struct timespec* timestamp) {
    struct amber_stream_out* out = (struct amber_stream_out*)stream;
    unsigned int avail;
    int ret = -ENODATA;

    pthread_mutex_lock(&out->lock);
    if (out->pcm && pcm_get_htimestamp(out->pcm, &avail, timestamp) == 0) {
        int64_t queued = (int64_t)pcm_get_buffer_size(out->pcm) - avail;
        int64_t played = (int64_t)out->frames_written - queued;

        if (played >= 0) {
            *frames = played;
            ret = 0;
        }
    }
    pthread_mutex_unlock(&out->lock);
    return ret;
}

static int adev_open_output_stream(struct audio_hw_device* dev __unused,
                                   audio_io_handle_t handle __unused,
                                   audio_devices_t devices __unused,
                                   audio_output_flags_t flags __unused,
                                   struct audio_config* config,
                                   struct audio_stream_out** stream_out,
                                   const char* address __unused) {
    struct amber_stream_out* out = calloc(1, sizeof(*out));
    struct audio_stream_out* s;

    if (!out) return -ENOMEM;
    pthread_mutex_init(&out->lock, NULL);
    config->sample_rate = OUT_RATE;
    config->channel_mask = AUDIO_CHANNEL_OUT_STEREO;
    config->format = AUDIO_FORMAT_PCM_16_BIT;

    s = &out->stream;
    s->common.get_sample_rate = out_get_sample_rate;
    s->common.set_sample_rate = out_set_sample_rate;
    s->common.get_buffer_size = out_get_buffer_size;
    s->common.get_channels = out_get_channels;
    s->common.get_format = out_get_format;
    s->common.set_format = out_set_format;
    s->common.standby = out_standby;
    s->common.dump = out_dump;
    s->common.get_device = out_get_device;
    s->common.set_device = out_set_device;
    s->common.set_parameters = out_set_parameters;
    s->common.get_parameters = out_get_parameters;
    s->common.add_audio_effect = out_add_audio_effect;
    s->common.remove_audio_effect = out_remove_audio_effect;
    s->get_latency = out_get_latency;
    s->write = out_write;
    s->get_render_position = out_get_render_position;
    s->get_presentation_position = out_get_presentation_position;
    *stream_out = s;
    return 0;
}

static void adev_close_output_stream(struct audio_hw_device* dev __unused,
                                     struct audio_stream_out* stream) {
    out_standby(&stream->common);
    free(stream);
}

/* The microphones -------------------------------------------------------- */

struct amber_stream_in {
    struct audio_stream_in stream;
    struct amber_device* adev;
    pthread_mutex_t lock;
    struct pcm* pcm;
    unsigned int channels; /* what Android reads: 1 or 2 */
    unsigned int mic;
    uint8_t* raw;
    size_t raw_frames;
    uint64_t frames_read;
};

#define IN(s) ((struct amber_stream_in*)(s))

static const struct pcm_config kInConfig = {
        .channels = IN_CHANNELS,
        .rate = IN_RATE,
        .period_size = IN_PERIOD,
        .period_count = IN_PERIODS,
        .format = PCM_FORMAT_S24_3LE,
};

static uint32_t in_get_sample_rate(const struct audio_stream* stream __unused) {
    return IN_RATE;
}

static int in_set_sample_rate(struct audio_stream* stream __unused, uint32_t rate __unused) {
    return -ENOSYS;
}

static size_t in_get_buffer_size(const struct audio_stream* stream) {
    return IN_PERIOD * ((const struct amber_stream_in*)stream)->channels * sizeof(int16_t);
}

static audio_channel_mask_t in_get_channels(const struct audio_stream* stream) {
    return ((const struct amber_stream_in*)stream)->channels == 2 ? AUDIO_CHANNEL_IN_STEREO
                                                                  : AUDIO_CHANNEL_IN_MONO;
}

static audio_format_t in_get_format(const struct audio_stream* stream __unused) {
    return AUDIO_FORMAT_PCM_16_BIT;
}

static int in_set_format(struct audio_stream* stream __unused, audio_format_t format __unused) {
    return -ENOSYS;
}

static int in_standby(struct audio_stream* stream) {
    struct amber_stream_in* in = IN(stream);

    pthread_mutex_lock(&in->lock);
    if (in->pcm) {
        pcm_close(in->pcm);
        in->pcm = NULL;
    }
    pthread_mutex_unlock(&in->lock);
    return 0;
}

static int in_dump(const struct audio_stream* stream __unused, int fd __unused) {
    return 0;
}

static audio_devices_t in_get_device(const struct audio_stream* stream __unused) {
    return AUDIO_DEVICE_IN_BUILTIN_MIC;
}

static int in_set_device(struct audio_stream* stream __unused, audio_devices_t device __unused) {
    return 0;
}

static int in_set_parameters(struct audio_stream* stream __unused, const char* kv __unused) {
    return 0;
}

static char* in_get_parameters(const struct audio_stream* stream __unused,
                               const char* keys __unused) {
    return strdup("");
}

static int in_add_audio_effect(const struct audio_stream* stream __unused,
                               effect_handle_t effect __unused) {
    return 0;
}

static int in_remove_audio_effect(const struct audio_stream* stream __unused,
                                  effect_handle_t effect __unused) {
    return 0;
}

static int in_set_gain(struct audio_stream_in* stream __unused, float gain __unused) {
    return 0;
}

static ssize_t in_read(struct audio_stream_in* stream, void* buffer, size_t bytes) {
    struct amber_stream_in* in = IN(stream);
    int16_t* dst = buffer;
    size_t frames = bytes / (in->channels * sizeof(int16_t));
    size_t i;
    int ret = 0;

    pthread_mutex_lock(&in->lock);
    if (!in->pcm) {
        struct pcm_config config = kInConfig;
        in->pcm = pcm_open(CARD, PCM_MICS, PCM_IN | PCM_MONOTONIC, &config);
        if (!in->pcm || !pcm_is_ready(in->pcm)) {
            ALOGE("cannot open the microphones: %s",
                  in->pcm ? pcm_get_error(in->pcm) : "no memory");
            if (in->pcm) pcm_close(in->pcm);
            in->pcm = NULL;
            ret = -ENODEV;
        }
    }
    if (in->pcm && frames > in->raw_frames) {
        uint8_t* raw = realloc(in->raw, frames * IN_CHANNELS * IN_BYTES);

        if (raw) {
            in->raw = raw;
            in->raw_frames = frames;
        } else {
            ret = -ENOMEM;
        }
    }
    if (in->pcm && ret == 0) {
        ret = pcm_read(in->pcm, in->raw, frames * IN_CHANNELS * IN_BYTES);
        if (ret != 0) ALOGW("microphone read failed: %s", pcm_get_error(in->pcm));
    }
    if (ret == 0 && !in->adev->mic_muted) {
        /* The samples are 24 bits. Android gets the top 16. */
        for (i = 0; i < frames; i++) {
            const uint8_t* frame = in->raw + i * IN_CHANNELS * IN_BYTES;
            unsigned int c;

            for (c = 0; c < in->channels; c++) {
                const uint8_t* sample = frame + ((in->mic + c) % IN_MICS) * IN_BYTES;

                dst[i * in->channels + c] = (int16_t)(sample[1] | sample[2] << 8);
            }
        }
    } else {
        memset(buffer, 0, bytes);
    }
    if (ret == 0) in->frames_read += frames;
    pthread_mutex_unlock(&in->lock);

    if (ret != 0) usleep(frames * 1000000ULL / IN_RATE);
    return bytes;
}

static uint32_t in_get_input_frames_lost(struct audio_stream_in* stream __unused) {
    return 0;
}

static int in_get_capture_position(const struct audio_stream_in* stream, int64_t* frames,
                                   int64_t* time) {
    struct amber_stream_in* in = (struct amber_stream_in*)stream;
    struct timespec ts;
    unsigned int avail;
    int ret = -ENODATA;

    if (!frames || !time) return -EINVAL;
    pthread_mutex_lock(&in->lock);
    if (in->pcm && pcm_get_htimestamp(in->pcm, &avail, &ts) == 0) {
        *frames = (int64_t)in->frames_read + avail;
        *time = ts.tv_sec * 1000000000LL + ts.tv_nsec;
        ret = 0;
    }
    pthread_mutex_unlock(&in->lock);
    return ret;
}

static int adev_open_input_stream(struct audio_hw_device* dev, audio_io_handle_t handle __unused,
                                  audio_devices_t devices __unused, struct audio_config* config,
                                  struct audio_stream_in** stream_in,
                                  audio_input_flags_t flags __unused, const char* address __unused,
                                  audio_source_t source __unused) {
    unsigned int channels = audio_channel_count_from_in_mask(config->channel_mask);
    struct amber_stream_in* in;
    struct audio_stream_in* s;

    /* One format: Android converts from it when an app asks for another. */
    if (config->sample_rate != IN_RATE || config->format != AUDIO_FORMAT_PCM_16_BIT ||
        (channels != 1 && channels != 2)) {
        config->sample_rate = IN_RATE;
        config->format = AUDIO_FORMAT_PCM_16_BIT;
        if (channels != 1 && channels != 2) config->channel_mask = AUDIO_CHANNEL_IN_MONO;
        return -EINVAL;
    }

    in = calloc(1, sizeof(*in));
    if (!in) return -ENOMEM;
    pthread_mutex_init(&in->lock, NULL);
    in->adev = (struct amber_device*)dev;
    in->channels = channels;
    in->mic = (unsigned int)property_get_int32("persist.amber.mic", 0) % IN_MICS;

    s = &in->stream;
    s->common.get_sample_rate = in_get_sample_rate;
    s->common.set_sample_rate = in_set_sample_rate;
    s->common.get_buffer_size = in_get_buffer_size;
    s->common.get_channels = in_get_channels;
    s->common.get_format = in_get_format;
    s->common.set_format = in_set_format;
    s->common.standby = in_standby;
    s->common.dump = in_dump;
    s->common.get_device = in_get_device;
    s->common.set_device = in_set_device;
    s->common.set_parameters = in_set_parameters;
    s->common.get_parameters = in_get_parameters;
    s->common.add_audio_effect = in_add_audio_effect;
    s->common.remove_audio_effect = in_remove_audio_effect;
    s->set_gain = in_set_gain;
    s->read = in_read;
    s->get_input_frames_lost = in_get_input_frames_lost;
    s->get_capture_position = in_get_capture_position;
    *stream_in = s;
    return 0;
}

static void adev_close_input_stream(struct audio_hw_device* dev __unused,
                                    struct audio_stream_in* stream) {
    in_standby(&stream->common);
    free(IN(stream)->raw);
    free(stream);
}

/* The device ------------------------------------------------------------- */

static int adev_init_check(const struct audio_hw_device* dev __unused) {
    return 0;
}

static int adev_set_voice_volume(struct audio_hw_device* dev __unused, float volume __unused) {
    return -ENOSYS;
}

static int adev_set_mode(struct audio_hw_device* dev __unused, audio_mode_t mode __unused) {
    return 0;
}

static int adev_set_mic_mute(struct audio_hw_device* dev, bool state) {
    ((struct amber_device*)dev)->mic_muted = state;
    return 0;
}

static int adev_get_mic_mute(const struct audio_hw_device* dev, bool* state) {
    if (!state) return -EINVAL;
    *state = ((const struct amber_device*)dev)->mic_muted;
    return 0;
}

static int adev_set_parameters(struct audio_hw_device* dev __unused, const char* kv __unused) {
    return 0;
}

static char* adev_get_parameters(const struct audio_hw_device* dev __unused,
                                 const char* keys __unused) {
    return strdup("");
}

static size_t adev_get_input_buffer_size(const struct audio_hw_device* dev __unused,
                                         const struct audio_config* config) {
    unsigned int channels = audio_channel_count_from_in_mask(config->channel_mask);

    return IN_PERIOD * (channels == 2 ? 2 : 1) * sizeof(int16_t);
}

static int adev_dump(const struct audio_hw_device* dev __unused, int fd __unused) {
    return 0;
}

static int adev_close(struct hw_device_t* device) {
    free(device);
    return 0;
}

static int adev_open(const struct hw_module_t* module, const char* name,
                     struct hw_device_t** device) {
    struct amber_device* adev;
    struct audio_hw_device* d;

    if (strcmp(name, AUDIO_HARDWARE_INTERFACE) != 0) return -EINVAL;

    adev = calloc(1, sizeof(*adev));
    if (!adev) return -ENOMEM;
    pthread_mutex_init(&adev->lock, NULL);

    d = &adev->device;
    d->common.tag = HARDWARE_DEVICE_TAG;
    /* 2.0: Android routes by stream parameters, with no audio patches. */
    d->common.version = AUDIO_DEVICE_API_VERSION_2_0;
    d->common.module = (struct hw_module_t*)module;
    d->common.close = adev_close;
    d->init_check = adev_init_check;
    d->set_voice_volume = adev_set_voice_volume;
    d->set_mode = adev_set_mode;
    d->set_mic_mute = adev_set_mic_mute;
    d->get_mic_mute = adev_get_mic_mute;
    d->set_parameters = adev_set_parameters;
    d->get_parameters = adev_get_parameters;
    d->get_input_buffer_size = adev_get_input_buffer_size;
    d->open_output_stream = adev_open_output_stream;
    d->close_output_stream = adev_close_output_stream;
    d->open_input_stream = adev_open_input_stream;
    d->close_input_stream = adev_close_input_stream;
    d->dump = adev_dump;

    {
        pthread_t thread;

        if (pthread_create(&thread, NULL, setup_thread, NULL) == 0) {
            pthread_detach(thread);
        } else {
            ALOGE("cannot start the amplifier's setup");
        }
    }
    *device = &d->common;
    return 0;
}

static struct hw_module_methods_t hal_module_methods = {
        .open = adev_open,
};

struct audio_module HAL_MODULE_INFO_SYM = {
        .common =
                {
                        .tag = HARDWARE_MODULE_TAG,
                        .module_api_version = AUDIO_MODULE_API_VERSION_0_1,
                        .hal_api_version = HARDWARE_HAL_API_VERSION,
                        .id = AUDIO_HARDWARE_MODULE_ID,
                        .name = "Lenovo Smart Display 8 audio HAL",
                        .author = "The LineageOS Project",
                        .methods = &hal_module_methods,
                },
};
