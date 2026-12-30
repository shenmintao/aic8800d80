#!/usr/bin/env python3
"""Exercise real driver callers with captured logging and mocked kernel services."""

from pathlib import Path
import json
import os
import shlex
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
DRIVER = ROOT / "drivers/aic8800/aic8800_fdrv"


def block(source, start):
    brace = source.index("{", start)
    end = brace + 1
    depth = 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


def function(source, signature):
    return block(source, source.index(signature))


PRELUDE = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#define KERN_ERR "\0013"
#define KERN_INFO "\0016"
#define KERN_DEBUG "\0017"

static char message[256];
static int calls;
static int error_calls;
static int printk(const char *format, ...)
    __attribute__((format(printf, 1, 2)));

static int printk(const char *format, ...)
{
    va_list args;
    int length;

    va_start(args, format);
    length = vsnprintf(message, sizeof(message), format, args);
    va_end(args);
    calls++;
    if (message[0] == '\001' && message[1] == '3')
        error_calls++;
    return length;
}

#include "aicwf_debug.h"
int aicwf_dbg_level = LOGERROR;
'''

SCAN_SERVICES = r'''
#define KERNEL_VERSION(a, b, c) (((a) << 16) | ((b) << 8) | (c))
#define LINUX_VERSION_CODE KERNEL_VERSION(6, 18, 71)
#define RWNX_DRV_STATUS_CONNECTING 1
#define NL80211_IFTYPE_STATION 2
#define NL80211_IFTYPE_P2P_CLIENT 8
#define RWNX_VIF_TYPE(vif) ((vif)->type)
#define wiphy_priv(wiphy) ((wiphy)->hw)
#define container_of(pointer, type, member) \
    ((type *)((char *)(pointer) - offsetof(type, member)))

struct wireless_dev { int unused; };
struct cfg80211_scan_request { struct wireless_dev *wdev; };
struct delayed_work { bool pending; };
struct rwnx_plat { bool wait_disconnect_cb; };
struct rwnx_vif {
    struct wireless_dev wdev;
    int drv_conn_state;
    int type;
    struct { bool external_auth; } sta;
};
struct rwnx_hw {
    struct rwnx_plat *plat;
    bool p2p_working;
    bool scanning;
    bool scan_cancelling;
    struct delayed_work scan_watch_work;
    int cb_lock;
    struct cfg80211_scan_request *scan_request;
    struct cfg80211_scan_request *cfg_scan_request;
};
struct wiphy { struct rwnx_hw *hw; };
int testmode;
static int submissions;
static int submit_result;
static int watch_starts;
static int watch_cancels;

