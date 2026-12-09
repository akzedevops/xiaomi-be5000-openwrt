"""Compile the patched mt7996 PCI lifecycle against an offline resource model."""

import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import tempfile


def c_block(text, pattern):
    match = re.search(pattern, text, re.MULTILINE)
    if match is None:
        raise RuntimeError(f"Cannot find {pattern}")
    end = text.index("\n}", match.end())
    return text[match.start():end + 2]


MOCK = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint32_t u32;
typedef uint8_t u8;
typedef int irqreturn_t;
typedef struct { bool held; } spinlock_t;
#define __iomem
#define BIT(n) (1UL << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(*(a)))
#define DMA_BIT_MASK(n) (BIT(n) - 1)
#define GFP_KERNEL 0
#define PCI_IRQ_ALL_TYPES 7
#define IRQF_SHARED 1
#define DL_FLAG_AUTOREMOVE_CONSUMER 2
#define DL_STATE_CONSUMER_PROBE 3
#define DL_STATE_DORMANT 4
#define EPROBE_DEFER 517
#define KBUILD_MODNAME "mt7996e"
#define PCI_VENDOR_ID_MEDIATEK 0x14c3
#define MT7996_DEVICE_ID 0x7990
#define MT7992_DEVICE_ID 0x7920
#define MT7990_DEVICE_ID 0x799a
#define MT7996_DEVICE_ID_2 0x7991
#define MT7992_DEVICE_ID_2 0x7921
#define MT7990_DEVICE_ID_2 0x799b
#define MT_PCIE_RECOG_ID 0
#define MT_PCIE_RECOG_ID_MASK 0xffff
#define MT_PCIE_RECOG_ID_SEM BIT(31)
#define MT_INT_MASK_CSR 1
#define MT_PCIE_MAC_INT_ENABLE 2
#define MT_INT1_MASK_CSR 3
#define MT_PCIE1_MAC_INT_ENABLE 4
#define IRQ_NONE 0
#define IRQ_HANDLED 1
#define MT76_STATE_INITIALIZED 0
#define test_bit(n, word) (!!(*(word) & BIT(n)))
#define set_bit(n, word) (*(word) |= BIT(n))
#define clear_bit(n, word) (*(word) &= ~BIT(n))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define IS_ERR(ptr) ((uintptr_t)(ptr) > (uintptr_t)-4096)
#define PTR_ERR(ptr) ((int)(intptr_t)(ptr))
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define to_pci_dev(p) container_of(p, struct pci_dev, dev)

struct list_head { struct list_head *next, *prev; };
#define LIST_HEAD(name) struct list_head name = { &name, &name }
#define DEFINE_SPINLOCK(name) spinlock_t name = { false }
#define list_for_each_entry(pos, root, member) \
    for (struct list_head *next = (root)->next; \
         next != (root) && ((pos) = container_of(next, __typeof__(*(pos)), member)); \
         next = next->next)
#define list_empty(list) ((list)->next == (list))

enum pci_bus_speed { SPEED };
enum pcie_link_width { WIDTH };
struct device { int refs; };
struct pci_dev {
    struct device dev;
    int channel, irq, vector_irq;
    bool vectors;
    void *driver_data, *iomap[1], *bus;
};
struct pci_device_id { int device; };
struct device_link { int flags, status; };
struct mtk_wed_device { bool active; int channel, irq; };
struct tasklet_struct { bool pending, drained; };
struct mt76_phy { unsigned long state; };
struct mt76_dev {
    struct device *dev;
    struct {
        struct mtk_wed_device wed, wed_hif2;
        void *an7552;
        spinlock_t irq_lock;
        u32 irqmask;
    } mmio;
    struct tasklet_struct irq_tasklet;
    void *napi_dev, *tx_napi_dev;
    int tx_napi;
    bool tx_napi_enabled, tx_napi_disabled;
};
#define CHECK(condition) do { \
    if (!(condition)) { \
        fprintf(stderr, "%s:%d: %s [case %s]\n", \
                __FILE__, __LINE__, #condition, scenario); \
        exit(1); \
    } \
} while (0)
static const char *scenario;
static spinlock_t *list_lock;
static void check_companion_publish(struct list_head *node);
static void check_companion_remove(struct list_head *node);
static void spin_lock_bh(spinlock_t *lock)
{
    CHECK(!lock->held);
    lock->held = true;
    list_lock = lock;
}
static void spin_unlock_bh(spinlock_t *lock)
{
    CHECK(lock->held);
    lock->held = false;
}
#define spin_lock_irqsave(lock, flags) do { \
    CHECK(!(lock)->held); \
    (lock)->held = true; \
    (flags) = 0; \
} while (0)
#define spin_unlock_irqrestore(lock, flags) do { \
    CHECK((lock)->held && !(flags)); \
    (lock)->held = false; \
} while (0)
static void list_add(struct list_head *node, struct list_head *head)
{
    CHECK(list_lock && list_lock->held);
    check_companion_publish(node);
    node->next = head->next;
    node->prev = head;
    head->next->prev = node;
    head->next = node;
}
static void list_del(struct list_head *node)
{
    CHECK(list_lock && list_lock->held);
    CHECK(node->next && node->prev);
    check_companion_remove(node);
    node->prev->next = node->next;
    node->next->prev = node->prev;
    node->next = node->prev = NULL;
}
static void list_del_init(struct list_head *node)
{
    list_del(node);
    node->next = node->prev = node;
}
"""

MOCK_DEVICE = r"""
struct mt7996_dev {
    struct mt76_dev mt76;
    struct mt76_phy mphy;
    struct mt7996_hif *hif2;
    int init_work, dump_work, reset_work, rc_work, reconf_work, attlm_work;
    int cntdwn_timer, cntdwn_work, rdd_resume_work, phy;
    struct { int work; } wed_rro;
    /* Supplemental declarations are generated from changed driver headers. */
    @DEV_FIELDS@
};

