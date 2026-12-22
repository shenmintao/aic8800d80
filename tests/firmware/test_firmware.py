#!/usr/bin/env python3
"""Check initramfs firmware inventory and extracted probe error handling.

Run with Python 3 and a C compiler. Pass --modules BUILD_DIR to also check the
firmware metadata in built modules using modinfo. No modules are installed.
The probe test mocks USB and allocation, not kernel scheduling or hardware.
"""
from pathlib import Path
import argparse
import os
import re
import subprocess
import tempfile
import unittest

parser = argparse.ArgumentParser()
parser.add_argument("--modules", type=Path)
args, remaining = parser.parse_known_args()
ROOT = Path(__file__).resolve().parents[2]


def function(source, signature):
    start = source.index(signature)
    brace = source.index("{", start)
    end, depth = brace + 1, 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


class FirmwareTests(unittest.TestCase):
    def test_declared_files_match_installed_inventory(self):
        expected = {p.relative_to(ROOT / "fw").as_posix()
                    for p in (ROOT / "fw").rglob("*") if p.is_file()}
        header = (ROOT / "drivers/aic8800/aicwf_firmware.h").read_text()
        declared = re.findall(r'MODULE_FIRMWARE\("([^"]+)"\)', header)
        self.assertEqual(len(declared), len(set(declared)))
        self.assertEqual(set(declared), expected)

    @unittest.skipUnless(args.modules, "pass --modules to inspect built modules")
    def test_built_modules_declare_installed_files(self):
        expected = {p.relative_to(ROOT / "fw").as_posix()
                    for p in (ROOT / "fw").rglob("*") if p.is_file()}
        for name in ("aic_load_fw", "aic8800_fdrv"):
            with self.subTest(module=name):
                module = args.modules / name / (name + ".ko")
                declared = subprocess.check_output(
                    ["modinfo", "-F", "firmware", str(module)], text=True).splitlines()
                self.assertEqual(set(declared), expected)

    def test_loader_waits_for_a_real_confirmation(self):
        # Model one outstanding register read. Run the driver's queue and
        # completion code, including a reply racing the end of the wait.
        loader = ROOT / "drivers/aic8800/aic_load_fw"
        source = (loader / "aicbluetooth_cmds.c").read_text()
        header = (loader / "aicbluetooth_cmds.h").read_text()
        types = header[header.index("#define RWNX_80211_CMD_TIMEOUT_MS"):
                       header.index("struct aicbt_patch_info_t")]
        types += header[header.index("#define rwnx_cmd_e2amsg"):
                        header.index("static inline void put_u16")]
        types += header[header.index("enum rwnx_cmd_mgr_state {"):
                        header.index("};", header.index("struct rwnx_cmd_mgr {")) + 2]
        prelude = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
typedef uint16_t u16;
typedef uint32_t u32;
typedef int spinlock_t;
struct completion { int done; };
struct work_struct { int unused; };
static void kfree(void *p);
struct list_head { struct list_head *next, *prev; };
#define BIT(n) (1U << (n))
#define printk(...) ((void)0)
#define cmd_dump(cmd) ((void)0)
#define lockdep_assert_held(p) assert(*(p))
#define spin_lock_bh(p) do { assert(!*(p)); *(p) = 1; } while (0)
#define spin_unlock_bh(p) do { assert(*(p)); *(p) = 0; } while (0)
#define list_empty(h) ((h)->next == (h))
#define list_entry(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define init_completion(c) ((c)->done = 0)
#define complete(c) ((c)->done++)
#define msecs_to_jiffies(ms) (ms)
static void list_add_tail(struct list_head *n, struct list_head *h) {
    assert(list_empty(h));
    n->prev = n->next = h;
    h->prev = h->next = n;
}
static void list_del(struct list_head *n) {
    assert(n->prev->next == n);
    n->next->prev = n->prev;
    n->prev->next = n->next;
}
"""
        mock = r"""
static struct rwnx_cmd_mgr mgr;
static struct rwnx_cmd cmd;
static struct lmac_msg msg;
static int sent, freed_cmd, freed_msg, reply;
static long wait_result;
static void kfree(void *p) {
    if (p == &cmd) freed_cmd++;
    else { assert(p == &msg); freed_msg++; }
}
static void aicwf_set_cmd_tx(void *dev, struct lmac_msg *m, size_t len) {
    assert(m == &msg); sent++;
}
static long wait_for_completion_killable_timeout(struct completion *c, long timeout) {
    assert(c == &cmd.complete && timeout > 0 && sent == 1);
    if (reply) {
        spin_lock_bh(&mgr.lock);
        cmd.flags &= ~RWNX_CMD_FLAG_WAIT_CFM;
        cmd_complete(&mgr, &cmd);
        spin_unlock_bh(&mgr.lock);
        assert(c->done == 1);
    }
    return wait_result;
}
"""
        checks = r"""
