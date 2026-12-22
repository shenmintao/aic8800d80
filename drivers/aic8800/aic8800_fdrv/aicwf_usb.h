/**
 * aicwf_usb.h
 *
 * USB function declarations
 *
 * Copyright (C) AICSemi 2018-2020
 */

#ifndef _AICWF_USB_H_
#define _AICWF_USB_H_

#include <linux/usb.h>
#include "rwnx_cmds.h"

#ifdef AICWF_USB_SUPPORT

/* USB Device ID */
#define USB_VENDOR_ID_AIC                0xA69C
#define USB_VENDOR_ID_TP                 0x2357
#define USB_VENDOR_ID_TENDA              0x2604
#define USB_VENDOR_ID_TENDA_V2           0x3625
#define USB_VENDOR_ID_AIC_V2             0x368B

#define USB_PRODUCT_ID_TP               0x014e
#define USB_PRODUCT_ID_MERCURY          0x014b
#define USB_PRODUCT_ID_FAST             0x014f

#define USB_PRODUCT_ID_TENDA_U11        0x001f
#define USB_PRODUCT_ID_TENDA_U11_PRO    0x0020
#define USB_PRODUCT_ID_TENDA_D80        0x0023
#define USB_PRODUCT_ID_TENDA_U11_PRO_V2 0x0024
#ifndef CONFIG_USB_BT
#define USB_PRODUCT_ID_AIC8800          0x8800
#define USB_PRODUCT_ID_AIC8801          0x8801
#define USB_PRODUCT_ID_AIC8800DC        0x88dc
#define USB_PRODUCT_ID_AIC8800DW        0x88dd
#define USB_PRODUCT_ID_AIC8800DE        0x88de
#define USB_PRODUCT_ID_AIC8800D81       0x8d81
#define USB_PRODUCT_ID_AIC8800D81X2     0x8d91
#define USB_PRODUCT_ID_AIC8800D89X2     0x8d99
#else
#define USB_PRODUCT_ID_AIC8801          0x8801
#define USB_PRODUCT_ID_AIC8800DC        0x88dc
#define USB_PRODUCT_ID_AIC8800DE        0x88de
#define USB_PRODUCT_ID_AIC8800DW        0x88dd
#define USB_PRODUCT_ID_AIC8800D81       0x8d81
#define USB_PRODUCT_ID_AIC8800D41       0x8d41
#define USB_PRODUCT_ID_AIC8800D81X2     0x8d91
#define USB_PRODUCT_ID_AIC8800D89X2     0x8d99
#define USB_PRODUCT_ID_AIC8800D80N      0x8d45
#define USB_PRODUCT_ID_AIC8800D80LN     0x8d46
#define USB_PRODUCT_ID_AIC8800D80WN     0x8d47
#define USB_PRODUCT_ID_AIC8800D40N      0x8d48
#define USB_PRODUCT_ID_AIC8800D40LN     0x8d49
#define USB_PRODUCT_ID_AIC8800D40WN     0x8d4a
#define USB_PRODUCT_ID_AIC8800DWN       0x8870
#define USB_PRODUCT_ID_AIC8800DLN       0x8871
#define USB_PRODUCT_ID_TENDA            0x0013
#define USB_PRODUCT_ID_TENDA_U2         0x0014
#define USB_PRODUCT_ID_TENDA_TX1U_NANO  0x0110
#define USB_PRODUCT_ID_AIC8800FC_CUS1   0x88df
#define USB_PRODUCT_ID_AIC8800FC_CUS2   0x88E0
#define USB_PRODUCT_ID_AIC8800FC_CUS3   0x88E1
#define USB_PRODUCT_ID_AIC8800FC_CUS4   0x88E2
#define USB_PRODUCT_ID_AIC8800FC_CUS5   0x88E3
#define USB_PRODUCT_ID_AIC8800FC_CUS6   0x88E5

