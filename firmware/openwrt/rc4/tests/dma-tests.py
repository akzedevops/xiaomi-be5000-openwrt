#!/usr/bin/env python3
"""Compile selected mt76 implementations against checked host-side resource mocks."""
import hashlib
import pathlib
import re
import subprocess
import sys
import tempfile


def function(source, name):
    signature = re.search(r"^(?:static\s+)?(?:int|void|bool)\s*\*?\s*"
                          + re.escape(name) + r"\s*\(", source, re.M)
    if not signature:
        raise ValueError("function not found: " + name)
    end = re.search(r"^}", source[signature.end():], re.M)
    if not end:
        raise ValueError("function end not found: " + name)
    return source[signature.start():signature.end() + end.end()]


FILES = {
    "dma.c": ("mt76_dma_alloc_queue", "mt76_dma_rx_cleanup", "mt76_dma_dequeue",
              "mt76_dma_tx_cleanup", "mt76_dma_rx_fill_buf", "mt76_dma_rx_queue_init",
              "mt76_dma_init", "mt76_dma_attach", "mt76_dma_cleanup"),
    "mac80211.c": ("mt76_create_page_pool",),
    "npu.c": ("mt76_npu_fill_rx_queue", "mt76_npu_queue_cleanup", "mt76_npu_rx_queue_init"),
    "mt7996/dma.c": ("mt7996_dma_rro_init", "native_rro_notify", "mt7996_npu_rro_start",
                    "mt7996_dma_rro_start", "mt7996_dma_init",
                    "mt7996_dma_rx_napi_disable", "mt7996_dma_cleanup"),
    "mt7996/npu.c": ("mt7996_npu_rx_queues_init",),
    "mt7996/init.c": ("mt7996_stop_hardware", "mt7996_init_hardware",
                     "mt7996_register_device", "mt7996_unregister_device"),
}

