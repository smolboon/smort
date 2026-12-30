/*
 * smort_accel.c — Optional, zero-dependency, single-file C23 native accelerator for smort.
 *
 * Strictly portable ISO C (C23 / C17 compatible) using only standard headers:
 *   <stdio.h>, <stdlib.h>, <stdint.h>, <stdbool.h>, <string.h>, <ctype.h>, <math.h>
 *
 * Compatible with FTLC, clang, and gcc with zero warnings (-Wall -Wextra -Werror):
 *   ftlc accel/smort_accel.c -o verify/logs/smort-accel
 *   clang -std=c23 -O3 -Wall -Wextra -Werror accel/smort_accel.c -o verify/logs/smort-accel -lm
 *   gcc   -std=c23 -O3 -Wall -Wextra -Werror accel/smort_accel.c -o verify/logs/smort-accel -lm
 *
 * Subcommands:
 *   version                 Print engine metadata JSON
 *   strip-comments <ext>    Strip comments from stdin -> stdout preserving exact \n count
 *   sha256 <file...>        Streaming FIPS 180-4 SHA-256 (64 KB chunks, constant memory)
 *   entropy-scan <file...>  Detect high-entropy secret-like tokens without echoing secrets
 *   bench-scan <file...>    Single-pass SHA-256 + comment-strip + entropy-scan summary JSON
 *   literal-search ...      Fast single-pass case-insensitive literal search with secret redaction
 *   batch-strip ...         Single-pass SHA-256 + comment-strip NDJSON over multiple files
 */

#include <ctype.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define SMORT_CHUNK_SIZE 65536u
#define SMORT_ENTROPY_MIN_LEN 20u
#define SMORT_ENTROPY_THRESHOLD 4.2
#define SMORT_LITERAL_MAX_FILE_BYTES (8u * 1024u * 1024u)
#define SMORT_LITERAL_NUL_CHECK_BYTES 8192u
#define SMORT_LITERAL_DEFAULT_MAX_HITS 50u
#define SMORT_LITERAL_CAP_MAX_HITS 500u
#define SMORT_LITERAL_DEFAULT_MAX_PER_FILE 3u
#define SMORT_LITERAL_SNIPPET_MAX 200u
#define SMORT_BATCH_DEFAULT_MAX_BYTES (2u * 1024u * 1024u)
#define SMORT_BATCH_CAP_MAX_BYTES (8u * 1024u * 1024u)

static const uint8_t ASCII_LOWER_LUT[256] = {
    0x00,0x01,0x02,0x03,0x04,0x05,0x06,0x07,0x08,0x09,0x0a,0x0b,0x0c,0x0d,0x0e,0x0f,
    0x10,0x11,0x12,0x13,0x14,0x15,0x16,0x17,0x18,0x19,0x1a,0x1b,0x1c,0x1d,0x1e,0x1f,
    0x20,0x21,0x22,0x23,0x24,0x25,0x26,0x27,0x28,0x29,0x2a,0x2b,0x2c,0x2d,0x2e,0x2f,
    0x30,0x31,0x32,0x33,0x34,0x35,0x36,0x37,0x38,0x39,0x3a,0x3b,0x3c,0x3d,0x3e,0x3f,
    0x40,0x61,0x62,0x63,0x64,0x65,0x66,0x67,0x68,0x69,0x6a,0x6b,0x6c,0x6d,0x6e,0x6f,
    0x70,0x71,0x72,0x73,0x74,0x75,0x76,0x77,0x78,0x79,0x7a,0x5b,0x5c,0x5d,0x5e,0x5f,
    0x60,0x61,0x62,0x63,0x64,0x65,0x66,0x67,0x68,0x69,0x6a,0x6b,0x6c,0x6d,0x6e,0x6f,
    0x70,0x71,0x72,0x73,0x74,0x75,0x76,0x77,0x78,0x79,0x7a,0x7b,0x7c,0x7d,0x7e,0x7f,
    0x80,0x81,0x82,0x83,0x84,0x85,0x86,0x87,0x88,0x89,0x8a,0x8b,0x8c,0x8d,0x8e,0x8f,
    0x90,0x91,0x92,0x93,0x94,0x95,0x96,0x97,0x98,0x99,0x9a,0x9b,0x9c,0x9d,0x9e,0x9f,
    0xa0,0xa1,0xa2,0xa3,0xa4,0xa5,0xa6,0xa7,0xa8,0xa9,0xaa,0xab,0xac,0xad,0xae,0xaf,
    0xb0,0xb1,0xb2,0xb3,0xb4,0xb5,0xb6,0xb7,0xb8,0xb9,0xba,0xbb,0xbc,0xbd,0xbe,0xbf,
    0xc0,0xc1,0xc2,0xc3,0xc4,0xc5,0xc6,0xc7,0xc8,0xc9,0xca,0xcb,0xcc,0xcd,0xce,0xcf,
    0xd0,0xd1,0xd2,0xd3,0xd4,0xd5,0xd6,0xd7,0xd8,0xd9,0xda,0xdb,0xdc,0xdd,0xde,0xdf,
    0xe0,0xe1,0xe2,0xe3,0xe4,0xe5,0xe6,0xe7,0xe8,0xe9,0xea,0xeb,0xec,0xed,0xee,0xef,
    0xf0,0xf1,0xf2,0xf3,0xf4,0xf5,0xf6,0xf7,0xf8,0xf9,0xfa,0xfb,0xfc,0xfd,0xfe,0xff
};

/* =========================================================================
 * Portable ASCII helpers (no POSIX strcasecmp / strdup; locale-independent)
 * ========================================================================= */

static inline unsigned char ascii_tolower(unsigned char c) {
    if (c >= (unsigned char)'A' && c <= (unsigned char)'Z') {
        return (unsigned char)(c + ('a' - 'A'));
    }
    return c;
}

static inline bool ascii_is_alpha(unsigned char c) {
    return (c >= (unsigned char)'a' && c <= (unsigned char)'z') ||
           (c >= (unsigned char)'A' && c <= (unsigned char)'Z');
}

static inline bool ascii_is_digit(unsigned char c) {
    return c >= (unsigned char)'0' && c <= (unsigned char)'9';
}

static inline bool ascii_is_alnum(unsigned char c) {
    return ascii_is_alpha(c) || ascii_is_digit(c);
}

static inline bool ascii_is_alnum_or_us(unsigned char c) {
    return ascii_is_alnum(c) || c == (unsigned char)'_';
}

static inline bool ascii_is_hex(unsigned char c) {
    return (c >= (unsigned char)'0' && c <= (unsigned char)'9') ||
           (c >= (unsigned char)'a' && c <= (unsigned char)'f') ||
           (c >= (unsigned char)'A' && c <= (unsigned char)'F');
}

static size_t utf8_step_len(const uint8_t *s, size_t len, size_t i, bool *is_valid) {
    uint8_t b0 = s[i];
    if (b0 < 0x80u) {
        *is_valid = true;
        return 1u;
    }
    if (b0 >= 0xc2u && b0 <= 0xdfu) {
        if (i + 1u < len && s[i + 1u] >= 0x80u && s[i + 1u] <= 0xbfu) {
            *is_valid = true;
            return 2u;
        }
        *is_valid = false;
        return 1u;
    }
    if (b0 == 0xe0u) {
        if (i + 1u < len && s[i + 1u] >= 0xa0u && s[i + 1u] <= 0xbfu) {
            if (i + 2u < len && s[i + 2u] >= 0x80u && s[i + 2u] <= 0xbfu) {
                *is_valid = true;
                return 3u;
            }
            *is_valid = false;
            return 2u;
        }
        *is_valid = false;
        return 1u;
    }
    if ((b0 >= 0xe1u && b0 <= 0xecu) || (b0 >= 0xeeu && b0 <= 0xefu)) {
        if (i + 1u < len && s[i + 1u] >= 0x80u && s[i + 1u] <= 0xbfu) {
            if (i + 2u < len && s[i + 2u] >= 0x80u && s[i + 2u] <= 0xbfu) {
                *is_valid = true;
                return 3u;
            }
            *is_valid = false;
            return 2u;
        }
        *is_valid = false;
        return 1u;
    }
    if (b0 == 0xedu) {
        if (i + 1u < len && s[i + 1u] >= 0x80u && s[i + 1u] <= 0x9fu) {
            if (i + 2u < len && s[i + 2u] >= 0x80u && s[i + 2u] <= 0xbfu) {
                *is_valid = true;
                return 3u;
            }
            *is_valid = false;
            return 2u;
        }
        *is_valid = false;
        return 1u;
    }
    if (b0 == 0xf0u) {
        if (i + 1u < len && s[i + 1u] >= 0x90u && s[i + 1u] <= 0xbfu) {
            if (i + 2u < len && s[i + 2u] >= 0x80u && s[i + 2u] <= 0xbfu) {
                if (i + 3u < len && s[i + 3u] >= 0x80u && s[i + 3u] <= 0xbfu) {
                    *is_valid = true;
                    return 4u;
                }
                *is_valid = false;
                return 3u;
            }
            *is_valid = false;
            return 2u;
        }
        *is_valid = false;
        return 1u;
    }
    if (b0 >= 0xf1u && b0 <= 0xf3u) {
        if (i + 1u < len && s[i + 1u] >= 0x80u && s[i + 1u] <= 0xbfu) {
            if (i + 2u < len && s[i + 2u] >= 0x80u && s[i + 2u] <= 0xbfu) {
                if (i + 3u < len && s[i + 3u] >= 0x80u && s[i + 3u] <= 0xbfu) {
                    *is_valid = true;
                    return 4u;
                }
                *is_valid = false;
                return 3u;
            }
            *is_valid = false;
            return 2u;
        }
        *is_valid = false;
        return 1u;
    }
    if (b0 == 0xf4u) {
        if (i + 1u < len && s[i + 1u] >= 0x80u && s[i + 1u] <= 0x8fu) {
            if (i + 2u < len && s[i + 2u] >= 0x80u && s[i + 2u] <= 0xbfu) {
                if (i + 3u < len && s[i + 3u] >= 0x80u && s[i + 3u] <= 0xbfu) {
                    *is_valid = true;
                    return 4u;
                }
                *is_valid = false;
                return 3u;
            }
            *is_valid = false;
            return 2u;
        }
        *is_valid = false;
        return 1u;
    }
    *is_valid = false;
    return 1u;
}

static const uint8_t JSON_SAFE_ASCII[256] = {
    0,0,0,0,0,0,0,0, 0,0,0,0,0,0,0,0, /* 0x00..0x0F */
    0,0,0,0,0,0,0,0, 0,0,0,0,0,0,0,0, /* 0x10..0x1F */
    1,1,0,1,1,1,1,1, 1,1,1,1,1,1,1,1, /* 0x20..0x2F ('"' = 0x22) */
    1,1,1,1,1,1,1,1, 1,1,1,1,1,1,1,1, /* 0x30..0x3F */
    1,1,1,1,1,1,1,1, 1,1,1,1,1,1,1,1, /* 0x40..0x4F */
    1,1,1,1,1,1,1,1, 1,1,1,1,0,1,1,1, /* 0x50..0x5F ('\\' = 0x5C) */
    1,1,1,1,1,1,1,1, 1,1,1,1,1,1,1,1, /* 0x60..0x6F */
    1,1,1,1,1,1,1,1, 1,1,1,1,1,1,1,1  /* 0x70..0x7F; 0x80..0xFF = 0 */
};

static void json_write_escaped_bytes(FILE *fp, const uint8_t *buf, size_t len) {
    static const uint8_t UFFFD_UTF8[3] = {0xefu, 0xbfu, 0xbdu};
    fputc('"', fp);
    size_t i = 0u;
    while (i < len) {
        size_t run_start = i;
        while (i < len && JSON_SAFE_ASCII[buf[i]]) {
            i++;
        }
        if (i > run_start) {
            (void)fwrite(buf + run_start, 1u, i - run_start, fp);
        }
        if (i >= len) {
            break;
        }
        uint8_t c = buf[i];
        if (c < 0x80u) {
            switch (c) {
                case '"':  fputs("\\\"", fp); break;
                case '\\': fputs("\\\\", fp); break;
                case '\b': fputs("\\b", fp);  break;
                case '\f': fputs("\\f", fp);  break;
                case '\n': fputs("\\n", fp);  break;
                case '\r': fputs("\\r", fp);  break;
                case '\t': fputs("\\t", fp);  break;
                default:   fprintf(fp, "\\u%04x", (unsigned int)c); break;
            }
            i++;
        } else {
            bool valid = false;
            size_t step = utf8_step_len(buf, len, i, &valid);
            if (valid) {
                (void)fwrite(buf + i, 1u, step, fp);
            } else {
                (void)fwrite(UFFFD_UTF8, 1u, 3u, fp);
            }
            i += step;
        }
    }
    fputc('"', fp);
}

static void json_write_escaped(FILE *fp, const char *s) {
    json_write_escaped_bytes(fp, (const uint8_t *)s, strlen(s));
}

/* =========================================================================
 * FIPS 180-4 SHA-256 (streaming, constant-memory)
 * ========================================================================= */

#define SHA256_MAX_BYTES (UINT64_MAX / 8ULL)

typedef struct {
    uint32_t state[8];
    uint64_t total_bytes;
    uint8_t buffer[64];
    size_t buflen;
    bool overflow;
} sha256_ctx;

static const uint32_t SHA256_K[64] = {
    0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u,
    0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
    0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u,
    0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
    0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu,
    0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
    0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u,
    0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
    0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u,
    0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
    0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u,
    0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
    0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u,
    0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
    0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u,
    0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u
};

static inline uint32_t rotr32(uint32_t x, unsigned int n) {
    return (x >> n) | (x << (32u - n));
}

static void sha256_init(sha256_ctx *ctx) {
    ctx->state[0] = 0x6a09e667u;
    ctx->state[1] = 0xbb67ae85u;
    ctx->state[2] = 0x3c6ef372u;
    ctx->state[3] = 0xa54ff53au;
    ctx->state[4] = 0x510e527fu;
    ctx->state[5] = 0x9b05688cu;
    ctx->state[6] = 0x1f83d9abu;
    ctx->state[7] = 0x5be0cd19u;
    ctx->total_bytes = 0u;
    ctx->buflen = 0u;
    ctx->overflow = false;
}

#define SHA256_ROUND(a, b, c, d, e, f, g, h, idx) do { \
    uint32_t s1_  = rotr32((e), 6u) ^ rotr32((e), 11u) ^ rotr32((e), 25u); \
    uint32_t ch_  = ((e) & (f)) ^ ((~(e)) & (g)); \
    uint32_t t1_  = (h) + s1_ + ch_ + SHA256_K[(idx)] + w[(idx)]; \
    uint32_t s0_  = rotr32((a), 2u) ^ rotr32((a), 13u) ^ rotr32((a), 22u); \
    uint32_t maj_ = ((a) & (b)) ^ ((a) & (c)) ^ ((b) & (c)); \
    (d) += t1_; \
    (h) = t1_ + s0_ + maj_; \
} while (0)

static void sha256_transform(sha256_ctx *ctx, const uint8_t block[64]) {
    uint32_t w[64];
    for (size_t i = 0u; i < 16u; i++) {
        size_t j = i * 4u;
        w[i] = ((uint32_t)block[j] << 24) |
               ((uint32_t)block[j + 1u] << 16) |
               ((uint32_t)block[j + 2u] << 8) |
               ((uint32_t)block[j + 3u]);
    }
    for (size_t i = 16u; i < 64u; i++) {
        uint32_t w15 = w[i - 15u];
        uint32_t w2  = w[i - 2u];
        uint32_t s0  = rotr32(w15, 7u) ^ rotr32(w15, 18u) ^ (w15 >> 3);
        uint32_t s1  = rotr32(w2, 17u) ^ rotr32(w2, 19u) ^ (w2 >> 10);
        w[i] = w[i - 16u] + s0 + w[i - 7u] + s1;
    }

    uint32_t a = ctx->state[0];
    uint32_t b = ctx->state[1];
    uint32_t c = ctx->state[2];
    uint32_t d = ctx->state[3];
    uint32_t e = ctx->state[4];
    uint32_t f = ctx->state[5];
    uint32_t g = ctx->state[6];
    uint32_t h = ctx->state[7];

    for (size_t i = 0u; i < 64u; i += 8u) {
        SHA256_ROUND(a, b, c, d, e, f, g, h, i + 0u);
        SHA256_ROUND(h, a, b, c, d, e, f, g, i + 1u);
        SHA256_ROUND(g, h, a, b, c, d, e, f, i + 2u);
        SHA256_ROUND(f, g, h, a, b, c, d, e, i + 3u);
        SHA256_ROUND(e, f, g, h, a, b, c, d, i + 4u);
        SHA256_ROUND(d, e, f, g, h, a, b, c, i + 5u);
        SHA256_ROUND(c, d, e, f, g, h, a, b, i + 6u);
        SHA256_ROUND(b, c, d, e, f, g, h, a, i + 7u);
    }

    ctx->state[0] += a;
    ctx->state[1] += b;
    ctx->state[2] += c;
    ctx->state[3] += d;
    ctx->state[4] += e;
    ctx->state[5] += f;
    ctx->state[6] += g;
    ctx->state[7] += h;
}

#undef SHA256_ROUND

static void sha256_update(sha256_ctx *ctx, const uint8_t *data, size_t len) {
    if (len == 0u) {
        return;
    }
    if ((uint64_t)len > SHA256_MAX_BYTES - ctx->total_bytes) {
        ctx->overflow = true;
        return;
    }
    ctx->total_bytes += (uint64_t)len;
    size_t offset = 0u;

    if (ctx->buflen > 0u) {
        size_t need = 64u - ctx->buflen;
        if (len < need) {
            memcpy(ctx->buffer + ctx->buflen, data, len);
            ctx->buflen += len;
            return;
        }
        memcpy(ctx->buffer + ctx->buflen, data, need);
        sha256_transform(ctx, ctx->buffer);
        ctx->buflen = 0u;
        offset = need;
    }

    while (len - offset >= 64u) {
        sha256_transform(ctx, data + offset);
        offset += 64u;
    }

    if (offset < len) {
        ctx->buflen = len - offset;
        memcpy(ctx->buffer, data + offset, ctx->buflen);
    }
}

