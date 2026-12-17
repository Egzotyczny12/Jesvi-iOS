/* Test-only declaration shim for the mocked sysctlbyname transport. */
#ifndef JESVI_TEST_SYS_SYSCTL_H
#define JESVI_TEST_SYS_SYSCTL_H

#include <stddef.h>
#include <sys/time.h>

int sysctlbyname(const char *name, void *old_data, size_t *old_length,
                 void *new_data, size_t new_length);

#endif
