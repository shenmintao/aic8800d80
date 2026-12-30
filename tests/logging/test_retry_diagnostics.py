#!/usr/bin/env python3
"""Capture diagnostics from real early-RX prefixes and connection busy guards."""

import unittest

from test_diagnostics import DRIVER, block, function, run_fixture


CONNECT_BUSY_RESULT = "-EBUSY"


RX_SERVICES = r'''
struct rx_buff { int unused; };
struct sk_buff { int unused; };
struct aicwf_rx_priv { int rxbuff_lock; };
struct aic_usb_dev {
    void *rwnx_hw;
    struct aicwf_rx_priv *rx_priv;
};
struct aicwf_usb_buf {
    struct aic_usb_dev *usbdev;
    struct rx_buff *rx_buff;
    struct sk_buff *skb;
};
struct urb { void *context; int status; };
static int rx_urb_cnt;
static int released;
static int returned;
static int resubmitted;

static inline void atomic_dec(int *value) { --*value; }
static inline int atomic_read(const int *value) { return *value; }
static inline void aicwf_prealloc_rxbuff_free(struct rx_buff *buffer, int *lock)
{
    assert(buffer != NULL);
    (void)lock;
    released++;
}
static inline void aicwf_dev_skb_free(struct sk_buff *buffer)
{
    assert(buffer != NULL);
    released++;
}
static void aicwf_usb_rx_buf_put(struct aic_usb_dev *device,
                               struct aicwf_usb_buf *buffer)
{
    assert(buffer->usbdev == device);
    returned++;
}
static void aicwf_usb_rx_submit_all_urb_(struct aic_usb_dev *device)
{
    assert(device->rwnx_hw == NULL);
    resubmitted++;
}
'''

RX_CHECKS = r'''
static void completions(int status, int mask)
{
    struct aicwf_rx_priv rx_priv = {0};
    struct aic_usb_dev device = { .rwnx_hw = NULL, .rx_priv = &rx_priv };
    struct aicwf_usb_buf buffer = { .usbdev = &device };
    struct urb urb = { .context = &buffer, .status = status };

    calls = 0;
    error_calls = 0;
    released = 0;
    returned = 0;
    resubmitted = 0;
    rx_urb_cnt = 120;
    aicwf_dbg_level = mask;

    for (int index = 0; index < 20; index++) {
#ifdef RX_PREALLOC
        struct rx_buff packet = {0};
        buffer.rx_buff = &packet;
#else
        struct sk_buff packet = {0};
        buffer.skb = &packet;
#endif
        aicwf_usb_rx_complete(&urb);
#ifdef RX_PREALLOC
        assert(buffer.rx_buff == NULL);
#else
        assert(buffer.skb == NULL);
#endif
        assert(released == index + 1 && returned == index + 1);
    }

    assert(rx_urb_cnt == 100);
    assert(resubmitted == (status == 0 ? 20 : 0));
    assert(error_calls == (status == 0 ? 0 : 20));
    assert(calls == (status == 0 && mask == LOGERROR ? 0 : 20));
    if (calls)
        assert(message[0] == '\001' && message[1] == (status == 0 ? '7' : '3'));
}

int main(void)
{
    int statuses[] = { 0, -EIO, -ETIMEDOUT, -EPROTO };
    for (unsigned int index = 0; index < sizeof(statuses) / sizeof(statuses[0]); index++) {
        completions(statuses[index], LOGERROR);
        completions(statuses[index], LOGERROR | LOGDEBUG);
    }
    return 0;
}
'''

CONNECTION_SERVICES = r'''
enum {
    RWNX_DRV_STATUS_DISCONNECTED,
    RWNX_DRV_STATUS_CONNECTING,
    RWNX_DRV_STATUS_CONNECTED,
    RWNX_DRV_STATUS_DISCONNECTING
};
struct rwnx_vif { int drv_conn_state; };
static int warnings;
static inline int atomic_read(const int *value) { return *value; }
#define WARN_ON(condition) do { if (condition) warnings++; } while (0)
'''