static bool sha256_final(sha256_ctx *ctx, uint8_t digest[32]) {
    if (ctx->overflow) {
        return false;
    }
    uint64_t bit_len = ctx->total_bytes * 8ULL;

    ctx->buffer[ctx->buflen++] = 0x80u;
    if (ctx->buflen > 56u) {
        if (ctx->buflen < 64u) {
            memset(ctx->buffer + ctx->buflen, 0, 64u - ctx->buflen);
        }
        sha256_transform(ctx, ctx->buffer);
        ctx->buflen = 0u;
    }
    if (ctx->buflen < 56u) {
        memset(ctx->buffer + ctx->buflen, 0, 56u - ctx->buflen);
    }

    for (unsigned int i = 0u; i < 8u; i++) {
        ctx->buffer[56u + i] = (uint8_t)((bit_len >> (56u - i * 8u)) & 0xffu);
    }
    sha256_transform(ctx, ctx->buffer);

    for (size_t i = 0u; i < 8u; i++) {
        digest[i * 4u]      = (uint8_t)((ctx->state[i] >> 24) & 0xffu);
        digest[i * 4u + 1u] = (uint8_t)((ctx->state[i] >> 16) & 0xffu);
        digest[i * 4u + 2u] = (uint8_t)((ctx->state[i] >> 8) & 0xffu);
        digest[i * 4u + 3u] = (uint8_t)(ctx->state[i] & 0xffu);
    }
    return true;
}

static void digest_to_hex(const uint8_t digest[32], char hex[65]) {
    static const char HEX[] = "0123456789abcdef";
    for (size_t i = 0u; i < 32u; i++) {
        hex[i * 2u]      = HEX[(digest[i] >> 4) & 0x0fu];
        hex[i * 2u + 1u] = HEX[digest[i] & 0x0fu];
    }
    hex[64] = '\0';
}

static bool sha256_file_stream(const char *path, uint8_t digest[32], uint8_t *chunk_buf) {
    FILE *fp = (strcmp(path, "-") == 0) ? stdin : fopen(path, "rb");
    if (fp == NULL) {
        fprintf(stderr, "smort-accel: cannot open '%s'\n", path);
        return false;
    }
    if (fp != stdin) {
        (void)setvbuf(fp, NULL, _IONBF, 0u);
    }

    sha256_ctx ctx;
    sha256_init(&ctx);
    for (;;) {
        size_t n = fread(chunk_buf, 1u, SMORT_CHUNK_SIZE, fp);
        if (n > 0u) {
            sha256_update(&ctx, chunk_buf, n);
            if (ctx.overflow) {
                fprintf(stderr, "smort-accel: input exceeds SHA-256 2^64-bit limit on '%s'\n", path);
                if (fp != stdin) {
                    fclose(fp);
                }
                return false;
            }
        }
        if (n < SMORT_CHUNK_SIZE) {
            if (ferror(fp)) {
                fprintf(stderr, "smort-accel: read error on '%s'\n", path);
                if (fp != stdin) {
                    fclose(fp);
                }
                return false;
            }
            break;
        }
    }

    if (fp != stdin) {
        fclose(fp);
    }
    return sha256_final(&ctx, digest);
}

/* =========================================================================
 * Comment Stripping (exact \n line count preservation)
 * ========================================================================= */

typedef struct {
    bool slash_line;
    bool slash_block;
    bool nested_block;
    bool hash_line;
    bool php_attrs;
    bool sql_dash;
    bool sql_quotes;
    bool py_triple;
    bool backtick_raw;
    bool backtick_tpl;
    bool js_regex;
    bool rs_syntax;
    bool cpp_digits;
    bool cpp_raw;
    bool sh_quotes;
    bool rb_pod;
    bool c_strings;
} lang_rules;

static void normalize_ext(const char *input, bool is_file_path, char out[24]) {
    const char *base = input;
    for (const char *p = input; *p != '\0'; p++) {
        if (*p == '/' || *p == '\\') {
            base = p + 1;
        }
    }
    const char *dot = strrchr(base, '.');
    const char *src = NULL;
    if (is_file_path) {
        /* Match Python Path(p).suffix: extensionless files and dotfiles (.py) have no suffix. */
        if (dot == NULL || dot == base) {
            out[0] = '\0';
            return;
        }
        src = dot;
    } else {
        src = (dot != NULL) ? dot : base;
    }

    size_t idx = 0u;
    if (src[0] != '.' && src[0] != '\0') {
        out[idx++] = '.';
    }
    for (size_t i = 0u; src[i] != '\0' && idx < 23u; i++) {
        out[idx++] = (char)ascii_tolower((unsigned char)src[i]);
    }
    out[idx] = '\0';
}

static lang_rules classify_ext(const char *ext_or_path, bool is_file_path) {
    char ext[24];
    normalize_ext(ext_or_path, is_file_path, ext);

    lang_rules r;
    memset(&r, 0, sizeof(r));

    if (strcmp(ext, ".c") == 0 || strcmp(ext, ".h") == 0) {
        r.slash_line = true;
        r.slash_block = true;
        r.c_strings = true;
        r.cpp_digits = true; /* ISO C23 & C++14 digit separators (1'000) */
    } else if (strcmp(ext, ".java") == 0 || strcmp(ext, ".cs") == 0 ||
               strcmp(ext, ".zig") == 0) {
        r.slash_line = true;
        r.slash_block = true;
        r.c_strings = true;
    } else if (strcmp(ext, ".cc") == 0 || strcmp(ext, ".cpp") == 0 ||
               strcmp(ext, ".hpp") == 0 || strcmp(ext, ".cxx") == 0 ||
               strcmp(ext, ".hxx") == 0) {
        r.slash_line = true;
        r.slash_block = true;
        r.c_strings = true;
        r.cpp_digits = true;
        r.cpp_raw = true;
    } else if (strcmp(ext, ".rs") == 0 || strcmp(ext, ".blood") == 0) {
        r.slash_line = true;
        r.slash_block = true;
        r.nested_block = true;
        r.c_strings = true;
        r.rs_syntax = true;
    } else if (strcmp(ext, ".swift") == 0 || strcmp(ext, ".kt") == 0) {
        r.slash_line = true;
        r.slash_block = true;
        r.nested_block = true;
        r.c_strings = true;
    } else if (strcmp(ext, ".go") == 0) {
        r.slash_line = true;
        r.slash_block = true;
        r.c_strings = true;
        r.backtick_raw = true;
    } else if (strcmp(ext, ".js") == 0 || strcmp(ext, ".ts") == 0 ||
               strcmp(ext, ".tsx") == 0 || strcmp(ext, ".jsx") == 0 ||
               strcmp(ext, ".mjs") == 0 || strcmp(ext, ".cjs") == 0 ||
               strcmp(ext, ".mts") == 0 || strcmp(ext, ".cts") == 0) {
        r.slash_line = true;
        r.slash_block = true;
        r.c_strings = true;
        r.backtick_tpl = true;
        r.js_regex = true;
    } else if (strcmp(ext, ".php") == 0) {
        r.slash_line = true;
        r.slash_block = true;
        r.hash_line = true;
        r.php_attrs = true;
        r.c_strings = true;
    } else if (strcmp(ext, ".py") == 0) {
        r.hash_line = true;
        r.c_strings = true;
        r.py_triple = true;
    } else if (strcmp(ext, ".sh") == 0) {
        r.hash_line = true;
        r.c_strings = true;
        r.sh_quotes = true;
    } else if (strcmp(ext, ".rb") == 0) {
        r.hash_line = true;
        r.rb_pod = true;
        r.c_strings = true;
    } else if (strcmp(ext, ".tf") == 0 || strcmp(ext, ".hcl") == 0) {
        r.hash_line = true;
        r.slash_line = true;
        r.slash_block = true;
        r.c_strings = true;
    } else if (strcmp(ext, ".sql") == 0) {
        r.sql_dash = true;
        r.slash_block = true;
        r.sql_quotes = true;
    }
    return r;
}

static bool is_cpp_digit_separator(const uint8_t *src, size_t len, size_t i) {
    /* True iff '\'' at index i separates digits inside a numeric literal (e.g. 1'000, 0xFF'FF),
     * NOT a char literal prefix such as L'x', u'x', U'x', or u8'x'. */
    if (i == 0u || i + 1u >= len) {
        return false;
    }
    if (!ascii_is_alnum(src[i - 1u]) || !ascii_is_alnum(src[i + 1u])) {
        return false;
    }
    size_t p = i;
    while (p > 0u && (ascii_is_alnum_or_us(src[p - 1u]) || src[p - 1u] == '\'')) {
        p--;
    }
    return p < i && ascii_is_digit(src[p]);
}

static bool is_rust_char_literal_start(const uint8_t *src, size_t len, size_t i) {
    /* Distinguish valid Rust/Blood char literals ('x', '\n', '\x7f', '\u{...}')
     * from lifetimes ('a, 'static) and malformed/unclosed escapes. */
    if (len - i <= 1u) {
        return false;
    }
    uint8_t next = src[i + 1u];
    if (next == '\\') {
        if (len - i <= 3u) {
            return false;
        }
        uint8_t esc = src[i + 2u];
        if (esc == '\n' || esc == '\r') {
            return false;
        }
        if (esc == 'x') {
            return len - i > 5u &&
                   ascii_is_hex(src[i + 3u]) &&
                   ascii_is_hex(src[i + 4u]) &&
                   src[i + 5u] == '\'';
        }
        if (esc == 'u' && src[i + 3u] == '{') {
            size_t p = i + 4u;
            size_t digits = 0u;
            while (p < len && (ascii_is_hex(src[p]) || src[p] == '_')) {
                if (ascii_is_hex(src[p])) {
                    digits++;
                }
                p++;
            }
            return digits > 0u && p + 1u < len && src[p] == '}' && src[p + 1u] == '\'';
        }
        return src[i + 3u] == '\'';
    }
    if (next == '\n' || next == '\r' || next == '\'') {
        return false;
    }
    /* Single ASCII char followed by closing quote: 'c' */
    if ((next & 0x80u) == 0u) {
        return (len - i > 2u && src[i + 2u] == '\'');
    }
    /* Single valid UTF-8 scalar (2..4 bytes) followed by closing quote */
    size_t width = 0u;
    if (next >= 0xc2u && next <= 0xdfu) {
        width = 2u;
    } else if (next >= 0xe0u && next <= 0xefu) {
        width = 3u;
    } else if (next >= 0xf0u && next <= 0xf4u) {
        width = 4u;
    } else {
        return false;
    }
    if (len - i <= 1u + width || src[i + 1u + width] != '\'') {
        return false;
    }
    for (size_t k = 1u; k < width; k++) {
        if ((src[i + 1u + k] & 0xc0u) != 0x80u) {
            return false;
        }
    }
    return true;
}

static bool match_rust_raw_string(const uint8_t *src, size_t len, size_t i,
                                  size_t *prefix_len, size_t *hash_count) {
    if (i > 0u && ascii_is_alnum_or_us(src[i - 1u])) {
        return false;
    }
    size_t p = i;
    if (p < len && (src[p] == 'b' || src[p] == 'c')) {
        p++;
    }
    if (p >= len || src[p] != 'r') {
        return false;
    }
    p++;
    size_t hashes = 0u;
    while (p < len && src[p] == '#') {
        hashes++;
        p++;
    }
    if (p >= len || src[p] != '"') {
        return false;
    }
    *prefix_len = (p + 1u) - i;
    *hash_count = hashes;
    return true;
}

static bool match_cpp_raw_string(const uint8_t *src, size_t len, size_t i,
                                 size_t *prefix_len, const uint8_t **delim, size_t *delim_len) {
    if (i > 0u && ascii_is_alnum_or_us(src[i - 1u])) {
        return false;
    }
    size_t p = i;
    if (p < len && src[p] == 'u') {
        p++;
        if (p < len && src[p] == '8') {
            p++;
        }
    } else if (p < len && (src[p] == 'U' || src[p] == 'L')) {
        p++;
    }
    if (p >= len || len - p < 3u || src[p] != 'R' || src[p + 1u] != '"') {
        return false;
    }
    p += 2u;
    size_t d_start = p;
    while (p < len && (p - d_start) <= 16u &&
           src[p] > (uint8_t)' ' && src[p] != '(' && src[p] != ')' && src[p] != '\\') {
        p++;
    }
    if (p >= len || src[p] != '(' || (p - d_start) > 16u) {
        return false;
    }
    *delim = src + d_start;
    *delim_len = p - d_start;
    *prefix_len = (p + 1u) - i;
    return true;
}

static bool is_js_regex_allowed(const uint8_t *out, size_t o) {
    size_t j = o;
    while (j > 0u) {
        uint8_t c = out[j - 1u];
        if (c == ' ' || c == '\t' || c == '\r' || c == '\n') {
            j--;
        } else {
            break;
        }
    }
    if (j == 0u) {
        return true;
    }
    uint8_t prev = out[j - 1u];
    if (prev == '+' || prev == '-') {
        if (j >= 2u && out[j - 2u] == prev) {
            return false;
        }
        return true;
    }
    switch (prev) {
        case '=': case '(': case ',': case '[': case '!':
        case '&': case '|': case '?': case ':': case ';':
        case '{': case '~': case '*': case '%': case '^':
            return true;
        default:
            break;
    }
    if (!ascii_is_alnum_or_us(prev)) {
        return false;
    }
    size_t end = j;
    while (j > 0u && ascii_is_alnum_or_us(out[j - 1u])) {
        j--;
    }
    size_t wlen = end - j;
    const uint8_t *word = out + j;
    static const struct { const char *kw; size_t len; } KWS[] = {
        {"return", 6u}, {"case", 4u}, {"throw", 5u}, {"typeof", 6u},
        {"in", 2u}, {"of", 2u}, {"delete", 6u}, {"void", 4u},
        {"yield", 5u}, {"await", 5u}, {"else", 4u},
        {"default", 7u}, {"do", 2u}, {"extends", 7u}, {"new", 3u}
    };
    for (size_t k = 0u; k < sizeof(KWS) / sizeof(KWS[0]); k++) {
        if (wlen == KWS[k].len && memcmp(word, KWS[k].kw, wlen) == 0) {
            return true;
        }
    }
    return false;
}

static bool is_sh_comment_start(const uint8_t *src, size_t i) {
    if (i == 0u) {
        return true;
    }
    uint8_t prev = src[i - 1u];
    return prev == ' ' || prev == '\t' || prev == '\n' || prev == '\r' ||
           prev == ';' || prev == '&' || prev == '|' ||
           prev == '(' || prev == ')' || prev == '`';
}

static bool match_rb_pod_word(const uint8_t *src, size_t len, size_t i,
                              const char *word, size_t wlen) {
    if (i > 0u && src[i - 1u] != '\n') {
        return false;
    }
    if (len - i < wlen || memcmp(src + i, word, wlen) != 0) {
        return false;
    }
    if (i + wlen == len) {
        return true;
    }
    uint8_t after = src[i + wlen];
    return after == ' ' || after == '\t' || after == '\r' || after == '\n';
}

