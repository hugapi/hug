#ifndef HUG_WORKSHOP_H
#define HUG_WORKSHOP_H

#include <stddef.h>

#define HUG_MAX_REQUEST 65536u
#define HUG_MAX_REPLY 1048576u

// Call once on a dedicated worker thread. All paths must come from the
// installed bundle. The app sets its private data directory as cwd first.
int hug_workshop_start(const char *archive, const char *stdlib, const char *extensions);

// Same thread only. Write into a caller-owned HUG_MAX_REPLY buffer. Zero
// means indeterminate outcome. Never retry a failed write automatically.
size_t hug_workshop_request(const void *body, size_t size, void *reply);

#endif