CONNECT_CHECKS = r'''
int main(void)
{
    int states[] = { RWNX_DRV_STATUS_CONNECTING, RWNX_DRV_STATUS_DISCONNECTING };
    int masks[] = { LOGERROR, LOGERROR | LOGDEBUG };
    for (unsigned int state = 0; state < sizeof(states) / sizeof(states[0]); state++) {
        for (unsigned int mask = 0; mask < sizeof(masks) / sizeof(masks[0]); mask++) {
            calls = 0;
            error_calls = 0;
            aicwf_dbg_level = masks[mask];
            for (int attempt = 0; attempt < 20; attempt++)
                assert(rwnx_cfg80211_connect(states[state]) == CONNECT_BUSY_RESULT);
            assert(calls == (masks[mask] == LOGERROR ? 0 : 20));
            assert(error_calls == 0);
            if (calls)
                assert(strncmp(message, "\0017", 2) == 0);
        }
    }
    return 0;
}
'''

DISCONNECT_CHECKS = r'''
int main(void)
{
    struct rwnx_vif vif = { .drv_conn_state = RWNX_DRV_STATUS_DISCONNECTING };
    int masks[] = { LOGERROR, LOGERROR | LOGDEBUG };
    for (unsigned int mask = 0; mask < sizeof(masks) / sizeof(masks[0]); mask++) {
        calls = 0;
        error_calls = 0;
        aicwf_dbg_level = masks[mask];
        for (int attempt = 0; attempt < 20; attempt++) {
            assert(rwnx_cfg80211_disconnect(&vif, 3) == -EBUSY);
            assert(vif.drv_conn_state == RWNX_DRV_STATUS_DISCONNECTING);
        }
        assert(calls == (masks[mask] == LOGERROR ? 0 : 20));
        assert(error_calls == 0 && warnings == 0);
        if (calls)
            assert(strncmp(message, "\0017", 2) == 0);
    }

    /* Leave the existing unexpected-state warning/error path intact. */
    calls = 0;
    error_calls = 0;
    aicwf_dbg_level = LOGERROR;
    vif.drv_conn_state = RWNX_DRV_STATUS_DISCONNECTED;
    assert(rwnx_cfg80211_disconnect(&vif, 3) == -EBUSY);
    assert(calls == 1 && error_calls == 1 && warnings == 1);
    assert(strncmp(message, "\0013", 2) == 0);
    return 0;
}
'''


class RetryDiagnosticTests(unittest.TestCase):
    def check_early_rx(self, preallocated):
        source = (DRIVER / "aicwf_usb.c").read_text()
        signature = "static void aicwf_usb_rx_complete("
        start = source.index(signature)
        if not preallocated:
            start = source.index(signature, start + len(signature))
        early_start = source.index("if(!usb_dev->rwnx_hw)", start)
        early_end = early_start + len(block(source, early_start))
        # Run the actual prefix, including buffer detachment and the URB counter.
        # Later receive paths are outside this fixture's initialization boundary.
        prefix = source[start:early_end] + "\n    (void)flags;\n    (void)rx_priv;\n}\n"
        define = "#define RX_PREALLOC\n" if preallocated else ""
        run_fixture(define + RX_SERVICES + prefix + RX_CHECKS)

    def test_early_rx_with_preallocation(self):
        self.check_early_rx(True)

    def test_early_rx_without_preallocation(self):
        self.check_early_rx(False)

    def connection_guards(self):
        source = (DRIVER / "rwnx_main.c").read_text()
        connect = function(source, "static int rwnx_cfg80211_connect(")
        disconnect = function(source, "static int rwnx_cfg80211_disconnect(")
        connecting = block(connect, connect.index("if(old_state == (int)RWNX_DRV_STATUS_DISCONNECTING"))
        disconnected = block(disconnect, disconnect.index("if(atomic_read(&rwnx_vif->drv_conn_state) == RWNX_DRV_STATUS_DISCONNECTED)"))
        disconnecting = block(disconnect, disconnect.index("if(atomic_read(&rwnx_vif->drv_conn_state) == RWNX_DRV_STATUS_DISCONNECTING)"))
        code = CONNECTION_SERVICES
        code += "\nstatic inline int rwnx_cfg80211_connect(int old_state) {\n"
        code += connecting + "\nreturn 1;\n}\n"
        code += "\nstatic inline int rwnx_cfg80211_disconnect(struct rwnx_vif *rwnx_vif, int reason_code) {\n"
        code += disconnected + "\n" + disconnecting + "\nreturn 1;\n}\n"
        return code

    def test_repeated_connect_requests(self):
        define = "#define CONNECT_BUSY_RESULT " + CONNECT_BUSY_RESULT + "\n"
        run_fixture(define + self.connection_guards() + CONNECT_CHECKS)

    def test_repeated_disconnect_requests(self):
        run_fixture(self.connection_guards() + DISCONNECT_CHECKS)


if __name__ == "__main__":
    unittest.main()