static size_t strip_comments_buf(const uint8_t *src, size_t len, const lang_rules *r,
                                 uint8_t *out, uint64_t *out_newlines) {
    size_t o = 0u;
    size_t i = 0u;
    uint64_t nl = 0u;

    size_t block_depth = 0u;
    bool in_rb_pod = false;
    uint8_t str_delim = 0u;       /* '"', '\'', '`' */
    bool str_triple = false;      /* Python """ or ''' */
    bool str_raw_rs = false;      /* Rust r#"..."# */
    size_t rs_hashes = 0u;
    bool str_raw_cpp = false;     /* C++ R"delim(...)delim" */
    const uint8_t *cpp_delim = NULL;
    size_t cpp_delim_len = 0u;
    size_t tpl_braces[64];
    size_t tpl_depth = 0u;

    /* Fast-stop byte table for normal code state (skips ~90% of bytes in one tight loop). */
    uint8_t fast_stop[256] = {0};
    bool has_rules = r->slash_line || r->slash_block || r->hash_line || r->sql_dash ||
                     r->sh_quotes || r->rs_syntax || r->cpp_raw || r->py_triple ||
                     r->sql_quotes || r->c_strings || r->backtick_raw || r->backtick_tpl ||
                     r->js_regex || r->rb_pod;
    if (!has_rules) {
        if (len > 0u) {
            memcpy(out, src, len);
        }
        if (out_newlines != NULL) {
            uint64_t count = 0u;
            const uint8_t *p = src;
            const uint8_t *end = src + len;
            while (p < end) {
                const uint8_t *hit = (const uint8_t *)memchr(p, '\n', (size_t)(end - p));
                if (hit == NULL) {
                    break;
                }
                count++;
                p = hit + 1u;
            }
            *out_newlines = count;
        }
        return len;
    }
    if (out_newlines != NULL) {
        fast_stop[(uint8_t)'\n'] = 1u;
    }
    if (r->slash_line || r->slash_block || r->js_regex) {
        fast_stop[(uint8_t)'/'] = 1u;
    }
    if (r->hash_line) {
        fast_stop[(uint8_t)'#'] = 1u;
    }
    if (r->sql_dash) {
        fast_stop[(uint8_t)'-'] = 1u;
    }
    if (r->sh_quotes) {
        fast_stop[(uint8_t)'\\'] = 1u;
    }
    if (r->rs_syntax) {
        fast_stop[(uint8_t)'r'] = 1u;
        fast_stop[(uint8_t)'b'] = 1u;
        fast_stop[(uint8_t)'c'] = 1u;
    }
    if (r->cpp_raw) {
        fast_stop[(uint8_t)'R'] = 1u;
        fast_stop[(uint8_t)'u'] = 1u;
        fast_stop[(uint8_t)'U'] = 1u;
        fast_stop[(uint8_t)'L'] = 1u;
    }
    if (r->py_triple || r->sql_quotes || r->c_strings) {
        fast_stop[(uint8_t)'"'] = 1u;
        fast_stop[(uint8_t)'\''] = 1u;
    }
    if (r->backtick_raw || r->backtick_tpl || r->sql_quotes) {
        fast_stop[(uint8_t)'`'] = 1u;
    }
    if (r->backtick_tpl) {
        fast_stop[(uint8_t)'{'] = 1u;
        fast_stop[(uint8_t)'}'] = 1u;
    }
    if (r->rb_pod) {
        fast_stop[(uint8_t)'='] = 1u;
    }

    while (i < len) {
        /* 1. Inside block comment */
        if (block_depth > 0u) {
            while (i < len && block_depth > 0u) {
                uint8_t c = src[i];
                if (c == '*' && i + 1u < len && src[i + 1u] == '/') {
                    block_depth--;
                    if (block_depth == 0u) {
                        out[o++] = ' ';
                    }
                    i += 2u;
                } else if (r->nested_block && c == '/' && i + 1u < len && src[i + 1u] == '*') {
                    block_depth++;
                    i += 2u;
                } else {
                    if (c == '\n') {
                        out[o++] = '\n';
                        nl++;
                    }
                    i++;
                }
            }
            continue;
        }

        /* 1b. Inside Ruby =begin ... =end block comment */
        if (in_rb_pod) {
            while (i < len && in_rb_pod) {
                if (match_rb_pod_word(src, len, i, "=end", 4u)) {
                    const uint8_t *nl_ptr = (const uint8_t *)memchr(src + i, '\n', len - i);
                    if (nl_ptr == NULL) {
                        i = len;
                    } else {
                        i = (size_t)(nl_ptr - src);
                    }
                    in_rb_pod = false;
                    break;
                }
                const uint8_t *nl_ptr = (const uint8_t *)memchr(src + i, '\n', len - i);
                if (nl_ptr == NULL) {
                    i = len;
                } else {
                    out[o++] = '\n';
                    nl++;
                    i = (size_t)(nl_ptr - src) + 1u;
                }
            }
            continue;
        }

        /* 2. Inside Rust raw string r#"..."# */
        if (str_raw_rs) {
            uint8_t ch = src[i];
            if (ch == '"') {
                size_t k = 0u;
                while (k < rs_hashes && (i + 1u + k) < len && src[i + 1u + k] == '#') {
                    k++;
                }
                if (k == rs_hashes) {
                    out[o++] = '"';
                    for (size_t h = 0u; h < rs_hashes; h++) {
                        out[o++] = '#';
                    }
                    i += 1u + rs_hashes;
                    str_raw_rs = false;
                    continue;
                }
            }
            out[o++] = ch;
            if (ch == '\n') {
                nl++;
            }
            i++;
            continue;
        }

        /* 2b. Inside C++ raw string R"delim(...)delim" */
        if (str_raw_cpp) {
            uint8_t ch = src[i];
            if (ch == ')' && len - i >= 2u + cpp_delim_len &&
                (cpp_delim_len == 0u || memcmp(src + i + 1u, cpp_delim, cpp_delim_len) == 0) &&
                src[i + 1u + cpp_delim_len] == '"') {
                size_t close_len = 2u + cpp_delim_len;
                memcpy(out + o, src + i, close_len);
                o += close_len;
                i += close_len;
                str_raw_cpp = false;
                continue;
            }
            out[o++] = ch;
            if (ch == '\n') {
                nl++;
            }
            i++;
            continue;
        }

        /* 3. Inside Python triple-quoted string */
        if (str_triple) {
            uint8_t ch = src[i];
            uint8_t nxt = (i + 1u < len) ? src[i + 1u] : 0u;
            if (ch == '\\' && i + 1u < len) {
                out[o++] = ch;
                out[o++] = nxt;
                if (nxt == '\n') {
                    nl++;
                }
                i += 2u;
                continue;
            }
            if (ch == str_delim && i + 2u < len &&
                src[i + 1u] == str_delim && src[i + 2u] == str_delim) {
                out[o++] = str_delim;
                out[o++] = str_delim;
                out[o++] = str_delim;
                str_triple = false;
                str_delim = 0u;
                i += 3u;
                continue;
            }
            out[o++] = ch;
            if (ch == '\n') {
                nl++;
            }
            i++;
            continue;
        }

        /* 4. Inside single/double/backtick string */
        if (str_delim != 0u) {
            if (r->sql_quotes && (str_delim == '\'' || str_delim == '"' || str_delim == '`')) {
                while (i < len) {
                    uint8_t c = src[i];
                    if (c == str_delim) {
                        if (i + 1u < len && src[i + 1u] == str_delim) {
                            out[o++] = c;
                            out[o++] = c;
                            i += 2u;
                            continue;
                        }
                        out[o++] = c;
                        str_delim = 0u;
                        i++;
                        break;
                    }
                    out[o++] = c;
                    if (c == '\n') {
                        nl++;
                    }
                    i++;
                }
                continue;
            }
            if (r->backtick_raw && str_delim == '`') {
                while (i < len) {
                    uint8_t c = src[i++];
                    out[o++] = c;
                    if (c == '\n') {
                        nl++;
                    } else if (c == '`') {
                        str_delim = 0u;
                        break;
                    }
                }
                continue;
            }
            if (r->backtick_tpl && str_delim == '`') {
                uint8_t ch = src[i];
                uint8_t nxt = (i + 1u < len) ? src[i + 1u] : 0u;
                if (ch == '\\' && i + 1u < len) {
                    out[o++] = ch;
                    out[o++] = nxt;
                    if (nxt == '\n') {
                        nl++;
                    }
                    i += 2u;
                    continue;
                }
                if (ch == '$' && nxt == '{' && tpl_depth < 64u) {
                    out[o++] = '$';
                    out[o++] = '{';
                    tpl_braces[tpl_depth++] = 1u;
                    str_delim = 0u;
                    i += 2u;
                    continue;
                }
                out[o++] = ch;
                if (ch == '\n') {
                    nl++;
                } else if (ch == '`') {
                    str_delim = 0u;
                }
                i++;
                continue;
            }
            if (r->sh_quotes && str_delim == '\'') {
                /* POSIX shell single-quoted strings have no backslash escaping and may span lines. */
                while (i < len) {
                    uint8_t c = src[i++];
                    out[o++] = c;
                    if (c == '\n') {
                        nl++;
                    } else if (c == '\'') {
                        str_delim = 0u;
                        break;
                    }
                }
                continue;
            }
            /* Standard backslash-escaped string literal */
            while (i < len) {
                uint8_t c = src[i];
                if (c == '\\' && i + 1u < len) {
                    uint8_t n2 = src[i + 1u];
                    out[o++] = c;
                    out[o++] = n2;
                    if (n2 == '\n') {
                        nl++;
                    }
                    i += 2u;
                    continue;
                }
                out[o++] = c;
                i++;
                if (c == '\n') {
                    nl++;
                    if (!r->sh_quotes && !(r->rs_syntax && str_delim == '"')) {
                        str_delim = 0u;
                        break;
                    }
                } else if (c == str_delim) {
                    str_delim = 0u;
                    break;
                }
            }
            continue;
        }

        /* Fast bulk copy of non-transition bytes in normal code state */
        while (i < len && !fast_stop[src[i]]) {
            out[o++] = src[i++];
        }
        if (i >= len) {
            break;
        }

        uint8_t ch = src[i];
        uint8_t nxt = (i + 1u < len) ? src[i + 1u] : 0u;

        /* 5. Normal code state: JS template expression brace tracking */
        if (tpl_depth > 0u) {
            if (ch == '{') {
                tpl_braces[tpl_depth - 1u]++;
                out[o++] = ch;
                i++;
                continue;
            }
            if (ch == '}') {
                tpl_braces[tpl_depth - 1u]--;
                out[o++] = ch;
                i++;
                if (tpl_braces[tpl_depth - 1u] == 0u) {
                    tpl_depth--;
                    str_delim = '`';
                }
                continue;
            }
        }

        /* 6. Line & block comments (SIMD memchr skip for line comments) */
        if (r->slash_line && ch == '/' && nxt == '/') {
            i += 2u;
            const uint8_t *nl_ptr = (const uint8_t *)memchr(src + i, '\n', len - i);
            if (nl_ptr == NULL) {
                i = len;
            } else {
                size_t nl_pos = (size_t)(nl_ptr - src);
                if (nl_pos > i && src[nl_pos - 1u] == '\r') {
                    out[o++] = '\r';
                }
                i = nl_pos;
            }
            continue;
        }
        if (r->slash_block && ch == '/' && nxt == '*') {
            block_depth = 1u;
            i += 2u;
            continue;
        }
        if (r->js_regex && ch == '/' && is_js_regex_allowed(out, o)) {
            size_t j = i + 1u;
            bool in_cc = false;
            bool closed = false;
            while (j < len && src[j] != '\n') {
                uint8_t rc = src[j];
                if (rc == '\\' && j + 1u < len && src[j + 1u] != '\n') {
                    j += 2u;
                    continue;
                }
                if (rc == '[') {
                    in_cc = true;
                } else if (rc == ']') {
                    in_cc = false;
                } else if (rc == '/' && !in_cc) {
                    closed = true;
                    j++;
                    while (j < len && ascii_is_alpha(src[j])) {
                        j++;
                    }
                    break;
                }
                j++;
            }
            if (closed) {
                size_t rlen = j - i;
                memcpy(out + o, src + i, rlen);
                o += rlen;
                i = j;
                continue;
            }
        }
        if (r->hash_line && ch == '#' &&
            !(r->php_attrs && nxt == '[') &&
            (!r->sh_quotes || is_sh_comment_start(src, i))) {
            i++;
            const uint8_t *nl_ptr = (const uint8_t *)memchr(src + i, '\n', len - i);
            if (nl_ptr == NULL) {
                i = len;
            } else {
                size_t nl_pos = (size_t)(nl_ptr - src);
                if (nl_pos > i && src[nl_pos - 1u] == '\r') {
                    out[o++] = '\r';
                }
                i = nl_pos;
            }
            continue;
        }
        if (r->sql_dash && ch == '-' && nxt == '-') {
            i += 2u;
            const uint8_t *nl_ptr = (const uint8_t *)memchr(src + i, '\n', len - i);
            if (nl_ptr == NULL) {
                i = len;
            } else {
                size_t nl_pos = (size_t)(nl_ptr - src);
                if (nl_pos > i && src[nl_pos - 1u] == '\r') {
                    out[o++] = '\r';
                }
                i = nl_pos;
            }
            continue;
        }
        if (r->rb_pod && ch == '=' && match_rb_pod_word(src, len, i, "=begin", 6u)) {
            in_rb_pod = true;
            const uint8_t *nl_ptr = (const uint8_t *)memchr(src + i, '\n', len - i);
            if (nl_ptr == NULL) {
                i = len;
            } else {
                out[o++] = '\n';
                nl++;
                i = (size_t)(nl_ptr - src) + 1u;
            }
            continue;
        }

        /* 7. Shell outside-quote backslash escape (e.g., echo \#literal) */
        if (r->sh_quotes && ch == '\\' && i + 1u < len) {
            out[o++] = ch;
            out[o++] = nxt;
            if (nxt == '\n') {
                nl++;
            }
            i += 2u;
            continue;
        }

        /* 8. String literal entries */
        if (r->rs_syntax && (ch == 'r' || ch == 'b' || ch == 'c') &&
            (nxt == '"' || nxt == '#' || nxt == 'r')) {
            size_t pref = 0u;
            size_t hashes = 0u;
            if (match_rust_raw_string(src, len, i, &pref, &hashes)) {
                memcpy(out + o, src + i, pref);
                o += pref;
                i += pref;
                str_raw_rs = true;
                rs_hashes = hashes;
                continue;
            }
        }
        if (r->cpp_raw && (ch == 'R' || ch == 'u' || ch == 'U' || ch == 'L') &&
            (nxt == '"' || nxt == 'R' || nxt == '8')) {
            size_t pref = 0u;
            const uint8_t *d_ptr = NULL;
            size_t d_len = 0u;
            if (match_cpp_raw_string(src, len, i, &pref, &d_ptr, &d_len)) {
                memcpy(out + o, src + i, pref);
                o += pref;
                i += pref;
                str_raw_cpp = true;
                cpp_delim = d_ptr;
                cpp_delim_len = d_len;
                continue;
            }
        }
        if (r->py_triple && (ch == '"' || ch == '\'') &&
            i + 2u < len && src[i + 1u] == ch && src[i + 2u] == ch) {
            out[o++] = ch;
            out[o++] = ch;
            out[o++] = ch;
            str_delim = ch;
            str_triple = true;
            i += 3u;
            continue;
        }
        if (r->sql_quotes && (ch == '\'' || ch == '"' || ch == '`')) {
            out[o++] = ch;
            str_delim = ch;
            i++;
            continue;
        }
        if ((r->backtick_raw || r->backtick_tpl) && ch == '`') {
            out[o++] = ch;
            str_delim = '`';
            i++;
            continue;
        }
        if (r->c_strings && ch == '"') {
            out[o++] = ch;
            str_delim = '"';
            i++;
            continue;
        }
        if (r->c_strings && ch == '\'') {
            bool enter_quote = true;
            if (r->cpp_digits && is_cpp_digit_separator(src, len, i)) {
                enter_quote = false;
            } else if (r->rs_syntax && !is_rust_char_literal_start(src, len, i)) {
                enter_quote = false;
            }
            out[o++] = ch;
            if (enter_quote) {
                str_delim = '\'';
            }
            i++;
            continue;
        }

        out[o++] = ch;
        if (ch == '\n') {
            nl++;
        }
        i++;
    }

    if (out_newlines != NULL) {
        *out_newlines = nl;
    }
    return o;
}

/* =========================================================================
 * Dual Comment+String Stripper for code-index (batch-strip --both)
 * Produces exact 1:1 Unicode code-point parity (clean, blank) matching
 * scripts/verify/code-index::strip_comments_both().
 * ========================================================================= */

typedef enum {
    CI_LANG_OTHER = 0,
    CI_LANG_JS,
    CI_LANG_RS,
    CI_LANG_SWIFT,
    CI_LANG_GO,
    CI_LANG_CPP,
    CI_LANG_JK,
    CI_LANG_CS,
    CI_LANG_ZIG,
    CI_LANG_PHP,
    CI_LANG_RB,
    CI_LANG_SH,
    CI_LANG_SQL,
    CI_LANG_HCL,
    CI_LANG_PY
} ci_lang_kind;

static ci_lang_kind classify_ci_lang(const char *path) {
    char ext[24];
    normalize_ext(path, true, ext);
    if (strcmp(ext, ".js") == 0 || strcmp(ext, ".jsx") == 0 ||
        strcmp(ext, ".mjs") == 0 || strcmp(ext, ".cjs") == 0 ||
        strcmp(ext, ".ts") == 0 || strcmp(ext, ".tsx") == 0 ||
        strcmp(ext, ".mts") == 0 || strcmp(ext, ".cts") == 0) {
        return CI_LANG_JS;
    }
    if (strcmp(ext, ".rs") == 0 || strcmp(ext, ".blood") == 0) {
        return CI_LANG_RS;
    }
    if (strcmp(ext, ".swift") == 0) {
        return CI_LANG_SWIFT;
    }
    if (strcmp(ext, ".go") == 0) {
        return CI_LANG_GO;
    }
    if (strcmp(ext, ".c") == 0 || strcmp(ext, ".h") == 0 ||
        strcmp(ext, ".cc") == 0 || strcmp(ext, ".cpp") == 0 ||
        strcmp(ext, ".cxx") == 0 || strcmp(ext, ".hpp") == 0 ||
        strcmp(ext, ".hxx") == 0) {
        return CI_LANG_CPP;
    }
    if (strcmp(ext, ".java") == 0 || strcmp(ext, ".kt") == 0) {
        return CI_LANG_JK;
    }
    if (strcmp(ext, ".cs") == 0) {
        return CI_LANG_CS;
    }
    if (strcmp(ext, ".zig") == 0) {
        return CI_LANG_ZIG;
    }
    if (strcmp(ext, ".php") == 0) {
        return CI_LANG_PHP;
    }
    if (strcmp(ext, ".rb") == 0) {
        return CI_LANG_RB;
    }
    if (strcmp(ext, ".sh") == 0) {
        return CI_LANG_SH;
    }
    if (strcmp(ext, ".sql") == 0) {
        return CI_LANG_SQL;
    }
    if (strcmp(ext, ".tf") == 0 || strcmp(ext, ".hcl") == 0) {
        return CI_LANG_HCL;
    }
    if (strcmp(ext, ".py") == 0) {
        return CI_LANG_PY;
    }
    return CI_LANG_OTHER;
}

static inline void emit_both_ch(uint8_t c, uint8_t *clean, size_t *oc,
                                uint8_t *blank, size_t *ob) {
    clean[(*oc)++] = c;
    blank[(*ob)++] = c;
}

static void emit_both_blank_nl(const uint8_t *src, size_t start, size_t end,
                               uint8_t *clean, size_t *oc,
                               uint8_t *blank, size_t *ob) {
    size_t p = start;
    while (p < end) {
        uint8_t c = src[p];
        if (c == '\n') {
            emit_both_ch('\n', clean, oc, blank, ob);
            p++;
        } else if (c < 0x80u) {
            emit_both_ch(' ', clean, oc, blank, ob);
            p++;
        } else {
            bool valid = false;
            size_t step = utf8_step_len(src, end, p, &valid);
            emit_both_ch(' ', clean, oc, blank, ob);
            p += step;
        }
    }
}

static size_t scan_quoted_dual(const uint8_t *src, size_t len, size_t i,
                               uint8_t q, bool allow_multiline, bool allow_escape,
                               uint8_t *clean, size_t *oc,
                               uint8_t *blank, size_t *ob) {
    emit_both_ch(q, clean, oc, blank, ob);
    i++;
    while (i < len) {
        uint8_t c = src[i];
        if (allow_escape && c == '\\') {
            clean[(*oc)++] = '\\';
            blank[(*ob)++] = ' ';
            i++;
            if (i < len) {
                uint8_t n2 = src[i];
                if (n2 == '\n') {
                    emit_both_ch('\n', clean, oc, blank, ob);
                    i++;
                } else if (n2 < 0x80u) {
                    clean[(*oc)++] = n2;
                    blank[(*ob)++] = ' ';
                    i++;
                } else {
                    bool valid = false;
                    size_t step = utf8_step_len(src, len, i, &valid);
                    memcpy(clean + *oc, src + i, step);
                    *oc += step;
                    blank[(*ob)++] = ' ';
                    i += step;
                }
            }
            continue;
        }
        if (c == q) {
            emit_both_ch(q, clean, oc, blank, ob);
            i++;
            break;
        }
        if (!allow_multiline && c == '\n') {
            break;
        }
        if (c == '\n') {
            emit_both_ch('\n', clean, oc, blank, ob);
            i++;
        } else if (c < 0x80u) {
            clean[(*oc)++] = c;
            blank[(*ob)++] = ' ';
            i++;
        } else {
            bool valid = false;
            size_t step = utf8_step_len(src, len, i, &valid);
            memcpy(clean + *oc, src + i, step);
            *oc += step;
            blank[(*ob)++] = ' ';
            i += step;
        }
    }
    return i;
}