PREAMBLE = r"""
#define _GNU_SOURCE
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;
typedef uintptr_t dma_addr_t;
#define __iomem
#define GFP_KERNEL 0
#define NUMA_NO_NODE -1
#define DMA_FROM_DEVICE 1
#define PP_FLAG_DMA_MAP 1
#define PP_FLAG_DMA_SYNC_DEV 2
#define PAGE_SIZE 4096
#define ARRAY_SIZE(a) ((int)(sizeof(a) / sizeof((a)[0])))
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define ERR_PTR(err) ((void *)(intptr_t)(err))
#define IS_ERR(ptr) ((uintptr_t)(ptr) >= (uintptr_t)-4095)
#define PTR_ERR(ptr) ((int)(intptr_t)(ptr))
#define FIELD_GET(mask, value) (((value) & (mask)) >> __builtin_ctz(mask))
#define le32_to_cpu(value) (value)
#define cpu_to_le32(value) (value)
#define SKB_WITH_OVERHEAD(size) (size)
#define MT_BAND0 0
#define MT_BAND1 1
#define MT_BAND2 2
#define MT_MCUQ_WM 0
#define MT_MCUQ_WA 1
#define MT_MCUQ_FWDL 2
#define MT_MCUQ_ID(i) (i)
#define MT_MCUQ_RING_BASE(i) 0
#define MT_TXQ_ID(i) (i)
#define MT_TXQ_RING_BASE(i) 0
#define MT_RXQ_ID(i) (i)
#define MT_RXQ_RING_BASE(i) 0
#define MT_RXQ_RRO_AP_RING_BASE 0
#define MT_RXQ_RRO_IND_RING_BASE 0
#define MT_WFDMA0_PCIE1(i) 512
#define MT_WFDMA0(i) 0
#define MT_RING_SIZE 16
/* Keep >= 3 descriptors so a buffer fail can occur after a posted buffer. */
#define MT7996_NPU_TX_RING_SIZE 8
#define MT7996_NPU_RX_RING_SIZE 16
#define MT7996_TX_RING_SIZE 4
#define MT7996_TX_MCU_RING_SIZE 4
#define MT7996_TX_FWDL_RING_SIZE 4
#define MT7996_RX_MCU_RING_SIZE 4
#define MT7996_RX_MCU_RING_SIZE_WA 4
#define MT7996_RX_MCU_BUF_SIZE 4096
#define MT7996_RX_RING_SIZE 4
#define MT_RX_BUF_SIZE 4096
#define MT7996_RX_BUF_SIZE 4096
#define MT7996_RX_MSDU_PAGE_SIZE 4096
#define MT76_NPU_RX_BUF_SIZE 4096
#define NPU_RX0_DESC_NUM 4
#define NPU_RX1_DESC_NUM 4
#define MT76_HWRRO_V3 1
#define MT76_HWRRO_V3_1 2
#define MT_INT_RRO_RX_DONE 1
#define MT_INT_TX_DONE_BAND2 2
#define MT_INT_MASK_CSR 0
#define MT_INT_SOURCE_CSR 0
#define MT_AFE_CTL_BAND_PLL_03(i) 0
#define MT_AFE_CTL_BAND_PLL_03_MSB_EN 0
#define MT7996_TOKEN_SIZE 8192
#define MT76_STATE_INITIALIZED 0
#define MT_DRV_TXWI_NO_FREE 1
#define MT_DMA_CTL_DMA_DONE 1
#define MT_DMA_WED_IND_CMD_CNT 8
#define MT_DMA_MAGIC_CNT 16
#define RRO_IND_DATA1_MAGIC_CNT_MASK 0xffU
#define RRO_RXDMAD_DATA3_MAGIC_CNT_MASK 0xffU
#define IRQF_SHARED 1
#define CLOCK_BOOTTIME 0
#define HRTIMER_MODE_ABS_SOFT 0

#define MT_WED_Q_RX(i) 1
#define MT_WED_Q_TXFREE 2
#define MT_NPU_Q_TXFREE(i) 3
#define MT_NPU_Q_RX(i) 4
#define MT_NPU_Q_TX(i) 5
#define MT_WED_RRO_Q_IND 8
#define MT_WED_RRO_Q_RXDMAD_C 9
#define MT_WED_RRO_Q_DATA(i) 10
#define MT_WED_RRO_Q_MSDU_PG(i) 11
#define MT_QFLAG_WED_RRO_EN 16
#define MT_QFLAG_EMI_EN 32

static const char *case_name;
#define CHECK(expr) do { if (!(expr)) { \
    fprintf(stderr, "%s failed at %s:%d: %s\n", case_name, __FILE__, __LINE__, #expr); \
    exit(1); \
} } while (0)

struct mt76_dev;
struct mt7996_dev;
struct net_device;
struct napi_struct {
    struct net_device *dev;
    bool added, enabled;
};
struct net_device {
    struct mt76_dev *priv;
    char name[32];
    bool freed, threaded;
    int attached;
};
struct mtk_wed_device { int active; };
struct airoha_npu { int irqs[2]; };
struct mt76_phy {
    struct mt76_queue *q_tx[4];
    void *priv;
    int band_idx, mac_work;
    unsigned long state;
};
struct mt7996_phy { struct mt7996_dev *dev; struct mt76_phy *mt76; };
struct mt76_desc { u32 ctrl; };
struct mt76_wed_rro_desc { u32 ctrl; };
struct airoha_npu_tx_dma_desc { u32 ctrl; };
struct airoha_npu_rx_dma_desc { dma_addr_t addr; };
struct mt76_wed_rro_ind { u32 data1; };
struct mt76_rro_rxdmad_c { u32 data3; };
struct mt76_queue_entry {
    void *buf, *txwi;
    unsigned dma_len[2];
    dma_addr_t dma_addr[2];
};
struct page_pool;
struct page { struct page_pool *owner; bool returned; };
struct mt76_queue {
    struct mt76_dev *dev;
    struct mt76_desc *desc;
    struct mt76_queue_entry *entry;
    struct page_pool *page_pool;
    struct mtk_wed_device *wed;
    void *regs;
    u32 *emi_cpu_idx;
    dma_addr_t desc_dma;
    unsigned flags;
    int ndesc, buf_size, buf_offset, hw_idx, lock, cleanup_lock;
    int head, tail, queued, pending, magic_cnt;
    void *rx_head;
    bool rx_skip_frags;
};
struct page_pool { struct mt76_queue *q; bool destroyed; int refs; };
struct page_pool_params {
    int order, flags, nid, pool_size, dma_dir, max_len, offset;
    void *dev;
    struct napi_struct *napi;
};
struct mt76_queue_buf { dma_addr_t addr; int len; bool skip_unmap; };
struct ieee80211_hw { const char *wiphy; };
struct driver_ops { int drv_flags; };
struct mt76_queue_ops {
    int (*init)(struct mt76_dev *, int (*)(struct napi_struct *, int));
    int (*alloc)(struct mt76_dev *, struct mt76_queue *, int, int, int, u32);
    void (*rx_queue_init)(struct mt76_dev *, enum mt76_rxq_id,
                          int (*)(struct napi_struct *, int));
    void (*rx_cleanup)(struct mt76_dev *, struct mt76_queue *);
    void (*tx_cleanup)(struct mt76_dev *, struct mt76_queue *, bool);
    void (*reset_q)(struct mt76_dev *, struct mt76_queue *, bool);
};
struct mt76_dev {
    struct mt76_phy phy, *phys[3];
    struct mt76_queue q_rx[__MT_RXQ_MAX], *q_mcu[3], tx[4];
    struct napi_struct tx_napi, napi[__MT_RXQ_MAX];
    struct net_device *napi_dev, *tx_napi_dev;
    const struct mt76_queue_ops *queue_ops;
    struct ieee80211_hw *hw;
    struct driver_ops *drv;
    int tx_worker, mutex;
    void *dev, *dma_dev;
    int hwrro_mode, token_start, token_size;
    struct {
        void *an7552, *regs;
        struct airoha_npu *npu;
        struct mtk_wed_device wed, wed_hif2;
        int irqmask, wed_reset, wed_reset_complete;
    } mmio;
};
struct cpu_rings { struct { u32 idx; } ring[1]; };
struct mt7996_dev {
    struct mt76_dev mt76;
    struct mt7996_phy phy;
    struct mt76_phy mphy;
    struct { bool hw_init_done; } recovery;
    struct {
        struct { struct cpu_rings *ptr; dma_addr_t phy_addr; } emi_rings_cpu;
        int work, poll_list, page_cache, page_map[4], lock;
    } wed_rro;
    int init_work, reconf_work, attlm_work, cntdwn_timer, cntdwn_work;
    int rdd_resume_work, rc_work, sta_rc_list, twt_list, reset_wait, reset_work;
    int dump_work, dump_mutex;
    bool vow_atf_en, hif2, irq_stopped;
    int chip;
};
enum injection { NONE, DESC, DESC_ERR, ENTRY, POOL, BUF_FIRST, BUF_SECOND,
                 RX_NETDEV, TX_NETDEV, NPU_QUEUES_START, NPU_RRO_SETUP,
                 NPU_START, EXT_NPU_IRQ, MCU_START, WED_SETUP };
static const char *const fault_names[] = {
    [NONE]="none", [DESC]="desc", [DESC_ERR]="desc-errptr", [ENTRY]="entry",
    [POOL]="pool", [BUF_FIRST]="buf-first", [BUF_SECOND]="buf-second",
    [RX_NETDEV]="rx-netdev", [TX_NETDEV]="tx-netdev",
    [NPU_QUEUES_START]="npu-queues-start", [NPU_RRO_SETUP]="npu-rro-setup",
    [NPU_START]="npu-start", [EXT_NPU_IRQ]="ext-npu-irq", [MCU_START]="mcu-start", [WED_SETUP]="wed-setup-after-prefill",
};
static const char *const queue_names[] = {
    [MT_RXQ_MAIN]="MAIN", [MT_RXQ_MCU]="MCU", [MT_RXQ_MCU_WA]="MCU_WA",
    [MT_RXQ_BAND1]="BAND1", [MT_RXQ_BAND1_WA]="BAND1_WA",
    [MT_RXQ_MAIN_WA]="MAIN_WA", [MT_RXQ_BAND2]="BAND2",
    [MT_RXQ_BAND2_WA]="BAND2_WA", [MT_RXQ_RRO_BAND0]="RRO_BAND0",
    [MT_RXQ_RRO_BAND1]="RRO_BAND1", [MT_RXQ_RRO_BAND2]="RRO_BAND2",
    [MT_RXQ_MSDU_PAGE_BAND0]="MSDU_PAGE_BAND0",
    [MT_RXQ_MSDU_PAGE_BAND1]="MSDU_PAGE_BAND1",
    [MT_RXQ_MSDU_PAGE_BAND2]="MSDU_PAGE_BAND2", [MT_RXQ_RRO_IND]="RRO_IND",
    [MT_RXQ_RRO_RXDMAD_C]="RRO_RXDMAD_C", [MT_RXQ_TXFREE_BAND0]="TXFREE_BAND0",
    [MT_RXQ_TXFREE_BAND1]="TXFREE_BAND1", [MT_RXQ_TXFREE_BAND2]="TXFREE_BAND2",
    [MT_RXQ_NPU0]="NPU0", [MT_RXQ_NPU1]="NPU1",
};
struct fixture {
    struct mt7996_dev dev;
    struct ieee80211_hw hw;
    struct driver_ops drv;
    struct cpu_rings emi;
    struct airoha_npu ext_npu;
    char reg_space[4096];
    enum injection fault;
    int fault_qid, seen, num_netdev, netdev_alloc_calls, num_pools;
    int buffer_tries[__MT_RXQ_MAX], queue_tries[__MT_RXQ_MAX];
    int disable_count, npu_stop_count, npu_release_count, irq_release_count;
    bool dma_running, native_running, native_staged, ext_running, was_dma_enabled;
    void *heap[1024];
    int heap_count;
    struct mt76_queue *last_queue;
    struct page *mapped[1024];
    int mapped_count;
};
static struct fixture *fx;

static void *host_alloc(size_t size)
{
    void *obj = calloc(1, size);
    CHECK(obj);
    CHECK(fx->heap_count < ARRAY_SIZE(fx->heap));
    fx->heap[fx->heap_count++] = obj;
    return obj;
}
static int qid(struct mt76_queue *q)
{
    for (int i = 0; i < __MT_RXQ_MAX; i++)
        if (q == &fx->dev.mt76.q_rx[i])
            return i;
    return -1;
}
static bool fail(enum injection type, int id)
{
    if (fx->fault != type || fx->fault_qid != id)
        return false;
    fx->seen++;
    return true;
}
static bool armed(enum injection type)
{
    return fail(type, -1);
}
static int wanted_error(enum injection type)
{
    if (type == DESC || type == ENTRY || type == RX_NETDEV || type == TX_NETDEV)
        return -ENOMEM;
    if (type == POOL)
        return -ENOSPC;
    if (type == NONE || type == BUF_FIRST || type == BUF_SECOND)
        return 0;
    return -EIO;
}

static bool mt76_queue_is_rx(struct mt76_dev *dev, struct mt76_queue *q) { return qid(q) >= 0; }
static bool mt76_queue_is_wed_rro(struct mt76_queue *q) { return (q->flags & 15) >= 8; }
static bool mt76_queue_is_wed_rro_ind(struct mt76_queue *q) { return (q->flags & 15) == 8; }
static bool mt76_queue_is_wed_rro_rxdmad_c(struct mt76_queue *q) { return (q->flags & 15) == 9; }
static bool mt76_queue_is_wed_rro_data(struct mt76_queue *q) { return (q->flags & 15) == 10; }
static bool mt76_queue_is_wed_rro_msdu_pg(struct mt76_queue *q) { return (q->flags & 15) == 11; }
static bool mt76_queue_is_wed_rx(struct mt76_queue *q) { return (q->flags & 15) == 1; }
static bool mt76_queue_is_wed_tx_free(struct mt76_queue *q) { return (q->flags & 15) == 2; }
static bool mt76_queue_is_npu_tx(struct mt76_queue *q) { return (q->flags & 15) == 5; }
static bool mt76_queue_is_npu_rx(struct mt76_queue *q) { return (q->flags & 15) == 4; }
static bool mt76_queue_is_npu(struct mt76_queue *q) { return mt76_queue_is_npu_rx(q) || mt76_queue_is_npu_tx(q); }
static bool mt76_queue_is_emi(struct mt76_queue *q) { return q->flags & MT_QFLAG_EMI_EN; }
static bool mt76_is_mmio(struct mt76_dev *dev) { return true; }
static bool is_mt7996(struct mt76_dev *dev) { return fx->dev.chip == 7996; }
static bool is_mt7992(struct mt76_dev *dev) { return fx->dev.chip == 7992; }
static bool mt76_npu_device_active(struct mt76_dev *dev) { return dev->mmio.npu; }
static bool mt76_npu_tx_active(struct mt76_dev *dev) { return dev->mmio.npu; }
static bool mtk_wed_device_active(struct mtk_wed_device *wed) { return wed->active; }
static bool mtk_wed_get_rx_capa(struct mtk_wed_device *wed) { return wed->active; }
static bool an7552_npu_active(void *npu) { return npu; }
static bool an7552_npu_rro_active(void *npu) { return npu && fx->native_staged; }
static bool mt7996_has_hwrro(struct mt7996_dev *dev) { return dev->mt76.hwrro_mode; }
static bool mt7996_has_wa(struct mt7996_dev *dev) { return true; }
static bool mt7996_band_valid(struct mt7996_dev *dev, int band) { return band < 2 || is_mt7996(&dev->mt76); }

static void spin_lock_init(int *lock) { *lock = 1; }
static void spin_lock_bh(int *lock) { CHECK(*lock == 1); *lock = 2; }
static void spin_unlock_bh(int *lock) { CHECK(*lock == 2); *lock = 1; }
#define mutex_lock(x) ((void)(x))
#define mutex_unlock(x) ((void)(x))
#define rcu_dereference_protected(p, lock) (p)
#define devm_kasprintf(...) "mt76-npu"
#define dev_kfree_skb(...) ((void)0)

static void *mt76_dma_alloc_coherent(struct mt76_dev *dev, size_t size,
                                    dma_addr_t *addr, int flags)
{
    struct mt76_queue *q = container_of(addr, struct mt76_queue, desc_dma);
    int id = qid(q);
    fx->last_queue = q;
    if (id >= 0)
        fx->queue_tries[id]++;
    if (fail(DESC, id))
        return NULL;
    if (fail(DESC_ERR, id))
        return ERR_PTR(-EIO);
    void *desc = host_alloc(size);
    *addr = (dma_addr_t)desc;
    return desc;
}
static void *devm_kzalloc(void *dev, size_t size, int flags)
{
    CHECK(fx->last_queue && fx->last_queue->desc);
    if (fail(ENTRY, qid(fx->last_queue)))
        return NULL;
    return host_alloc(size);
}
static struct page_pool *page_pool_create(struct page_pool_params *params)
{
    struct mt76_queue *q = fx->last_queue;
    int id = qid(q);
    CHECK(q && q->desc && q->entry);
    if (id >= 0)
        CHECK(params->napi == &fx->dev.mt76.napi[id]);
    if (fail(POOL, id))
        return ERR_PTR(-ENOSPC);
    struct page_pool *pool = host_alloc(sizeof(*pool));
    pool->q = q;
    fx->num_pools++;
    return pool;
}
static void page_pool_destroy(struct page_pool *pool)
{
    /* Kernel page_pool_destroy explicitly accepts NULL. */
    if (!pool)
        return;
    CHECK(!IS_ERR(pool) && !pool->destroyed && pool->refs == 0);
    CHECK(!fx->dma_running && !fx->native_staged && !fx->ext_running);
    CHECK(!fx->was_dma_enabled || fx->dev.irq_stopped);
    CHECK(qid(pool->q) < 0 || !fx->dev.mt76.napi[qid(pool->q)].added);
    pool->destroyed = true;
    fx->num_pools--;
}
static void *mt76_get_page_pool_buf(struct mt76_queue *q, int *offset, int size)
{
    int id = qid(q);
    CHECK(id >= 0 && q->page_pool && !q->page_pool->destroyed);
    int count = ++fx->buffer_tries[id];
    if ((count == 1 && fail(BUF_FIRST, id)) ||
        (count == 2 && fail(BUF_SECOND, id)))
        return NULL;
    struct page *page = host_alloc(sizeof(*page));
    page->owner = q->page_pool;
    page->owner->refs++;
    *offset = 0;
    if (mt76_queue_is_wed_rro(q)) {
        CHECK(fx->mapped_count < ARRAY_SIZE(fx->mapped));
        fx->mapped[fx->mapped_count++] = page;
    }
    return page;
}
static void mt76_put_page_pool_buf(void *buf, bool direct)
{
    struct page *page = buf;
    CHECK(page && !page->returned && !page->owner->destroyed);
    CHECK(page->owner->refs > 0);
    page->returned = true;
    page->owner->refs--;
}
#define virt_to_head_page(p) ((struct page *)(p))
static dma_addr_t page_pool_get_dma_addr(struct page *page) { return (dma_addr_t)page; }
static int page_pool_get_dma_dir(struct page_pool *pool) { CHECK(pool && !pool->destroyed); return DMA_FROM_DEVICE; }
#define dma_sync_single_for_cpu(...) ((void)0)
static struct net_device *alloc_netdev_dummy(size_t size)
{
    enum injection stage = fx->netdev_alloc_calls++ ? TX_NETDEV : RX_NETDEV;
    if (armed(stage))
        return NULL;
    struct net_device *netdev = host_alloc(sizeof(*netdev));
    fx->num_netdev++;
    return netdev;
}
static void free_netdev(struct net_device *dev)
{
    CHECK(dev && !dev->freed && !dev->attached);
    dev->freed = true;
    fx->num_netdev--;
}
#define netdev_priv(dev) (&(dev)->priv)
#define wiphy_name(name) (name)
#define init_completion(x) (*(x) = 1)
static void netif_napi_add(struct net_device *dev, struct napi_struct *napi,
                          int (*poll)(struct napi_struct *, int))
{
    CHECK(dev && !dev->freed && !napi->added);
    napi->dev = dev;
    napi->added = true;
    dev->attached++;
}
#define netif_napi_add_tx netif_napi_add
static void napi_enable(struct napi_struct *napi)
{
    CHECK(napi->added && !napi->enabled);
    napi->enabled = true;
}
static void napi_disable(struct napi_struct *napi)
{
    CHECK(napi->added && napi->dev && !napi->dev->freed && napi->enabled);
    napi->enabled = false;
}
static void netif_napi_del(struct napi_struct *napi)
{
    CHECK(napi->added && napi->dev && !napi->dev->freed && !napi->enabled);
    napi->added = false;
    napi->dev->attached--;
    /* Linux leaves the dev pointer after deletion. */
}
static void napi_schedule(struct napi_struct *napi) { (void)napi; }
"""