static void check(long waited, int confirmed, int expected) {
    mgr = (struct rwnx_cmd_mgr){.state = RWNX_CMD_MGR_STATE_INITED};
    mgr.cmds.next = mgr.cmds.prev = &mgr.cmds;
    cmd = (struct rwnx_cmd){.flags = RWNX_CMD_FLAG_REQ_CFM, .a2e_msg = &msg};
    wait_result = waited; reply = confirmed;
    sent = freed_cmd = freed_msg = 0;
    assert(cmd_mgr_queue(&mgr, &cmd) == expected);
    assert(!mgr.lock && !mgr.queue_sz && list_empty(&mgr.cmds));
    assert(freed_cmd == 1 && freed_msg == 1);
    assert(mgr.state == (confirmed ? RWNX_CMD_MGR_STATE_INITED : RWNX_CMD_MGR_STATE_CRASHED));
    if (!confirmed) {
        cmd = (struct rwnx_cmd){.flags = RWNX_CMD_FLAG_REQ_CFM, .a2e_msg = &msg};
        assert(cmd_mgr_queue(&mgr, &cmd) == -EPIPE);
        assert(sent == 1 && freed_cmd == 2 && freed_msg == 2);
    }
}
int main(void) {
    check(1, 1, 0);
    check(0, 0, -ETIMEDOUT);
    check(-EINTR, 0, -EINTR);
    check(0, 1, 0);
    return 0;
}
"""
        with tempfile.TemporaryDirectory(prefix="aic-loader-test-") as temp:
            c_file = Path(temp) / "queue.c"
            binary = Path(temp) / "queue"
            c_file.write_text(prelude + types + function(source, "static void cmd_complete(")
                              + mock + function(source, "static int cmd_mgr_queue(") + checks)
            subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-o",
                            str(binary), str(c_file)], check=True)
            subprocess.run([str(binary)], check=True, timeout=10)

    def test_probe_errors_and_intentional_reenumeration(self):
        source = (ROOT / "drivers/aic8800/aic_load_fw/aicwf_usb.c").read_text()
        probe = function(source, "static int aicwf_usb_probe(")
        # Start before RX allocation so the fixture also exercises early cleanup.
        body = probe[probe.index("rx_priv = aicwf_rx_init(usb_dev);"):probe.rfind("}")]
        prelude = r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stddef.h>
#define USB_SPEED_HIGH 2
#define USB_SPEED_SUPER 3
#define PRODUCT_ID_AIC8801 1
#define PRODUCT_ID_AIC8800D81 2
#define PRODUCT_ID_AIC8800D81X2 3
#define PRODUCT_ID_AIC8800D89X2 4
#define txrx_err(...) ((void)0)
#define usb_err(...) ((void)0)
#define printk(...) ((void)0)
#define kfree(...) ((void)0)
struct usb_device { int speed; };
struct aic_usb_dev { int chipid; bool app_cmp; void *rx_priv; };
static int config_result, download_result, cleanup, downloads, reboots, fw_loaded;
static struct aic_usb_dev device;
static struct usb_device usb_device;
static bool rx_failed;
static int bus_result, rx_cleanup, cleared;
static void *aicwf_rx_init(void *dev) { return rx_failed ? NULL : dev; }
static int aicwf_bus_init(unsigned int len, void *dev) { return bus_result; }
static int aicwf_bus_start(void *bus) { return 0; }
static void aic_bt_platform_init(struct aic_usb_dev *dev) {}
static void system_reboot(struct aic_usb_dev *dev) { reboots++; }
static void rwnx_send_reboot(struct aic_usb_dev *dev) { reboots++; }
static int system_config(struct aic_usb_dev *dev) { return config_result; }
static int aicfw_download_fw(struct aic_usb_dev *dev) { downloads++; return download_result; }
static void aicwf_bus_deinit(void *dev) { cleanup++; }
static void aicwf_rx_deinit(void *rx) { assert(rx == &device); rx_cleanup++; }
static void dev_set_drvdata(void *dev, void *data) { assert(!data); cleared++; }
static void aicwf_usb_deinit(void *dev) {}
static void usb_set_intfdata(void *intf, void *data) {}
static int probe(void) {
    int ret = 0;
    struct aic_usb_dev *usb_dev = &device;
    struct usb_device *usb = &usb_device;
    void *bus_if = NULL, *dev = NULL, *intf = NULL, *rx_priv = NULL;
'''
        checks = r'''
}
static void setup(void) {
    config_result = download_result = cleanup = downloads = reboots = fw_loaded = 0;
    rx_failed = false; device.rx_priv = NULL;
    bus_result = rx_cleanup = cleared = 0;
    device.chipid = 0; device.app_cmp = false; usb_device.speed = USB_SPEED_HIGH;
}
int main(void) {
    setup(); assert(probe() == 0 && device.app_cmp && fw_loaded && downloads == 1);
    assert(!cleanup && !rx_cleanup && !cleared);
    setup(); rx_failed = true;
    assert(probe() == -ENOMEM && !cleanup && !rx_cleanup && cleared == 1 && !downloads);
    setup(); bus_result = -EAGAIN;
    assert(probe() == -EAGAIN && cleanup == 1 && rx_cleanup == 1 && cleared == 1 && !downloads);
    setup(); config_result = -ETIMEDOUT;
    assert(probe() == -ETIMEDOUT && cleanup == 1 && !downloads && !fw_loaded);
    setup(); config_result = -EIO;
    assert(probe() == -EIO && cleanup == 1 && downloads == 0 && !fw_loaded);
    setup(); config_result = 1;
    assert(probe() == -EIO && cleanup == 1 && downloads == 0);
    setup(); download_result = -ENOMEM;
    assert(probe() == -ENOMEM && cleanup == 1 && !device.app_cmp && !fw_loaded);
    setup(); download_result = 1; assert(probe() == -EIO && cleanup == 1);
    setup(); device.chipid = PRODUCT_ID_AIC8800D81;
    assert(probe() == 0 && reboots == 1 && cleanup == 1 && downloads == 0);
    setup(); usb_device.speed = 1;
    assert(probe() == 0 && reboots == 1 && cleanup == 1 && downloads == 0);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="aic-firmware-test-") as temp:
            c_file = Path(temp) / "probe.c"
            binary = Path(temp) / "probe"
            c_file.write_text(prelude + body + checks)
            subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-o",
                            str(binary), str(c_file)], check=True)
            subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    unittest.main(argv=[__file__] + remaining)