static size_t scan_triple_blank_dual(const uint8_t *src, size_t len, size_t i,
                                     uint8_t q, bool allow_escape,
                                     uint8_t *clean, size_t *oc,
                                     uint8_t *blank, size_t *ob) {
    emit_both_ch(q, clean, oc, blank, ob);
    emit_both_ch(q, clean, oc, blank, ob);
    emit_both_ch(q, clean, oc, blank, ob);
    i += 3u;
    while (i < len) {
        uint8_t c = src[i];
        if (allow_escape && c == '\\') {
            emit_both_ch(' ', clean, oc, blank, ob);
            i++;
            if (i < len) {
                if (src[i] == '\n') {
                    emit_both_ch('\n', clean, oc, blank, ob);
                    i++;
                } else if (src[i] < 0x80u) {
                    emit_both_ch(' ', clean, oc, blank, ob);
                    i++;
                } else {
                    bool valid = false;
                    size_t step = utf8_step_len(src, len, i, &valid);
                    emit_both_ch(' ', clean, oc, blank, ob);
                    i += step;
                }
            }
            continue;
        }
        if (c == q && i + 2u < len && src[i + 1u] == q && src[i + 2u] == q) {
            emit_both_ch(q, clean, oc, blank, ob);
            emit_both_ch(q, clean, oc, blank, ob);
            emit_both_ch(q, clean, oc, blank, ob);
            i += 3u;
            break;
        }
        if (c == '\n') {
            emit_both_ch('\n', clean, oc, blank, ob);
            i++;
        } else if (c < 0x80u) {
            emit_both_ch(' ', clean, oc, blank, ob);
            i++;
        } else {
            bool valid = false;
            size_t step = utf8_step_len(src, len, i, &valid);
            emit_both_ch(' ', clean, oc, blank, ob);
            i += step;
        }
    }
    return i;
}

static size_t scan_doubled_quote_blank_dual(const uint8_t *src, size_t len, size_t i,
                                            uint8_t q, uint8_t *clean, size_t *oc,
                                            uint8_t *blank, size_t *ob) {
    emit_both_ch(q, clean, oc, blank, ob);
    while (i < len) {
        uint8_t c = src[i];
        if (c == q) {
            if (i + 1u < len && src[i + 1u] == q) {
                emit_both_ch(' ', clean, oc, blank, ob);
                emit_both_ch(' ', clean, oc, blank, ob);
                i += 2u;
                continue;
            }
            emit_both_ch(q, clean, oc, blank, ob);
            i++;
            break;
        }
        if (c == '\n') {
            emit_both_ch('\n', clean, oc, blank, ob);
            i++;
        } else if (c < 0x80u) {
            emit_both_ch(' ', clean, oc, blank, ob);
            i++;
        } else {
            bool valid = false;
            size_t step = utf8_step_len(src, len, i, &valid);
            emit_both_ch(' ', clean, oc, blank, ob);
            i += step;
        }
    }
    return i;
}

static size_t scan_block_comment_dual(const uint8_t *src, size_t len, size_t i,
                                      bool nested, uint8_t *clean, size_t *oc,
                                      uint8_t *blank, size_t *ob) {
    size_t depth = 1u;
    i += 2u;
    while (i < len && depth > 0u) {
        uint8_t c = src[i];
        if (c == '*' && i + 1u < len && src[i + 1u] == '/') {
            depth--;
            i += 2u;
        } else if (nested && c == '/' && i + 1u < len && src[i + 1u] == '*') {
            depth++;
            i += 2u;
        } else {
            if (c == '\n') {
                emit_both_ch('\n', clean, oc, blank, ob);
            }
            i++;
        }
    }
    if (depth == 0u) {
        emit_both_ch(' ', clean, oc, blank, ob);
    }
    return i;
}

static inline size_t skip_line_comment_ci(const uint8_t *src, size_t len, size_t i) {
    const uint8_t *nl_ptr = (const uint8_t *)memchr(src + i, '\n', len - i);
    return (nl_ptr == NULL) ? len : (size_t)(nl_ptr - src);
}

static inline bool is_sh_ci_comment_prev(uint8_t prev) {
    return prev == ' ' || prev == '\t' || prev == '\n' || prev == '\r' ||
           prev == '\v' || prev == '\f' || prev == ';' || prev == '|' ||
           prev == '&' || prev == '(' || prev == ')';
}

static void strip_comments_both_buf(const uint8_t *src, size_t len, ci_lang_kind lang,
                                    uint8_t *clean, size_t *out_clean_len,
                                    uint8_t *blank, size_t *out_blank_len) {
    size_t oc = 0u;
    size_t ob = 0u;
    size_t i = 0u;

    if (lang == CI_LANG_OTHER || len == 0u) {
        if (len > 0u) {
            memcpy(clean, src, len);
            memcpy(blank, src, len);
            oc = len;
            ob = len;
        }
        *out_clean_len = oc;
        *out_blank_len = ob;
        return;
    }

    bool in_tpl = false;
    size_t tpl_braces[64];
    size_t tpl_depth = 0u;

    uint8_t fast_stop[256] = {0};
    switch (lang) {
        case CI_LANG_JS:
            fast_stop['/'] = 1u; fast_stop['"'] = 1u; fast_stop['\''] = 1u;
            fast_stop['`'] = 1u; fast_stop['{'] = 1u; fast_stop['}'] = 1u;
            break;
        case CI_LANG_RS:
            fast_stop['/'] = 1u; fast_stop['"'] = 1u; fast_stop['\''] = 1u;
            fast_stop['r'] = 1u; fast_stop['b'] = 1u; fast_stop['c'] = 1u;
            break;
        case CI_LANG_SWIFT:
            fast_stop['/'] = 1u; fast_stop['"'] = 1u; fast_stop['#'] = 1u;
            break;
        case CI_LANG_GO:
            fast_stop['/'] = 1u; fast_stop['"'] = 1u; fast_stop['\''] = 1u;
            fast_stop['`'] = 1u;
            break;
        case CI_LANG_CPP:
            fast_stop['/'] = 1u; fast_stop['"'] = 1u; fast_stop['\''] = 1u;
            fast_stop['R'] = 1u; fast_stop['u'] = 1u; fast_stop['U'] = 1u; fast_stop['L'] = 1u;
            break;
        case CI_LANG_JK:
            fast_stop['/'] = 1u; fast_stop['"'] = 1u; fast_stop['\''] = 1u;
            fast_stop['`'] = 1u;
            break;
        case CI_LANG_CS:
            fast_stop['/'] = 1u; fast_stop['"'] = 1u; fast_stop['\''] = 1u;
            fast_stop['@'] = 1u; fast_stop['$'] = 1u;
            break;
        case CI_LANG_ZIG:
            fast_stop['/'] = 1u; fast_stop['"'] = 1u; fast_stop['\''] = 1u;
            fast_stop['\\'] = 1u;
            break;
        case CI_LANG_PHP:
            fast_stop['/'] = 1u; fast_stop['#'] = 1u; fast_stop['"'] = 1u; fast_stop['\''] = 1u;
            break;
        case CI_LANG_RB:
            fast_stop['='] = 1u; fast_stop['#'] = 1u; fast_stop['"'] = 1u;
            fast_stop['\''] = 1u; fast_stop['`'] = 1u;
            break;
        case CI_LANG_SH:
            fast_stop['#'] = 1u; fast_stop['"'] = 1u; fast_stop['\''] = 1u; fast_stop['`'] = 1u;
            break;
        case CI_LANG_SQL:
            fast_stop['-'] = 1u; fast_stop['/'] = 1u; fast_stop['\''] = 1u;
            fast_stop['"'] = 1u; fast_stop['`'] = 1u;
            break;
        case CI_LANG_HCL:
            fast_stop['/'] = 1u; fast_stop['#'] = 1u; fast_stop['"'] = 1u;
            fast_stop['\''] = 1u; fast_stop['`'] = 1u;
            break;
        case CI_LANG_PY:
            fast_stop['#'] = 1u; fast_stop['"'] = 1u; fast_stop['\''] = 1u;
            break;
        case CI_LANG_OTHER:
            break;
    }

    while (i < len) {
        if (in_tpl) {
            uint8_t c = src[i];
            if (c == '\\') {
                if (i + 1u < len) {
                    if (src[i + 1u] == '\n') {
                        emit_both_ch('\n', clean, &oc, blank, &ob);
                        i += 2u;
                    } else if (src[i + 1u] < 0x80u) {
                        emit_both_ch(' ', clean, &oc, blank, &ob);
                        i += 2u;
                    } else {
                        bool valid = false;
                        size_t step = utf8_step_len(src, len, i + 1u, &valid);
                        emit_both_ch(' ', clean, &oc, blank, &ob);
                        i += 1u + step;
                    }
                } else {
                    emit_both_ch(' ', clean, &oc, blank, &ob);
                    i++;
                }
                continue;
            }
            if (c == '$' && i + 1u < len && src[i + 1u] == '{' && tpl_depth < 64u) {
                emit_both_ch('$', clean, &oc, blank, &ob);
                emit_both_ch('{', clean, &oc, blank, &ob);
                tpl_braces[tpl_depth++] = 1u;
                in_tpl = false;
                i += 2u;
                continue;
            }
            if (c == '`') {
                emit_both_ch('`', clean, &oc, blank, &ob);
                in_tpl = false;
                i++;
                continue;
            }
            if (c == '\n') {
                emit_both_ch('\n', clean, &oc, blank, &ob);
                i++;
            } else if (c < 0x80u) {
                emit_both_ch(' ', clean, &oc, blank, &ob);
                i++;
            } else {
                bool valid = false;
                size_t step = utf8_step_len(src, len, i, &valid);
                emit_both_ch(' ', clean, &oc, blank, &ob);
                i += step;
            }
            continue;
        }

        size_t run_start = i;
        while (i < len && !fast_stop[src[i]]) {
            i++;
        }
        if (i > run_start) {
            size_t run_len = i - run_start;
            memcpy(clean + oc, src + run_start, run_len);
            memcpy(blank + ob, src + run_start, run_len);
            oc += run_len;
            ob += run_len;
        }
        if (i >= len) {
            break;
        }

        uint8_t ch = src[i];
        uint8_t nxt = (i + 1u < len) ? src[i + 1u] : 0u;

        /* JS/TS template expression brace tracking */
        if (lang == CI_LANG_JS && tpl_depth > 0u) {
            if (ch == '{') {
                tpl_braces[tpl_depth - 1u]++;
                emit_both_ch('{', clean, &oc, blank, &ob);
                i++;
                continue;
            }
            if (ch == '}') {
                tpl_braces[tpl_depth - 1u]--;
                emit_both_ch('}', clean, &oc, blank, &ob);
                i++;
                if (tpl_braces[tpl_depth - 1u] == 0u) {
                    tpl_depth--;
                    in_tpl = true;
                }
                continue;
            }
        }

        /* Slash line/block comments & JS regex */
        if (ch == '/' && lang != CI_LANG_RB && lang != CI_LANG_SH && lang != CI_LANG_PY) {
            if (nxt == '/' && lang != CI_LANG_SQL) {
                i = skip_line_comment_ci(src, len, i + 2u);
                continue;
            }
            if (nxt == '*') {
                bool nested = (lang == CI_LANG_RS || lang == CI_LANG_SWIFT);
                i = scan_block_comment_dual(src, len, i, nested, clean, &oc, blank, &ob);
                continue;
            }
            if (lang == CI_LANG_JS && is_js_regex_allowed(clean, oc)) {
                size_t j = i + 1u;
                bool in_cc = false;
                bool closed = false;
                while (j < len && src[j] != '\n') {
                    uint8_t rc = src[j];
                    if (rc == '\\' && j + 1u < len && src[j + 1u] != '\n') {
                        j += 2u;
                        continue;
                    }
                    if (rc == '[') {
                        in_cc = true;
                    } else if (rc == ']') {
                        in_cc = false;
                    } else if (rc == '/' && !in_cc) {
                        closed = true;
                        j++;
                        while (j < len && ascii_is_alpha(src[j])) {
                            j++;
                        }
                        break;
                    }
                    j++;
                }
                if (closed) {
                    memcpy(clean + oc, "/re/", 4u);
                    memcpy(blank + ob, "/re/", 4u);
                    oc += 4u;
                    ob += 4u;
                    i = j;
                    continue;
                }
            }
        }

        /* SQL -- line comment */
        if (lang == CI_LANG_SQL && ch == '-' && nxt == '-') {
            i = skip_line_comment_ci(src, len, i + 2u);
            continue;
        }

        /* Hash comments & Swift extended strings */
        if (ch == '#') {
            if (lang == CI_LANG_SWIFT) {
                size_t hashes = 0u;
                while (i + hashes < len && src[i + hashes] == '#') {
                    hashes++;
                }
                if (i + hashes + 2u < len && src[i + hashes] == '"' &&
                    src[i + hashes + 1u] == '"' && src[i + hashes + 2u] == '"') {
                    size_t body = i + hashes + 3u;
                    size_t p = body;
                    bool found = false;
                    while (p + 3u + hashes <= len) {
                        const uint8_t *qpos = (const uint8_t *)memchr(src + p, '"', len - p);
                        if (qpos == NULL) {
                            break;
                        }
                        size_t idx = (size_t)(qpos - src);
                        if (idx + 3u + hashes > len) {
                            break;
                        }
                        if (src[idx + 1u] == '"' && src[idx + 2u] == '"') {
                            size_t k = 0u;
                            while (k < hashes && src[idx + 3u + k] == '#') {
                                k++;
                            }
                            if (k == hashes) {
                                memcpy(clean + oc, "\"\"\"", 3u);
                                memcpy(blank + ob, "\"\"\"", 3u);
                                oc += 3u; ob += 3u;
                                emit_both_blank_nl(src, body, idx, clean, &oc, blank, &ob);
                                memcpy(clean + oc, "\"\"\"", 3u);
                                memcpy(blank + ob, "\"\"\"", 3u);
                                oc += 3u; ob += 3u;
                                i = idx + 3u + hashes;
                                found = true;
                                break;
                            }
                        }
                        p = idx + 1u;
                    }
                    if (!found) {
                        memcpy(clean + oc, "\"\"\"", 3u);
                        memcpy(blank + ob, "\"\"\"", 3u);
                        oc += 3u; ob += 3u;
                        emit_both_blank_nl(src, body, len, clean, &oc, blank, &ob);
                        i = len;
                    }
                    continue;
                }
                if (i + hashes < len && src[i + hashes] == '"') {
                    size_t body = i + hashes + 1u;
                    size_t p = body;
                    bool found = false;
                    while (p + 1u + hashes <= len) {
                        const uint8_t *qpos = (const uint8_t *)memchr(src + p, '"', len - p);
                        if (qpos == NULL) {
                            break;
                        }
                        size_t idx = (size_t)(qpos - src);
                        if (idx + 1u + hashes > len) {
                            break;
                        }
                        size_t k = 0u;
                        while (k < hashes && src[idx + 1u + k] == '#') {
                            k++;
                        }
                        if (k == hashes) {
                            emit_both_ch('"', clean, &oc, blank, &ob);
                            emit_both_blank_nl(src, body, idx, clean, &oc, blank, &ob);
                            emit_both_ch('"', clean, &oc, blank, &ob);
                            i = idx + 1u + hashes;
                            found = true;
                            break;
                        }
                        p = idx + 1u;
                    }
                    if (!found) {
                        emit_both_ch('"', clean, &oc, blank, &ob);
                        emit_both_blank_nl(src, body, len, clean, &oc, blank, &ob);
                        i = len;
                    }
                    continue;
                }
            } else if (lang == CI_LANG_PY || lang == CI_LANG_RB || lang == CI_LANG_HCL) {
                i = skip_line_comment_ci(src, len, i + 1u);
                continue;
            } else if (lang == CI_LANG_PHP && nxt != '[') {
                i = skip_line_comment_ci(src, len, i + 1u);
                continue;
            } else if (lang == CI_LANG_SH && (i == 0u || is_sh_ci_comment_prev(src[i - 1u]))) {
                i = skip_line_comment_ci(src, len, i + 1u);
                continue;
            }
        }

        /* Ruby =begin ... =end block comment */
        if (lang == CI_LANG_RB && ch == '=' && match_rb_pod_word(src, len, i, "=begin", 6u)) {
            const uint8_t *nl_ptr = (const uint8_t *)memchr(src + i, '\n', len - i);
            if (nl_ptr == NULL) {
                i = len;
            } else {
                emit_both_ch('\n', clean, &oc, blank, &ob);
                i = (size_t)(nl_ptr - src) + 1u;
                while (i < len) {
                    if (match_rb_pod_word(src, len, i, "=end", 4u)) {
                        i = skip_line_comment_ci(src, len, i + 4u);
                        break;
                    }
                    const uint8_t *nl2 = (const uint8_t *)memchr(src + i, '\n', len - i);
                    if (nl2 == NULL) {
                        i = len;
                    } else {
                        emit_both_ch('\n', clean, &oc, blank, &ob);
                        i = (size_t)(nl2 - src) + 1u;
                    }
                }
            }
            continue;
        }

        /* Rust / Blood raw strings */
        if (lang == CI_LANG_RS && (ch == 'r' || ch == 'b' || ch == 'c') &&
            (nxt == '"' || nxt == '#' || nxt == 'r')) {
            size_t pref = 0u;
            size_t hashes = 0u;
            if (match_rust_raw_string(src, len, i, &pref, &hashes)) {
                size_t body = i + pref;
                size_t p = body;
                bool found = false;
                while (p + 1u + hashes <= len) {
                    const uint8_t *qpos = (const uint8_t *)memchr(src + p, '"', len - p);
                    if (qpos == NULL) {
                        break;
                    }
                    size_t idx = (size_t)(qpos - src);
                    if (idx + 1u + hashes > len) {
                        break;
                    }
                    size_t k = 0u;
                    while (k < hashes && src[idx + 1u + k] == '#') {
                        k++;
                    }
                    if (k == hashes) {
                        emit_both_ch('"', clean, &oc, blank, &ob);
                        emit_both_blank_nl(src, body, idx, clean, &oc, blank, &ob);
                        emit_both_ch('"', clean, &oc, blank, &ob);
                        i = idx + 1u + hashes;
                        found = true;
                        break;
                    }
                    p = idx + 1u;
                }
                if (!found) {
                    emit_both_ch('"', clean, &oc, blank, &ob);
                    emit_both_blank_nl(src, body, len, clean, &oc, blank, &ob);
                    i = len;
                }
                continue;
            }
        }

        /* C / C++ raw strings R"delim(...)delim" */
        if (lang == CI_LANG_CPP && (ch == 'R' || ch == 'u' || ch == 'U' || ch == 'L') &&
            (nxt == '"' || nxt == 'R' || nxt == '8')) {
            size_t pref = 0u;
            const uint8_t *d_ptr = NULL;
            size_t d_len = 0u;
            if (match_cpp_raw_string(src, len, i, &pref, &d_ptr, &d_len)) {
                size_t body = i + pref;
                size_t p = body;
                bool found = false;
                while (p + 2u + d_len <= len) {
                    const uint8_t *rpos = (const uint8_t *)memchr(src + p, ')', len - p);
                    if (rpos == NULL) {
                        break;
                    }
                    size_t idx = (size_t)(rpos - src);
                    if (idx + 2u + d_len > len) {
                        break;
                    }
                    if ((d_len == 0u || memcmp(src + idx + 1u, d_ptr, d_len) == 0) &&
                        src[idx + 1u + d_len] == '"') {
                        emit_both_ch('"', clean, &oc, blank, &ob);
                        emit_both_blank_nl(src, body, idx, clean, &oc, blank, &ob);
                        emit_both_ch('"', clean, &oc, blank, &ob);
                        i = idx + 2u + d_len;
                        found = true;
                        break;
                    }
                    p = idx + 1u;
                }
                if (!found) {
                    emit_both_ch('"', clean, &oc, blank, &ob);
                    emit_both_blank_nl(src, body, len, clean, &oc, blank, &ob);
                    i = len;
                }
                continue;
            }
        }

        /* C# verbatim strings @"..." / $@"..." / @$"..." */
        if (lang == CI_LANG_CS && (ch == '@' || ch == '$')) {
            size_t q_off = 0u;
            if (ch == '@' && nxt == '"') {
                q_off = 1u;
            } else if (((ch == '@' && nxt == '$') || (ch == '$' && nxt == '@')) &&
                       i + 2u < len && src[i + 2u] == '"') {
                q_off = 2u;
            }
            if (q_off > 0u) {
                i = scan_doubled_quote_blank_dual(src, len, i + q_off + 1u, '"',
                                                  clean, &oc, blank, &ob);
                continue;
            }
        }

        /* Zig multiline string literal \\... */
        if (lang == CI_LANG_ZIG && ch == '\\' && nxt == '\\') {
            emit_both_ch('\\', clean, &oc, blank, &ob);
            emit_both_ch('\\', clean, &oc, blank, &ob);
            i += 2u;
            const uint8_t *nl_ptr = (const uint8_t *)memchr(src + i, '\n', len - i);
            size_t line_end = (nl_ptr == NULL) ? len : (size_t)(nl_ptr - src);
            size_t slen = line_end - i;
            if (slen > 0u) {
                memcpy(clean + oc, src + i, slen);
                oc += slen;
                size_t p = i;
                while (p < line_end) {
                    if (src[p] < 0x80u) {
                        blank[ob++] = ' ';
                        p++;
                    } else {
                        bool valid = false;
                        size_t step = utf8_step_len(src, line_end, p, &valid);
                        blank[ob++] = ' ';
                        p += step;
                    }
                }
            }
            i = line_end;
            continue;
        }

        /* Double-quoted strings (including triple-quoted for Py/Swift/Java/Kt/C#) */
        if (ch == '"') {
            if ((lang == CI_LANG_PY || lang == CI_LANG_SWIFT || lang == CI_LANG_JK || lang == CI_LANG_CS) &&
                i + 2u < len && src[i + 1u] == '"' && src[i + 2u] == '"') {
                bool allow_esc = (lang != CI_LANG_CS);
                i = scan_triple_blank_dual(src, len, i, '"', allow_esc, clean, &oc, blank, &ob);
                continue;
            }
            bool allow_ml = (lang == CI_LANG_RS);
            i = scan_quoted_dual(src, len, i, '"', allow_ml, true, clean, &oc, blank, &ob);
            continue;
        }

        /* Single-quoted strings / char literals */
        if (ch == '\'' && lang != CI_LANG_SWIFT) {
            if (lang == CI_LANG_PY && i + 2u < len && src[i + 1u] == '\'' && src[i + 2u] == '\'') {
                i = scan_triple_blank_dual(src, len, i, '\'', true, clean, &oc, blank, &ob);
                continue;
            }
            if (lang == CI_LANG_SQL) {
                i = scan_doubled_quote_blank_dual(src, len, i + 1u, '\'', clean, &oc, blank, &ob);
                continue;
            }
            if (lang == CI_LANG_SH) {
                i = scan_quoted_dual(src, len, i, '\'', false, false, clean, &oc, blank, &ob);
                continue;
            }
            if (lang == CI_LANG_CPP && is_cpp_digit_separator(src, len, i)) {
                emit_both_ch('\'', clean, &oc, blank, &ob);
                i++;
                continue;
            }
            if (lang == CI_LANG_RS && !is_rust_char_literal_start(src, len, i)) {
                emit_both_ch('\'', clean, &oc, blank, &ob);
                i++;
                continue;
            }
            i = scan_quoted_dual(src, len, i, '\'', false, true, clean, &oc, blank, &ob);
            continue;
        }

        /* Backtick strings */
        if (ch == '`') {
            if (lang == CI_LANG_JS) {
                emit_both_ch('`', clean, &oc, blank, &ob);
                in_tpl = true;
                i++;
                continue;
            }
            if (lang == CI_LANG_GO) {
                emit_both_ch('`', clean, &oc, blank, &ob);
                size_t body = i + 1u;
                const uint8_t *end_bt = (const uint8_t *)memchr(src + body, '`', len - body);
                if (end_bt != NULL) {
                    size_t idx = (size_t)(end_bt - src);
                    emit_both_blank_nl(src, body, idx, clean, &oc, blank, &ob);
                    emit_both_ch('`', clean, &oc, blank, &ob);
                    i = idx + 1u;
                } else {
                    emit_both_blank_nl(src, body, len, clean, &oc, blank, &ob);
                    i = len;
                }
                continue;
            }
            if (lang == CI_LANG_JK || lang == CI_LANG_SH || lang == CI_LANG_SQL || lang == CI_LANG_HCL) {
                i = scan_quoted_dual(src, len, i, '`', true, true, clean, &oc, blank, &ob);
                continue;
            }
            if (lang == CI_LANG_RB) {
                i = scan_quoted_dual(src, len, i, '`', false, true, clean, &oc, blank, &ob);
                continue;
            }
        }

        emit_both_ch(ch, clean, &oc, blank, &ob);
        i++;
    }

    *out_clean_len = oc;
    *out_blank_len = ob;
}