#define USB_PRODUCT_ID_AIC8800M80_CUS0  0x8D84
#define USB_PRODUCT_ID_AIC8800M80_CUS1  0x8D83
#define USB_PRODUCT_ID_AIC8800M80_CUS2  0x8D85
#define USB_PRODUCT_ID_AIC8800M80_CUS3  0x8D86
#define USB_PRODUCT_ID_AIC8800D80_UGREEN  0x8D88
#define USB_PRODUCT_ID_AIC8800M80_CUS4  0x8D89
#define USB_PRODUCT_ID_AIC8800M80_CUS5  0x8D8A
#define USB_PRODUCT_ID_AIC8800M80_CUS6  0x8D8C
#define USB_PRODUCT_ID_AIC8800M80_CUS7  0x8D8B
#define USB_PRODUCT_ID_AIC8800M80_CUS8  0x8D8D
#endif

enum AICWF_IC{
	PRODUCT_ID_AIC8801	=	0,
	PRODUCT_ID_AIC8800DC,
	PRODUCT_ID_AIC8800DW,
	PRODUCT_ID_AIC8800DLN,
	PRODUCT_ID_AIC8800D80N,
	PRODUCT_ID_AIC8800D81,
	PRODUCT_ID_AIC8800D81X2,
	PRODUCT_ID_AIC8800D89X2
};


#define AICWF_USB_RX_URBS               (20)//(200)
#ifdef CONFIG_USB_MSG_IN_EP
#define AICWF_USB_MSG_RX_URBS           (100)
#endif
#ifdef CONFIG_USB_TX_AGGR
#define TXQLEN                          (2048*4)
#define AICWF_USB_TX_URBS               (50)
#else
#define AICWF_USB_TX_URBS               200//(100)
#endif
#define AICWF_USB_TX_LOW_WATER         (AICWF_USB_TX_URBS/4)//25%
#define AICWF_USB_TX_HIGH_WATER        (AICWF_USB_TX_LOW_WATER*3)//75%
#ifdef CONFIG_PLATFORM_HI
#define AICWF_USB_AGGR_MAX_PKT_SIZE     (2048*1)
#else
#define AICWF_USB_AGGR_MAX_PKT_SIZE     (2048*10)
#endif
#define AICWF_USB_MSG_MAX_PKT_SIZE      (2048)
#define AICWF_USB_MAX_PKT_SIZE          (2048)
#define AICWF_USB_MAX_AMSDU_PKT_SIZE    (2048*6)
#define AICWF_USB_FC_PERSTA_HIGH_WATER		64
#define AICWF_USB_FC_PERSTA_LOW_WATER		16


typedef enum {
    USB_TYPE_DATA         = 0X00,
    USB_TYPE_CFG          = 0X10,
    USB_TYPE_CFG_CMD_RSP  = 0X11,
    USB_TYPE_CFG_DATA_CFM = 0X12,
    USB_TYPE_CFG_PRINT    = 0X13
} usb_type;

enum aicwf_usb_state {
    USB_DOWN_ST,
    USB_UP_ST,
    USB_SLEEP_ST
};

struct aicwf_usb_buf {
    struct list_head list;
    struct aic_usb_dev *usbdev;
    struct urb *urb;
    struct sk_buff *skb;
#ifdef CONFIG_PREALLOC_RX_SKB
    struct rx_buff *rx_buff;
#endif
    #ifdef CONFIG_USB_NO_TRANS_DMA_MAP
    u8 *data_buf;
    dma_addr_t data_dma_trans_addr;
    #endif
    bool cfm;
    #ifdef CONFIG_USB_TX_AGGR
    u8 aggr_cnt;
    #endif
	u8* usb_align_data;
};

struct aic_usb_dev {
    struct rwnx_hw *rwnx_hw;
    struct rwnx_plat *plat;
    struct aicwf_bus *bus_if;
    struct usb_device *udev;
    struct usb_interface *intf;
    struct device *dev;
    struct aicwf_rx_priv* rx_priv;
    enum aicwf_usb_state state;
    struct rwnx_cmd_mgr cmd_mgr;
    /* The stall watch (rwnx_cmds.c): this device's join watch. */
    struct delayed_work join_watch_work;
    bool join_watch_on;
    unsigned long join_watch_since, join_scan_since;

#ifdef CONFIG_USB_TX_AGGR
    struct aicwf_tx_priv *tx_priv;
#endif