enum event {
    REQUEST_MAIN, REQUEST_HIF2, STOP, DRAIN, FREE_MAIN, FREE_HIF2,
    RELEASE_MAIN_PCI, RELEASE_HIF2_PCI, RELEASE_MAIN_WED, RELEASE_HIF2_WED,
    PUT_COMPANION, FREE_RADIO, REMOVE_COMPANION
};
enum failure { SUCCEED, LINK, LINK_LATE, NPU, MAIN_WED, MAIN_PCI, MAIN_LOOKUP,
               MAIN_REQUEST, HIF2_WED, HIF2_PCI, HIF2_LOOKUP, HIF2_REQUEST,
               REGISTER, REGISTER_EARLY, REGISTER_DMA };
static struct {
    enum event log[32];
    unsigned log_len;
    enum failure failure;
    bool wired[2], dual, shared, radio_allocated;
    bool registered, stopping, unrelated_irq_action, tx_napi_disabled;
    bool rx_napi_enabled, net_synced;
    unsigned registered_irq[2], attempts;
    unsigned mask_before[2], mask_after[2];
    void *irq_cookie[2];
    int companion_memory;
    u32 recognition;
    struct pci_dev main_pdev, companion_pdev;
    struct mt7996_dev radio;
    struct mt7996_hif companion;
    struct device_link link;
} mock;

static void record(enum event event)
{
    CHECK(mock.log_len < ARRAY_SIZE(mock.log));
    mock.log[mock.log_len++] = event;
}

static void check_irq_mask(unsigned channel, bool wed, u32 mask)
{
    if (!mock.radio.irq_stopped)
        return;
    CHECK(channel < 2 && (channel == 0 || mock.dual));
    CHECK(!mask);
    CHECK(wed == (channel ? mock.radio.mt76.mmio.wed_hif2.active : mock.radio.mt76.mmio.wed.active));
    if (mock.radio.mt76.irq_tasklet.drained) {
        CHECK(mock.net_synced && !mock.registered_irq[0] && !mock.registered_irq[1]);
        mock.mask_after[channel]++;
    } else {
        CHECK(mock.registered_irq[0]);
        mock.mask_before[channel]++;
    }
}

static unsigned event_count(enum event event)
{
    unsigned count = 0;
    for (unsigned index = 0; index < mock.log_len; index++)
        if (mock.log[index] == event)
            count++;
    return count;
}

static void check_companion_publish(struct list_head *node)
{
    CHECK(node == &mock.companion.list);
    CHECK(mock.companion_pdev.driver_data == &mock.companion);
}

static void check_companion_remove(struct list_head *node)
{
    CHECK(node == &mock.companion.list);
    CHECK(mock.companion_pdev.dev.refs == 1 && !mock.radio_allocated);
    record(REMOVE_COMPANION);
}

static struct device *get_device(struct device *device)
{
    CHECK(device->refs > 0);
    CHECK(list_lock && list_lock->held);
    device->refs++;
    return device;
}