/* =========================================================================
 * High-Entropy Secret Scanner (never echoes raw tokens)
 * ========================================================================= */

/* 256-byte word delimiter lookup table: c <= ' ' or one of "'`()[]{}<>,; */
static const uint8_t WORD_DELIM_LUT[256] = {
    1,1,1,1,1,1,1,1, 1,1,1,1,1,1,1,1, /* 0x00..0x0F */
    1,1,1,1,1,1,1,1, 1,1,1,1,1,1,1,1, /* 0x10..0x1F */
    1,0,1,0,0,0,0,1, 1,1,0,0,1,0,0,0, /* 0x20 ' ', '"'(34), '\''(39), '('(40), ')'(41), ','(44) */
    0,0,0,0,0,0,0,0, 0,0,0,1,1,0,1,0, /* 0x30 ';'(59), '<'(60), '>'(62) */
    0,0,0,0,0,0,0,0, 0,0,0,0,0,0,0,0, /* 0x40..0x4F */
    0,0,0,0,0,0,0,0, 0,0,0,1,0,1,0,0, /* 0x50 '['(91), ']'(93) */
    1,0,0,0,0,0,0,0, 0,0,0,0,0,0,0,0, /* 0x60 '`'(96) */
    0,0,0,0,0,0,0,0, 0,0,0,1,0,1,0,0, /* 0x70 '{'(123), '}'(125) */
    /* 0x80..0xFF default-initialized to 0 */
};

static bool is_uuid_token(const uint8_t *s, size_t len) {
    /* Standard 8-4-4-4-12 UUID (36 chars) */
    if (len != 36u) {
        return false;
    }
    for (size_t i = 0u; i < 36u; i++) {
        if (i == 8u || i == 13u || i == 18u || i == 23u) {
            if (s[i] != '-') {
                return false;
            }
        } else if (!ascii_is_hex(s[i])) {
            return false;
        }
    }
    return true;
}

static bool contains_lower(const uint8_t *low_hay, size_t hlen,
                           const char *needle, size_t nlen) {
    if (nlen == 0u || nlen > hlen) {
        return false;
    }
    uint8_t first = (uint8_t)needle[0];
    size_t limit = hlen - nlen;
    const uint8_t *p = low_hay;
    const uint8_t *end = low_hay + limit + 1u;
    while (p < end) {
        const uint8_t *hit = (const uint8_t *)memchr(p, first, (size_t)(end - p));
        if (hit == NULL) {
            return false;
        }
        if (nlen == 1u || memcmp(hit + 1u, needle + 1u, nlen - 1u) == 0) {
            return true;
        }
        p = hit + 1u;
    }
    return false;
}

static bool contains_ci(const uint8_t *hay, size_t hlen,
                        const char *needle, size_t nlen) {
    if (nlen == 0u || nlen > hlen) {
        return false;
    }
    size_t limit = hlen - nlen;
    for (size_t i = 0u; i <= limit; i++) {
        size_t j = 0u;
        while (j < nlen && ascii_tolower(hay[i + j]) == (unsigned char)needle[j]) {
            j++;
        }
        if (j == nlen) {
            return true;
        }
    }
    return false;
}

static bool is_placeholder_token(const uint8_t *s, const uint8_t *low_buf, size_t len) {
    static const struct { const char *str; size_t len; } PLACEHOLDERS[] = {
        {"example", 7u},
        {"placeholder", 11u},
        {"dummy", 5u},
        {"redacted", 8u},
        {"changeme", 8u},
        {"your_", 5u},
        {"your-", 5u},
        {"sample", 6u},
        {"not_a_secret", 12u},
        {"not-a-secret", 12u},
        {"xxxx", 4u},
        {"0000", 4u}
    };
    const size_t count = sizeof(PLACEHOLDERS) / sizeof(PLACEHOLDERS[0]);
    if (low_buf != NULL) {
        for (size_t i = 0u; i < count; i++) {
            if (contains_lower(low_buf, len, PLACEHOLDERS[i].str, PLACEHOLDERS[i].len)) {
                return true;
            }
        }
        return false;
    }
    for (size_t i = 0u; i < count; i++) {
        if (contains_ci(s, len, PLACEHOLDERS[i].str, PLACEHOLDERS[i].len)) {
            return true;
        }
    }
    return false;
}

static double shannon_entropy(const uint8_t *s, size_t len) {
    if (len == 0u) {
        return 0.0;
    }
    size_t counts[256] = {0};
    uint8_t seen[256];
    size_t n_seen = 0u;

    for (size_t i = 0u; i < len; i++) {
        uint8_t b = s[i];
        if (counts[b] == 0u) {
            seen[n_seen++] = b;
        }
        counts[b]++;
    }

    double inv_n = 1.0 / (double)len;
    double h = 0.0;
    for (size_t i = 0u; i < n_seen; i++) {
        double p = (double)counts[seen[i]] * inv_n;
        h -= p * log2(p);
    }
    return h;
}

static bool check_candidate_token_ex(const uint8_t *tok, size_t len,
                                     const char *file_path, uint64_t line_no,
                                     bool emit_json, double min_entropy) {
    /* Trim trailing sentence punctuation '.' or ':' while keeping '=' padding and internal '.' (JWT). */
    while (len > 0u && (tok[len - 1u] == '.' || tok[len - 1u] == ':')) {
        len--;
    }
    while (len > 0u && tok[0] == ':') {
        tok++;
        len--;
    }
    if (len < SMORT_ENTROPY_MIN_LEN) {
        return false;
    }

    /* Single-pass pre-filter: pure-hex check + character class count + stack lowercasing. */
    size_t hex_start = (len >= 2u && tok[0] == '0' && (tok[1] == 'x' || tok[1] == 'X')) ? 2u : 0u;
    bool all_hex = (hex_start < len);
    unsigned int cls_mask = 0u;
    uint8_t low_stack[256];
    uint8_t *low_buf = (len <= sizeof(low_stack)) ? low_stack : NULL;

    for (size_t i = 0u; i < len; i++) {
        uint8_t c = tok[i];
        if (c >= 'a' && c <= 'z') {
            cls_mask |= 1u;
            if (i >= hex_start && c > 'f') {
                all_hex = false;
            }
            if (low_buf != NULL) {
                low_buf[i] = c;
            }
        } else if (c >= 'A' && c <= 'Z') {
            cls_mask |= 2u;
            if (i >= hex_start && c > 'F') {
                all_hex = false;
            }
            if (low_buf != NULL) {
                low_buf[i] = (uint8_t)(c + ('a' - 'A'));
            }
        } else if (c >= '0' && c <= '9') {
            cls_mask |= 4u;
            if (low_buf != NULL) {
                low_buf[i] = c;
            }
        } else {
            cls_mask |= 8u;
            if (i >= hex_start) {
                all_hex = false;
            }
            if (low_buf != NULL) {
                low_buf[i] = c;
            }
        }
    }

    if (all_hex) {
        return false;
    }
    /* Need at least 2 distinct character classes (cls_mask has >= 2 bits set). */
    if ((cls_mask & (cls_mask - 1u)) == 0u) {
        return false;
    }
    if (len == 36u && is_uuid_token(tok, len)) {
        return false;
    }
    if (is_placeholder_token(tok, low_buf, len)) {
        return false;
    }

    double ent = shannon_entropy(tok, len);
    if (ent < min_entropy) {
        return false;
    }
    if (emit_json) {
        fputs("{\"file\":", stdout);
        json_write_escaped(stdout, file_path);
        fprintf(stdout, ",\"line\":%llu,\"entropy\":%.2f,\"len\":%llu}\n",
                (unsigned long long)line_no, ent, (unsigned long long)len);
    }
    return true;
}

static bool check_candidate_token(const uint8_t *tok, size_t len,
                                  const char *file_path, uint64_t line_no,
                                  bool emit_json) {
    return check_candidate_token_ex(tok, len, file_path, line_no, emit_json, SMORT_ENTROPY_THRESHOLD);
}

static size_t find_url_scheme_sep(const uint8_t *w, size_t len) {
    /* Return index of "://" if valid RFC 3986 URI scheme precedes it, else len. O(scheme_len). */
    if (len < 4u || !ascii_is_alpha(w[0])) {
        return len;
    }
    for (size_t i = 1u; i + 2u < len; i++) {
        uint8_t c = w[i];
        if (c == ':') {
            return (w[i + 1u] == '/' && w[i + 2u] == '/') ? i : len;
        }
        if (!(ascii_is_alnum(c) || c == '+' || c == '-' || c == '.')) {
            return len;
        }
    }
    return len;
}

static uint64_t scan_url_word_ex(const uint8_t *w, size_t len, size_t sep,
                                 const char *file_path, uint64_t line_no,
                                 bool emit_json, double min_entropy) {
    size_t auth_start = sep + 3u;
    size_t auth_end = auth_start;
    while (auth_end < len && w[auth_end] != '/' && w[auth_end] != '?' && w[auth_end] != '#') {
        auth_end++;
    }
    /* Per RFC 3986, the LAST '@' inside authority separates userinfo from host
     * (handles email usernames like user@corp.com:secret@host). */
    size_t at_pos = auth_end;
    for (size_t k = auth_end; k > auth_start; k--) {
        if (w[k - 1u] == '@') {
            at_pos = k - 1u;
            break;
        }
    }
    if (at_pos == auth_end) {
        return 0u; /* URL without credentials -> skip */
    }
    size_t colon_pos = at_pos;
    for (size_t k = auth_start; k < at_pos; k++) {
        if (w[k] == ':') {
            colon_pos = k;
            break;
        }
    }
    if (colon_pos == at_pos) {
        return check_candidate_token_ex(w + auth_start, at_pos - auth_start,
                                        file_path, line_no, emit_json, min_entropy) ? 1u : 0u;
    }
    uint64_t hits = 0u;
    if (colon_pos > auth_start &&
        check_candidate_token_ex(w + auth_start, colon_pos - auth_start,
                                 file_path, line_no, emit_json, min_entropy)) {
        hits++;
    }
    if (at_pos > colon_pos + 1u &&
        check_candidate_token_ex(w + colon_pos + 1u, at_pos - (colon_pos + 1u),
                                 file_path, line_no, emit_json, min_entropy)) {
        hits++;
    }
    return hits;
}

static uint64_t scan_word_for_entropy_ex(const uint8_t *w, size_t len,
                                         const char *file_path, uint64_t line_no,
                                         bool emit_json, double min_entropy) {
    if (len < SMORT_ENTROPY_MIN_LEN) {
        return 0u;
    }

    /* Check URLs: skip URLs without credentials; inspect credential part if user:pass@host present. */
    size_t sep = find_url_scheme_sep(w, len);
    if (sep < len) {
        return scan_url_word_ex(w, len, sep, file_path, line_no, emit_json, min_entropy);
    }

    /* Also handle unspaced assignment prefixes like KEY=https://... or key:postgres://user:pw@host. */
    const uint8_t *eq_ptr = (const uint8_t *)memchr(w, '=', len);
    const uint8_t *colon_ptr = (const uint8_t *)memchr(w, ':', len);
    const uint8_t *first_sep = NULL;
    if (eq_ptr != NULL && (colon_ptr == NULL || eq_ptr < colon_ptr)) {
        first_sep = eq_ptr;
    } else if (colon_ptr != NULL) {
        first_sep = colon_ptr;
    }
    if (first_sep != NULL) {
        size_t pos = (size_t)(first_sep - w);
        if (pos > 0u && pos + 4u < len) {
            const uint8_t *rhs = w + pos + 1u;
            size_t rhs_len = len - (pos + 1u);
            size_t rhs_sep = find_url_scheme_sep(rhs, rhs_len);
            if (rhs_sep < rhs_len) {
                uint64_t lhs_hit = check_candidate_token_ex(w, pos, file_path, line_no, emit_json, min_entropy) ? 1u : 0u;
                return lhs_hit + scan_url_word_ex(rhs, rhs_len, rhs_sep, file_path, line_no, emit_json, min_entropy);
            }
        }
    }

    /* Fast path: no ':' and no '=' anywhere in word -> check single token directly. */
    if (eq_ptr == NULL && colon_ptr == NULL) {
        return check_candidate_token_ex(w, len, file_path, line_no, emit_json, min_entropy) ? 1u : 0u;
    }

    /* Precompute trailing '=' boundary once in O(trailing_eq) so splitting is strictly O(len). */
    size_t non_eq_end = len;
    while (non_eq_end > 0u && w[non_eq_end - 1u] == '=') {
        non_eq_end--;
    }

    /* Split on assignment '=' (not trailing base64 '=' padding) and ':' */
    uint64_t hits = 0u;
    size_t seg_start = 0u;
    for (size_t k = 0u; k <= len; k++) {
        bool is_split = (k == len) || (w[k] == ':') || (w[k] == '=' && k < non_eq_end);
        if (is_split) {
            if (k > seg_start) {
                if (check_candidate_token_ex(w + seg_start, k - seg_start,
                                             file_path, line_no, emit_json, min_entropy)) {
                    hits++;
                }
            }
            seg_start = k + 1u;
        }
    }
    return hits;
}