    struct usb_anchor rx_submitted;
    struct work_struct rx_urb_work;
#ifdef CONFIG_USB_MSG_IN_EP
	struct usb_anchor msg_rx_submitted;
	struct work_struct msg_rx_urb_work;
#endif

    spinlock_t rx_free_lock;
    spinlock_t tx_free_lock;
    spinlock_t tx_post_lock;
    spinlock_t tx_flow_lock;
#ifdef CONFIG_USB_MSG_IN_EP
	spinlock_t msg_rx_free_lock;
#endif

    struct list_head rx_free_list;
    struct list_head tx_free_list;
    struct list_head tx_post_list;
#ifdef CONFIG_USB_MSG_IN_EP
	struct list_head msg_rx_free_list;
#endif

    uint bulk_in_pipe;
    uint bulk_out_pipe;
#ifdef CONFIG_USB_MSG_OUT_EP
    uint msg_out_pipe;
#endif
#ifdef CONFIG_USB_MSG_IN_EP
	uint msg_in_pipe;
#endif

    int tx_free_count;
    int tx_post_count;
    bool rx_prepare_ready;
#if 0
    struct aicwf_usb_buf usb_tx_buf[AICWF_USB_TX_URBS];
    struct aicwf_usb_buf usb_rx_buf[AICWF_USB_RX_URBS];
#else
    struct aicwf_usb_buf *usb_tx_buf;
    struct aicwf_usb_buf *usb_rx_buf;
#endif

#ifdef CONFIG_USB_MSG_IN_EP
	struct aicwf_usb_buf usb_msg_rx_buf[AICWF_USB_MSG_RX_URBS];
#endif

    int msg_finished;
    wait_queue_head_t msg_wait;
    ulong msg_busy;
    struct urb *msg_out_urb;
    #ifdef CONFIG_USB_NO_TRANS_DMA_MAP
    dma_addr_t cmd_dma_trans_addr;
    #endif

#ifdef CONFIG_RX_TASKLET//AIDEN tasklet
	struct tasklet_struct recv_tasklet;
#endif
#ifdef CONFIG_TX_TASKLET//AIDEN tasklet
	struct tasklet_struct xmit_tasklet;
#endif
	/* Set only after rwnx_platform_init has created the vifs; the receive paths drop frames until
	 * then, because rwnx_hw is assigned before the vifs exist. Cleared before the platform goes. */
	bool platform_ready;
	atomic_t rx_dropped_notready;
	/* Command replies and indications need the manager, vif list and TX queues. */
	bool msg_ready;
	atomic_t msg_dropped_notready;
	u16 chipid;
    bool tbusy;
};

/* Data and management frames may be delivered only once the platform and its vifs are ready. */
static inline bool aicwf_usb_platform_ready(struct aic_usb_dev *usb)
{
	if (!usb || !smp_load_acquire(&usb->platform_ready))
		return false;
	return usb->rwnx_hw != NULL;
}

/* Command responses may be delivered only once the command manager exists. */
static inline bool aicwf_usb_msg_ready(struct aic_usb_dev *usb)
{
	if (!usb || !smp_load_acquire(&usb->msg_ready))
		return false;
	return usb->rwnx_hw != NULL;
}

void aicwf_usb_stop_rx(struct aic_usb_dev *usb);
extern void aicwf_usb_exit(void);
extern void aicwf_usb_register(void);
extern void aicwf_usb_tx_flowctrl(struct rwnx_hw *rwnx_hw, bool state);
#ifdef CONFIG_USB_MSG_IN_EP
int usb_msg_busrx_thread(void *data);
#endif
int usb_bustx_thread(void *data);
int usb_busrx_thread(void *data);
void rwnx_stop_sta_all_queues(void *sta, struct rwnx_hw *rwnx_hw);
void rwnx_wake_sta_all_queues(void *sta, struct rwnx_hw *rwnx_hw);
void aicwf_usb_cancel_all_urbs(struct aic_usb_dev *usb_dev);

extern void aicwf_hostif_ready(struct rwnx_plat *rwnx_plat);

#endif /* AICWF_USB_SUPPORT */
#endif /* _AICWF_USB_H_       */
