// btd700mon: print a timestamped line whenever the dongle's connection
// state, active codec or link quality changes.
#define _POSIX_C_SOURCE 200809L

#include <btd700/btd700_c.h>

#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

static volatile sig_atomic_t g_running = 1;
static int g_dirty = 1;

static void on_signal(int sig) { (void)sig; g_running = 0; }

static void on_event(const btd700_event_t* event, void* user_data) {
    (void)event; (void)user_data;
    g_dirty = 1; // re-query outside the callback
}

static void codec_names(uint16_t mask, char* out, size_t size) {
    out[0] = '\0';
    for (int i = 0; i <= 5; ++i) {
        if (!(mask & (1 << i))) continue;
        if (out[0]) strncat(out, "+", size - strlen(out) - 1);
        strncat(out, btd700_codec_string((btd700_codec_t)i), size - strlen(out) - 1);
    }
    if (!out[0]) snprintf(out, size, "none");
}

int main(void) {
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = on_signal;
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);
    setvbuf(stdout, NULL, _IOLBF, 0);

    btd700_driver_t* drv = NULL;
    btd700_error_t err = btd700_driver_create(&drv);
    if (err == BTD700_OK) err = btd700_driver_connect(drv);
    if (err != BTD700_OK) {
        fprintf(stderr, "btd700mon: %s\n", btd700_error_string(err));
        return 1;
    }
    btd700_driver_set_event_callback(drv, on_event, NULL);

    char last[256] = "";
    time_t last_query = 0;

    while (g_running) {
        err = btd700_driver_poll_events(drv, 200);
        if (!g_running) break;
        if (err == BTD700_ERR_HID || err == BTD700_ERR_DEVICE_NOT_OPEN) {
            fprintf(stderr, "btd700mon: dongle disconnected\n");
            break;
        }

        // events trigger a refresh; a slow poll catches anything unannounced
        const time_t now = time(NULL);
        if (!g_dirty && now - last_query < 5) continue;
        g_dirty = 0;
        last_query = now;

        btd700_dongle_state_t state;
        btd700_audio_config_t cfg;
        btd700_audio_quality_t q;
        uint16_t active = 0;
        if (btd700_driver_state(drv, &state) != BTD700_OK ||
            btd700_driver_audio_config(drv, &cfg) != BTD700_OK ||
            btd700_driver_active_codec(drv, &active) != BTD700_OK ||
            btd700_driver_audio_quality(drv, &q) != BTD700_OK) {
            continue;
        }

        char codec[96], line[256];
        codec_names(active, codec, sizeof(codec));
        snprintf(line, sizeof(line), "%-16s codec: %-14s %s / %s  mode: %s",
                 btd700_dongle_state_string(state), codec,
                 btd700_audio_frequency_string(q.frequency),
                 btd700_audio_resolution_string(q.resolution),
                 btd700_audio_mode_string(cfg.mode));

        if (strcmp(line, last) != 0) {
            char ts[16];
            strftime(ts, sizeof(ts), "%H:%M:%S", localtime(&now));
            printf("%s  %s\n", ts, line);
            snprintf(last, sizeof(last), "%s", line);
        }
    }

    btd700_driver_disconnect(drv);
    btd700_driver_destroy(drv);
    return 0;
}