static void put_device(struct device *device)
{
    CHECK(device == &mock.companion_pdev.dev && device->refs == 2);
    CHECK(!mock.registered_irq[0] && !mock.registered_irq[1]);
    CHECK(!mock.companion_pdev.vectors && !mock.radio.mt76.mmio.wed_hif2.active);
    device->refs--;
    record(PUT_COMPANION);
}

static u32 readl(void *reg)
{
    (void)reg;
    CHECK(list_lock && list_lock->held);
    return mock.recognition;
}

static void writel(u32 value, void *reg)
{
    (void)reg;
    mock.recognition = value;
}

static struct pci_dev *pci_get_device(int vendor, int device, void *from)
{
    CHECK(vendor == PCI_VENDOR_ID_MEDIATEK && !from);
    if (!mock.dual || device != MT7996_DEVICE_ID_2)
        return NULL;
    mock.companion_pdev.dev.refs++;
    return &mock.companion_pdev;
}

static void pci_dev_put(struct pci_dev *pdev)
{
    CHECK(pdev == &mock.companion_pdev && pdev->dev.refs >= 2);
    pdev->dev.refs--;
}

static int pcim_enable_device(struct pci_dev *pdev) { return 0; }
static int pcim_iomap_regions(struct pci_dev *pdev, unsigned mask,
                             const char *name) { return 0; }
static const char *pci_name(struct pci_dev *pdev) { return "mock"; }
static int dma_set_mask(struct device *device, unsigned long mask) { return 0; }
static int dma_set_coherent_mask(struct device *device, unsigned long mask)
{
    return 0;
}
static void mt76_pci_disable_aspm(struct pci_dev *pdev) {}
static void **pcim_iomap_table(struct pci_dev *pdev) { return pdev->iomap; }
static void pci_set_master(struct pci_dev *pdev) {}
static void pci_clear_master(struct pci_dev *pdev) {}
static void *devm_kzalloc(struct device *device, size_t size, int gfp)
{
    if (device == &mock.main_pdev.dev) {
        static union { max_align_t alignment; unsigned char data[1024]; } allocation;
        CHECK(size <= sizeof(allocation.data));
        memset(allocation.data, 0, sizeof(allocation.data));
        return allocation.data;
    }
    CHECK(device == &mock.companion_pdev.dev && size == sizeof(mock.companion));
    memset(&mock.companion, 0, size);
    return &mock.companion;
}
static int pcie_bandwidth_available(struct pci_dev *pdev, void *unused,
                                    enum pci_bus_speed *speed,
                                    enum pcie_link_width *width)
{
    *speed = SPEED;
    *width = WIDTH;
    return 0;
}

static void pci_set_drvdata(struct pci_dev *pdev, void *p) { pdev->driver_data = p; }
static void *pci_get_drvdata(struct pci_dev *pdev) { return pdev->driver_data; }
static void dev_set_drvdata(struct device *device, void *p) { pci_set_drvdata(to_pci_dev(device), p); }
static void *dev_get_drvdata(struct device *device)
{
    if (device == &mock.companion_pdev.dev)
        CHECK(mock.link.status == DL_STATE_CONSUMER_PROBE);
    return pci_get_drvdata(to_pci_dev(device));
}

static struct device_link *device_link_add(struct device *consumer,
                                           struct device *supplier, int flags)
{
    CHECK(consumer == &mock.main_pdev.dev && supplier == &mock.companion_pdev.dev);
    CHECK(supplier->refs == 2);
    CHECK(flags == DL_FLAG_AUTOREMOVE_CONSUMER);
    if (mock.failure == LINK)
        return NULL;
    mock.link.flags = flags;
    mock.link.status = mock.failure == LINK_LATE ? DL_STATE_DORMANT : DL_STATE_CONSUMER_PROBE;
    return &mock.link;
}

static struct mt7996_dev *mt7996_mmio_probe(struct device *device, void *reg, u32 id)
{
    CHECK(device == &mock.main_pdev.dev && !mock.radio_allocated);
    mock.radio_allocated = true;
    mock.radio.mt76.dev = device;
    pci_set_drvdata(&mock.main_pdev, &mock.radio.mt76);
    return &mock.radio;
}

static void mt7996_wfsys_reset(struct mt7996_dev *dev) {}
static unsigned long pci_resource_start(struct pci_dev *pdev, int bar) { return 0; }
static int pci_domain_nr(void *bus) { return 0; }
static int mt76_npu_init(struct mt76_dev *dev, unsigned long addr, int slot)
{
    return mock.failure == NPU ? -EIO : 0;
}

