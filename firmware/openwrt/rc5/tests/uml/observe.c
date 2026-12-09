/* Count outer AWG IPv4 GSO datagrams on the isolated guest's veth. */
#include <arpa/inet.h>
#include <errno.h>
#include <linux/if_packet.h>
#include <net/ethernet.h>
#include <net/if.h>
#include <netinet/ip.h>
#include <netinet/udp.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

static volatile sig_atomic_t stop;
static void done(int signo) { (void)signo; stop = 1; }

int main(int argc, char **argv)
{
    if (argc != 3) return 2;
    struct sockaddr_ll addr = { .sll_family = AF_PACKET, .sll_protocol = htons(ETH_P_ALL),
                                .sll_ifindex = if_nametoindex(argv[1]) };
    int fd = socket(AF_PACKET, SOCK_DGRAM, htons(ETH_P_ALL));
    if (fd < 0 || !addr.sll_ifindex || bind(fd, (void *)&addr, sizeof(addr))) {
        perror("packet socket");
        return 1;
    }
    signal(SIGTERM, done);
    unsigned packets = 0, large = 0, largest = 0;
    while (!stop) {
        struct pollfd pfd = { .fd = fd, .events = POLLIN };
        if (poll(&pfd, 1, 250) <= 0) continue;
        unsigned char buf[128];
        ssize_t n = recv(fd, buf, sizeof(buf), 0);
        if (n < (ssize_t)sizeof(struct iphdr)) continue;
        struct iphdr iph;
        memcpy(&iph, buf, sizeof(iph));
        const unsigned hlen = iph.ihl * 4;
        if (iph.version != 4 || iph.protocol != IPPROTO_UDP || hlen < 20 ||
            n < (ssize_t)(hlen + sizeof(struct udphdr))) continue;
        struct udphdr uh;
        memcpy(&uh, buf + hlen, sizeof(uh));
        unsigned src = ntohs(uh.source), dst = ntohs(uh.dest);
        if (!((src == 17201 && dst == 17202) || (src == 17202 && dst == 17201))) continue;
        unsigned len = ntohs(iph.tot_len);
        packets++;
        if (len > 1500 && ntohs(uh.len) == len - hlen) large++;
        if (len > largest) largest = len;
    }
    printf("outer AWG packets=%u aggregate-above-1500=%u largest-ip=%u\n",
           packets, large, largest);
    return !packets || (strcmp(argv[2], "yes") == 0 ? large == 0 : large != 0);
}