MOCKS = r"""
static int mt76_dma_alloc_queue(struct mt76_dev *, struct mt76_queue *, int, int, int, u32);
static int mt76_dma_init(struct mt76_dev *, int (*)(struct napi_struct *, int));
static int mt76_create_page_pool(struct mt76_dev *, struct mt76_queue *);
static void mt76_dma_attach(struct mt76_dev *);
static void mt76_dma_cleanup(struct mt76_dev *);
static void *mt76_dma_dequeue(struct mt76_dev *, struct mt76_queue *, bool, int *, u32 *, bool *, bool *);
static void mt76_dma_rx_cleanup(struct mt76_dev *, struct mt76_queue *);
static void mt76_dma_tx_cleanup(struct mt76_dev *, struct mt76_queue *, bool);
static int mt76_dma_rx_fill_buf(struct mt76_dev *, struct mt76_queue *, bool);
static void mt76_dma_rx_queue_init(struct mt76_dev *, enum mt76_rxq_id,
                                  int (*)(struct napi_struct *, int));
static void mt7996_dma_cleanup(struct mt7996_dev *);
static void mt7996_dma_rx_napi_disable(struct mt7996_dev *);
static int mt7996_npu_rx_queues_init(struct mt7996_dev *);
static int mt7996_dma_rro_init(struct mt7996_dev *);
static int mt76_npu_rx_queue_init(struct mt76_dev *, struct mt76_queue *);
static void mt76_npu_queue_cleanup(struct mt76_dev *, struct mt76_queue *);

static void mt76_dma_queue_magic_cnt_init(struct mt76_dev *dev, struct mt76_queue *q) {}
static void mt76_npu_queue_setup(struct mt76_dev *dev, struct mt76_queue *q) {}
static int mt76_wed_dma_setup(struct mt76_dev *dev, struct mt76_queue *q, bool reset)
{
    if (!mt76_queue_is_wed_tx_free(q))
        return 0;
    CHECK(mt76_dma_rx_fill_buf(dev, q, false) > 0);
    return fail(WED_SETUP, qid(q)) ? -EIO : 0;
}
static void mt76_dma_queue_reset(struct mt76_dev *dev, struct mt76_queue *q, bool reset)
{
    CHECK(q->desc && q->entry);
    q->head = q->tail = q->queued = 0;
}
static void mt76_dma_kick_queue(struct mt76_dev *dev, struct mt76_queue *q)
{
    CHECK(q->desc && q->entry);
}
static int mt76_dma_add_rx_buf(struct mt76_dev *dev, struct mt76_queue *q,
                               struct mt76_queue_buf *qbuf, void *buf)
{
    CHECK(q->desc && q->entry && q->page_pool && !q->page_pool->destroyed);
    q->entry[q->head].buf = buf;
    q->head = (q->head + 1) % q->ndesc;
    q->queued++;
    return 0;
}
static void *mt76_dma_get_buf(struct mt76_dev *dev, struct mt76_queue *q,
                             int idx, int *len, u32 *info, bool *more, bool *drop, bool flush)
{
    CHECK(q->desc && q->entry && q->page_pool && !q->page_pool->destroyed);
    void *buf = q->entry[idx].buf;
    q->entry[idx].buf = NULL;
    if (!buf)
        CHECK(mt76_queue_is_wed_rro_rxdmad_c(q) || mt76_queue_is_wed_rro_ind(q));
    return buf;
}
static int mt76_dma_read_dma_idx(struct mt76_queue *q, int index) { return q->head; }
static void mt76_dma_sync_idx(struct mt76_dev *dev, struct mt76_queue *q)
{
    CHECK(q->desc && q->entry);
}
static void mt76_dma_tx_cleanup_idx(struct mt76_dev *dev, struct mt76_queue *q, int i,
                                   struct mt76_queue_entry *entry)
{
    CHECK(q->entry && q->desc && q->queued > 0);
    *entry = q->entry[i];
    q->tail = (q->tail + 1) % q->ndesc;
    q->queued--;
}
#define wake_up(...) ((void)0)
#define mt76_npu_txdesc_cleanup(...) ((void)0)
#define mt76_queue_tx_complete(...) ((void)0)
#define mt76_put_txwi(...) ((void)0)
#define mt76_worker_disable(...) ((void)0)
#define mt76_free_pending_txwi(...) ((void)0)
#define mt76_free_pending_rxwi(...) ((void)0)
static void mtk_wed_device_detach(struct mtk_wed_device *wed) { wed->active = false; }

static const struct mt76_queue_ops mt76_dma_ops = {
    .init = mt76_dma_init,
    .alloc = mt76_dma_alloc_queue,
    .rx_queue_init = mt76_dma_rx_queue_init,
    .rx_cleanup = mt76_dma_rx_cleanup,
    .tx_cleanup = mt76_dma_tx_cleanup,
    .reset_q = mt76_dma_queue_reset,
};
static void mt7996_dma_config(struct mt7996_dev *dev) {}
static void mt7996_dma_disable(struct mt7996_dev *dev, bool reset)
{
    fx->disable_count++;
    fx->dma_running = false;
}
static void mt7996_dma_enable(struct mt7996_dev *dev, bool reset)
{
    CHECK(!fx->dma_running && !dev->irq_stopped);
    fx->dma_running = true;
    fx->was_dma_enabled = true;
}
static void mt7996_pci_release_irqs(struct mt7996_dev *dev)
{
    if (!dev->irq_stopped) {
        dev->irq_stopped = true;
        dev->mphy.state &= ~1UL;
        fx->irq_release_count++;
    }
}
static void mt7996_rro_msdu_page_map_free(struct mt7996_dev *dev)
{
    CHECK(!fx->native_staged && !fx->dma_running);
    for (int i = 0; i < fx->mapped_count; i++)
        mt76_put_page_pool_buf(fx->mapped[i], false);
    fx->mapped_count = 0;
}
static void mt76_npu_stop(struct mt76_dev *dev)
{
    if (fx->ext_running) {
        fx->ext_running = false;
        fx->npu_release_count++;
    }
}
static void an7552_npu_stop(void *npu)
{
    if (npu && fx->native_staged) {
        fx->native_staged = false;
        fx->native_running = false;
        fx->npu_stop_count++;
    }
}
static int an7552_npu_queues_start(void *npu)
{
    if (!npu)
        return 0;
    if (armed(NPU_QUEUES_START))
        return -EIO;
    fx->native_staged = true;
    return 0;
}
#define an7552_npu_txfree_write(...) ((void)0)
static int mock_rro_setup(void)
{
    CHECK(fx->native_staged);
    return armed(NPU_RRO_SETUP) ? -EIO : 0;
}
#define an7552_npu_rro_setup(...) mock_rro_setup()
static int an7552_npu_start(void *npu)
{
    if (!npu)
        return 0;
    if (armed(NPU_START))
        return -EIO;
    CHECK(fx->native_staged);
    fx->native_running = true;
    return 0;
}
static int devm_request_irq(void *dev, int irq, int (*fn)(int, void *), int flags,
                            const char *name, struct mt76_queue *q)
{
    CHECK(qid(q) == MT_RXQ_NPU0 || qid(q) == MT_RXQ_NPU1);
    if (fail(EXT_NPU_IRQ, qid(q)))
        return -EIO;
    fx->ext_running = true;
    return 0;
}
static int mt76_npu_irq_handler(int irq, void *q) { return 0; }
static int mt76_npu_rx_poll(struct napi_struct *napi, int budget) { return 0; }
static int mt76_dma_rx_poll(struct napi_struct *napi, int budget) { return 0; }
static int mt7996_poll_tx(struct napi_struct *napi, int budget) { return 0; }
static int mt7996_init_tx_queues(struct mt7996_phy *phy, int idx, int n_desc,
                                int base, struct mtk_wed_device *wed)
{
    struct mt76_dev *dev = &phy->dev->mt76;
    phy->mt76->q_tx[0] = &dev->tx[0];
    return mt76_dma_alloc_queue(dev, &dev->tx[0], idx, n_desc, 0, base);
}
static int mt76_init_mcu_queue(struct mt76_dev *dev, int queue, int idx, int n_desc, int base)
{
    dev->q_mcu[queue] = &dev->tx[1 + queue];
    return mt76_dma_alloc_queue(dev, dev->q_mcu[queue], idx, n_desc, 0, base);
}
#define mt76_wr(...) ((void)0)
#define mt76_rmw(...) ((void)0)
#define mt7996_irq_enable(...) ((void)0)
#define mt7996_irq_disable(...) ((void)0)
#define mtk_wed_device_start_hw_rro(...) ((void)0)
#define INIT_WORK(...) ((void)0)
#define INIT_DELAYED_WORK(...) ((void)0)
#define INIT_LIST_HEAD(...) ((void)0)
#define init_waitqueue_head(...) ((void)0)
#define hrtimer_setup(...) ((void)0)
#define cancel_work_sync(...) ((void)0)
#define hrtimer_cancel(...) ((void)0)
#define set_bit(bit, word) (*(word) |= (1UL << (bit)))
#define mutex_init(...) ((void)0)
#define mt7996_quiesce_recovery(...) ((void)0)
#define mt7996_npu_hw_stop(...) ((void)0)
#define an7552_npu_require_quiescent(...) ((void)0)
#define mt7996_mcu_exit(...) ((void)0)
#define mt7996_tx_token_put(...) ((void)0)
#define mt7996_wed_rro_free(...) ((void)0)
#define mt7996_variant_type_init(...) (0)
#define mt7996_variant_fem_init(...) (0)
#define mt7996_eeprom_init(...) (0)
#define mt7996_global_wcid_init(...) (0)
static int mt7996_mcu_init(struct mt7996_dev *dev) { return armed(MCU_START) ? -EIO : 0; }
static int mt7996_wed_rro_init(struct mt7996_dev *dev)
{
    if (!mt7996_has_hwrro(dev))
        return 0;
    dev->wed_rro.emi_rings_cpu.ptr = &fx->emi;
    return mt7996_dma_rro_init(dev);
}
#define mt76_hw(dev) ((dev)->mt76.hw)
#define mt7996_init_wiphy(...) ((void)hw)
#define mt7996_register_phy(...) (0)
#define mt7996_npu_hw_init(...) (0)
#define mt76_register_device(...) (0)
#define mt7996_for_each_phy(dev, phy) for (phy = &(dev)->phy; phy; phy = NULL)
#define mt7996_thermal_init(phy) ((void)(phy))
#define mt7996_unregister_thermal(phy) ((void)(phy))
#define ieee80211_queue_work(...) ((void)0)
#define mt7996_set_hw_init_done(dev, done) ((dev)->recovery.hw_init_done = (done))
#define mt7996_init_debugfs(...) (0)
#define mt7996_coredump_register(...) (0)
#define mt7996_coredump_unregister(...) ((void)0)
#define mt7996_unregister_phy(...) ((void)0)
#define mt76_unregister_device(...) ((void)0)
"""