static int mt7996_mmio_wed_init(struct mt7996_dev *dev, void *pdev_arg,
                              bool hif2, int *irq)
{
    struct pci_dev *pdev = pdev_arg;
    struct mtk_wed_device *wed = hif2 ? &dev->mt76.mmio.wed_hif2 : &dev->mt76.mmio.wed;
    CHECK(pdev->channel == hif2 && !wed->active);
    if (mock.failure == (hif2 ? HIF2_WED : MAIN_WED))
        return -ENOMEM;
    if (!mock.wired[hif2])
        return 0;
    wed->active = true;
    wed->channel = hif2;
    wed->irq = hif2 ? 202 : 201;
    *irq = wed->irq;
    return 1;
}

static bool mtk_wed_device_active(struct mtk_wed_device *wed) { return wed->active; }
static void mtk_wed_device_detach(struct mtk_wed_device *wed)
{
    CHECK(wed->active && !mock.registered_irq[0] && !mock.registered_irq[1]);
    CHECK(!mock.radio.mt76.irq_tasklet.pending);
    wed->active = false;
    record(wed->channel ? RELEASE_HIF2_WED : RELEASE_MAIN_WED);
}
static void mtk_wed_device_irq_set_mask(struct mtk_wed_device *wed, u32 mask)
{
    CHECK(wed->active);
    check_irq_mask(wed->channel, true, mask);
}

static int pci_alloc_irq_vectors(struct pci_dev *pdev, unsigned min,
                                 unsigned max, unsigned flags)
{
    CHECK(!pdev->vectors && min == 1 && max == 1);
    if (mock.failure == (pdev->channel ? HIF2_PCI : MAIN_PCI))
        return -ENOSPC;
    pdev->vectors = true;
    pdev->vector_irq = mock.shared ? 51 : (51 + pdev->channel);
    return 1;
}
static int pci_irq_vector(struct pci_dev *pdev, unsigned index)
{
    CHECK(pdev->vectors && !index);
    if (mock.failure == (pdev->channel ? HIF2_LOOKUP : MAIN_LOOKUP))
        return -EINVAL;
    return pdev->vector_irq;
}
static void pci_free_irq_vectors(struct pci_dev *pdev)
{
    CHECK(pdev->vectors && !mock.registered_irq[0] && !mock.registered_irq[1]);
    CHECK(!mock.radio.mt76.irq_tasklet.pending);
    pdev->vectors = false;
    pdev->vector_irq = 0;
    record(pdev->channel ? RELEASE_HIF2_PCI : RELEASE_MAIN_PCI);
}

irqreturn_t mt7996_irq_handler(int irq, void *cookie);
static int model_request_irq(struct device *owner, int irq,
                            irqreturn_t (*handler)(int, void *), unsigned flags,
                            const char *name, void *cookie)
{
    unsigned channel = mock.attempts++;
    struct pci_dev *pdev = channel ? &mock.companion_pdev : &mock.main_pdev;
    struct mtk_wed_device *wed = channel ? &mock.radio.mt76.mmio.wed_hif2 :
                                         &mock.radio.mt76.mmio.wed;
    CHECK(channel < 2 && owner == &mock.main_pdev.dev && cookie);
    CHECK(handler == mt7996_irq_handler && flags == IRQF_SHARED);
    CHECK(irq == (wed->active ? wed->irq : pdev->vector_irq));
    if (mock.failure == (channel ? HIF2_REQUEST : MAIN_REQUEST))
        return -EIO;
    if (channel && mock.registered_irq[0] == irq && mock.irq_cookie[0] == cookie)
        return -EBUSY;
    mock.registered_irq[channel] = irq;
    mock.irq_cookie[channel] = cookie;
    record(channel ? REQUEST_HIF2 : REQUEST_MAIN);
    /* Kernel DEBUG_SHIRQ can call an IRQ action immediately on request. */
    CHECK(handler(irq, cookie) == IRQ_NONE);
    return 0;
}
static int devm_request_irq(struct device *owner, int irq,
                            irqreturn_t (*handler)(int, void *), unsigned flags,
                            const char *name, void *cookie)
{
    return model_request_irq(owner, irq, handler, flags, name, cookie);
}
static int request_irq(int irq, irqreturn_t (*handler)(int, void *), unsigned flags,
                       const char *name, void *cookie)
{
    return model_request_irq(&mock.main_pdev.dev, irq, handler, flags, name, cookie);
}

