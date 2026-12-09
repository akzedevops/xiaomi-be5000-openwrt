#!/usr/bin/env python3
"""Compile prepared reset functions in a checked model of BE5000 native DMA.

Pass the prepared mt76 and Linux source trees. The test uses MT7992 with native
AN7552 and RRO V3.1. MMIO, IRQ delivery, the Linux scheduler and mac80211 are
host models, with no physical traffic or concurrency verification.
"""
import argparse
import hashlib
import pathlib
import re
import subprocess
import tempfile

MAC = (
    "mt7996_wed_stop", "mt7996_mac_restart", "mt7996_mac_full_reset",
    "mt7996_mac_reset_napi_enable", "mt7996_mac_reset_l1_abort",
    "mt7996_mac_full_reset_queue", "mt7996_mac_reset_work",
)
DMA = (
    "mt7996_dma_start", "native_rro_notify", "mt7996_npu_rro_start",
    "mt7996_dma_reset",
)
NATIVE = (
    "station_ready", "__an7552_npu_txfree_setup", "an7552_npu_txfree_setup", "an7552_npu_txfree_write",
    "native_txfree_stop", "an7552_npu_rro_active",
    "native_rro_stop", "an7552_npu_rro_setup", "an7552_npu_active",
    "__an7552_npu_stop", "an7552_npu_stop",
    "an7552_npu_radio_lost", "an7552_npu_forward_path",
    "__an7552_npu_prepare", "an7552_npu_prepare",
    "__an7552_npu_queues_start", "an7552_npu_queues_start",
    "__an7552_npu_start", "an7552_npu_start",
)

def extract(source, name):
    definition = re.search(
        rf"^(?:static\s+)?(?:void|int|bool)\s+{name}\s*\([^;]*?\)\s*\n{{",
        source, re.M,
    )
    if not definition:
        raise ValueError(f"Function definition not found: {name}")
    end = source.index("\n}", definition.end()) + 2
    return source[definition.start():end]