DRIVER = r"""
enum profile { NATIVE, NO_RRO, EXT_NPU, TRI_BAND, RRO_IND, WED };
static const char *const profiles[] = {
    "mt7992-native-rro", "mt7992-no-rro", "mt7992-external-npu",
    "mt7996-external-npu-v3", "mt7992-legacy-rro", "mt7992-wed",
};

static void init_fixture(struct fixture *fixture, enum profile profile, enum injection fault, int ring)
{
    memset(fixture, 0, sizeof(*fixture));
    fixture->fault = fault;
    fixture->fault_qid = ring;
    fixture->dev.chip = profile == TRI_BAND ? 7996 : 7992;
    fixture->dev.hif2 = profile == TRI_BAND;
    fixture->dev.mt76.hwrro_mode = profile == NO_RRO ? 0 :
                                  (profile == RRO_IND || profile == TRI_BAND) ? MT76_HWRRO_V3 : MT76_HWRRO_V3_1;
    fixture->dev.mt76.mmio.an7552 = profile == NATIVE ? fixture : NULL;
    fixture->dev.mt76.mmio.wed.active = profile == WED;
    if (profile == EXT_NPU || profile == TRI_BAND) {
        fixture->dev.mt76.mmio.npu = &fixture->ext_npu;
        fixture->ext_npu.irqs[0] = 100;
        fixture->ext_npu.irqs[1] = 101;
    }
    fixture->hw.wiphy = "test";
    fixture->dev.mt76.phys[0] = &fixture->dev.mt76.phy;
    fixture->dev.mt76.drv = &fixture->drv;
    fixture->dev.mt76.hw = &fixture->hw;
    fixture->dev.mt76.dev = fixture;
    fixture->dev.mt76.dma_dev = fixture;
    fixture->dev.mt76.mmio.regs = fixture->reg_space;
    fx = fixture;
}
static void verify_clean(void)
{
    /* mt76_npu_deinit drains both external NPU queues even on early probe failure. */
    if (!fx->dev.mt76.mmio.an7552) {
        mt76_npu_queue_cleanup(&fx->dev.mt76, &fx->dev.mt76.q_rx[MT_RXQ_NPU0]);
        mt76_npu_queue_cleanup(&fx->dev.mt76, &fx->dev.mt76.q_rx[MT_RXQ_NPU1]);
    }
    CHECK(!fx->num_netdev && !fx->num_pools && !fx->mapped_count);
    CHECK(fx->disable_count >= (fx->was_dma_enabled ? 2 : 1));
    CHECK(fx->irq_release_count == 1);
    CHECK(!fx->dev.recovery.hw_init_done);
    CHECK(!fx->dma_running && !fx->native_staged && !fx->native_running && !fx->ext_running);
    CHECK(!fx->dev.mt76.tx_napi.added && !fx->dev.mt76.tx_napi.enabled);
    for (int id = 0; id < __MT_RXQ_MAX; id++) {
        CHECK(!fx->dev.mt76.napi[id].added);
        CHECK(!fx->dev.mt76.napi[id].enabled);
    }
    /* Devres frees managed descriptor and entry storage after unbind. */
    for (int i = fx->heap_count - 1; i >= 0; i--)
        free(fx->heap[i]);
}
static void verify_success(enum profile profile)
{
    CHECK(fx->dma_running && fx->dev.recovery.hw_init_done);
    CHECK(fx->num_netdev == 2 && fx->dev.mt76.tx_napi.enabled);
    CHECK(fx->native_running == (profile == NATIVE));
    CHECK(fx->ext_running == (profile == EXT_NPU || profile == TRI_BAND));
    for (int i = 0; i < __MT_RXQ_MAX; i++) {
        struct mt76_queue *q = &fx->dev.mt76.q_rx[i];
        if (!fx->queue_tries[i])
            continue;
        CHECK(q->page_pool && !q->page_pool->destroyed);
        if (!mt76_queue_is_wed_rro_rxdmad_c(q) && fx->dev.mt76.napi[i].added) {
            int missing = fx->fault_qid == i && fx->fault == BUF_FIRST ? q->ndesc - 1 :
                          fx->fault_qid == i && fx->fault == BUF_SECOND ? q->ndesc - 2 : 0;
            CHECK(q->queued == q->ndesc - 1 - missing);
        }
    }
}
static void discover(enum profile profile)
{
    struct fixture fixture;
    init_fixture(&fixture, profile, NONE, -1);
    CHECK(mt7996_register_device(&fixture.dev) == 0);
    verify_success(profile);
    mt7996_unregister_device(&fixture.dev);
    verify_clean();
    for (int i = 0; i < __MT_RXQ_MAX; i++)
        if (fixture.queue_tries[i])
            printf("%d %s %d\n", i, queue_names[i], fixture.buffer_tries[i]);
}
int main(int argc, char **argv)
{
    case_name = "argument parsing";
    CHECK(argc == 4);
    enum profile profile = atoi(argv[1]);
    enum injection fault = atoi(argv[2]);
    int ring = atoi(argv[3]);
    CHECK(profile >= 0 && profile < ARRAY_SIZE(profiles));
    if ((int)fault == -1) {
        case_name = profiles[profile];
        discover(profile);
        return 0;
    }
    CHECK(fault >= NONE && fault <= WED_SETUP);
    CHECK(ring < __MT_RXQ_MAX);
    char name[128];
    snprintf(name, sizeof(name), "%s %s %s", profiles[profile], fault_names[fault],
             ring >= 0 ? queue_names[ring] : "probe");
    case_name = name;
    struct fixture first, reprobe;
    init_fixture(&first, profile, fault, ring);
    int ret = mt7996_register_device(&first.dev);
    CHECK(ret == wanted_error(fault));
    CHECK(first.seen == (fault != NONE));
    if (ret == 0) {
        verify_success(profile);
        mt7996_unregister_device(&first.dev);
    } else {
        /* The enclosing PCI probe frees IRQ resources after registration fails. */
        mt7996_pci_release_irqs(&first.dev);
    }
    verify_clean();

    init_fixture(&reprobe, profile, NONE, -1);
    CHECK(mt7996_register_device(&reprobe.dev) == 0);
    verify_success(profile);
    mt7996_unregister_device(&reprobe.dev);
    verify_clean();

    printf("PASS %s, clean subsequent probe and removal\n", name);
}
"""