static void devm_free_irq(struct device *owner, int irq, void *cookie)
{
    unsigned channel = 0;
    CHECK(owner == &mock.main_pdev.dev && mock.radio_allocated && cookie);
    CHECK(mock.mask_before[0] == 1 && mock.mask_before[1] == mock.dual);
    CHECK(!mock.mask_after[0] && !mock.mask_after[1]);
    if (mock.registered_irq[0] != irq || mock.irq_cookie[0] != cookie)
        channel = 1;
    CHECK(mock.registered_irq[channel] == irq && mock.irq_cookie[channel] == cookie);
    if (mock.registered)
        CHECK(mock.stopping);
    mock.registered_irq[channel] = 0;
    mock.irq_cookie[channel] = NULL;
    record(channel ? FREE_HIF2 : FREE_MAIN);
}
static void free_irq(int irq, void *cookie)
{
    devm_free_irq(&mock.main_pdev.dev, irq, cookie);
}

static void synchronize_irq(int irq)
{
    CHECK(mock.radio_allocated && irq);
    CHECK(irq == mock.registered_irq[0] || irq == mock.registered_irq[1]);
}
static void disable_irq(unsigned irq)
{
    if (mock.shared && irq == 51)
        mock.unrelated_irq_action = false;
}
static void disable_irq_nosync(unsigned irq) { disable_irq(irq); }
static void tasklet_kill(struct tasklet_struct *tasklet)
{
    CHECK(mock.radio_allocated);
    CHECK(!mock.registered_irq[0] && !mock.registered_irq[1] && mock.net_synced);
    if (tasklet->pending)
        mock.radio.mt76.mmio.irqmask = BIT(8);
    tasklet->pending = false;
    tasklet->drained = true;
    record(DRAIN);
}
static void tasklet_schedule(struct tasklet_struct *tasklet)
{
    CHECK(mock.radio_allocated && !tasklet->drained);
    tasklet->pending = true;
}
static void mt76_wr(struct mt7996_dev *dev, unsigned reg, u32 value)
{
    CHECK(mock.radio_allocated);
    if (reg == MT_INT1_MASK_CSR || reg == MT_PCIE1_MAC_INT_ENABLE)
        CHECK(mock.companion_pdev.dev.refs == 2);
    if (reg == MT_INT_MASK_CSR || reg == MT_INT1_MASK_CSR)
        check_irq_mask(reg == MT_INT1_MASK_CSR, false, value);
}
static void mt76_mmio_wr(struct mt76_dev *mdev, u32 reg, u32 value)
{
    mt76_wr(container_of(mdev, struct mt7996_dev, mt76), reg, value);
}
static inline void mt7996_irq_disable(struct mt7996_dev *dev, u32 mask);
static inline void mt7996_irq_enable(struct mt7996_dev *dev, u32 mask);
void mt7996_dma_cleanup(struct mt7996_dev *dev);
static void mt7996_dma_rx_napi_disable(struct mt7996_dev *dev);
@STOP_DECL@;
static int mt7996_register_device(struct mt7996_dev *dev)
{
    CHECK(mock.registered_irq[0]);
    if (mock.dual)
        CHECK(mock.registered_irq[1] || mock.shared);
    if (mock.failure == REGISTER_EARLY)
        return -EIO;
    @INIT_FLAGS@
    dev->mt76.napi_dev = dev;
    mock.rx_napi_enabled = true;
    dev->mt76.tx_napi_dev = dev;
    dev->mt76.tx_napi_enabled = true;
    if (mock.failure == REGISTER_DMA) {
        mt7996_dma_rx_napi_disable(dev);
        mt7996_dma_cleanup(dev);
        return -EIO;
    }
    set_bit(MT76_STATE_INITIALIZED, &dev->mphy.state);
    if (mock.failure == REGISTER) {
        @STOP_NAME@(dev);
        return -EIO;
    }
    mock.registered = true;
    return 0;
}
void mt7996_unregister_device(struct mt7996_dev *dev);
static void mt7996_quiesce_recovery(struct mt7996_dev *dev) {}
static void an7552_npu_shutdown(void *npu) {}
static void cancel_work_sync(int *work) {}
static void hrtimer_cancel(int *timer) {}
static void mt7996_set_hw_init_done(struct mt7996_dev *dev, bool done) {}
static void *mt7996_phy2(struct mt7996_dev *dev) { return NULL; }
static void *mt7996_phy3(struct mt7996_dev *dev) { return NULL; }
static void mt7996_unregister_phy(void *phy) {}
static void mt7996_unregister_thermal(void *phy) {}
static void mt7996_coredump_unregister(struct mt7996_dev *dev) {}
static void mt76_unregister_device(struct mt76_dev *mdev)
{
    CHECK(mock.registered && !mock.stopping && mock.registered_irq[0]);
    if (mock.dual)
        CHECK(mock.companion_pdev.dev.refs == 2);
    mock.stopping = true;
    record(STOP);
}
static void an7552_npu_require_quiescent(void *npu) {}
static void an7552_npu_stop(void *npu) {}
static void mt7996_npu_hw_stop(struct mt7996_dev *dev) {}
static void mt76_npu_stop(struct mt76_dev *mdev) {}
static void mt7996_dma_rx_napi_disable(struct mt7996_dev *dev)
{
    mock.rx_napi_enabled = false;
}
static void napi_disable(int *napi)
{
    CHECK(napi == &mock.radio.mt76.tx_napi && !mock.tx_napi_disabled);
    mock.tx_napi_disabled = true;
}
static void synchronize_net(void)
{
    CHECK(!mock.rx_napi_enabled);
    if (mock.radio.mt76.tx_napi_enabled)
        mt7996_irq_enable(&mock.radio, 1);
    mock.net_synced = true;
}
static void mt7996_mcu_exit(struct mt7996_dev *dev)
{
    CHECK(mock.radio_allocated && mock.registered_irq[0]);
}
static void mt7996_tx_token_put(struct mt7996_dev *dev) {}
void mt7996_dma_cleanup(struct mt7996_dev *dev);
static void mt7996_dma_disable(struct mt7996_dev *dev, bool reset) {}
static void mt76_dma_cleanup(struct mt76_dev *mdev)
{
    CHECK(!mock.registered_irq[0] && !mock.registered_irq[1]);
    CHECK(mock.net_synced && mdev->irq_tasklet.drained);
    CHECK(mdev->napi_dev || mdev->tx_napi_dev);
    if (mdev->tx_napi_enabled) {
        napi_disable(&mdev->tx_napi);
        mdev->tx_napi_enabled = false;
    }
    if (mtk_wed_device_active(&mdev->mmio.wed))
        mtk_wed_device_detach(&mdev->mmio.wed);
    if (mtk_wed_device_active(&mdev->mmio.wed_hif2))
        mtk_wed_device_detach(&mdev->mmio.wed_hif2);
}
static bool mt7996_has_hwrro(struct mt7996_dev *dev) { return true; }
static void mt7996_rro_msdu_page_map_free(struct mt7996_dev *dev) {}
static void tasklet_disable(struct tasklet_struct *tasklet) {}
static void mt7996_wed_rro_free(struct mt7996_dev *dev) {}
static void mt76_free_device(struct mt76_dev *mdev)
{
    CHECK(mock.radio_allocated);
    CHECK(!mdev->irq_tasklet.pending);
    CHECK(!mock.registered_irq[0] && !mock.registered_irq[1]);
    CHECK(!mock.main_pdev.vectors && !mock.companion_pdev.vectors);
    CHECK(!mtk_wed_device_active(&mdev->mmio.wed));
    CHECK(!mtk_wed_device_active(&mdev->mmio.wed_hif2));
    CHECK(mock.companion_pdev.dev.refs == 1);
    mock.radio_allocated = false;
    record(FREE_RADIO);
}
"""

CASES = r"""
static void run(const char *name, enum failure failure,
                bool dual, bool main_wed, bool hif2_wed, bool shared, bool supplier_first,
                int expected_rc)
{
    const struct pci_device_id main_id = { .device = MT7996_DEVICE_ID };
    const struct pci_device_id companion_id = { .device = MT7996_DEVICE_ID_2 };
    int ret;

    scenario = name;
    CHECK(list_empty(&hif_list));
    memset(&mock, 0, sizeof(mock));
    mock.failure = failure;
    mock.dual = dual;
    mock.shared = shared;
    mock.unrelated_irq_action = shared;
    mock.wired[0] = main_wed;
    mock.wired[1] = hif2_wed;
    mock.radio.mt76.mmio.irqmask = ~(u32)0;
    mock.main_pdev.dev.refs = mock.companion_pdev.dev.refs = 1;
    mock.main_pdev.irq = shared ? 51 : 31;
    mock.companion_pdev.channel = 1;
    mock.companion_pdev.irq = shared ? 51 : 32;

    if (dual) {
        CHECK(mt7996_pci_probe(&mock.companion_pdev, &companion_id) == 0);
        CHECK(!list_empty(&hif_list));
        CHECK(mock.companion_pdev.driver_data == &mock.companion);
    }

    ret = mt7996_pci_probe(&mock.main_pdev, &main_id);
    CHECK(ret == expected_rc);
    if (ret == 0) {
        CHECK(mt7996_irq_handler(mock.registered_irq[0], mock.irq_cookie[0]) == IRQ_HANDLED);
        if (supplier_first)
            CHECK(mock.link.flags == DL_FLAG_AUTOREMOVE_CONSUMER);
        /* The linked supplier-first case models core consumer-first removal. */
        mt7996_pci_remove(&mock.main_pdev);
        if (dual)
            mt7996_hif_remove(&mock.companion_pdev);
    } else if (dual) {
        mt7996_hif_remove(&mock.companion_pdev);
    }

    CHECK(list_empty(&hif_list));
    CHECK(!list_lock || !list_lock->held);
    CHECK(!mock.radio_allocated);
    CHECK(mock.log_len && mock.log[mock.log_len - 1] ==
          (dual ? REMOVE_COMPANION : FREE_RADIO));
    CHECK(event_count(FREE_RADIO) == 1);
    CHECK(mock.companion_pdev.dev.refs == 1);
    CHECK(!mock.registered_irq[0] && !mock.registered_irq[1]);
    CHECK(!mock.main_pdev.vectors && !mock.companion_pdev.vectors);
    CHECK(mock.unrelated_irq_action == shared);
    CHECK(event_count(REQUEST_MAIN) == event_count(FREE_MAIN));
    CHECK(event_count(REQUEST_HIF2) == event_count(FREE_HIF2));
    for (unsigned channel = 0; channel < 2; channel++) {
        bool expected_mask = event_count(REQUEST_MAIN) && (channel == 0 || dual);
        CHECK(mock.mask_before[channel] == expected_mask);
        CHECK(mock.mask_after[channel] == expected_mask);
    }
    CHECK(event_count(PUT_COMPANION) == dual);
    if (expected_rc == 0 || failure == REGISTER || failure == REGISTER_EARLY || failure == REGISTER_DMA) {
        CHECK(event_count(REQUEST_MAIN) == 1);
        CHECK(event_count(REQUEST_HIF2) == (dual && !shared));
        CHECK(event_count(main_wed ? RELEASE_MAIN_WED : RELEASE_MAIN_PCI) == 1);
        CHECK(event_count(hif2_wed ? RELEASE_HIF2_WED : RELEASE_HIF2_PCI) == dual);
    }
    printf("PASS %s\n", scenario);
}

