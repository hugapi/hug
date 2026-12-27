// Test harness only. Do not link this file into Runner.
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include "workshop.h"

static char line[HUG_MAX_REQUEST + 3];
static char reply[HUG_MAX_REPLY];

static void *other_thread(void *unused) {
    (void)unused;
    const char open[] = "{\"action\":\"open\"}";
    return hug_workshop_request(open, sizeof(open) - 1, reply) ? reply : NULL;
}

int main(int argc, char **argv) {
    if (argc != 4 || !hug_workshop_start(argv[1], argv[2], argv[3]))
        return 1;
    pthread_t other;
    void *unexpected;
    if (pthread_create(&other, NULL, other_thread, NULL) ||
        pthread_join(other, &unexpected) || unexpected)
        return 1;
    while (fgets(line, sizeof(line), stdin)) {
        size_t length = hug_workshop_request(line, strcspn(line, "\n"), reply);
        if (fwrite(reply, 1, length, stdout) != length || puts("") < 0 || fflush(stdout))
            return 1;
    }
    return ferror(stdin) ? 1 : 0;
}