def build_source(root):
    parts = []
    header = (root / "mt76.h").read_text()
    parts.append(re.search(r"^enum mt76_rxq_id \{.*?^};", header, re.M | re.S)[0])
    parts += [PREAMBLE, MOCKS]
    for name in ("mt76_init_queues", "mt76_queue_alloc", "mt76_queue_rx_init",
                 "mt76_queue_reset", "mt76_for_each_q_rx", "mt76_queue_rx_cleanup"):
        pattern = rf"^#define {name}\b(?:[^\n]*\\\n)*[^\n]*"
        parts.append(re.search(pattern, header, re.M)[0])
    for name, symbols in FILES.items():
        path = root / name
        content = path.read_text()
        print(hashlib.sha256(path.read_bytes()).hexdigest(), name, flush=True)
        for symbol in symbols:
            body = function(content, symbol)
            line = content[:content.index(body)].count("\n") + 1
            parts.append(f'#line {line} "{name}"\n{body}')
    parts.append('#line 1 "host-runner"\n' + DRIVER)
    return "\n".join(parts)


def cases(exe, selected_profiles):
    passed = failed = 0
    for profile in selected_profiles:
        def invoke(fault, ring):
            return subprocess.run([exe, str(profile), str(fault), str(ring)],
                                  text=True, capture_output=True, timeout=10)

        discovery = invoke(-1, -1)
        if discovery.returncode:
            print(discovery.stderr, end="")
            failed += 1
            continue
        print("Profile", profile, "reached rings",
              ", ".join(line.split()[1] for line in discovery.stdout.splitlines()))
        profile_cases = [(0, -1), (7, -1), (8, -1), (13, -1)]
        if profile == 0:
            profile_cases.extend([(9, -1), (10, -1), (11, -1)])
        for line in discovery.stdout.splitlines():
            raw_id, ring_name, raw_buf_count = line.split()
            ring = int(raw_id)
            count = int(raw_buf_count)
            profile_cases.extend((fault, ring) for fault in range(1, 5))
            if count > 1 and profile != 5:
                profile_cases.extend([(5, ring), (6, ring)])
            if ring_name.startswith("NPU"):
                profile_cases.append((12, ring))
            if profile == 5 and ring_name == "MAIN_WA":
                profile_cases.append((14, ring))
        for fault, ring in profile_cases:
            result = invoke(fault, ring)
            if result.returncode:
                print(result.stderr or f"Profile {profile} fault {fault} ring {ring}: exit {result.returncode}",
                      end="" if result.stderr else "\n")
                failed += 1
            else:
                print(result.stdout, end="")
                passed += 1
    print(f"{passed} passed, {failed} failed")
    return bool(failed)


def main():
    root = pathlib.Path(sys.argv[1])
    profiles = [int(arg) for arg in sys.argv[2:]] or list(range(6))
    print(f"Source: {root.resolve()}", flush=True)
    print("Host GCC, undefined-behavior sanitizer, fail-fast individual cases", flush=True)
    with tempfile.TemporaryDirectory(prefix="be5000-dma-host-") as temp:
        src = pathlib.Path(temp) / "dma-tests.c"
        exe = pathlib.Path(temp) / "dma-tests"
        src.write_text(build_source(root))
        subprocess.run(["gcc", "-std=gnu11", "-O1", "-g", "-Wall",
                        "-Werror=implicit-function-declaration", "-Werror=incompatible-pointer-types",
                        "-Wno-unused-variable", "-Wno-unused-but-set-variable", "-Wno-unused-function", "-Wno-sign-compare",
                        "-fsanitize=undefined", "-fno-sanitize-recover=all", str(src), "-o", str(exe)],
                       check=True)
        return cases(exe, profiles)


if __name__ == "__main__":
    sys.exit(main())