int main(void)
{
    run("main PCI remove",          SUCCEED, false, false, false, false, false, 0);
    run("dual PCI remove",          SUCCEED, true,  false, false, false, false, 0);
    run("HIF2 supplier-first order",SUCCEED, true,  false, false, false, true,  0);
    run("dual shared PCI line",     SUCCEED, true,  false, false, true,  false, 0);
    run("main WED remove",          SUCCEED, false, true,  false, false, false, 0);
    run("dual WED remove",          SUCCEED, true,  true,  true,  false, false, 0);
    run("main PCI / HIF2 WED",      SUCCEED, true,  false, true,  false, false, 0);
    run("main WED / HIF2 PCI",      SUCCEED, true,  true,  false, false, false, 0);
    run("HIF2 link failure",        LINK,    true,  false, false, false, false, -ENOMEM);
    run("HIF2 link not live",       LINK_LATE,true, false, false, false, false, -EPROBE_DEFER);
    run("NPU setup failure",        NPU,     true,  false, false, false, false, -EIO);
    run("main WED setup failure",   MAIN_WED,false, true,  false, false, false, -ENOMEM);
    run("main PCI vector failure",  MAIN_PCI,false, false, false, false, false, -ENOSPC);
    run("main PCI IRQ lookup failure", MAIN_LOOKUP,false,false,false,false,false, -EINVAL);
    run("main PCI request failure", MAIN_REQUEST, false, false, false, false, false, -EIO);
    run("main WED request failure", MAIN_REQUEST, false, true,  false, false, false, -EIO);
    run("HIF2 WED setup failure",   HIF2_WED,true,  false, true,  false, false, -ENOMEM);
    run("HIF2 PCI vector failure",  HIF2_PCI,true,  true,  false, false, false, -ENOSPC);
    run("HIF2 PCI IRQ lookup failure", HIF2_LOOKUP,true,true,false,false,false, -EINVAL);
    run("HIF2 PCI request failure", HIF2_REQUEST,true,false,false,false,false, -EIO);
    run("HIF2 WED request failure", HIF2_REQUEST,true,true,true,false,false, -EIO);
    run("main radio registration failure", REGISTER,false,false,false,false,false, -EIO);
    run("dual radio registration failure", REGISTER,true,true,true,false,false, -EIO);
    run("shared-line registration failure", REGISTER,true,false,false,true,false, -EIO);
    run("early radio registration failure", REGISTER_EARLY,true,true,true,false,false, -EIO);
    run("NPU RX setup failure after DMA allocation", REGISTER_DMA,true,true,true,false,false, -EIO);
    return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="patched mt76 source tree or - for JSON source on stdin")
    parser.add_argument("--compile-only", action="store_true")
    args = parser.parse_args()
    names = ("mt7996.h", "pci.c", "mmio.c", "init.c", "dma.c", "core-mmio.c")
    if args.source == "-":
        contents = json.load(sys.stdin)
    else:
        source = pathlib.Path(args.source) / "mt7996"
        contents = {name: (source / name).read_text() for name in names[:-1]}
        contents["core-mmio.c"] = (source.parent / "mmio.c").read_text()
    header, pci, mmio, init, dma, core_mmio = (contents[name] for name in names)
    hif = c_block(header, r"^struct mt7996_hif \{") + ";"
    radio = c_block(header, r"^struct mt7996_dev \{")
    fields = []
    for line in radio.splitlines():
        if re.search(r"\(\*\w*irq\w*\)", line):
            fields.append(line)
            continue
        if re.fullmatch(r"\s*bool (?:\w+_initialized|stopped);", line):
            fields.append(line)
            continue
        if re.match(r"\s*(?:int|unsigned(?: int)?|bool|u32|u8|struct mt7996_\w+)\s+", line):
            if re.search(r"\w*(?:irq|pci)\w*\s*(?:\[[^]]*\])?;", line):
                fields.append(line)
    pci = re.sub(r"^#include[^\n]+\n", "", pci, flags=re.MULTILINE)
    pci = re.sub(r"^(?:MODULE_\w+|module_param)\([^;]+;\n", "", pci, flags=re.MULTILINE)
    pci = re.sub(r"^static const struct pci_device_id [^;]+;\n", "", pci, flags=re.MULTILINE)
    pci = re.sub(r"^struct pci_driver [^;]+;\n", "", pci, flags=re.MULTILINE)
    with tempfile.TemporaryDirectory(prefix="mt7996-irq-test-") as directory:
        compiled = pathlib.Path(directory) / "irq-test"
        unit = compiled.with_suffix(".c")
        handler = c_block(mmio, r"^irqreturn_t mt7996_irq_handler\(")
        dual_mask = c_block(mmio, r"^void mt7996_dual_hif_set_irq_mask\(")
        single_mask = c_block(core_mmio, r"^void mt76_set_irq_mask\(")
        rearm = c_block(header, r"^static inline void mt7996_irq_enable\(")
        mask = c_block(header, r"^static inline void mt7996_irq_disable\(")
        stop = c_block(init, r"^(?:static )?void mt7996_stop_(?:hardware|device)\([^;]+?\)\n\{")
        stop_declaration = stop.splitlines()[0]
        stop_name = re.search(r"\b(mt7996_stop_\w+)\(", stop_declaration)[1]
        unregister = c_block(init, r"^void mt7996_unregister_device\(")
        dma_cleanup = c_block(dma, r"^void mt7996_dma_cleanup\(")
        initialized = re.findall(r"dev->(\w+_initialized) = true;", init)
        init_flags = "\n    ".join(f"dev->{name} = true;" for name in dict.fromkeys(initialized) if any(name in line for line in fields))
        mocks = (MOCK_DEVICE.replace("@DEV_FIELDS@", "\n".join(fields))
                 .replace("@STOP_DECL@", stop_declaration)
                 .replace("@STOP_NAME@", stop_name)
                 .replace("@INIT_FLAGS@", init_flags))
        unit.write_text("\n".join((MOCK, hif, mocks, pci, handler, dual_mask, single_mask,
                                   rearm, mask, dma_cleanup, stop, unregister, CASES)))
        subprocess.run(
            ["cc", "-std=gnu11", "-Werror", "-Wall", "-Wextra",
             "-Wno-unused-parameter", "-Wno-unused-function", "-Wno-sign-compare",
             str(unit), "-o", str(compiled)],
            check=True,
        )
        if not args.compile_only:
            digest = hashlib.sha256()
            for name in names:
                digest.update(name.encode() + b"\0" + contents[name].encode() + b"\0")
            print(f"mt7996 source snapshot SHA256 {digest.hexdigest()}", flush=True)
            subprocess.run([str(compiled)], check=True)


if __name__ == "__main__":
    main()