static uint64_t entropy_scan_buf_ex(const uint8_t *buf, size_t len,
                                    const char *file_path, bool emit_json,
                                    double min_entropy) {
    uint64_t hits = 0u;
    uint64_t line_no = 1u;
    size_t i = 0u;
    while (i < len) {
        while (i < len && WORD_DELIM_LUT[buf[i]]) {
            if (buf[i] == '\n') {
                line_no++;
            }
            i++;
        }
        size_t start = i;
        while (i < len && !WORD_DELIM_LUT[buf[i]]) {
            i++;
        }
        if (i - start >= SMORT_ENTROPY_MIN_LEN) {
            hits += scan_word_for_entropy_ex(buf + start, i - start,
                                             file_path, line_no, emit_json, min_entropy);
        }
    }
    return hits;
}

static uint64_t entropy_scan_buf(const uint8_t *buf, size_t len,
                                 const char *file_path, bool emit_json) {
    return entropy_scan_buf_ex(buf, len, file_path, emit_json, SMORT_ENTROPY_THRESHOLD);
}

/* Broad delimiter table matching _smort_lib.SECRET_ASSIGN_RE value exclusions: [\s"'`#,;{}\[\]] */
static const uint8_t BROAD_DELIM_LUT[256] = {
    1,1,1,1,1,1,1,1, 1,1,1,1,1,1,1,1, /* 0x00..0x0F */
    1,1,1,1,1,1,1,1, 1,1,1,1,1,1,1,1, /* 0x10..0x1F */
    1,0,1,1,0,0,0,1, 0,0,0,0,1,0,0,0, /* 0x20 ' ', '"'(34), '#'(35), '\''(39), ','(44) */
    0,0,0,0,0,0,0,0, 0,0,0,1,0,0,0,0, /* 0x30 ';'(59) */
    0,0,0,0,0,0,0,0, 0,0,0,0,0,0,0,0, /* 0x40..0x4F */
    0,0,0,0,0,0,0,0, 0,0,0,1,0,1,0,0, /* 0x50 '['(91), ']'(93) */
    1,0,0,0,0,0,0,0, 0,0,0,0,0,0,0,0, /* 0x60 '`'(96) */
    0,0,0,0,0,0,0,0, 0,0,0,1,0,1,0,0, /* 0x70 '{'(123), '}'(125) */
    /* 0x80..0xFF default-initialized to 0 */
};

static bool check_broad_token(const uint8_t *tok, size_t len, double min_entropy, double *out_ent) {
    if (len < SMORT_ENTROPY_MIN_LEN) {
        return false;
    }
    if (tok[0] == '/') {
        return false;
    }
    if (len >= 7u && memcmp(tok, "http://", 7u) == 0) {
        return false;
    }
    if (len >= 8u && memcmp(tok, "https://", 8u) == 0) {
        return false;
    }
    bool all_low_hex64 = (len == 64u);
    unsigned int cls_mask = 0u;
    for (size_t i = 0u; i < len; i++) {
        uint8_t c = tok[i];
        if (c >= 0x80u) {
            /* Conservative pass-through for non-ASCII bytes (e.g. Unicode whitespace) so Python verifies exact match. */
            *out_ent = min_entropy;
            return true;
        }
        if (c >= 'a' && c <= 'z') {
            cls_mask |= 1u;
            if (c > 'f') {
                all_low_hex64 = false;
            }
        } else if (c >= 'A' && c <= 'Z') {
            cls_mask |= 2u;
            all_low_hex64 = false;
        } else if (c >= '0' && c <= '9') {
            cls_mask |= 4u;
        } else {
            cls_mask |= 8u;
            all_low_hex64 = false;
        }
    }
    if (all_low_hex64) {
        return false;
    }
    if ((cls_mask & (cls_mask - 1u)) == 0u) {
        return false;
    }
    double ent = shannon_entropy(tok, len);
    if (ent < min_entropy) {
        return false;
    }
    *out_ent = ent;
    return true;
}

static uint64_t entropy_scan_buf_broad(const uint8_t *buf, size_t len,
                                       const char *file_path, bool emit_json,
                                       double min_entropy) {
    uint64_t hits = 0u;
    uint64_t line_no = 1u;
    size_t pos = 0u;
    while (pos < len) {
        const uint8_t *nl_ptr = (const uint8_t *)memchr(buf + pos, '\n', len - pos);
        size_t line_end = (nl_ptr != NULL) ? (size_t)(nl_ptr - buf) : len;
        size_t i = pos;
        bool line_hit = false;
        while (i < line_end && !line_hit) {
            while (i < line_end && BROAD_DELIM_LUT[buf[i]]) {
                i++;
            }
            size_t start = i;
            while (i < line_end && !BROAD_DELIM_LUT[buf[i]]) {
                i++;
            }
            size_t wlen = i - start;
            if (wlen < SMORT_ENTROPY_MIN_LEN) {
                continue;
            }
            const uint8_t *w = buf + start;
            double ent = 0.0;
            size_t hit_len = wlen;
            if (check_broad_token(w, wlen, min_entropy, &ent)) {
                line_hit = true;
            } else {
                size_t sep_count = 0u;
                for (size_t k = 0u; k + SMORT_ENTROPY_MIN_LEN < wlen; k++) {
                    if (w[k] == '=' || w[k] == ':') {
                        sep_count++;
                        if (sep_count > 32u) {
                            /* Strict O(L) bound: conservatively defer dense separator lines to Python verifier. */
                            ent = min_entropy;
                            hit_len = wlen;
                            line_hit = true;
                            break;
                        }
                        if (check_broad_token(w + k + 1u, wlen - (k + 1u), min_entropy, &ent)) {
                            hit_len = wlen - (k + 1u);
                            line_hit = true;
                            break;
                        }
                    }
                }
            }
            if (line_hit) {
                hits++;
                if (emit_json) {
                    fputs("{\"file\":", stdout);
                    json_write_escaped(stdout, file_path);
                    fprintf(stdout, ",\"line\":%llu,\"entropy\":%.2f,\"len\":%llu}\n",
                            (unsigned long long)line_no, ent, (unsigned long long)hit_len);
                }
            }
        }
        if (nl_ptr == NULL) {
            break;
        }
        pos = line_end + 1u;
        line_no++;
    }
    return hits;
}

/* =========================================================================
 * Literal Search (single-pass case-insensitive + mandatory secret redaction)
 * ========================================================================= */

typedef struct {
    uint8_t *low;
    size_t len;
} literal_term;

typedef struct {
    const char *file;
    size_t file_idx;
    uint64_t line;
    uint32_t score;
    char snippet[SMORT_LITERAL_SNIPPET_MAX + 8u];
} literal_hit;

static bool parse_positive_size(const char *s, size_t *out) {
    if (s == NULL || s[0] == '\0') {
        return false;
    }
    size_t val = 0u;
    for (const unsigned char *p = (const unsigned char *)s; *p != '\0'; p++) {
        if (!ascii_is_digit(*p)) {
            return false;
        }
        size_t digit = (size_t)(*p - (unsigned char)'0');
        if (val > (SIZE_MAX - digit) / 10u) {
            val = SIZE_MAX;
        } else {
            val = val * 10u + digit;
        }
    }
    if (val == 0u) {
        return false;
    }
    *out = val;
    return true;
}

static bool has_prefix_cs(const uint8_t *s, size_t len, const char *pref, size_t plen) {
    return len >= plen && memcmp(s, pref, plen) == 0;
}

static bool is_known_vendor_secret(const uint8_t *tok, size_t len) {
    while (len > 0u && (tok[len - 1u] == '.' || tok[len - 1u] == ':')) {
        len--;
    }
    while (len > 0u && tok[0] == ':') {
        tok++;
        len--;
    }
    if (len < 15u) {
        return false;
    }
    if (len >= 20u && (has_prefix_cs(tok, len, "ghp_", 4u) ||
                       has_prefix_cs(tok, len, "gho_", 4u) ||
                       has_prefix_cs(tok, len, "ghu_", 4u) ||
                       has_prefix_cs(tok, len, "ghs_", 4u) ||
                       has_prefix_cs(tok, len, "ghr_", 4u) ||
                       has_prefix_cs(tok, len, "github_pat_", 11u))) {
        return true;
    }
    if (len == 20u && (has_prefix_cs(tok, len, "AKIA", 4u) || has_prefix_cs(tok, len, "ASIA", 4u))) {
        bool ok = true;
        for (size_t i = 4u; i < 20u; i++) {
            if (!((tok[i] >= 'A' && tok[i] <= 'Z') || (tok[i] >= '0' && tok[i] <= '9'))) {
                ok = false;
                break;
            }
        }
        if (ok) {
            return true;
        }
    }
    if (len >= 15u && has_prefix_cs(tok, len, "xox", 3u) && tok[4] == '-' &&
        (tok[3] == 'a' || tok[3] == 'b' || tok[3] == 'e' || tok[3] == 'o' ||
         tok[3] == 'p' || tok[3] == 'r' || tok[3] == 's')) {
        return true;
    }
    if (len >= 16u && (has_prefix_cs(tok, len, "sk_live_", 8u) ||
                       has_prefix_cs(tok, len, "sk_test_", 8u) ||
                       has_prefix_cs(tok, len, "rk_live_", 8u) ||
                       has_prefix_cs(tok, len, "rk_test_", 8u))) {
        return true;
    }
    if (len >= 23u && has_prefix_cs(tok, len, "sk-", 3u)) {
        for (size_t i = 3u; i < len; i++) {
            if (ascii_is_digit(tok[i])) {
                return true;
            }
        }
    }
    if (len >= 39u && has_prefix_cs(tok, len, "AIza", 4u)) {
        return true;
    }
    if (len >= 30u && (has_prefix_cs(tok, len, "npm_", 4u) ||
                       has_prefix_cs(tok, len, "pypi-", 5u) ||
                       has_prefix_cs(tok, len, "hf_", 3u) ||
                       has_prefix_cs(tok, len, "SG.", 3u))) {
        return true;
    }
    if (len >= 24u && has_prefix_cs(tok, len, "eyJ", 3u)) {
        size_t dots = 0u;
        for (size_t i = 3u; i < len; i++) {
            if (tok[i] == '.') {
                dots++;
            }
        }
        if (dots >= 2u) {
            return true;
        }
    }
    if (len >= 30u && contains_ci(tok, len, "hooks.slack.com/services/", 25u)) {
        return true;
    }
    return false;
}

static bool is_secret_key_name(const uint8_t *tok, size_t len) {
    if (len < 5u) {
        return false;
    }
    static const struct { const char *kw; size_t len; } KWS[] = {
        {"secret", 6u}, {"token", 5u}, {"password", 8u}, {"passwd", 6u},
        {"api_key", 7u}, {"api-key", 7u}, {"apikey", 6u},
        {"access_key", 10u}, {"access-key", 10u},
        {"private_key", 11u}, {"private-key", 11u},
        {"signing_key", 11u}, {"signing-key", 11u},
        {"master_key", 10u}, {"master-key", 10u},
        {"encryption_key", 14u}, {"encryption-key", 14u},
        {"auth_key", 8u}, {"auth-key", 8u},
        {"bearer", 6u}
    };
    for (size_t i = 0u; i < sizeof(KWS) / sizeof(KWS[0]); i++) {
        if (contains_ci(tok, len, KWS[i].kw, KWS[i].len)) {
            return true;
        }
    }
    return false;
}

static bool is_suspicious_token(const uint8_t *tok, size_t len, bool after_secret_key) {
    if (len == 0u) {
        return false;
    }
    if (is_known_vendor_secret(tok, len)) {
        return true;
    }
    if (check_candidate_token(tok, len, "", 0u, false)) {
        return true;
    }
    if (!after_secret_key) {
        return false;
    }
    while (len > 0u && (tok[len - 1u] == '.' || tok[len - 1u] == ':')) {
        len--;
    }
    while (len > 0u && tok[0] == ':') {
        tok++;
        len--;
    }
    if (len < 8u) {
        return false;
    }
    if (tok[0] == '/' ||
        (len >= 7u && memcmp(tok, "http://", 7u) == 0) ||
        (len >= 8u && memcmp(tok, "https://", 8u) == 0)) {
        return false;
    }
    if (is_placeholder_token(tok, NULL, len)) {
        return false;
    }
    bool all_low_hex64 = (len == 64u);
    unsigned int cls_mask = 0u;
    for (size_t i = 0u; i < len; i++) {
        uint8_t c = tok[i];
        if (c >= 'a' && c <= 'z') {
            cls_mask |= 1u;
            if (c > 'f') {
                all_low_hex64 = false;
            }
        } else if (c >= 'A' && c <= 'Z') {
            cls_mask |= 2u;
            all_low_hex64 = false;
        } else if (c >= '0' && c <= '9') {
            cls_mask |= 4u;
        } else {
            cls_mask |= 8u;
            all_low_hex64 = false;
        }
    }
    if (all_low_hex64) {
        return false;
    }
    unsigned int cls_count = ((cls_mask & 1u) ? 1u : 0u) +
                             ((cls_mask & 2u) ? 1u : 0u) +
                             ((cls_mask & 4u) ? 1u : 0u) +
                             ((cls_mask & 8u) ? 1u : 0u);
    if (cls_count < 2u) {
        return false;
    }
    double ent = shannon_entropy(tok, len);
    if (len >= 20u && ent >= 3.8) {
        return true;
    }
    if (cls_count >= 3u && ent >= 3.0) {
        return true;
    }
    if ((cls_mask & 4u) != 0u && ent >= 3.4) {
        return true;
    }
    return false;
}

static bool snip_append_raw(char *out, size_t *out_len, size_t max_out,
                            const uint8_t *src, size_t slen, bool *truncated) {
    for (size_t i = 0u; i < slen; i++) {
        if (*out_len >= max_out) {
            *truncated = true;
            return false;
        }
        uint8_t c = src[i];
        if (c == '\r' || c == '\n' || c == '\0') {
            c = ' ';
        }
        out[(*out_len)++] = (char)c;
    }
    return true;
}

static bool snip_append_redacted(char *out, size_t *out_len, size_t max_out, bool *truncated) {
    static const uint8_t TAG[] = "[REDACTED]";
    const size_t tlen = 10u;
    if (*out_len + tlen > max_out) {
        *truncated = true;
        return false;
    }
    memcpy(out + *out_len, TAG, tlen);
    *out_len += tlen;
    return true;
}

static bool redact_url_into_snip(const uint8_t *w, size_t wlen, size_t sep,
                                 char *out, size_t *out_len, size_t max_out,
                                 bool *truncated) {
    if (is_known_vendor_secret(w, wlen)) {
        return snip_append_redacted(out, out_len, max_out, truncated);
    }
    size_t auth_start = sep + 3u;
    size_t auth_end = auth_start;
    while (auth_end < wlen && w[auth_end] != '/' && w[auth_end] != '?' && w[auth_end] != '#') {
        auth_end++;
    }
    size_t at_pos = auth_end;
    for (size_t k = auth_end; k > auth_start; k--) {
        if (w[k - 1u] == '@') {
            at_pos = k - 1u;
            break;
        }
    }
    if (at_pos < auth_end) {
        if (!snip_append_raw(out, out_len, max_out, w, auth_start, truncated)) {
            return false;
        }
        if (!snip_append_redacted(out, out_len, max_out, truncated)) {
            return false;
        }
        return snip_append_raw(out, out_len, max_out, w + at_pos, wlen - at_pos, truncated);
    }
    return snip_append_raw(out, out_len, max_out, w, wlen, truncated);
}

