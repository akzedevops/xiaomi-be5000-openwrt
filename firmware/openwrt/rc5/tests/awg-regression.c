#include <assert.h>
#include <errno.h>
#include <net/ethernet.h>
#include <netinet/in.h>
#include <netinet/ip.h>
#include <netinet/udp.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t __be16;
typedef uint32_t __be32;

enum { CHECKSUM_PARTIAL = 3, SKB_GSO_UDP_L4 = 2, SKB_GSO_FRAGLIST = 4 };

struct sk_buff {
    struct sk_buff *next;
    unsigned int len, data_len, truesize, mark, ignore_df, protocol;
    unsigned int ip_summed, csum_start, csum_offset, net, transport;
    void *dev;
    unsigned char *head, *data;
    union {
        struct iphdr ip;
        unsigned char storage[96];
    } buf;
    struct {
        u8 ds;
        bool is_keepalive;
    } cb;
    struct {
        unsigned int gso_size, gso_segs, gso_type;
        struct sk_buff *frag_list;
    } shinfo;
    struct {
        char opt[8];
    } ipcb;
};

struct flowi4 {
    __be32 saddr, daddr;
    __be16 fl4_sport, fl4_dport;
    unsigned int flowi4_mark, flowi4_proto;
};

struct dst_cache { bool valid; };
struct dst_entry { unsigned int mtu; u8 hoplimit; };
struct rtable { struct dst_entry dst; };
struct sock { __be16 inet_sport; };
struct wg_device { void *dev; unsigned int fwmark; struct sock *sock4; };
struct endpoint { struct sockaddr addr; struct sockaddr_in addr4; struct in_addr src4; };
struct wg_peer {
    struct wg_device *device;
    struct endpoint endpoint;
    struct dst_cache endpoint_cache;
    unsigned int endpoint_lock;
    size_t tx_bytes;
};

enum { HEADROOM = 64, MAX_PKTS = 140 };
static struct sk_buff packets[MAX_PKTS];
static struct sk_buff preexisting_frag;
static struct sock socket4;
static struct wg_device device;
static struct wg_peer peer;
static struct rtable route;
static unsigned int batch_count, single_count, dropped, traversals, authenticated, timer, refreshed;
static unsigned int batch_sizes[MAX_PKTS], sent[MAX_PKTS], sent_count;
static unsigned int route_refs, route_puts;
static int fail_single;
static int nested_index;

#define AWG_TX_BATCH 1
#define PACKET_CB(skb) (&(skb)->cb)
#define IPCB(skb) (&(skb)->ipcb)
#define READ_ONCE(value) (value)
#define likely(value) (value)
#define unlikely(value) (value)
#define max(a, b) ((a) > (b) ? (a) : (b))
#define read_lock_bh(lock) ((void)(lock))
#define read_unlock_bh(lock) ((void)(lock))
#define rcu_read_lock_bh() ((void)0)
#define rcu_read_unlock_bh() ((void)0)
#define rcu_dereference_bh(sock) (sock)
#define inet_sk(sock) (sock)
#define ip4_dst_hoplimit(dst) ((dst)->hoplimit)
#define dst_mtu(dst) ((dst)->mtu)
#define ip_dst_mtu_maybe_forward(dst, forwarding) ((void)(forwarding), dst_mtu(dst))
#define skb_mark_not_on_list(skb) ((skb)->next = NULL)
#define skb_orphan(skb) ((void)(skb))
#define skb_shinfo(skb) (&(skb)->shinfo)
#define skb_has_frag_list(skb) ((skb)->shinfo.frag_list != NULL)
#define skb_pagelen(skb) ((skb)->len - (skb)->data_len)
#define skb_transport_header(skb) ((skb)->head + (skb)->transport)
#define skb_reset_transport_header(skb) ((skb)->transport = (skb)->data - (skb)->head)
#define skb_reset_network_header(skb) ((skb)->net = (skb)->data - (skb)->head)
#define udp_hdr(skb) ((struct udphdr *)skb_transport_header(skb))
#define ip_hdr(skb) ((struct iphdr *)((skb)->head + (skb)->net))
#define ip_rt_put(rt) do { \
    assert((rt) == &route && route_refs == 1); \
    route_refs--; \
    route_puts++; \
} while (0)
#define skb_list_walk_safe(first, skb, next) \
    for ((skb) = (first); (skb) && ((next) = (skb)->next, 1); (skb) = (next))
