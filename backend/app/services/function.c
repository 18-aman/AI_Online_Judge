#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <limits.h>

typedef struct { char *data; size_t length; } OjString;
typedef struct { int *data; size_t length; } OjInts;
typedef struct { OjString *data; size_t length; } OjStrings;

static int oj_number(void) {
    char line[32];
    if (!fgets(line, sizeof line, stdin)) exit(1);
    return (int)strtol(line, NULL, 10);
}

static int oj_digit(char c) {
    return c <= '9' ? c - '0' : c - 'a' + 10;
}

static OjString oj_string(void) {
    char *line = NULL;
    size_t cap = 0;
    ssize_t bytes = getline(&line, &cap, stdin);
    if (bytes < 2 || line[0] != 's') exit(1);
    size_t n = (bytes - 2) / 2;
    for (size_t i = 0; i < n; i++)
        line[i] = oj_digit(line[2*i+1])*16 + oj_digit(line[2*i+2]);
    line[n] = 0;
    return (OjString){line, n};
}

static OjInts oj_ints(void) {
    size_t n = oj_number();
    int *data = calloc(n + 1, sizeof *data);
    if (!data) exit(1);
    for (size_t i = 0; i < n; i++) data[i] = oj_number();
    return (OjInts){data, n};
}

static OjStrings oj_strings(void) {
    size_t n = oj_number();
    OjString *data = calloc(n + 1, sizeof *data);
    if (!data) exit(1);
    for (size_t i = 0; i < n; i++) data[i] = oj_string();
    return (OjStrings){data, n};
}

static void oj_emit_string(OjString s) {
    putchar('"');
    for (size_t i = 0; i < s.length; i++) {
        unsigned char c = s.data[i];
        if (c < 32) printf("\\u%04x", (unsigned)c);
        else {
            if (c == '"' || c == '\\') putchar('\\');
            putchar(c);
        }
    }
    putchar('"');
}

static void oj_emit_ints(OjInts v) {
    putchar('[');
    for (size_t i = 0; i < v.length; i++) {
        if (i) putchar(',');
        printf("%d", v.data[i]);
    }
    putchar(']');
}

static void oj_emit_strings(OjStrings v) {
    putchar('[');
    for (size_t i = 0; i < v.length; i++) {
        if (i) putchar(',');
        oj_emit_string(v.data[i]);
    }
    putchar(']');
}