static void redact_snippet_line(const uint8_t *line, size_t line_len,
                                char out[SMORT_LITERAL_SNIPPET_MAX + 8u]) {
    while (line_len > 0u &&
           (line[0] == ' ' || line[0] == '\t' || line[0] == '\r' || line[0] == '\n')) {
        line++;
        line_len--;
    }
    while (line_len > 0u &&
           (line[line_len - 1u] == ' ' || line[line_len - 1u] == '\t' ||
            line[line_len - 1u] == '\r' || line[line_len - 1u] == '\n')) {
        line_len--;
    }
    if (line_len == 0u) {
        out[0] = '\0';
        return;
    }
    if (contains_ci(line, line_len, "private key", 11u)) {
        memcpy(out, "[REDACTED]", 11u);
        return;
    }

    size_t out_len = 0u;
    bool truncated = false;
    bool after_secret_key = false;
    size_t i = 0u;

    while (i < line_len && out_len < SMORT_LITERAL_SNIPPET_MAX) {
        while (i < line_len && WORD_DELIM_LUT[line[i]]) {
            uint8_t d = line[i++];
            if (d == ',' || d == ';' || d == ')' || d == '}' || d == '\r' || d == '\n') {
                after_secret_key = false;
            }
            if (!snip_append_raw(out, &out_len, SMORT_LITERAL_SNIPPET_MAX, &d, 1u, &truncated)) {
                break;
            }
        }
        if (i >= line_len || out_len >= SMORT_LITERAL_SNIPPET_MAX) {
            if (i < line_len) {
                truncated = true;
            }
            break;
        }

        size_t start = i;
        while (i < line_len && !WORD_DELIM_LUT[line[i]]) {
            i++;
        }
        const uint8_t *w = line + start;
        size_t wlen = i - start;

        size_t url_sep = find_url_scheme_sep(w, wlen);
        if (url_sep < wlen) {
            (void)redact_url_into_snip(w, wlen, url_sep, out, &out_len, SMORT_LITERAL_SNIPPET_MAX, &truncated);
            after_secret_key = false;
            continue;
        }

        if (wlen == 1u && (w[0] == '=' || w[0] == ':')) {
            (void)snip_append_raw(out, &out_len, SMORT_LITERAL_SNIPPET_MAX, w, 1u, &truncated);
            continue;
        }

        const uint8_t *eq_ptr = (const uint8_t *)memchr(w, '=', wlen);
        const uint8_t *colon_ptr = (const uint8_t *)memchr(w, ':', wlen);
        const uint8_t *first_sep = NULL;
        if (eq_ptr != NULL && (colon_ptr == NULL || eq_ptr < colon_ptr)) {
            first_sep = eq_ptr;
        } else if (colon_ptr != NULL) {
            first_sep = colon_ptr;
        }

        if (first_sep != NULL) {
            size_t pos = (size_t)(first_sep - w);
            if (pos > 0u && pos + 1u < wlen) {
                const uint8_t *rhs = w + pos + 1u;
                size_t rhs_len = wlen - (pos + 1u);
                bool lhs_is_key = is_secret_key_name(w, pos);
                if (is_suspicious_token(w, pos, false)) {
                    if (!snip_append_redacted(out, &out_len, SMORT_LITERAL_SNIPPET_MAX, &truncated)) {
                        break;
                    }
                } else if (!snip_append_raw(out, &out_len, SMORT_LITERAL_SNIPPET_MAX, w, pos, &truncated)) {
                    break;
                }
                if (!snip_append_raw(out, &out_len, SMORT_LITERAL_SNIPPET_MAX, w + pos, 1u, &truncated)) {
                    break;
                }
                size_t rhs_url_sep = find_url_scheme_sep(rhs, rhs_len);
                if (rhs_url_sep < rhs_len) {
                    (void)redact_url_into_snip(rhs, rhs_len, rhs_url_sep, out, &out_len, SMORT_LITERAL_SNIPPET_MAX, &truncated);
                } else if (is_suspicious_token(rhs, rhs_len, lhs_is_key || after_secret_key)) {
                    (void)snip_append_redacted(out, &out_len, SMORT_LITERAL_SNIPPET_MAX, &truncated);
                } else {
                    size_t non_eq_end = rhs_len;
                    while (non_eq_end > 0u && rhs[non_eq_end - 1u] == '=') {
                        non_eq_end--;
                    }
                    size_t seg_start = 0u;
                    for (size_t k = 0u; k <= rhs_len && out_len < SMORT_LITERAL_SNIPPET_MAX; k++) {
                        bool is_split = (k == rhs_len) || (rhs[k] == ':') || (rhs[k] == '=' && k < non_eq_end);
                        if (is_split) {
                            if (k > seg_start) {
                                if (is_suspicious_token(rhs + seg_start, k - seg_start, lhs_is_key)) {
                                    if (!snip_append_redacted(out, &out_len, SMORT_LITERAL_SNIPPET_MAX, &truncated)) {
                                        break;
                                    }
                                } else if (!snip_append_raw(out, &out_len, SMORT_LITERAL_SNIPPET_MAX,
                                                            rhs + seg_start, k - seg_start, &truncated)) {
                                    break;
                                }
                            }
                            if (k < rhs_len) {
                                if (!snip_append_raw(out, &out_len, SMORT_LITERAL_SNIPPET_MAX, rhs + k, 1u, &truncated)) {
                                    break;
                                }
                            }
                            seg_start = k + 1u;
                        }
                    }
                }
                after_secret_key = false;
                continue;
            }
        }

        if (is_suspicious_token(w, wlen, after_secret_key)) {
            (void)snip_append_redacted(out, &out_len, SMORT_LITERAL_SNIPPET_MAX, &truncated);
            after_secret_key = false;
        } else {
            size_t base_len = wlen;
            while (base_len > 0u && (w[base_len - 1u] == ':' || w[base_len - 1u] == '=')) {
                base_len--;
            }
            after_secret_key = is_secret_key_name(w, base_len);
            (void)snip_append_raw(out, &out_len, SMORT_LITERAL_SNIPPET_MAX, w, wlen, &truncated);
        }
    }

    if (truncated && out_len > 0u) {
        /* Avoid cutting inside a multi-byte UTF-8 sequence. */
        size_t k = out_len;
        while (k > 0u && (((uint8_t)out[k - 1u] & 0xc0u) == 0x80u)) {
            k--;
        }
        if (k > 0u) {
            uint8_t lead = (uint8_t)out[k - 1u];
            size_t expected = 1u;
            if ((lead & 0x80u) == 0u) {
                expected = 1u;
            } else if ((lead & 0xe0u) == 0xc0u) {
                expected = 2u;
            } else if ((lead & 0xf0u) == 0xe0u) {
                expected = 3u;
            } else if ((lead & 0xf8u) == 0xf0u) {
                expected = 4u;
            }
            if (out_len - (k - 1u) < expected) {
                out_len = k - 1u;
            }
        }
    }
    out[out_len] = '\0';
}

static bool literal_hit_better(const literal_hit *a, const literal_hit *b) {
    if (a->score != b->score) {
        return a->score > b->score;
    }
    if (a->file_idx != b->file_idx) {
        return a->file_idx < b->file_idx;
    }
    return a->line < b->line;
}

static void insert_sorted_hit(literal_hit *arr, size_t *len, size_t cap, const literal_hit *cand) {
    if (cap == 0u) {
        return;
    }
    if (*len == cap && !literal_hit_better(cand, &arr[*len - 1u])) {
        return;
    }
    size_t pos = *len;
    if (pos == cap) {
        pos = cap - 1u;
    } else {
        (*len)++;
    }
    while (pos > 0u && literal_hit_better(cand, &arr[pos - 1u])) {
        arr[pos] = arr[pos - 1u];
        pos--;
    }
    arr[pos] = *cand;
}

/* =========================================================================
 * Dynamic buffer helper for reading files / stdin cleanly
 * ========================================================================= */

typedef struct {
    uint8_t *data;
    size_t len;
    size_t cap;
} byte_buf;

static bool byte_buf_reserve(byte_buf *b, size_t need) {
    if (need <= b->cap) {
        return true;
    }
    size_t new_cap = (b->cap == 0u) ? SMORT_CHUNK_SIZE : b->cap;
    while (new_cap < need) {
        if (new_cap > (SIZE_MAX / 2u)) {
            new_cap = need;
            break;
        }
        new_cap *= 2u;
    }
    uint8_t *p = (uint8_t *)realloc(b->data, new_cap);
    if (p == NULL) {
        return false;
    }
    b->data = p;
    b->cap = new_cap;
    return true;
}

static bool byte_buf_append(byte_buf *b, const void *src, size_t n) {
    if (n == 0u) {
        return true;
    }
    if (n > SIZE_MAX - b->len || !byte_buf_reserve(b, b->len + n)) {
        return false;
    }
    memcpy(b->data + b->len, src, n);
    b->len += n;
    return true;
}

static bool json_append_escaped_bytes(byte_buf *dst, const uint8_t *buf, size_t len) {
    static const char HEX[] = "0123456789abcdef";
    static const uint8_t UFFFD_UTF8[3] = {0xefu, 0xbfu, 0xbdu};
    /* Worst-case expansion is 6 bytes per input byte (\u00xx) + 2 quotes. */
    if (len > (SIZE_MAX - 2u) / 6u) {
        return false;
    }
    size_t max_add = len * 6u + 2u;
    if (max_add > SIZE_MAX - dst->len || !byte_buf_reserve(dst, dst->len + max_add)) {
        return false;
    }
    uint8_t *out = dst->data;
    size_t o = dst->len;
    out[o++] = '"';
    size_t i = 0u;
    while (i < len) {
        size_t run_start = i;
        while (i < len && JSON_SAFE_ASCII[buf[i]]) {
            i++;
        }
        if (i > run_start) {
            size_t rlen = i - run_start;
            memcpy(out + o, buf + run_start, rlen);
            o += rlen;
        }
        if (i >= len) {
            break;
        }
        uint8_t c = buf[i];
        if (c < 0x80u) {
            out[o++] = '\\';
            switch (c) {
                case '"':  out[o++] = '"';  break;
                case '\\': out[o++] = '\\'; break;
                case '\b': out[o++] = 'b';  break;
                case '\f': out[o++] = 'f';  break;
                case '\n': out[o++] = 'n';  break;
                case '\r': out[o++] = 'r';  break;
                case '\t': out[o++] = 't';  break;
                default:
                    out[o++] = 'u';
                    out[o++] = '0';
                    out[o++] = '0';
                    out[o++] = (uint8_t)HEX[(c >> 4) & 0x0fu];
                    out[o++] = (uint8_t)HEX[c & 0x0fu];
                    break;
            }
            i++;
        } else {
            bool valid = false;
            size_t step = utf8_step_len(buf, len, i, &valid);
            if (valid) {
                memcpy(out + o, buf + i, step);
                o += step;
            } else {
                memcpy(out + o, UFFFD_UTF8, 3u);
                o += 3u;
            }
            i += step;
        }
    }
    out[o++] = '"';
    dst->len = o;
    return true;
}

static bool read_stream_all(FILE *fp, byte_buf *b) {
    b->len = 0u;
    for (;;) {
        if (b->len > SIZE_MAX - SMORT_CHUNK_SIZE ||
            !byte_buf_reserve(b, b->len + SMORT_CHUNK_SIZE)) {
            return false;
        }
        size_t n = fread(b->data + b->len, 1u, SMORT_CHUNK_SIZE, fp);
        b->len += n;
        if (n < SMORT_CHUNK_SIZE) {
            return !ferror(fp);
        }
    }
}

static bool read_file_into_buf(const char *path, byte_buf *b) {
    FILE *fp = fopen(path, "rb");
    if (fp == NULL) {
        fprintf(stderr, "smort-accel: cannot open '%s'\n", path);
        return false;
    }
    (void)setvbuf(fp, NULL, _IONBF, 0u);
    bool ok = read_stream_all(fp, b);
    if (!ok) {
        fprintf(stderr, "smort-accel: read error on '%s'\n", path);
    }
    fclose(fp);
    return ok;
}

static bool read_file_for_literal_search(const char *path, byte_buf *b, bool *skipped) {
    *skipped = false;
    b->len = 0u;
    FILE *fp = fopen(path, "rb");
    if (fp == NULL) {
        *skipped = true;
        return true;
    }
    (void)setvbuf(fp, NULL, _IONBF, 0u);

    for (;;) {
        size_t remaining_allowed = (SMORT_LITERAL_MAX_FILE_BYTES + 1u) - b->len;
        size_t to_read = (remaining_allowed < SMORT_CHUNK_SIZE) ? remaining_allowed : SMORT_CHUNK_SIZE;
        if (!byte_buf_reserve(b, b->len + to_read)) {
            fclose(fp);
            return false;
        }
        size_t prev_len = b->len;
        size_t n = fread(b->data + prev_len, 1u, to_read, fp);
        b->len += n;

        if (prev_len < SMORT_LITERAL_NUL_CHECK_BYTES && b->len > prev_len) {
            size_t check_end = (b->len < SMORT_LITERAL_NUL_CHECK_BYTES) ? b->len : SMORT_LITERAL_NUL_CHECK_BYTES;
            if (memchr(b->data + prev_len, '\0', check_end - prev_len) != NULL) {
                fclose(fp);
                b->len = 0u;
                *skipped = true;
                return true;
            }
        }
        if (b->len > SMORT_LITERAL_MAX_FILE_BYTES) {
            fclose(fp);
            b->len = 0u;
            *skipped = true;
            return true;
        }
        if (n < to_read) {
            if (ferror(fp)) {
                fclose(fp);
                b->len = 0u;
                *skipped = true;
                return true;
            }
            break;
        }
    }
    fclose(fp);
    return true;
}

static bool read_file_for_batch_strip(const char *path, byte_buf *b, size_t max_bytes,
                                      const char **skip_reason) {
    *skip_reason = NULL;
    b->len = 0u;
    FILE *fp = fopen(path, "rb");
    if (fp == NULL) {
        *skip_reason = "io_error";
        return true;
    }
    (void)setvbuf(fp, NULL, _IONBF, 0u);

    for (;;) {
        size_t remaining_allowed = (max_bytes + 1u) - b->len;
        size_t to_read = (remaining_allowed < SMORT_CHUNK_SIZE) ? remaining_allowed : SMORT_CHUNK_SIZE;
        if (!byte_buf_reserve(b, b->len + to_read)) {
            fclose(fp);
            return false;
        }
        size_t prev_len = b->len;
        size_t n = fread(b->data + prev_len, 1u, to_read, fp);
        b->len += n;

        if (n > 0u) {
            size_t check_len = (b->len > max_bytes) ? (max_bytes - prev_len) : n;
            if (check_len > 0u && memchr(b->data + prev_len, '\0', check_len) != NULL) {
                fclose(fp);
                b->len = 0u;
                *skip_reason = "binary";
                return true;
            }
        }
        if (b->len > max_bytes) {
            fclose(fp);
            b->len = 0u;
            *skip_reason = "oversized";
            return true;
        }
        if (n < to_read) {
            if (ferror(fp)) {
                fclose(fp);
                b->len = 0u;
                *skip_reason = "io_error";
                return true;
            }
            break;
        }
    }
    fclose(fp);
    return true;
}

/* =========================================================================
 * Subcommand entrypoints
 * ========================================================================= */

static int finish_stdout(int rc) {
    if (fflush(stdout) != 0 || ferror(stdout)) {
        fprintf(stderr, "smort-accel: write error\n");
        return 1;
    }
    return rc;
}

static int cmd_version(void) {
    puts("{\"engine\":\"smort-accel\",\"lang\":\"c23\",\"ops\":[\"version\",\"strip-comments\",\"sha256\",\"entropy-scan\",\"bench-scan\",\"literal-search\",\"batch-strip\"]}");
    return finish_stdout(0);
}

static int cmd_strip_comments(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "Usage: smort-accel strip-comments <ext>\n");
        return 2;
    }
    lang_rules rules = classify_ext(argv[2], false);

    byte_buf in = {NULL, 0u, 0u};
    if (!read_stream_all(stdin, &in)) {
        fprintf(stderr, "smort-accel: failed reading stdin\n");
        free(in.data);
        return 1;
    }

    if (in.len > 0u) {
        uint8_t *out = (uint8_t *)malloc(in.len);
        if (out == NULL) {
            fprintf(stderr, "smort-accel: out of memory\n");
            free(in.data);
            return 1;
        }
        uint64_t nl = 0u;
        size_t out_len = strip_comments_buf(in.data, in.len, &rules, out, &nl);
        if (out_len > 0u && fwrite(out, 1u, out_len, stdout) != out_len) {
            fprintf(stderr, "smort-accel: write error\n");
            free(out);
            free(in.data);
            return 1;
        }
        free(out);
    }

    free(in.data);
    return finish_stdout(0);
}

static int cmd_sha256(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "Usage: smort-accel sha256 <file...>\n");
        return 2;
    }
    uint8_t *chunk = (uint8_t *)malloc(SMORT_CHUNK_SIZE);
    if (chunk == NULL) {
        fprintf(stderr, "smort-accel: out of memory\n");
        return 1;
    }

    int rc = 0;
    for (int i = 2; i < argc; i++) {
        uint8_t digest[32];
        if (!sha256_file_stream(argv[i], digest, chunk)) {
            rc = 1;
            continue;
        }
        char hex[65];
        digest_to_hex(digest, hex);
        printf("%s  %s\n", hex, argv[i]);
    }

    free(chunk);
    return finish_stdout(rc);
}

static int cmd_entropy_scan(int argc, char **argv) {
    double min_entropy = SMORT_ENTROPY_THRESHOLD;
    bool broad = false;
    int file_start = 2;

    while (file_start < argc) {
        if (strcmp(argv[file_start], "--") == 0) {
            file_start++;
            break;
        }
        if (strcmp(argv[file_start], "--min-entropy") == 0) {
            if (file_start + 1 >= argc) {
                fprintf(stderr, "Usage: smort-accel entropy-scan [--min-entropy <F>] [--broad] <file...>\n");
                return 2;
            }
            const char *val_str = argv[++file_start];
            char *endp = NULL;
            double v = strtod(val_str, &endp);
            if (endp == val_str || *endp != '\0' || !isfinite(v) || v <= 0.0 || v > 8.0) {
                fprintf(stderr, "smort-accel: invalid --min-entropy '%s'\n", val_str);
                return 2;
            }
            min_entropy = v;
            file_start++;
        } else if (strcmp(argv[file_start], "--broad") == 0) {
            broad = true;
            file_start++;
        } else {
            break;
        }
    }

    if (file_start >= argc) {
        fprintf(stderr, "Usage: smort-accel entropy-scan [--min-entropy <F>] [--broad] <file...>\n");
        return 2;
    }
    byte_buf buf = {NULL, 0u, 0u};
    int rc = 0;

    for (int i = file_start; i < argc; i++) {
        if (!read_file_into_buf(argv[i], &buf)) {
            rc = 1;
            continue;
        }
        if (buf.len == 0u) {
            continue;
        }
        if (broad) {
            (void)entropy_scan_buf_broad(buf.data, buf.len, argv[i], true, min_entropy);
        } else {
            (void)entropy_scan_buf_ex(buf.data, buf.len, argv[i], true, min_entropy);
        }
    }

    free(buf.data);
    return finish_stdout(rc);
}