#define wg_timers_any_authenticated_packet_traversal(peer) ((void)(peer), traversals++)
#define wg_timers_any_authenticated_packet_sent(peer) ((void)(peer), authenticated++)
#define wg_timers_data_sent(peer) ((void)(peer), timer++)
#define keep_key_fresh(peer) ((void)(peer), refreshed++)

static struct rtable *dst_cache_get_ip4(struct dst_cache *cache, __be32 *saddr)
{
    assert(*saddr == peer.endpoint.src4.s_addr);
    if (!cache->valid)
        return NULL;
    route_refs++;
    return &route;
}

static void __skb_push(struct sk_buff *skb, unsigned int size)
{
    assert(skb->data >= skb->head + size);
    skb->data -= size;
    skb->len += size;
}

static void __skb_pull(struct sk_buff *skb, unsigned int size)
{
    assert(skb->len >= size);
    skb->data += size;
    skb->len -= size;
}

static __be16 udp_v4_check(unsigned int len, __be32 src, __be32 dst, unsigned int sum)
{
    assert(src == peer.endpoint.src4.s_addr && dst == peer.endpoint.addr4.sin_addr.s_addr);
    assert(sum == 0);
    return htons(len + 1);
}

static void ip_send_check(struct iphdr *ip)
{
    ip->check = htons(0x1234);
}

static void kfree_skb_list(struct sk_buff *head)
{
    for (; head; head = head->next)
        dropped++;
}

static void record_send(struct sk_buff *skb)
{
    assert(sent_count < MAX_PKTS);
    sent[sent_count++] = skb - packets;
}

static void check_udp(struct sk_buff *skb, unsigned int wire_payload, unsigned int checksum_payload)
{
    struct udphdr *udp = udp_hdr(skb);

    assert(skb->ip_summed == CHECKSUM_PARTIAL);
    assert(skb->csum_start == skb->transport && skb->csum_offset == offsetof(struct udphdr, check));
    assert(udp->source == socket4.inet_sport && udp->dest == peer.endpoint.addr4.sin_port);
    assert(ntohs(udp->len) == wire_payload + sizeof(*udp));
    assert(ntohs(udp->check) == (uint16_t)~(checksum_payload + sizeof(*udp) + 1));
    assert(skb->mark == device.fwmark && skb->ignore_df == 1 && skb->dev == device.dev);
}

static void awg_iptunnel_xmit(struct sock *sock, struct rtable *rt, struct sk_buff *head,
                             __be32 src, __be32 dst, int proto, u8 ds, u8 ttl, int df, bool xnet)
{
    assert(sock == &socket4 && rt == &route);
    assert(src == peer.endpoint.src4.s_addr && dst == peer.endpoint.addr4.sin_addr.s_addr);
    assert(proto == IPPROTO_UDP && ttl == route.dst.hoplimit && df == 0 && !xnet);
    assert(ds == head->cb.ds && head->next == NULL);
    assert(head->shinfo.gso_type == (SKB_GSO_UDP_L4 | SKB_GSO_FRAGLIST));
    check_udp(head, head->len - sizeof(struct udphdr), head->shinfo.gso_size);
    record_send(head);

    unsigned int count = 1;
    unsigned int tail_len = 0;
    for (struct sk_buff *tail = head->shinfo.frag_list; tail; tail = tail->next, count++) {
        struct iphdr *ip = ip_hdr(tail);

        assert(ds == tail->cb.ds && tail->protocol == htons(ETH_P_IP));
        assert(ip->version == 4 && ip->ihl == 5 && ip->tos == ds && ip->ttl == ttl);
        assert(ip->protocol == proto && ip->saddr == src && ip->daddr == dst);
        assert(ntohs(ip->tot_len) == tail->len + sizeof(*ip) + sizeof(struct udphdr));
        assert(ip->check == htons(0x1234));
        assert(tail->data == tail->head + HEADROOM);
        check_udp(tail, tail->len, tail->len);
        record_send(tail);
        tail_len += tail->len;
    }
    assert(count == head->shinfo.gso_segs);
    assert(head->data_len == tail_len);
    assert(head->len == head->shinfo.gso_size + sizeof(struct udphdr) + tail_len);
    batch_sizes[batch_count++] = count;
    assert(route_refs == 1);
    route_refs--;
}

