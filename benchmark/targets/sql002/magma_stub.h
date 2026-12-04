#ifndef MAGMA_STUB_H
#define MAGMA_STUB_H

#ifndef _GNU_SOURCE
#define _GNU_SOURCE 1
#endif

#ifdef __cplusplus
#include <cstdlib>
#else
#include <stdlib.h>
#endif

#define MAGMA_ENABLE_CANARIES 1

#ifndef MAGMA_LOG
#define MAGMA_LOG(b, c) do { if ((c)) { abort(); } } while (0)
#endif

#ifndef MAGMA_AND
#define MAGMA_AND(a, b) ((a) && (b))
#endif

#ifndef MAGMA_OR
#define MAGMA_OR(a, b) ((a) || (b))
#endif

#endif // MAGMA_STUB_H

