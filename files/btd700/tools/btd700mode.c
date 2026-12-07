// btd700mode: print the dongle's audio mode, or set it (the dongle keeps it across replugs).
//   btd700mode                              -> high_quality | gaming | broadcast
//   btd700mode high_quality|gaming|broadcast   no write when the mode already matches
#include <btd700/btd700_c.h>

#include <stdio.h>
#include <string.h>

static const char* const NAMES[] = {"high_quality", "gaming", "broadcast"};

int main(int argc, char* argv[]) {
    int want = -1;
    if (argc == 2) {
        for (int i = 0; i < 3; ++i)
            if (strcmp(argv[1], NAMES[i]) == 0) want = i;
    }
    if (argc > 2 || (argc == 2 && want < 0)) {
        fprintf(stderr, "usage: btd700mode [high_quality|gaming|broadcast]\n");
        return 2;
    }

    btd700_driver_t* drv = NULL;
    btd700_audio_config_t cfg;
    btd700_error_t err = btd700_driver_create(&drv);
    if (err == BTD700_OK) err = btd700_driver_connect(drv);
    if (err == BTD700_OK) err = btd700_driver_audio_config(drv, &cfg);
    if (err == BTD700_OK && want >= 0 && (int)cfg.mode != want) {
        err = btd700_driver_set_audio_mode(drv, (btd700_audio_mode_t)want, cfg.transport);
        if (err == BTD700_OK) err = btd700_driver_audio_config(drv, &cfg);
        if (err == BTD700_OK && (int)cfg.mode != want) {
            fprintf(stderr, "btd700mode: the dongle stayed in %s\n", btd700_audio_mode_string(cfg.mode));
            btd700_driver_destroy(drv);
            return 1;
        }
    }
    if (err != BTD700_OK) {
        fprintf(stderr, "btd700mode: %s\n", btd700_error_string(err));
        if (drv) btd700_driver_destroy(drv);
        return 1;
    }
    if ((unsigned)cfg.mode < 3) puts(NAMES[cfg.mode]);
    btd700_driver_disconnect(drv);
    btd700_driver_destroy(drv);
    return 0;
}