static int wg_socket_send_skb_to_peer(struct wg_peer *destination, struct sk_buff *skb, u8 ds)
{
    assert(destination == &peer && ds == skb->cb.ds);
    assert(skb->data == skb->head + HEADROOM && skb->shinfo.gso_type == 0);
    if (skb - packets == nested_index)
        assert(skb->shinfo.frag_list == &preexisting_frag && skb->data_len == 50);
    skb->next = NULL;
    single_count++;
    if (fail_single == -1 || skb - packets == fail_single) {
        dropped++;
        return -EIO;
    }
    record_send(skb);
    peer.tx_bytes += skb->len;
    return 0;
}

#include "awg-functions.inc"

static void reset(unsigned int count, unsigned int payload)
{
    batch_count = single_count = dropped = traversals = authenticated = timer = refreshed = sent_count = 0;
    route_refs = route_puts = 0;
    route = (struct rtable){ .dst = { .mtu = 1500, .hoplimit = 42 } };
    fail_single = -2;
    nested_index = -1;
    awg_tx_batch = true;
    socket4 = (struct sock){ .inet_sport = htons(1234) };
    device = (struct wg_device){ .dev = &device, .fwmark = 42, .sock4 = &socket4 };
    peer = (struct wg_peer){
        .device = &device,
        .endpoint = {
            .addr = { .sa_family = AF_INET },
            .addr4 = { .sin_port = htons(4321), .sin_addr = { .s_addr = htonl(0xc0000201) } },
            .src4 = { .s_addr = htonl(0xc0000202) }
        },
        .endpoint_cache = { .valid = true }
    };
    memset(packets, 0, sizeof(packets));
    for (unsigned int i = 0; i < count; i++) {
        packets[i].next = i + 1 < count ? &packets[i + 1] : NULL;
        packets[i].head = packets[i].buf.storage;
        packets[i].data = packets[i].head + HEADROOM;
        packets[i].len = payload;
        packets[i].truesize = 2000;
    }
}

static void send_packets(unsigned int count, size_t bytes, unsigned int timer_calls)
{
    wg_packet_create_data_done(&peer, packets);
    assert(sent_count == count && peer.tx_bytes == bytes);
    assert(traversals == 1 && authenticated == 1 && refreshed == 1 && timer == timer_calls);
    assert(route_refs == 0);
    for (unsigned int i = 1; i < sent_count; i++)
        assert(sent[i - 1] < sent[i]);
}