SETUP = r"""
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint32_t u32;
#define __iomem
#define ARRAY_SIZE(a) ((int)(sizeof(a) / sizeof((a)[0])))
#define BIT(x) (1U << (x))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, y) ((x) = (y))
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define le32_to_cpu(x) (x)
#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "%s: assertion at line %d: %s\n", test_name, __LINE__, #x); \
    exit(1); \
} } while (0)

enum {
    MT_RXQ_MAIN, MT_RXQ_MCU, MT_RXQ_MCU_WA, MT_RXQ_BAND1, MT_RXQ_BAND1_WA,
    MT_RXQ_MAIN_WA, MT_RXQ_BAND2, MT_RXQ_BAND2_WA, MT_RXQ_RRO_BAND0,
    MT_RXQ_RRO_BAND1, MT_RXQ_RRO_BAND2, MT_RXQ_MSDU_PAGE_BAND0,
    MT_RXQ_MSDU_PAGE_BAND1, MT_RXQ_MSDU_PAGE_BAND2, MT_RXQ_TXFREE_BAND0,
    MT_RXQ_TXFREE_BAND1, MT_RXQ_TXFREE_BAND2, MT_RXQ_RRO_IND,
    MT_RXQ_RRO_RXDMAD_C, MT_RXQ_NPU0, MT_RXQ_NPU1, __MT_RXQ_MAX,
};
enum { MT_BAND0, MT_BAND1, MT_BAND2 };
enum { MT76_RESET, MT76_MCU_RESET, MT76_STATE_MCU_RUNNING,
       MT76_RESTART, MT76_STATE_RUNNING };
enum { MT76_HWRRO_V3 = 1, MT76_HWRRO_V3_1 };
enum { __MT_TXQ_MAX = 2, __MT_MCUQ_MAX = 2, __MT_MAX_BAND = 3 };
enum {
    MT_INT_MASK_CSR, MT_INT_SOURCE_CSR, MT_INT1_MASK_CSR, MT_INT1_SOURCE_CSR,
    MT_PCIE_MAC_INT_ENABLE, MT_PCIE1_MAC_INT_ENABLE, MT_INT_PCIE1_MASK_CSR,
    MT_WFDMA0_MCU_HOST_INT_ENA, MT_MCU_INT_EVENT, MT_RRO_3_0_EMU_CONF,
    MT_WFDMA0_GLO_CFG,
};
enum {
    MT_MCU_CMD_STOP_DMA = BIT(0), MT_MCU_CMD_RESET_DONE = BIT(1),
    MT_MCU_CMD_RECOVERY_DONE = BIT(2), MT_MCU_CMD_NORMAL_STATE = BIT(3),
    MT_MCU_CMD_WA_WDT = BIT(4), MT_MCU_CMD_WDT_MASK = BIT(4) | BIT(5),
    MT_MCU_INT_EVENT_DMA_STOPPED = BIT(6), MT_MCU_INT_EVENT_DMA_INIT = BIT(7),
    MT_MCU_INT_EVENT_RESET_DONE = BIT(8),
};
#define MT_WFDMA0_PCIE1(i) (256 + (i))
#define MT_WFDMA0(i) (i)
#define MT_WFDMA0_GLO_CFG_TX_DMA_EN BIT(0)
#define MT_WFDMA0_GLO_CFG_RX_DMA_EN BIT(1)
#define MT_WFDMA0_GLO_CFG_OMIT_TX_INFO BIT(2)
#define MT_WFDMA0_GLO_CFG_OMIT_RX_INFO_PFET2 BIT(3)
#define MT_WFDMA0_GLO_CFG_EXT_EN BIT(4)
#define MT_INT_RX(i) BIT(i)
#define MT_INT_MCU_CMD BIT(21)
#define MT_INT_RX_DONE_MCU BIT(22)
#define MT_INT_TX_DONE_MCU BIT(23)
#define MT_INT_BAND0_RX_DONE (MT_INT_RX(MT_RXQ_MAIN) | MT_INT_RX(MT_RXQ_MAIN_WA))
#define MT_INT_BAND1_RX_DONE (MT_INT_RX(MT_RXQ_BAND1) | MT_INT_RX(MT_RXQ_BAND1_WA))
#define MT_INT_BAND2_RX_DONE MT_INT_RX(MT_RXQ_BAND2)
#define MT_INT_RRO_RX_DONE BIT(24)
#define MT_INT_TX_RX_DONE_EXT BIT(25)
#define MT_INT_TX_DONE_BAND0 BIT(26)
#define MT_INT_TX_DONE_BAND1 BIT(27)
#define MT_INT_TX_DONE_BAND2 BIT(28)
#define MT_INT_RX_TXFREE_BAND1_EXT BIT(29)
#define MT_RRO_3_0_EMU_CONF_EN_MASK 1
#define MT_WF_RFCR_DROP_OTHER_UC 1
#define IEEE80211_IFACE_SKIP_SDATA_NOT_IN_DRIVER 1
#define IEEE80211_IFACE_ITER_RESUME_ALL 2
#define MT7996_WATCHDOG_TIME 1
#define CODE_BASE 0x80400000
#define AN7552_STATION_HOST (CODE_BASE + 0x1000)
#define AN7552_STATION_COUNT 16
#define AN7552_TXFREE_CONTROL 0x240
#define AN7552_NATIVE_CONTROL 0x340
#define AN7552_RX_DATA_CONTROL 0x440
#define AN7552_RRO_CONTROL 0x540
#define AN7552_FORWARD_CONTROL 0x640
#define AN7552_TDMA_CONTROL 0x740
#define BOOT_CONFIG 0x100
#define BOOT_TRIGGER 0x104
#define AN_REG(off) (npu.regs + 0x3000 + (off))

struct list_head { struct list_head *next, *prev; };
#define LIST_HEAD(name) struct list_head name = { &name, &name }
#define list_empty(p) ((p)->next == (p))
#define list_first_entry(p, t, m) container_of((p)->next, t, m)
#define list_for_each_entry_safe(a, b, head, m) \
    for ((a) = NULL, (b) = NULL; (a) != NULL && (b) == NULL;)
static void list_del_init(struct list_head *list) { (void)list; abort(); }
static void list_splice_init(struct list_head *source, struct list_head *dest)
{ if (!list_empty(source) || !list_empty(dest)) abort(); }

struct work_struct { bool pending, running; };
struct napi_struct { void *dev; bool enabled; unsigned disabled, enabled_again; };
struct mtk_wed_device { bool active; };
struct an7552_npu {
    unsigned char *regs, *ram;
    void *dev, *rro_notify, *txfree_notify[2];
    bool running, failed, pn_failed, stopping, radio_lost, defer_queues, tdma_enabled;
    int queue_error, rro_irq, txfree_irqs[2], txfree_bands[2];
    u32 tx_count[2], tx_base[2];
    struct {
        u32 base, count, regs;
        void (*notify)(void *);
        void *context;
    } txfree_config[2];
};
struct mt76_desc { u32 ctrl; };
struct mt76_queue {
    bool npu_txfree, rro;
    int ndesc, head;
    struct mt76_desc *desc;
    uintptr_t desc_dma;
    void *regs;
};
struct ieee80211_hw { int *wiphy; };
struct mt76_phy {
    struct mt76_queue *q_tx[__MT_TXQ_MAX];
    unsigned long state;
    struct ieee80211_hw *hw;
    int mac_work, band_idx;
};
struct mt7996_phy {
    struct mt76_phy *mt76;
    bool counter_reset;
    int omac_mask, rxfilter, beacon_rate;
    void *inband_discov_link;
};
struct mt76_dev {
    struct mt76_phy *phys[__MT_MAX_BAND];
    struct mt76_queue q_rx[__MT_RXQ_MAX], *q_mcu[__MT_MCUQ_MAX];
    struct napi_struct tx_napi, napi[__MT_RXQ_MAX];
    struct ieee80211_hw *hw;
    struct {
        struct an7552_npu *an7552;
        void *regs;
        u32 irqmask;
        struct mtk_wed_device wed, wed_hif2;
    } mmio;
    struct { int wait; } mcu;
    void *dev, *wq;
    int tx_worker, irq_tasklet, mutex, lock, token, sta_poll_lock, hwrro_mode;
};
struct mt7996_twt_flow { struct list_head list; int id; };
struct mt7996_sta_link {
    struct { struct mt7996_twt_flow flow[2]; unsigned int flowid_mask; } twt;
};
struct mt7996_wed_rro_session_id { struct list_head list; };
struct mt7996_dev {
    struct mt76_dev mt76;
    struct mt76_phy mphy;
    struct mt7996_phy *radio_phy[__MT_MAX_BAND], *rdd2_phy;
    struct {
        bool hw_full_reset, restart, shutdown;
        int state, wa_reset_count, wm_reset_count;
    } recovery;
    struct {
        struct { uintptr_t phy_addr; } emi_rings_cpu;
        struct work_struct work;
        struct list_head poll_list;
        int lock;
    } wed_rro;
    struct list_head sta_rc_list, twt_list;
    struct { int table_mask, n_agrt, btwt_mask; } twt;
    struct work_struct reset_work;
    bool hif2;
    int reset_wait, mld_idx_mask, mld_remap_idx_mask, epcs_slot[4];
};


enum fault {
    NONE, EARLY, BAND1, RRO, TDMA, DMA_PREPARE, HANDSHAKE, SHUTDOWN, PERMANENT, FULL_RETRY,
};
static struct mt7996_dev radio;
static struct an7552_npu npu;
static const char *test_name;
static enum fault injection;
static bool queue_stopped, radio_dma, radio_firmware, rro_hw_ready, radio_l1;
static bool did_inject, dirty_at_failure, prepare_fault_armed;
static int bh_depth, l1_dma_starts, l1_completed, full_attempts, reloads;
static int hw_restarts, queue_wakes, full_failures, init_external, queue_count;
static int watchdog_disables, watchdog_enables, mac_runs;
static int failed_queue_band, stage_at_failure, cleanups_after_l1, l1_rro_attempts;
static int queue_stop_count, token_releases, token_inits, tdma_attempts;
static int registers[512];
static u32 irq_active;
static unsigned char npu_regs[0x310000], npu_ram[0x2000], radio_regs[1024];

#define mt76_hw(dev) ((dev)->mt76.hw)
#define mt76_for_each_q_rx(dev, i) \
    for (i = 0; i < ARRAY_SIZE((dev)->q_rx); i++) \
        if ((dev)->q_rx[i].ndesc)
#define mt7996_for_each_phy(dev, phy) \
    for (int p = 0; p < ARRAY_SIZE((dev)->radio_phy); p++) \
        if (((phy) = (dev)->radio_phy[p]) != NULL)
static void set_bit(int bit, unsigned long *p) { *p |= BIT(bit); }
static void clear_bit(int bit, unsigned long *p) { *p &= ~BIT(bit); }
static bool test_bit(int bit, const unsigned long *p) { return *p & BIT(bit); }
static void lock(int *count) { CHECK(*count == 0); *count = 1; }
static void unlock(int *count) { CHECK(*count == 1); *count = 0; }
#define wiphy_lock lock
#define wiphy_unlock unlock
#define mutex_lock lock
#define mutex_unlock unlock
#define spin_lock_bh lock
#define spin_unlock_bh unlock
#define lockdep_assert_held(p) CHECK(*(p) == 1)

#define NOOP(...) ((void)0)
#define dev_warn NOOP
#define dev_dbg NOOP
#define usleep_range NOOP
#define wake_up NOOP
#define tasklet_schedule NOOP
#define cancel_work_sync NOOP
#define cancel_delayed_work_sync NOOP
#define ieee80211_iterate_stations_atomic NOOP
#define ieee80211_iterate_active_interfaces_atomic NOOP
#define cfg80211_background_cac_abort NOOP
#define kfree NOOP
#define mt76_abort_scan NOOP
#define mt76_abort_roc NOOP
#define mt76_put_kept_links NOOP
#define mt7996_mac_reset_sta_ps NOOP
#define mt76_txq_schedule_all NOOP
#define mt7996_mac_save_key_pn NOOP
#define mt7996_npu_save_pn NOOP
#define mt76_tx_status_check NOOP
#define mt7996_rro_msdu_page_map_free NOOP
#define mt7996_wed_int_agent_disable NOOP
#define mt76_npu_disable_irqs NOOP
#define mt76_wed_dma_reset NOOP
#define mtk_wed_device_dma_reset NOOP
#define mtk_wed_device_stop NOOP
#define mtk_wed_device_start NOOP
#define mtk_wed_device_start_hw_rro NOOP
#define mt7996_mac_init NOOP
#define mt7996_init_txpower NOOP
#define mt7996_mcu_set_dup_wtbl NOOP
#define mt7996_mac_airtime_reset NOOP
#define mt76_reset_device NOOP
#define mt7996_global_wcid_init NOOP
#define mt7996_update_beacons NOOP
#define ieee80211_queue_delayed_work NOOP
#define mt7996_mac_reset_channel_restore(phy) true
#define dev_is_pci(dev) true
#define is_mt7996(dev) false
#define is_mt7992(dev) true
#define mt7996_band_valid(dev, band) ((band) < MT_BAND2)
#define mt7996_has_wa(dev) true
#define mt76_npu_device_active(dev) false
#define mt76_npu_tx_active(dev) true
#define mt7996_has_hwrro(dev) true
#define mtk_wed_device_active(dev) ((dev)->active)
#define mtk_wed_get_rx_capa(dev) false
#define mt76_queue_is_npu_txfree(q) ((q)->npu_txfree)
#define mt76_queue_is_wed_rro(q) ((q)->rro)
#define mt76_queue_is_wed_rro_ind(q) ((q)->rro)
#define mt76_queue_is_wed_rro_msdu_pg(q) ((q)->rro)
#define mt76_queue_is_wed_rro_data(q) ((q)->rro)
#define mt76_queue_is_wed_tx_free(q) false

static void dev_info(void *dev, const char *fmt, ...)
{ if (strstr(fmt, "L1 SER recovery completed")) l1_completed++; }
static void dev_err(void *dev, const char *fmt, ...)
{ if (strstr(fmt, "chip full reset failed")) full_failures++; }
#define wiphy_name(dev) "host test"

static void napi_disable(struct napi_struct *n)
{
    CHECK(n->dev && n->enabled);
    n->enabled = false;
    n->disabled++;
}
static void napi_enable(struct napi_struct *n)
{
    CHECK(n->dev && !n->enabled);
    n->enabled = true;
    n->enabled_again++;
}
static void napi_schedule(struct napi_struct *n) { CHECK(n->dev && n->enabled); }
static void local_bh_disable(void) { CHECK(bh_depth++ == 0); }
static void local_bh_enable(void) { CHECK(--bh_depth == 0); }
static void mt76_worker_disable(int *enabled) { CHECK(*enabled == 1); *enabled = 0; }
static void mt76_worker_enable(int *enabled) { CHECK(!*enabled); *enabled = 1; }

static bool queue_work(void *wq, struct work_struct *work)
{
    CHECK(work == &radio.reset_work);
    CHECK(radio.mt76.lock);
    CHECK(!radio.mt76.mutex && !*radio.mt76.hw->wiphy);
    CHECK(queue_stopped && test_bit(MT76_MCU_RESET, &radio.mphy.state));
    if (work->pending)
        return false;
    work->pending = true;
    queue_count++;
    return true;
}
static void ieee80211_stop_queues(struct ieee80211_hw *hw)
{
    queue_stopped = true;
    queue_stop_count++;
}
static void ieee80211_wake_queues(struct ieee80211_hw *hw)
{
    CHECK(queue_stopped);
    queue_stopped = false;
    queue_wakes++;
}
static void ieee80211_restart_hw(struct ieee80211_hw *hw)
{
    CHECK(!radio.mt76.mutex);
    CHECK(!radio.recovery.hw_full_reset);
    hw_restarts++;
}
static void mt76_wr(struct mt7996_dev *dev, u32 reg, u32 val)
{ registers[reg] = val; }
static void mt76_set(struct mt7996_dev *dev, u32 reg, u32 val)
{
    registers[reg] |= val;
    if (reg == MT_WFDMA0_GLO_CFG && (val & MT_WFDMA0_GLO_CFG_RX_DMA_EN)) {
        radio_dma = true;
        CHECK(radio.mt76.mutex && queue_stopped);
        if (radio_l1)
            l1_dma_starts++;
    }
    if (reg == MT_WFDMA0_MCU_HOST_INT_ENA)
        watchdog_enables++;
}
static void mt76_clear(struct mt7996_dev *dev, u32 reg, u32 val)
{
    registers[reg] &= ~val;
    if (reg == MT_WFDMA0_GLO_CFG && (val & MT_WFDMA0_GLO_CFG_RX_DMA_EN))
        radio_dma = false;
    if (reg == MT_WFDMA0_MCU_HOST_INT_ENA)
        watchdog_disables++;
}
static void mt7996_irq_enable(struct mt7996_dev *dev, u32 mask) { irq_active |= mask; }
static void mt7996_irq_disable(struct mt7996_dev *dev, u32 mask) { irq_active &= ~mask; }

void mt7996_mac_full_reset_queue(struct mt7996_dev *dev);
int an7552_npu_prepare(struct an7552_npu *ctx, bool full);
void an7552_npu_stop(struct an7552_npu *ctx);
void an7552_npu_radio_lost(struct an7552_npu *ctx);
static void mt7996_dma_enable(struct mt7996_dev *dev, bool reset);
bool an7552_npu_forward_path(struct an7552_npu *ctx, u32 band, u32 bss, u32 wcid);
int an7552_npu_txfree_setup(struct an7552_npu *ctx, u32 band, u32 base,
                            u32 count, u32 regs, void (*notify)(void *), void *context);


static u32 readl(const void *addr)
{
    u32 data;
    memcpy(&data, addr, sizeof(data));
    return data;
}
static void writel(u32 value, void *addr) { memcpy(addr, &value, sizeof(value)); }
#define memset_io memset
#define readl_poll_timeout(addr, val, condition, interval, max) \
    ({ (val) = readl(addr); (condition) ? 0 : -ETIMEDOUT; })
static bool an7552_npu_setup_enter(struct an7552_npu *ctx)
{
    if (injection == DMA_PREPARE && !did_inject && radio_l1 &&
        prepare_fault_armed && !radio_dma && ctx->stopping) {
        did_inject = true;
        return false;
    }
    return true;
}
#define an7552_npu_setup_exit NOOP
#define native_ppe_stop NOOP
#define free_irq NOOP

static u32 native_tx(int band) { return readl(AN_REG(AN7552_NATIVE_CONTROL + band * 64 + 20)); }
static u32 native_txfree(int band) { return readl(AN_REG(AN7552_TXFREE_CONTROL + band * 64 + 16)); }
static u32 native_rro(void) { return readl(AN_REG(AN7552_RRO_CONTROL + 16)); }

static void __an7552_npu_tx_setup(struct an7552_npu *ctx, unsigned band,
                                  u32 base, u32 count)
{
    CHECK(ctx->running && !ctx->stopping);
    CHECK(!radio_l1 || !radio_dma);
    if (ctx->defer_queues) {
        ctx->tx_base[band] = base;
        ctx->tx_count[band] = count;
        return;
    }
    CHECK(ctx->tx_base[band] == base && ctx->tx_count[band] == count);
    CHECK(!native_tx(band));
    writel(1, AN_REG(AN7552_NATIVE_CONTROL + band * 64 + 20));
}

static int native_txfree_setup(struct an7552_npu *ctx, u32 band, u32 base,
                               u32 count, u32 regs, void (*notify)(void *),
                               void *context)
{
    CHECK(ctx->running && !ctx->stopping && !ctx->defer_queues);
    CHECK(!radio_l1 || !radio_dma);
    CHECK(native_tx(band) && !native_txfree(band));
    CHECK(!band || (native_tx(0) && native_txfree(0)));
    if (!did_inject && ((injection == EARLY && band == 0) ||
                        (injection == BAND1 && band == 1))) {
        did_inject = true;
        failed_queue_band = band;
        dirty_at_failure = native_tx(0) && (!band || native_txfree(0));
        stage_at_failure = band + 1;
        return -EIO;
    }
    writel(1, AN_REG(AN7552_TXFREE_CONTROL + band * 64 + 16));
    ctx->txfree_irqs[band] = band + 1;
    return 0;
}

static int __an7552_npu_rro_setup(struct an7552_npu *ctx, u32 base, u32 count,
                                  u32 data0, u32 data1, u32 regs0, u32 regs1,
                                  u32 emi, u32 capacity0, u32 capacity1,
                                  void (*notify)(void *), void *context)
{
    CHECK(ctx->running && !ctx->stopping && !ctx->defer_queues && rro_hw_ready);
    CHECK(radio_firmware);
    CHECK(!radio_l1 || !radio_dma);
    CHECK(native_txfree(0) && native_txfree(1) && !native_rro());
    CHECK(readl(AN_REG(AN7552_TXFREE_CONTROL + 60)) > 0);
    CHECK(readl(AN_REG(AN7552_TXFREE_CONTROL + 64 + 60)) > 0);
    CHECK(base && count && data0 && data1 && regs0 != regs1);
    CHECK(emi && capacity0 && capacity1 && notify && context == &radio.mt76);
    if (radio_l1)
        l1_rro_attempts++;
    if (!did_inject && injection == RRO) {
        did_inject = true;
        dirty_at_failure = native_txfree(0) && native_txfree(1);
        stage_at_failure = 3;
        return -EIO;
    }
    writel(1, AN_REG(AN7552_RRO_CONTROL + 16));
    ctx->rro_irq = 3;
    return 0;
}

static int tdma_start(struct an7552_npu *ctx)
{
    CHECK(native_tx(0) && native_tx(1) && native_txfree(0) && native_txfree(1));
    CHECK(native_rro());
    CHECK(!ctx->tdma_enabled && !ctx->queue_error && !ctx->defer_queues);
    CHECK(!(irq_active & MT_INT_RRO_RX_DONE));
    tdma_attempts++;
    if (injection == FULL_RETRY && tdma_attempts == 2)
        return -EIO;
    if (!did_inject && (injection == TDMA || injection == SHUTDOWN ||
                        injection == PERMANENT || injection == FULL_RETRY)) {
        did_inject = true;
        dirty_at_failure = native_txfree(0) && native_txfree(1) && native_rro();
        stage_at_failure = 4;
        if (injection == SHUTDOWN)
            radio.recovery.shutdown = true;
        if (injection == PERMANENT)
            ctx->failed = true;
        return -EIO;
    }
    ctx->tdma_enabled = true;
    writel(1, AN_REG(AN7552_FORWARD_CONTROL));
    writel(2, AN_REG(AN7552_FORWARD_CONTROL + 4));
    writel(1, AN_REG(AN7552_TDMA_CONTROL));
    return 0;
}

static void tdma_stop(struct an7552_npu *ctx)
{
    if (!ctx->tdma_enabled)
        return;
    CHECK(ctx->radio_lost);
    ctx->tdma_enabled = false;
    writel(0, AN_REG(AN7552_FORWARD_CONTROL));
    writel(0, AN_REG(AN7552_TDMA_CONTROL));
}

static void assert_native_quiescent(void)
{
    CHECK(!native_tx(0) && !native_tx(1));
    CHECK(!native_txfree(0) && !native_txfree(1));
    CHECK(!native_rro() && !npu.rro_irq && !npu.txfree_irqs[0] && !npu.txfree_irqs[1]);
    CHECK(!npu.tdma_enabled);
    CHECK(!an7552_npu_forward_path(&npu, 0, 0, 1));
}

static void mt7996_wfsys_reset(struct mt7996_dev *dev)
{
    CHECK(dev->recovery.hw_full_reset && radio.mt76.mutex);
    assert_native_quiescent();
    CHECK(npu.stopping);
    CHECK(!radio_dma && !dev->mt76.tx_worker);
    full_attempts++;
    radio_firmware = false;
    rro_hw_ready = false;
}
static void mt7996_dma_disable(struct mt7996_dev *dev, bool force)
{
    CHECK(!radio_dma && !dev->mt76.tx_worker);
    assert_native_quiescent();
    irq_active = 0;
    prepare_fault_armed = true;
}
static void mt76_queue_tx_cleanup(struct mt7996_dev *dev,
                                  struct mt76_queue *q, bool flush)
{
    CHECK(!radio_dma && !dev->mt76.tx_worker);
    assert_native_quiescent();
}
static void mt76_queue_rx_cleanup(struct mt7996_dev *dev, struct mt76_queue *q)
{
    if (dev->recovery.hw_full_reset)
        cleanups_after_l1++;
    CHECK(!radio_dma && !dev->mt76.tx_worker);
    assert_native_quiescent();
    q->head = 0;
}
static void txfree_notify(void *context) { napi_schedule(context); }
static void mt76_queue_reset(struct mt7996_dev *dev, struct mt76_queue *q, bool reset)
{
    CHECK(reset && npu.defer_queues && !npu.stopping);
    CHECK(!q->rro || radio_firmware);
    if (q == &dev->mt76.q_rx[MT_RXQ_MAIN_WA] || q == &dev->mt76.q_rx[MT_RXQ_BAND1_WA]) {
        unsigned int band = q == &dev->mt76.q_rx[MT_RXQ_BAND1_WA];
        CHECK(!an7552_npu_txfree_setup(&npu, band, q->desc_dma, q->ndesc,
                                      0x20000000 + (q->regs - dev->mt76.mmio.regs),
                                      txfree_notify, &dev->mt76.napi[q - dev->mt76.q_rx]));
    }
}
static void mt76_dma_reset_tx_queue(struct mt76_dev *dev, struct mt76_queue *q)
{
    int band = q == dev->phys[MT_BAND1]->q_tx[0];
    if (q == dev->phys[MT_BAND0]->q_tx[0] || band)
        __an7552_npu_tx_setup(&npu, band, 0x84000000 + band * 0x1000, 16);
}
static void mt76_queue_rx_reset(struct mt7996_dev *dev, int i)
{
    struct mt76_queue *q = &dev->mt76.q_rx[i];
    CHECK(!q->rro || radio_firmware);
    q->head = q->ndesc ? q->ndesc - 1 : 0;
}
static void mt7996_tx_token_put(struct mt7996_dev *dev)
{
    assert_native_quiescent();
    token_releases++;
}
static void idr_init(int *token) { token_inits++; }

static int mt7996_mcu_init_firmware(struct mt7996_dev *dev)
{
    CHECK(dev->recovery.hw_full_reset && !radio_firmware && radio_dma);
    CHECK(dev->mt76.mutex && !test_bit(MT76_MCU_RESET, &dev->mphy.state));
    CHECK(npu.defer_queues);
    set_bit(MT76_STATE_MCU_RUNNING, &dev->mphy.state);
    radio_firmware = true;
    reloads++;
    return 0;
}
static void mt7996_rro_hw_init(struct mt7996_dev *dev)
{
    CHECK(radio_firmware && npu.defer_queues);
    CHECK(!radio_l1 || !radio_dma);
    rro_hw_ready = true;
}
static int mt7996_mcu_set_eeprom(struct mt7996_dev *dev)
{ CHECK(radio_firmware && npu.tdma_enabled && native_rro()); return 0; }
static int mt7996_txbf_init(struct mt7996_dev *dev)
{ CHECK(radio_firmware); return 0; }
static int mt7996_run(struct mt7996_phy *phy)
{ CHECK(radio_firmware && npu.tdma_enabled); mac_runs++; return 0; }
static int mt7996_mcu_get_chan_mib_info(struct mt7996_phy *phy, bool reset)
{ CHECK(reset && radio_firmware); return 0; }
static int mt7996_npu_hw_stop(struct mt7996_dev *dev)
{ return 0; }
static int __mt7996_npu_hw_init(struct mt7996_dev *dev)
{ CHECK(radio.mt76.mutex); init_external++; return 0; }

static bool mt7996_wait_reset_state(struct mt7996_dev *dev, int target)
{
    if (target == MT_MCU_CMD_RESET_DONE) {
        CHECK(registers[MT_MCU_INT_EVENT] == MT_MCU_INT_EVENT_DMA_STOPPED);
        radio_dma = false;
    } else if (target == MT_MCU_CMD_RECOVERY_DONE) {
        CHECK(registers[MT_MCU_INT_EVENT] == MT_MCU_INT_EVENT_DMA_INIT);
        if (injection == HANDSHAKE && !did_inject) {
            did_inject = true;
            return false;
        }
    } else {
        CHECK(target == MT_MCU_CMD_NORMAL_STATE);
        CHECK(registers[MT_MCU_INT_EVENT] == MT_MCU_INT_EVENT_RESET_DONE);
    }
    dev->recovery.state = target;
    return true;
}

void mt7996_dma_start(struct mt7996_dev *dev, bool reset, bool wed_reset);
static void mt7996_dma_enable(struct mt7996_dev *dev, bool reset)
{
    /* Model register programming and call the actual final DMA enable. */
    CHECK(!radio_dma && !!reset == radio_l1);
    mt7996_dma_start(dev, reset, true);
}
"""


