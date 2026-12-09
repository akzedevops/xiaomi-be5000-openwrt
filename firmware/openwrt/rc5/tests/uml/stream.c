/* Bidirectional test stream for two AWG peers in a disposable guest. */
#include <arpa/inet.h>
#include <errno.h>
#include <netinet/in.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

enum { total = 4 * 1024 * 1024 + 73, chunk = 16381 };

static void fail(const char *call)
{
    perror(call);
    exit(1);
}

static void transfer(int fd, int writing, unsigned seed)
{
    unsigned char buffer[chunk];
    uint32_t state = seed;
    size_t offset = 0;
    while (offset < total) {
        size_t want = total - offset < sizeof(buffer) ? total - offset : sizeof(buffer);
        ssize_t n;
        if (writing) {
            for (size_t i = 0; i < want; i++) {
                state = 1664525u * state + 1013904223u;
                buffer[i] = state >> 24;
            }
            size_t sent = 0;
            while (sent < want) {
                n = send(fd, buffer + sent, want - sent, 0);
                if (n <= 0) fail("send");
                sent += n;
            }
            offset += want;
        } else {
            n = recv(fd, buffer, want, 0);
            if (n <= 0) fail("recv");
            for (ssize_t i = 0; i < n; i++) {
                state = 1664525u * state + 1013904223u;
                if (buffer[i] != (state >> 24)) {
                    fprintf(stderr, "mismatch at %zu\n", offset + i);
                    exit(2);
                }
            }
            offset += n;
        }
    }
}

int main(int argc, char **argv)
{
    if (argc != 4) return 2;
    int listener = strcmp(argv[1], "server") == 0;
    struct sockaddr_in addr = { .sin_family = AF_INET, .sin_port = htons(atoi(argv[3])) };
    if (inet_pton(AF_INET, argv[2], &addr.sin_addr) != 1) return 2;
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) fail("socket");
    alarm(75);
    if (listener) {
        if (bind(fd, (struct sockaddr *)&addr, sizeof(addr)) || listen(fd, 1)) fail("listen");
        int client = accept(fd, NULL, NULL);
        if (client < 0) fail("accept");
        close(fd);
        fd = client;
    } else if (connect(fd, (struct sockaddr *)&addr, sizeof(addr))) fail("connect");
    transfer(fd, !listener, 17);
    transfer(fd, listener, 179);
    close(fd);
    printf("%s verified %d bytes received\n", argv[1], total);
    return 0;
}