static int atomic_read(const int *value) { return *value; }
static void spin_lock_bh(int *lock) { assert((*lock)++ == 0); }
static void spin_unlock_bh(int *lock) { assert(--(*lock) == 0); }
static inline void rwnx_scan_watch_start(struct rwnx_hw *hw)
{
    watch_starts++;
    hw->scan_watch_work.pending = true;
}
static inline bool cancel_delayed_work(struct delayed_work *work)
{
    bool pending = work->pending;
    watch_cancels++;
    work->pending = false;
    return pending;
}
static int rwnx_send_check_p2p(struct cfg80211_scan_request *request)
{
    (void)request;
    return 0;
}
static int rwnx_send_scanu_req(struct rwnx_hw *hw, struct rwnx_vif *vif,
                             struct cfg80211_scan_request *request)
{
    (void)hw;
    (void)vif;
    (void)request;
    submissions++;
    return submit_result;
}
'''

SCAN_CHECKS = r'''
int main(void)
{
    for (int reason = 0; reason < 6; reason++) {
        struct rwnx_plat plat = {0};
        struct rwnx_hw hw = { .plat = &plat };
        struct rwnx_vif vif = { .type = NL80211_IFTYPE_STATION };
        struct cfg80211_scan_request request = { .wdev = &vif.wdev };
        struct wiphy wiphy = { .hw = &hw };

        testmode = 0;
        switch (reason) {
        case 0:
            testmode = 1;
            break;
        case 1:
            vif.drv_conn_state = RWNX_DRV_STATUS_CONNECTING;
            break;
        case 2:
            plat.wait_disconnect_cb = true;
            break;
        case 3:
            hw.scanning = true;
            break;
        case 4:
            hw.p2p_working = true;
            break;
        case 5:
            vif.sta.external_auth = true;
            break;
        }

        calls = 0;
        submissions = 0;
        aicwf_dbg_level = LOGERROR;
        assert(rwnx_cfg80211_scan(&wiphy, &request) == -EBUSY);
        assert(calls == 0);
        assert(submissions == 0);
        assert(hw.cfg_scan_request == NULL && hw.scan_request == NULL);

        aicwf_dbg_level = LOGERROR | LOGINFO | LOGDEBUG;
        assert(rwnx_cfg80211_scan(&wiphy, &request) == -EBUSY);
        assert(calls == 1);
        assert(message[0] == '\001');
        assert(message[1] == (reason < 4 ? '7' : '6'));
        assert(submissions == 0);
    }

#ifdef SCAN_WATCH
    {
        struct rwnx_plat plat = {0};
        struct rwnx_hw hw = { .plat = &plat, .scan_cancelling = true };
        struct rwnx_vif vif = { .type = NL80211_IFTYPE_STATION };
        struct cfg80211_scan_request request = { .wdev = &vif.wdev };
        struct wiphy wiphy = { .hw = &hw };

        calls = 0;
        submissions = 0;
        assert(rwnx_cfg80211_scan(&wiphy, &request) == -EBUSY);
        assert(calls == 0 && submissions == 0);
        assert(hw.cfg_scan_request == NULL);
        assert(hw.cb_lock == 0 && watch_starts == 0 && watch_cancels == 0);
    }
#endif

    struct rwnx_plat plat = {0};
    struct rwnx_hw hw = { .plat = &plat };
    struct rwnx_vif vif = { .type = NL80211_IFTYPE_STATION };
    struct cfg80211_scan_request request = { .wdev = &vif.wdev };
    struct wiphy wiphy = { .hw = &hw };

    testmode = 0;
    calls = 0;
    submissions = 0;
    aicwf_dbg_level = LOGERROR;
    submit_result = -EIO;
    assert(rwnx_cfg80211_scan(&wiphy, &request) == -EIO);
    assert(submissions == 1);
    assert(hw.cfg_scan_request == NULL && hw.scan_request == NULL);
    assert(hw.cb_lock == 0);
#ifdef SCAN_WATCH
    assert(watch_starts == 1 && watch_cancels == 1);
    assert(!hw.scan_watch_work.pending);
#endif

    submit_result = 0;
    assert(rwnx_cfg80211_scan(&wiphy, &request) == 0);
    assert(submissions == 2);
    assert(hw.cfg_scan_request == &request);
    assert(hw.cb_lock == 0);
#ifdef SCAN_WATCH
    assert(watch_starts == 2 && watch_cancels == 1);
    assert(hw.scan_watch_work.pending);
#endif
    return 0;
}
'''

CONFIG_CHECKS = r'''
int main(void)
{
    rwnx_plat_userconfig_parsing(bundled, sizeof(bundled) - 1);
    assert(calls == 0);

#ifdef LEGACY_KEYS
    userconfig_info_t before = userconfig_info;
    rwnx_plat_nvram_set_value("loss_enable", "0");
    rwnx_plat_nvram_set_value("loss_value", "2");
    assert(calls == 0);
    assert(memcmp(&before, &userconfig_info, sizeof(before)) == 0);

    /* The real parser filters nondigits before the setter sees these values. */
    char normalized[] = "loss_enable=0junk\nloss_value=2x\n";
    rwnx_plat_userconfig_parsing(normalized, sizeof(normalized) - 1);
    assert(calls == 0);
    assert(memcmp(&before, &userconfig_info, sizeof(before)) == 0);

    aicwf_dbg_level = LOGDEBUG;
    rwnx_plat_nvram_set_value("loss_enable", "0");
    rwnx_plat_nvram_set_value("loss_value", "2");
    assert(calls == 2);
    assert(strncmp(message, "\0017", 2) == 0);
    assert(strstr(message, "unsupported legacy cmd: loss_value=2"));
    assert(memcmp(&before, &userconfig_info, sizeof(before)) == 0);

    calls = 0;
    rwnx_plat_userconfig_parsing(normalized, sizeof(normalized) - 1);
    assert(calls == 2 && error_calls == 0);
    assert(strstr(message, "unsupported legacy cmd: loss_value=2"));
    assert(memcmp(&before, &userconfig_info, sizeof(before)) == 0);

    calls = 0;
    aicwf_dbg_level = LOGERROR;
    rwnx_plat_nvram_set_value("loss_enable", "1");
    assert(calls == 1);
    assert(strncmp(message, "\0013", 2) == 0);
    assert(strstr(message, "invalid cmd: loss_enable"));
    calls = 0;
    rwnx_plat_nvram_set_value("loss_value", "9");
    assert(calls == 1);
    assert(strncmp(message, "\0013", 2) == 0);
    assert(strstr(message, "invalid cmd: loss_value"));
    assert(memcmp(&before, &userconfig_info, sizeof(before)) == 0);

    calls = 0;
    error_calls = 0;
    char unsupported[] = "loss_enable=1junk\nloss_value=8x\n";
    rwnx_plat_userconfig_parsing(unsupported, sizeof(unsupported) - 1);
    assert(calls == 2 && error_calls == 2);
    assert(strstr(message, "invalid cmd: loss_value"));
    assert(memcmp(&before, &userconfig_info, sizeof(before)) == 0);
#endif

    calls = 0;
    aicwf_dbg_level = LOGERROR;
    char valid[] = "loss_enable_2g4=1\nloss_value_2g4=4\n";
    rwnx_plat_userconfig_parsing(valid, sizeof(valid) - 1);
    assert(calls == 0);
    assert(userconfig_info.txpwr_loss.loss_enable_2g4 == 1);
    assert(userconfig_info.txpwr_loss.loss_value_2g4 == 4);

    char invalid[] = "loss_enable_typo=1\n";
    rwnx_plat_userconfig_parsing(invalid, sizeof(invalid) - 1);
    assert(calls == 1);
    assert(strncmp(message, "\0013", 2) == 0);
    assert(strstr(message, "invalid cmd: loss_enable_typo"));
    return 0;
}
'''

READ_SERVICES = r'''
struct aic_usb_dev { int unused; };
struct dbg_mem_read_cfm { unsigned int memaddr; unsigned int memdata; };
static int read_result;
static int rwnx_send_dbg_mem_read_req(struct aic_usb_dev *device,
                                     unsigned int address,
                                     struct dbg_mem_read_cfm *confirmation)
{
    (void)device;
    (void)address;
    (void)confirmation;
    return read_result;
}
static int read_configuration(void)
{
    struct aic_usb_dev device = {0};
    struct aic_usb_dev *usb_dev = &device;
    unsigned int rd_patch_addr = 0x120198;
    struct dbg_mem_read_cfm rd_patch_addr_cfm = {0};
    int ret;
'''

READ_CHECKS = r'''
    return 0;
}
int main(void)
{
    int errors[] = { -EIO, -ETIMEDOUT };
    for (unsigned int index = 0; index < sizeof(errors) / sizeof(errors[0]); index++) {
        calls = 0;
        read_result = errors[index];
        assert(read_configuration() == errors[index]);
        assert(calls == 1);
        assert(strncmp(message, "\0013", 2) == 0);
        assert(strstr(message, "rd fail:"));
    }
    calls = 0;
    read_result = 0;
    assert(read_configuration() == 0);
    assert(calls == 0);
    return 0;
}
'''


def run_fixture(source):
    compiler = shlex.split(os.environ.get("CC", "cc"))
    with tempfile.TemporaryDirectory() as directory:
        fixture = Path(directory) / "diagnostics.c"
        executable = Path(directory) / "diagnostics"
        fixture.write_text(PRELUDE + source)
        subprocess.run(
            compiler
            + [
                "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                "-I", str(DRIVER), str(fixture), "-o", str(executable),
            ],
            check=True,
        )
        subprocess.run([str(executable)], check=True)


class DiagnosticTests(unittest.TestCase):
    def test_scan_busy_diagnostics(self):
        source = (DRIVER / "rwnx_main.c").read_text()
        scan = function(source, "static int rwnx_cfg80211_scan(")
        defines = "#define SCAN_WATCH\n" if "rwnx_scan_watch_start(" in scan else ""
        run_fixture(defines + SCAN_SERVICES + scan + SCAN_CHECKS)

    def test_bundled_configuration_and_unknown_key(self):
        source = (DRIVER / "rwnx_platform.c").read_text()
        messages = (DRIVER / "lmac_msg.h").read_text()
        platform = (DRIVER / "rwnx_platform.h").read_text()
        end = messages.index("} xtal_cap_conf_t;") + len("} xtal_cap_conf_t;")
        first_type = messages.index("} txpwr_lvl_conf_t;")
        start = messages.rfind("typedef struct", 0, first_type)
        types = messages[start:end]
        userconfig_end = platform.index("} userconfig_info_t;") + len("} userconfig_info_t;")
        userconfig_start = platform.rfind("typedef struct", 0, userconfig_end)
        types += "\n" + platform[userconfig_start:userconfig_end]

        bundled = (ROOT / "fw/aic8800D80/aic_userconfig_8800d80.txt").read_text()
        code = "typedef uint8_t u8_l;\ntypedef int8_t s8_l;\n" + types
        code += "\nuserconfig_info_t userconfig_info;\n"
        code += "\n".join(
            line for line in source.splitlines()
            if line.startswith(("#define INIT ", "#define CMD ", "#define PRINT ", "#define GET_VALUE "))
        )
        code += "\n" + function(source, "int rwnx_atoi(")
        code += "\n" + function(source, "void rwnx_plat_nvram_set_value(")
        code += "\n" + function(source, "void rwnx_plat_userconfig_parsing(")
        code += "\nstatic char bundled[] = " + json.dumps(bundled) + ";\n"
        if "loss_enable=" in bundled:
            code += "#define LEGACY_KEYS\n"
        run_fixture(code + CONFIG_CHECKS)

    def test_firmware_read_errors_remain_visible(self):
        source = (ROOT / "drivers/aic8800/aic_load_fw/aic_compat_8800d80.c").read_text()
        patch = function(source, "int aicwf_patch_config_8800d80(")
        start = patch.index("if ((ret = rwnx_send_dbg_mem_read_req(")
        failure = block(patch, start)
        run_fixture(READ_SERVICES + failure + READ_CHECKS)


if __name__ == "__main__":
    unittest.main()