static int cmd_literal_search(int argc, char **argv) {
    size_t max_hits = SMORT_LITERAL_DEFAULT_MAX_HITS;
    size_t max_per_file = SMORT_LITERAL_DEFAULT_MAX_PER_FILE;
    bool saw_sep = false;
    int file_start = argc;

    literal_term *terms = NULL;
    size_t n_terms = 0u;
    size_t terms_cap = 0u;

    int rc = 0;
    for (int i = 2; i < argc; i++) {
        if (strcmp(argv[i], "--") == 0) {
            saw_sep = true;
            file_start = i + 1;
            break;
        }
        if (strcmp(argv[i], "--max-hits") == 0) {
            if (i + 1 >= argc || !parse_positive_size(argv[++i], &max_hits)) {
                fprintf(stderr, "smort-accel: invalid --max-hits\n");
                rc = 2;
                goto cleanup_terms;
            }
            if (max_hits > SMORT_LITERAL_CAP_MAX_HITS) {
                max_hits = SMORT_LITERAL_CAP_MAX_HITS;
            }
        } else if (strcmp(argv[i], "--max-per-file") == 0) {
            if (i + 1 >= argc || !parse_positive_size(argv[++i], &max_per_file)) {
                fprintf(stderr, "smort-accel: invalid --max-per-file\n");
                rc = 2;
                goto cleanup_terms;
            }
            if (max_per_file > SMORT_LITERAL_CAP_MAX_HITS) {
                max_per_file = SMORT_LITERAL_CAP_MAX_HITS;
            }
        } else if (strcmp(argv[i], "--term") == 0) {
            if (i + 1 >= argc) {
                fprintf(stderr, "smort-accel: missing value for --term\n");
                rc = 2;
                goto cleanup_terms;
            }
            const char *raw_t = argv[++i];
            size_t tlen = strlen(raw_t);
            if (tlen == 0u) {
                continue;
            }
            uint8_t *low_t = (uint8_t *)malloc(tlen);
            if (low_t == NULL) {
                fprintf(stderr, "smort-accel: out of memory\n");
                rc = 1;
                goto cleanup_terms;
            }
            for (size_t k = 0u; k < tlen; k++) {
                low_t[k] = ASCII_LOWER_LUT[(uint8_t)raw_t[k]];
            }
            /* Deduplicate case-insensitively so distinct matched-term scoring stays accurate. */
            bool dup = false;
            for (size_t e = 0u; e < n_terms; e++) {
                if (terms[e].len == tlen && memcmp(terms[e].low, low_t, tlen) == 0) {
                    dup = true;
                    break;
                }
            }
            if (dup) {
                free(low_t);
                continue;
            }
            if (n_terms == terms_cap) {
                size_t next_cap = (terms_cap == 0u) ? 8u : terms_cap * 2u;
                literal_term *nt = (literal_term *)realloc(terms, next_cap * sizeof(literal_term));
                if (nt == NULL) {
                    free(low_t);
                    fprintf(stderr, "smort-accel: out of memory\n");
                    rc = 1;
                    goto cleanup_terms;
                }
                terms = nt;
                terms_cap = next_cap;
            }
            terms[n_terms].low = low_t;
            terms[n_terms].len = tlen;
            n_terms++;
        } else {
            fprintf(stderr, "smort-accel: unknown literal-search option '%s'\n", argv[i]);
            rc = 2;
            goto cleanup_terms;
        }
    }

    if (!saw_sep || n_terms == 0u) {
        fprintf(stderr, "Usage: smort-accel literal-search [--max-hits N] [--max-per-file M] --term <t1> [--term <t2> ...] -- <file1> [file2 ...]\n");
        rc = 2;
        goto cleanup_terms;
    }

    size_t eff_per_file = (max_per_file < max_hits) ? max_per_file : max_hits;
    literal_hit *global_hits = (literal_hit *)calloc(max_hits, sizeof(literal_hit));
    literal_hit *file_hits = (literal_hit *)calloc(eff_per_file, sizeof(literal_hit));
    size_t *matched_term_idx = (size_t *)malloc(n_terms * sizeof(size_t));
    if (global_hits == NULL || file_hits == NULL || matched_term_idx == NULL) {
        fprintf(stderr, "smort-accel: out of memory\n");
        free(global_hits);
        free(file_hits);
        free(matched_term_idx);
        rc = 1;
        goto cleanup_terms;
    }

    size_t global_len = 0u;
    byte_buf raw = {NULL, 0u, 0u};
    byte_buf low = {NULL, 0u, 0u};

    for (int f = file_start; f < argc; f++) {
        /* Exact early stop: global buffer full with maximum possible distinct-term score. */
        if (global_len == max_hits && global_hits[global_len - 1u].score >= (uint32_t)n_terms) {
            break;
        }

        bool skipped = false;
        if (!read_file_for_literal_search(argv[f], &raw, &skipped)) {
            fprintf(stderr, "smort-accel: out of memory\n");
            rc = 1;
            break;
        }
        if (skipped || raw.len == 0u) {
            continue;
        }
        if (!byte_buf_reserve(&low, raw.len)) {
            fprintf(stderr, "smort-accel: out of memory\n");
            rc = 1;
            break;
        }
        const uint8_t *rptr = raw.data;
        uint8_t *lptr = low.data;
        size_t flen = raw.len;
        for (size_t k = 0u; k < flen; k++) {
            lptr[k] = ASCII_LOWER_LUT[rptr[k]];
        }

        /* Whole-file SIMD memchr pre-screen: skip non-matching files without splitting lines. */
        size_t n_file_terms = 0u;
        size_t min_tlen = SIZE_MAX;
        for (size_t t = 0u; t < n_terms; t++) {
            if (contains_lower(lptr, flen, (const char *)terms[t].low, terms[t].len)) {
                matched_term_idx[n_file_terms++] = t;
                if (terms[t].len < min_tlen) {
                    min_tlen = terms[t].len;
                }
            }
        }
        if (n_file_terms == 0u) {
            continue;
        }
        /* Exact file-level prune: later file cannot displace full global_hits with higher/equal score. */
        if (global_len == max_hits && (uint32_t)n_file_terms <= global_hits[global_len - 1u].score) {
            continue;
        }

        size_t file_hits_len = 0u;
        size_t file_idx = (size_t)(f - file_start);
        uint64_t line_no = 1u;
        size_t pos = 0u;

        while (pos < flen) {
            const uint8_t *nl_ptr = (const uint8_t *)memchr(lptr + pos, '\n', flen - pos);
            size_t line_end = (nl_ptr != NULL) ? (size_t)(nl_ptr - lptr) : flen;
            size_t content_end = line_end;
            if (content_end > pos && lptr[content_end - 1u] == '\r') {
                content_end--;
            }
            size_t line_len = content_end - pos;
            if (line_len >= min_tlen) {
                uint32_t score = 0u;
                for (size_t mt = 0u; mt < n_file_terms; mt++) {
                    const literal_term *lt = &terms[matched_term_idx[mt]];
                    if (line_len >= lt->len &&
                        contains_lower(lptr + pos, line_len, (const char *)lt->low, lt->len)) {
                        score++;
                    }
                }
                if (score > 0u) {
                    bool worth_keeping = (file_hits_len < eff_per_file) ||
                                         (score > file_hits[file_hits_len - 1u].score);
                    if (worth_keeping && global_len == max_hits &&
                        score <= global_hits[global_len - 1u].score) {
                        worth_keeping = false;
                    }
                    if (worth_keeping) {
                        literal_hit cand;
                        cand.file = argv[f];
                        cand.file_idx = file_idx;
                        cand.line = line_no;
                        cand.score = score;
                        redact_snippet_line(rptr + pos, line_len, cand.snippet);
                        insert_sorted_hit(file_hits, &file_hits_len, eff_per_file, &cand);
                        if (file_hits_len == eff_per_file &&
                            file_hits[file_hits_len - 1u].score >= (uint32_t)n_file_terms) {
                            break;
                        }
                    }
                }
            }
            if (nl_ptr == NULL) {
                break;
            }
            pos = line_end + 1u;
            line_no++;
        }

        for (size_t h = 0u; h < file_hits_len; h++) {
            insert_sorted_hit(global_hits, &global_len, max_hits, &file_hits[h]);
        }
    }

    if (rc == 0) {
        fputs("{\"hits\":[", stdout);
        for (size_t h = 0u; h < global_len; h++) {
            if (h > 0u) {
                fputc(',', stdout);
            }
            fputs("{\"file\":", stdout);
            json_write_escaped(stdout, global_hits[h].file);
            fprintf(stdout, ",\"line\":%llu,\"score\":%u,\"snippet\":",
                    (unsigned long long)global_hits[h].line,
                    (unsigned int)global_hits[h].score);
            json_write_escaped(stdout, global_hits[h].snippet);
            fputc('}', stdout);
        }
        fputs("]}\n", stdout);
        rc = finish_stdout(0);
    }

    free(raw.data);
    free(low.data);
    free(global_hits);
    free(file_hits);
    free(matched_term_idx);

cleanup_terms:
    for (size_t t = 0u; t < n_terms; t++) {
        free(terms[t].low);
    }
    free(terms);
    return rc;
}

static uint64_t count_newlines_memchr(const uint8_t *data, size_t len) {
    uint64_t nl = 0u;
    const uint8_t *p = data;
    const uint8_t *end = data + len;
    while (p < end) {
        const uint8_t *hit = (const uint8_t *)memchr(p, '\n', (size_t)(end - p));
        if (hit == NULL) {
            break;
        }
        nl++;
        p = hit + 1u;
    }
    return nl;
}

static int cmd_bench_scan(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "Usage: smort-accel bench-scan <file...>\n");
        return 2;
    }

    byte_buf raw = {NULL, 0u, 0u};
    byte_buf stripped = {NULL, 0u, 0u};
    uint64_t total_files = 0u;
    uint64_t total_bytes = 0u;
    uint64_t total_lines = 0u;
    uint64_t total_hits = 0u;
    uint8_t digest_xor[32] = {0};
    int rc = 0;

    for (int i = 2; i < argc; i++) {
        if (!read_file_into_buf(argv[i], &raw)) {
            rc = 1;
            continue;
        }
        if (raw.len > 0u && !byte_buf_reserve(&stripped, raw.len)) {
            fprintf(stderr, "smort-accel: out of memory\n");
            rc = 1;
            break;
        }

        /* 1. SHA-256 over raw file bytes */
        sha256_ctx ctx;
        uint8_t digest[32];
        sha256_init(&ctx);
        if (raw.len > 0u) {
            sha256_update(&ctx, raw.data, raw.len);
        }
        if (!sha256_final(&ctx, digest)) {
            fprintf(stderr, "smort-accel: SHA-256 length overflow on '%s'\n", argv[i]);
            rc = 1;
            continue;
        }
        for (size_t k = 0u; k < 32u; k++) {
            digest_xor[k] ^= digest[k];
        }

        /* 2. Comment-strip preserving exact line count; count lines from stripped output
         *    so the optimizer must genuinely materialize the stripped buffer. */
        lang_rules rules = classify_ext(argv[i], true);
        uint64_t nl = 0u;
        if (raw.len > 0u) {
            size_t stripped_len = strip_comments_buf(raw.data, raw.len, &rules, stripped.data, NULL);
            nl = count_newlines_memchr(stripped.data, stripped_len);
        }
        uint64_t file_lines = nl;
        if (raw.len > 0u && raw.data[raw.len - 1u] != '\n') {
            file_lines++;
        }

        /* 3. High-entropy secret scan */
        uint64_t hits = entropy_scan_buf(raw.data, raw.len, argv[i], false);

        total_files++;
        total_bytes += (uint64_t)raw.len;
        total_lines += file_lines;
        total_hits += hits;
    }

    char hex[65];
    digest_to_hex(digest_xor, hex);
    printf("{\"files\":%llu,\"bytes\":%llu,\"lines\":%llu,\"entropy_hits\":%llu,\"digest_xor\":\"%s\"}\n",
           (unsigned long long)total_files,
           (unsigned long long)total_bytes,
           (unsigned long long)total_lines,
           (unsigned long long)total_hits,
           hex);

    free(raw.data);
    free(stripped.data);
    return finish_stdout(rc);
}

static int cmd_batch_strip(int argc, char **argv) {
    size_t max_bytes = SMORT_BATCH_DEFAULT_MAX_BYTES;
    bool emit_both = false;
    bool saw_sep = false;
    int file_start = 2;

    while (file_start < argc) {
        if (strcmp(argv[file_start], "--") == 0) {
            saw_sep = true;
            file_start++;
            break;
        }
        if (strcmp(argv[file_start], "--max-bytes") == 0) {
            if (file_start + 1 >= argc || !parse_positive_size(argv[file_start + 1], &max_bytes)) {
                fprintf(stderr, "smort-accel: invalid --max-bytes\n");
                return 2;
            }
            if (max_bytes > SMORT_BATCH_CAP_MAX_BYTES) {
                max_bytes = SMORT_BATCH_CAP_MAX_BYTES;
            }
            file_start += 2;
        } else if (strcmp(argv[file_start], "--both") == 0) {
            emit_both = true;
            file_start++;
        } else if (argv[file_start][0] == '-' && argv[file_start][1] != '\0') {
            fprintf(stderr, "smort-accel: unknown batch-strip option '%s'\n", argv[file_start]);
            return 2;
        } else {
            break;
        }
    }

    if (!saw_sep && file_start >= argc) {
        fprintf(stderr, "Usage: smort-accel batch-strip [--max-bytes N] [--both] [--] <file1> [file2 ...]\n");
        return 2;
    }

    (void)setvbuf(stdout, NULL, _IOFBF, SMORT_CHUNK_SIZE);

    byte_buf raw = {NULL, 0u, 0u};
    byte_buf clean_buf = {NULL, 0u, 0u};
    byte_buf blank_buf = {NULL, 0u, 0u};
    byte_buf out_line = {NULL, 0u, 0u};
    int rc = 0;

    for (int f = file_start; f < argc; f++) {
        const char *path = argv[f];
        const char *skip_reason = NULL;
        if (!read_file_for_batch_strip(path, &raw, max_bytes, &skip_reason)) {
            fprintf(stderr, "smort-accel: out of memory\n");
            rc = 1;
            break;
        }
        if (skip_reason != NULL) {
            out_line.len = 0u;
            const char *tail = emit_both
                ? ",\"bytes\":0,\"lines\":0,\"sha256\":\"\",\"code\":\"\",\"blank\":\"\"}\n"
                : ",\"bytes\":0,\"lines\":0,\"sha256\":\"\",\"code\":\"\"}\n";
            if (!byte_buf_append(&out_line, "{\"file\":", 8u) ||
                !json_append_escaped_bytes(&out_line, (const uint8_t *)path, strlen(path)) ||
                !byte_buf_append(&out_line, ",\"ok\":false,\"skipped\":true,\"reason\":", 36u) ||
                !json_append_escaped_bytes(&out_line, (const uint8_t *)skip_reason, strlen(skip_reason)) ||
                !byte_buf_append(&out_line, tail, strlen(tail))) {
                fprintf(stderr, "smort-accel: out of memory\n");
                rc = 1;
                break;
            }
            if (fwrite(out_line.data, 1u, out_line.len, stdout) != out_line.len) {
                fprintf(stderr, "smort-accel: write error\n");
                rc = 1;
                break;
            }
            continue;
        }

        /* 1. FIPS 180-4 SHA-256 over raw file bytes */
        sha256_ctx ctx;
        uint8_t digest[32];
        sha256_init(&ctx);
        if (raw.len > 0u) {
            sha256_update(&ctx, raw.data, raw.len);
        }
        if (!sha256_final(&ctx, digest)) {
            out_line.len = 0u;
            const char *tail = emit_both
                ? ",\"ok\":false,\"skipped\":true,\"reason\":\"oversized\",\"bytes\":0,\"lines\":0,\"sha256\":\"\",\"code\":\"\",\"blank\":\"\"}\n"
                : ",\"ok\":false,\"skipped\":true,\"reason\":\"oversized\",\"bytes\":0,\"lines\":0,\"sha256\":\"\",\"code\":\"\"}\n";
            if (!byte_buf_append(&out_line, "{\"file\":", 8u) ||
                !json_append_escaped_bytes(&out_line, (const uint8_t *)path, strlen(path)) ||
                !byte_buf_append(&out_line, tail, strlen(tail))) {
                fprintf(stderr, "smort-accel: out of memory\n");
                rc = 1;
                break;
            }
            if (fwrite(out_line.data, 1u, out_line.len, stdout) != out_line.len) {
                fprintf(stderr, "smort-accel: write error\n");
                rc = 1;
                break;
            }
            continue;
        }
        char hex[65];
        digest_to_hex(digest, hex);

        /* 2. Line count from raw bytes (exact parity with bench-scan & Python splitlines on LF/CRLF) */
        uint64_t nl = (raw.len > 0u) ? count_newlines_memchr(raw.data, raw.len) : 0u;
        uint64_t file_lines = nl;
        if (raw.len > 0u && raw.data[raw.len - 1u] != '\n') {
            file_lines++;
        }

        /* 3. Language-aware comment stripping preserving exact '\n' line count */
        size_t clean_len = 0u;
        size_t blank_len = 0u;
        if (emit_both) {
            size_t need = raw.len * 2u + 16u;
            if (!byte_buf_reserve(&clean_buf, need) || !byte_buf_reserve(&blank_buf, need)) {
                fprintf(stderr, "smort-accel: out of memory\n");
                rc = 1;
                break;
            }
            ci_lang_kind lang = classify_ci_lang(path);
            strip_comments_both_buf(raw.data, raw.len, lang,
                                    clean_buf.data, &clean_len,
                                    blank_buf.data, &blank_len);
        } else if (raw.len > 0u) {
            if (!byte_buf_reserve(&clean_buf, raw.len)) {
                fprintf(stderr, "smort-accel: out of memory\n");
                rc = 1;
                break;
            }
            lang_rules rules = classify_ext(path, true);
            clean_len = strip_comments_buf(raw.data, raw.len, &rules, clean_buf.data, NULL);
        }

        char meta_buf[192];
        int meta_n = snprintf(meta_buf, sizeof(meta_buf),
                              ",\"ok\":true,\"skipped\":false,\"bytes\":%llu,\"lines\":%llu,\"sha256\":\"%s\",\"code\":",
                              (unsigned long long)raw.len,
                              (unsigned long long)file_lines,
                              hex);
        if (meta_n < 0 || (size_t)meta_n >= sizeof(meta_buf)) {
            fprintf(stderr, "smort-accel: internal format error\n");
            rc = 1;
            break;
        }
        out_line.len = 0u;
        if (!byte_buf_append(&out_line, "{\"file\":", 8u) ||
            !json_append_escaped_bytes(&out_line, (const uint8_t *)path, strlen(path)) ||
            !byte_buf_append(&out_line, meta_buf, (size_t)meta_n) ||
            !json_append_escaped_bytes(&out_line, clean_buf.data, clean_len) ||
            (emit_both && (!byte_buf_append(&out_line, ",\"blank\":", 9u) ||
                           !json_append_escaped_bytes(&out_line, blank_buf.data, blank_len))) ||
            !byte_buf_append(&out_line, "}\n", 2u)) {
            fprintf(stderr, "smort-accel: out of memory\n");
            rc = 1;
            break;
        }
        if (fwrite(out_line.data, 1u, out_line.len, stdout) != out_line.len) {
            fprintf(stderr, "smort-accel: write error\n");
            rc = 1;
            break;
        }
    }

    free(raw.data);
    free(clean_buf.data);
    free(blank_buf.data);
    free(out_line.data);
    return finish_stdout(rc);
}

static void print_usage(void) {
    fprintf(stderr,
            "Usage: smort-accel <command> [args...]\n"
            "Commands:\n"
            "  version                 Print engine capability JSON\n"
            "  strip-comments <ext>    Strip comments from stdin to stdout\n"
            "  sha256 <file...>        Compute FIPS 180-4 SHA-256 digests\n"
            "  entropy-scan <file...>  Scan for high-entropy secret tokens\n"
            "  bench-scan <file...>    Single-pass SHA-256 + strip + entropy summary\n"
            "  literal-search ...      Case-insensitive multi-term search with secret redaction\n"
            "  batch-strip ...         Single-pass SHA-256 + comment-strip NDJSON over files\n");
}

int main(int argc, char **argv) {
    if (argc < 2) {
        print_usage();
        return 2;
    }
    const char *cmd = argv[1];
    if (strcmp(cmd, "version") == 0) {
        return cmd_version();
    }
    if (strcmp(cmd, "strip-comments") == 0) {
        return cmd_strip_comments(argc, argv);
    }
    if (strcmp(cmd, "sha256") == 0) {
        return cmd_sha256(argc, argv);
    }
    if (strcmp(cmd, "entropy-scan") == 0) {
        return cmd_entropy_scan(argc, argv);
    }
    if (strcmp(cmd, "bench-scan") == 0) {
        return cmd_bench_scan(argc, argv);
    }
    if (strcmp(cmd, "literal-search") == 0) {
        return cmd_literal_search(argc, argv);
    }
    if (strcmp(cmd, "batch-strip") == 0) {
        return cmd_batch_strip(argc, argv);
    }
    fprintf(stderr, "smort-accel: unknown command '%s'\n", cmd);
    print_usage();
    return 2;
}
