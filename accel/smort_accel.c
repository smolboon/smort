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

static void json_write_escaped(FILE *fp, const char *s) {
    fputc('"', fp);
    for (const unsigned char *p = (const unsigned char *)s; *p != '\0'; p++) {
        unsigned char c = *p;
        switch (c) {
            case '"':  fputs("\\\"", fp); break;
            case '\\': fputs("\\\\", fp); break;
            case '\b': fputs("\\b", fp);  break;
            case '\f': fputs("\\f", fp);  break;
            case '\n': fputs("\\n", fp);  break;
            case '\r': fputs("\\r", fp);  break;
            case '\t': fputs("\\t", fp);  break;
            default:
                if (c < 0x20u) {
                    fprintf(fp, "\\u%04x", (unsigned int)c);
                } else {
                    fputc((int)c, fp);
                }
                break;
        }
    }
    fputc('"', fp);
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
        {"yield", 5u}, {"await", 5u}, {"else", 4u}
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
                    if (!r->sh_quotes) {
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

static bool check_candidate_token(const uint8_t *tok, size_t len,
                                  const char *file_path, uint64_t line_no,
                                  bool emit_json) {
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
    if (ent < SMORT_ENTROPY_THRESHOLD) {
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

static uint64_t scan_url_word(const uint8_t *w, size_t len, size_t sep,
                              const char *file_path, uint64_t line_no,
                              bool emit_json) {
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
        return check_candidate_token(w + auth_start, at_pos - auth_start,
                                     file_path, line_no, emit_json) ? 1u : 0u;
    }
    uint64_t hits = 0u;
    if (colon_pos > auth_start &&
        check_candidate_token(w + auth_start, colon_pos - auth_start,
                              file_path, line_no, emit_json)) {
        hits++;
    }
    if (at_pos > colon_pos + 1u &&
        check_candidate_token(w + colon_pos + 1u, at_pos - (colon_pos + 1u),
                              file_path, line_no, emit_json)) {
        hits++;
    }
    return hits;
}

static uint64_t scan_word_for_entropy(const uint8_t *w, size_t len,
                                      const char *file_path, uint64_t line_no,
                                      bool emit_json) {
    if (len < SMORT_ENTROPY_MIN_LEN) {
        return 0u;
    }

    /* Check URLs: skip URLs without credentials; inspect credential part if user:pass@host present. */
    size_t sep = find_url_scheme_sep(w, len);
    if (sep < len) {
        return scan_url_word(w, len, sep, file_path, line_no, emit_json);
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
                uint64_t lhs_hit = check_candidate_token(w, pos, file_path, line_no, emit_json) ? 1u : 0u;
                return lhs_hit + scan_url_word(rhs, rhs_len, rhs_sep, file_path, line_no, emit_json);
            }
        }
    }

    /* Fast path: no ':' and no '=' anywhere in word -> check single token directly. */
    if (eq_ptr == NULL && colon_ptr == NULL) {
        return check_candidate_token(w, len, file_path, line_no, emit_json) ? 1u : 0u;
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
                if (check_candidate_token(w + seg_start, k - seg_start,
                                          file_path, line_no, emit_json)) {
                    hits++;
                }
            }
            seg_start = k + 1u;
        }
    }
    return hits;
}

static uint64_t entropy_scan_buf(const uint8_t *buf, size_t len,
                                 const char *file_path, bool emit_json) {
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
            hits += scan_word_for_entropy(buf + start, i - start,
                                          file_path, line_no, emit_json);
        }
    }
    return hits;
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
    puts("{\"engine\":\"smort-accel\",\"lang\":\"c23\",\"ops\":[\"version\",\"strip-comments\",\"sha256\",\"entropy-scan\",\"bench-scan\"]}");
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
    if (argc < 3) {
        fprintf(stderr, "Usage: smort-accel entropy-scan <file...>\n");
        return 2;
    }
    byte_buf buf = {NULL, 0u, 0u};
    int rc = 0;

    for (int i = 2; i < argc; i++) {
        if (!read_file_into_buf(argv[i], &buf)) {
            rc = 1;
            continue;
        }
        (void)entropy_scan_buf(buf.data, buf.len, argv[i], true);
    }

    free(buf.data);
    return finish_stdout(rc);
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

static void print_usage(void) {
    fprintf(stderr,
            "Usage: smort-accel <command> [args...]\n"
            "Commands:\n"
            "  version                 Print engine capability JSON\n"
            "  strip-comments <ext>    Strip comments from stdin to stdout\n"
            "  sha256 <file...>        Compute FIPS 180-4 SHA-256 digests\n"
            "  entropy-scan <file...>  Scan for high-entropy secret tokens\n"
            "  bench-scan <file...>    Single-pass SHA-256 + strip + entropy summary\n");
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
    fprintf(stderr, "smort-accel: unknown command '%s'\n", cmd);
    print_usage();
    return 2;
}
