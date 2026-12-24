
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

__attribute__((noinline)) void bug_sink(const char *tag) {
    volatile char *p = (volatile char *)malloc(8);
    if (p) {
        free((void *)p);
        p[0] = tag[0];
    }
    abort();
}

__attribute__((noinline)) void easy_s3(const unsigned char *buf, size_t n) {
    if (n < 10) return;
    if (buf[4] == 'E' && buf[5] == 'Z') {
        bug_sink("EASY");
    }
}

__attribute__((noinline)) void easy_s2(const unsigned char *buf, size_t n) {
    if (n < 8) return;
    if (buf[3] >= 'a' && buf[3] <= 'z') {
        easy_s3(buf, n);
    }
}

__attribute__((noinline)) void easy_s1(const unsigned char *buf, size_t n) {
    if (n < 6) return;
    if (buf[1] != 0 && buf[2] > 10) {
        easy_s2(buf, n);
    }
}

__attribute__((noinline)) void hard_s3(const unsigned char *buf, size_t n) {
    if (n < 32) return;
    uint32_t k = 0;
    memcpy(&k, buf + 20, 4);
    if (k == 0xCAFEBABEu && strcmp((const char *)(buf + 24), "UNLOCK") == 0) {
        bug_sink("HARD");
    }
}

__attribute__((noinline)) void hard_s2(const unsigned char *buf, size_t n) {
    if (n < 24) return;
    uint32_t k = 0;
    memcpy(&k, buf + 16, 4);
    if (k == 0xDEADBEEFu) {
        hard_s3(buf, n);
    }
}

__attribute__((noinline)) void hard_s1(const unsigned char *buf, size_t n) {
    if (n < 16) return;
    if (memcmp(buf + 1, "MAGIC_HDR_V2", 12) == 0) {
        hard_s2(buf, n);
    }
}

__attribute__((noinline)) void run_branching(const unsigned char *buf, size_t n) {
    if (n < 1) return;
    if (buf[0] == 'A') {
        easy_s1(buf, n);
    } else if (buf[0] == 'B') {
        hard_s1(buf, n);
    } else if (buf[0] == 'C') {
        if (n >= 16 && memcmp(buf + 1, "ZZZZZZZZZZZZ", 12) == 0) {
            volatile int x = 1;
            (void)x;
        }
    }
}

__attribute__((noinline)) void run_mandatory(const unsigned char *buf, size_t n) {
    if (n < 8) return;
    uint32_t magic = 0;
    memcpy(&magic, buf + 1, 4);
    if (magic == 0x5A3C9E17u) {
        if (buf[5] == '!' && buf[6] == '!') {
            bug_sink("MANDATORY");
        }
    }
}

int main(int argc, char **argv) {
    if (argc < 2) return 0;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 0;
    unsigned char buf[128] = {0};
    size_t n = fread(buf, 1, sizeof(buf) - 1, f);
    fclose(f);
#ifdef MANDATORY_ONLY
    run_mandatory(buf, n);
#else
    run_branching(buf, n);
#endif
    return 0;
}