CASES = r"""
static void list_init(struct list_head *list) { list->next = list->prev = list; }

static void restore_station(void)
{
    /* Model mac80211 reprogramming one authorized station after restart. */
    void *entry = npu.ram + AN7552_STATION_HOST - CODE_BASE + 32;

    writel(1, entry);
    writel(0, entry + 4);
    writel(0x80, entry + 16);
}

static void init(void)
{
    static int wiphy;
    static struct ieee80211_hw hw = { .wiphy = &wiphy };
    static struct mt76_phy band1;
    static struct mt7996_phy phy[2];
    static struct mt76_queue tx[2][__MT_TXQ_MAX], mcu[__MT_MCUQ_MAX];
    static struct mt76_desc desc[__MT_RXQ_MAX];
    const int queues[] = {
        MT_RXQ_MAIN, MT_RXQ_MCU, MT_RXQ_MCU_WA, MT_RXQ_BAND1, MT_RXQ_BAND1_WA,
        MT_RXQ_MAIN_WA, MT_RXQ_RRO_BAND0, MT_RXQ_RRO_BAND1, MT_RXQ_RRO_RXDMAD_C,
    };

    npu.regs = npu_regs;
    npu.ram = npu_ram;
    npu.running = true;
    npu.tdma_enabled = true;
    writel(1, AN_REG(AN7552_FORWARD_CONTROL));
    writel(2, AN_REG(AN7552_FORWARD_CONTROL + 4));
    writel(1, AN_REG(AN7552_TDMA_CONTROL));
    writel(1, AN_REG(AN7552_RRO_CONTROL + 16));
    npu.rro_irq = 3;
    for (int band = 0; band < 2; band++) {
        writel(1, AN_REG(AN7552_NATIVE_CONTROL + band * 64 + 20));
        writel(1, AN_REG(AN7552_TXFREE_CONTROL + band * 64 + 16));
        npu.txfree_irqs[band] = band + 1;
    }
    restore_station();

    radio.mt76.mmio.an7552 = &npu;
    radio.mt76.mmio.regs = radio_regs;
    radio.mt76.hw = &hw;
    radio.mt76.hwrro_mode = MT76_HWRRO_V3_1;
    radio.mt76.tx_worker = 1;
    radio.mt76.tx_napi = (struct napi_struct){ .dev = &radio, .enabled = true };
    radio.mt76.phys[MT_BAND0] = &radio.mphy;
    radio.mt76.phys[MT_BAND1] = &band1;
    for (int band = 0; band < 2; band++) {
        phy[band].mt76 = radio.mt76.phys[band];
        phy[band].mt76->hw = &hw;
        phy[band].mt76->band_idx = band;
        set_bit(MT76_STATE_RUNNING, &phy[band].mt76->state);
        radio.radio_phy[band] = &phy[band];
        for (int i = 0; i < __MT_TXQ_MAX; i++)
            phy[band].mt76->q_tx[i] = &tx[band][i];
    }
    for (int i = 0; i < __MT_MCUQ_MAX; i++)
        radio.mt76.q_mcu[i] = &mcu[i];

    for (int i = 0; i < ARRAY_SIZE(queues); i++) {
        int id = queues[i];
        struct mt76_queue *q = &radio.mt76.q_rx[id];

        q->ndesc = 4;
        q->head = 3;
        q->desc = &desc[id];
        q->desc->ctrl = 2048U << 16;
        q->desc_dma = 0x85000000 + id * 0x1000;
        q->regs = radio_regs + id * 16;
        q->rro = id >= MT_RXQ_RRO_BAND0;
        radio.mt76.napi[id] = (struct napi_struct){ .dev = q, .enabled = true };
    }
    radio.wed_rro.emi_rings_cpu.phy_addr = 0x86000000;
    list_init(&radio.twt_list);
    list_init(&radio.sta_rc_list);
    list_init(&radio.wed_rro.poll_list);
    radio_firmware = true;
    radio_dma = true;
    irq_active = MT_INT_MCU_CMD;
    radio.recovery.state = MT_MCU_CMD_STOP_DMA;
    radio.reset_work.pending = true;
}

static void run_work(bool l1_expected)
{
    CHECK(radio.reset_work.pending && !radio.reset_work.running);
    CHECK(l1_expected == !radio.recovery.restart);
    radio_l1 = l1_expected;
    radio.reset_work.pending = false;
    radio.reset_work.running = true;
    mt7996_mac_reset_work(&radio.reset_work);
    radio.reset_work.running = false;
}

static void check_resources(unsigned cycles)
{
    CHECK(!radio.mt76.lock && !radio.mt76.mutex && !*radio.mt76.hw->wiphy && !bh_depth);
    CHECK(radio.mt76.tx_worker);
    CHECK(radio.mt76.tx_napi.enabled && radio.mt76.tx_napi.disabled == cycles);
    CHECK(radio.mt76.tx_napi.disabled == radio.mt76.tx_napi.enabled_again);

    int i;
    mt76_for_each_q_rx(&radio.mt76, i) {
        struct napi_struct *n = &radio.mt76.napi[i];
        CHECK(n->enabled && n->disabled == cycles);
        CHECK(n->disabled == n->enabled_again);
    }
    CHECK(token_releases == token_inits);
}

static void check_success(unsigned completions)
{
    CHECK(radio_dma && l1_dma_starts == completions && l1_completed == completions);
    CHECK(!queue_stopped && !radio.reset_work.pending && !radio.recovery.restart);
    CHECK(radio.recovery.state == MT_MCU_CMD_NORMAL_STATE);
    CHECK(!test_bit(MT76_MCU_RESET, &radio.mphy.state));
    for (int band = 0; band < 2; band++)
        CHECK(!test_bit(MT76_RESET, &radio.mt76.phys[band]->state));
    CHECK(!npu.stopping && npu.tdma_enabled && npu.running && !npu.failed);
    CHECK(native_tx(0) && native_tx(1) && native_txfree(0) && native_txfree(1));
    CHECK(native_rro() && npu.rro_irq && npu.txfree_irqs[0] && npu.txfree_irqs[1]);
    CHECK(an7552_npu_forward_path(&npu, 0, 0, 1));
}

static void check_failed_first_pass(void)
{
    CHECK(did_inject);
    if (injection >= EARLY && injection <= TDMA)
        CHECK(dirty_at_failure && stage_at_failure == (int)injection);
    if (injection == EARLY || injection == BAND1)
        CHECK(failed_queue_band == (int)injection - 1);
    CHECK(l1_dma_starts == 0);
    CHECK(l1_completed == 0 && queue_wakes == 0 && queue_stopped);
    CHECK(!radio_dma && !full_attempts && !hw_restarts);
    CHECK(test_bit(MT76_MCU_RESET, &radio.mphy.state));
    for (int band = 0; band < 2; band++)
        CHECK(test_bit(MT76_RESET, &radio.mt76.phys[band]->state));
    if (injection != HANDSHAKE)
        assert_native_quiescent();
    check_resources(1);
}

static const char *const cases[] = {
    [NONE] = "successful-l1",
    [EARLY] = "band0-txfree-failure",
    [BAND1] = "band1-txfree-after-band0",
    [RRO] = "rro-setup-failure",
    [TDMA] = "final-tdma-start-failure",
    [DMA_PREPARE] = "dma-prepare-refusal",
    [HANDSHAKE] = "l1-firmware-handshake-timeout",
    [SHUTDOWN] = "shutdown-during-recovery",
    [PERMANENT] = "permanent-native-failure",
    [FULL_RETRY] = "native-failure-on-first-full-retry",
};
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    injection = atoi(argv[1]);
    if (injection >= ARRAY_SIZE(cases))
        return 2;
    test_name = cases[injection];
    init();

    run_work(true);
    if (injection == NONE) {
        check_success(1);
        check_resources(1);
        CHECK(l1_rro_attempts == 1 && queue_wakes == 1 && !queue_count && !hw_restarts);
        puts("PASS successful L1: native queues before radio DMA, forwarding eligible");
        return 0;
    }
    check_failed_first_pass();

    if (injection == SHUTDOWN) {
        CHECK(radio.recovery.shutdown && !radio.recovery.restart);
        CHECK(!radio.reset_work.pending && !queue_count);
        /* Work already pending at shutdown is ignored by the entry guard. */
        radio.reset_work.pending = true;
        run_work(true);
        CHECK(queue_stopped && !radio_dma && !full_attempts && !hw_restarts);
        check_resources(1);
        puts("PASS shutdown: no full reset queued and stale queued work ignored");
        return 0;
    }

    CHECK(radio.recovery.restart && radio.reset_work.pending && queue_count == 1);
    run_work(false);
    CHECK(!radio.recovery.restart && !radio.reset_work.pending);
    CHECK(radio.recovery.state == MT_MCU_CMD_NORMAL_STATE);
    CHECK(watchdog_disables == 1 && watchdog_enables == 1 && hw_restarts == 1);
    CHECK(queue_wakes == 1 && queue_stop_count == 2 && cleanups_after_l1 > 0);

    if (injection == PERMANENT) {
        CHECK(full_attempts == 10 && full_failures == 1 && !reloads);
        CHECK(npu.failed && !radio_dma);
        assert_native_quiescent();
        check_resources(11);
        puts("PASS permanent failure: all 10 full retries terminate, forwarding ineligible");
        return 0;
    }

    int expected_attempts = injection == FULL_RETRY ? 2 : 1;
    CHECK(full_attempts == expected_attempts && reloads == expected_attempts);
    CHECK(full_failures == 0 && mac_runs == 2);
    CHECK(npu.tdma_enabled && native_rro());
    CHECK(!an7552_npu_forward_path(&npu, 0, 0, 1));
    restore_station();
    check_success(0);
    check_resources(1 + expected_attempts);

    radio.recovery.state = MT_MCU_CMD_STOP_DMA;
    radio.reset_work.pending = true;
    run_work(true);
    check_success(1);
    check_resources(2 + expected_attempts);
    CHECK(queue_wakes == 2 && queue_count == 1 && hw_restarts == 1);
    printf("PASS %s: L1 abort, completed full recovery (%d %s), then successful L1 retry\n",
           test_name, expected_attempts, expected_attempts == 1 ? "attempt" : "attempts");
    return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mt76", type=pathlib.Path)
    parser.add_argument("linux", type=pathlib.Path)
    parser.add_argument("--parent", action="store_true", help="expect the original fall-through")
    args = parser.parse_args()
    inputs = (
        (args.linux / "drivers/net/ethernet/airoha/an7552_npu.c", NATIVE),
        (args.mt76 / "mt7996/dma.c", DMA),
        (args.mt76 / "mt7996/mac.c", MAC),
    )
    units = [SETUP]
    print("Prepared input SHA-256", flush=True)
    for path, names in inputs:
        data = path.read_bytes()
        print(f"  {hashlib.sha256(data).hexdigest()}  {path}", flush=True)
        print("  " + ", ".join(names), flush=True)
        units.extend(extract(data.decode(), name) for name in names)
    units.append(CASES)
    print("Native MT7992 with synthetic registers, synchronous workqueue and simulated station reinstall",
          flush=True)
    print("Injected at register-programming, firmware-handshake, and queue-activation boundaries",
          flush=True)
    with tempfile.TemporaryDirectory(prefix="be5000-l1-") as tmp:
        source = pathlib.Path(tmp, "test.c")
        binary = pathlib.Path(tmp, "test")
        source.write_text("\n\n".join(units))
        subprocess.run(
            ["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-parameter", "-Wno-unused-variable", "-Wno-sign-compare",
             str(source), "-o", str(binary)],
            check=True,
        )
        for case in range(10):
            result = subprocess.run([str(binary), str(case)], capture_output=True, text=True)
            if args.parent and (1 <= case <= 4 or case >= 7):
                if result.returncode != 1 or "l1_dma_starts == 0" not in result.stderr:
                    raise RuntimeError(f"Unexpected negative control for case {case}: {result}")
                print("EXPECTED FAIL: " + result.stderr.strip())
                continue
            if result.stderr:
                print(result.stderr, end="", flush=True)
            result.check_returncode()
            print(result.stdout, end="", flush=True)


if __name__ == "__main__":
    main()