int main(void)
{
    assert(awg_tx_batch);
    reset(4, 200);
    packets[1].len = 160;
    packets[2].cb.ds = packets[3].cb.ds = 16;
    packets[2].len = 250;
    send_packets(4, 810, 1);
    assert(batch_count == 2 && batch_sizes[0] == 2 && batch_sizes[1] == 2 && single_count == 0);
    puts("PASS AWG default-on GSO, aggregate UDP length, per-packet checksum lengths and byte count");
    puts("PASS AWG mixed packet lengths, DSCP split, prepared headers and send order");

    reset(130, 200);
    send_packets(130, 26000, 1);
    assert(batch_count == 3 && batch_sizes[0] == 64 && batch_sizes[1] == 64 && batch_sizes[2] == 2);
    reset(41, 1472);
    send_packets(41, 41 * 1472, 1);
    assert(batch_count == 1 && batch_sizes[0] == 40 && single_count == 1);
    puts("PASS AWG 64-segment and exactly 60,000-byte boundaries");

    reset(3, 160);
    awg_tx_batch = false;
    send_packets(3, 480, 1);
    assert(batch_count == 0 && single_count == 3);
    reset(1, 160);
    send_packets(1, 160, 1);
    assert(batch_count == 0 && single_count == 1);
    reset(2, 160);
    peer.endpoint.addr.sa_family = AF_INET6;
    send_packets(2, 320, 1);
    assert(batch_count == 0 && single_count == 2);
    reset(2, 160);
    peer.endpoint_cache.valid = false;
    send_packets(2, 320, 1);
    assert(batch_count == 0 && single_count == 2);
    puts("PASS AWG runtime disable, singleton, IPv6 endpoint and route-cache-miss ordinary send paths");

    for (int i = 0; i < 3; i++) {
        reset(3, 200);
        nested_index = i;
        packets[i].shinfo.frag_list = &preexisting_frag;
        packets[i].data_len = preexisting_frag.len = 50;
        send_packets(3, 600, 1);
        assert(batch_count == 0 && single_count == 3 && dropped == 0);
    }
    puts("PASS AWG ordinary send preserves pre-existing frag_list in first, middle and last packet");

    reset(3, 200);
    route.dst.mtu = 260;
    packets[1].len = 232;
    send_packets(3, 632, 1);
    assert(batch_count == 1 && batch_sizes[0] == 3 && single_count == 0 && route_puts == 0);
    for (int i = 0; i < 3; i++) {
        reset(3, 200);
        route.dst.mtu = 259;
        packets[i].len = 232;
        send_packets(3, 632, 1);
        assert(batch_count == 0 && single_count == 3 && dropped == 0 && route_puts == 1);
    }
    puts("PASS AWG exact cached outer MTU batches; oversize first/middle/last falls back and releases route");

    reset(2, 160);
    device.sock4 = NULL;
    send_packets(0, 0, 0);
    assert(batch_count == 0 && single_count == 0 && dropped == 2);
    reset(2, 160);
    peer.endpoint_cache.valid = false;
    fail_single = 0;
    send_packets(1, 160, 1);
    assert(batch_count == 0 && single_count == 2 && dropped == 1 && sent[0] == 1);
    reset(2, 160);
    peer.endpoint_cache.valid = false;
    fail_single = -1;
    send_packets(0, 0, 0);
    assert(batch_count == 0 && single_count == 2 && dropped == 2);
    reset(2, 160);
    packets[0].cb.is_keepalive = packets[1].cb.is_keepalive = true;
    send_packets(2, 320, 0);
    assert(batch_count == 1 && batch_sizes[0] == 2);
    puts("PASS AWG no socket, failed fallback sends and keepalive-only timer behavior");

    for (int i = 0; i < 2; i++) {
        reset(2, 160);
        peer.endpoint_cache.valid = false;
        packets[1].cb.is_keepalive = true;
        fail_single = i;
        send_packets(1, 160, i == 1);
        assert(batch_count == 0 && single_count == 2 && dropped == 1);
        assert(sent[0] == (unsigned int)(1 - i));
    }
    reset(3, 160);
    packets[2].cb.is_keepalive = true;
    send_packets(3, 480, 1);
    assert(batch_count == 1 && batch_sizes[0] == 2 && single_count == 1);
    puts("PASS AWG separates data and keepalive; data-timer arms only after a successful data send");
}
