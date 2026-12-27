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
 * Portable ASCII helpers (no POSIX strcasecmp / strdup)
 * ========================================================================= */

static unsigned char ascii_tolower(unsigned char c) {
    if (c >= (unsigned char)'A' && c <= (unsigned char)'Z') {
        return (unsigned char)(c + ('a' - 'A'));
    }
    return c;
}

static bool ascii_is_alnum_or_us(unsigned char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
           (c >= '0' && c <= '9') || c == '_';
}

static bool ascii_is_hex(unsigned char c) {
    return (c >= '0' && c <= '9') ||
           (c >= 'a' && c <= 'f') ||
           (c >= 'A' && c <= 'F');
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

typedef struct {
    uint32_t state[8];
    uint64_t total_bytes;
    uint8_t buffer[64];
    size_t buflen;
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

static uint32_t rotr32(uint32_t x, unsigned int n) {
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
}

static void sha256_transform(sha256_ctx *ctx, const uint8_t block[64]) {
    uint32_t w[64];
    for (size_t i = 0; i < 16; i++) {
        size_t j = i * 4u;
        w[i] = ((uint32_t)block[j] << 24) |
               ((uint32_t)block[j + 1u] << 16) |
               ((uint32_t)block[j + 2u] << 8) |
               ((uint32_t)block[j + 3u]);
    }
    for (size_t i = 16; i < 64; i++) {
        uint32_t s0 = rotr32(w[i - 15u], 7u) ^ rotr32(w[i - 15u], 18u) ^ (w[i - 15u] >> 3);
        uint32_t s1 = rotr32(w[i - 2u], 17u) ^ rotr32(w[i - 2u], 19u) ^ (w[i - 2u] >> 10);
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

    for (size_t i = 0; i < 64; i++) {
        uint32_t S1 = rotr32(e, 6u) ^ rotr32(e, 11u) ^ rotr32(e, 25u);
        uint32_t ch = (e & f) ^ ((~e) & g);
        uint32_t temp1 = h + S1 + ch + SHA256_K[i] + w[i];
        uint32_t S0 = rotr32(a, 2u) ^ rotr32(a, 13u) ^ rotr32(a, 22u);
        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t temp2 = S0 + maj;

        h = g;
        g = f;
        f = e;
        e = d + temp1;
        d = c;
        c = b;
        b = a;
        a = temp1 + temp2;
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

static void sha256_update(sha256_ctx *ctx, const uint8_t *data, size_t len) {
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

    while (offset + 64u <= len) {
        sha256_transform(ctx, data + offset);
        offset += 64u;
    }

    if (offset < len) {
        ctx->buflen = len - offset;
        memcpy(ctx->buffer, data + offset, ctx->buflen);
    }
}

static void sha256_final(sha256_ctx *ctx, uint8_t digest[32]) {
    uint64_t bit_len = ctx->total_bytes * 8ULL;

    ctx->buffer[ctx->buflen++] = 0x80u;
    if (ctx->buflen > 56u) {
        memset(ctx->buffer + ctx->buflen, 0, 64u - ctx->buflen);
        sha256_transform(ctx, ctx->buffer);
        ctx->buflen = 0u;
    }
    memset(ctx->buffer + ctx->buflen, 0, 56u - ctx->buflen);

    for (int i = 0; i < 8; i++) {
        ctx->buffer[56 + i] = (uint8_t)((bit_len >> (56 - i * 8)) & 0xffu);
    }
    sha256_transform(ctx, ctx->buffer);

    for (size_t i = 0; i < 8; i++) {
        digest[i * 4u]      = (uint8_t)((ctx->state[i] >> 24) & 0xffu);
        digest[i * 4u + 1u] = (uint8_t)((ctx->state[i] >> 16) & 0xffu);
        digest[i * 4u + 2u] = (uint8_t)((ctx->state[i] >> 8) & 0xffu);
        digest[i * 4u + 3u] = (uint8_t)(ctx->state[i] & 0xffu);
    }
}

static void digest_to_hex(const uint8_t digest[32], char hex[65]) {
    static const char HEX[] = "0123456789abcdef";
    for (size_t i = 0; i < 32; i++) {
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

    sha256_ctx ctx;
    sha256_init(&ctx);
    for (;;) {
        size_t n = fread(chunk_buf, 1u, SMORT_CHUNK_SIZE, fp);
        if (n > 0u) {
            sha256_update(&ctx, chunk_buf, n);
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
    sha256_final(&ctx, digest);
    return true;
}

/* =========================================================================
 * Comment Stripping (exact \n line count preservation)
 * ========================================================================= */

typedef struct {
    bool slash_line;
    bool slash_block;
    bool nested_block;
    bool hash_line;
    bool sql_dash;
    bool sql_quotes;
    bool py_triple;
    bool backtick_raw;
    bool backtick_tpl;
    bool rs_syntax;
    bool cpp_digits;
    bool sh_quotes;
    bool c_strings;
} lang_rules;

static void normalize_ext(const char *input, char out[24]) {
    const char *base = input;
    for (const char *p = input; *p != '\0'; p++) {
        if (*p == '/' || *p == '\\') {
            base = p + 1;
        }
    }
    const char *dot = strrchr(base, '.');
    const char *src = (dot != NULL) ? dot : base;
    size_t idx = 0u;
    if (src[0] != '.' && src[0] != '\0') {
        out[idx++] = '.';
    }
    for (size_t i = 0; src[i] != '\0' && idx < 23u; i++) {
        out[idx++] = (char)ascii_tolower((unsigned char)src[i]);
    }
    out[idx] = '\0';
}

static lang_rules classify_ext(const char *ext_or_path) {
    char ext[24];
    normalize_ext(ext_or_path, ext);

    lang_rules r;
    memset(&r, 0, sizeof(r));

    if (strcmp(ext, ".c") == 0 || strcmp(ext, ".h") == 0 ||
        strcmp(ext, ".java") == 0 || strcmp(ext, ".cs") == 0 ||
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
               strcmp(ext, ".mjs") == 0 || strcmp(ext, ".cjs") == 0) {
        r.slash_line = true;
        r.slash_block = true;
        r.c_strings = true;
        r.backtick_tpl = true;
    } else if (strcmp(ext, ".php") == 0) {
        r.slash_line = true;
        r.slash_block = true;
        r.hash_line = true;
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

static bool is_rust_char_literal_start(const uint8_t *src, size_t len, size_t i) {
    /* Distinguish Rust/Blood char literals ('x', '\n', '\u{...}') from lifetimes ('a, 'static). */
    if (i + 1u >= len) {
        return false;
    }
    uint8_t next = src[i + 1u];
    if (next == '\\') {
        return true;
    }
    if (next == '\n' || next == '\r' || next == '\'') {
        return false;
    }
    /* Single ASCII char followed by closing quote: 'c' */
    if ((next & 0x80u) == 0u) {
        return (i + 2u < len && src[i + 2u] == '\'');
    }
    /* Single UTF-8 scalar (2..4 bytes) followed by closing quote */
    size_t width = 0u;
    if ((next & 0xe0u) == 0xc0u) {
        width = 2u;
    } else if ((next & 0xf0u) == 0xe0u) {
        width = 3u;
    } else if ((next & 0xf8u) == 0xf0u) {
        width = 4u;
    } else {
        return false;
    }
    return (i + 1u + width < len && src[i + 1u + width] == '\'');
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

static size_t strip_comments_buf(const uint8_t *src, size_t len, const lang_rules *r,
                                 uint8_t *out, uint64_t *out_newlines) {
    size_t o = 0u;
    size_t i = 0u;
    uint64_t nl = 0u;

    int block_depth = 0;
    uint8_t str_delim = 0u;       /* '"', '\'', '`' */
    bool str_triple = false;      /* Python """ or ''' */
    bool str_raw_rs = false;      /* Rust r#"..."# */
    size_t rs_hashes = 0u;
    int tpl_braces[64];
    int tpl_depth = 0;

    while (i < len) {
        uint8_t ch = src[i];
        uint8_t nxt = (i + 1u < len) ? src[i + 1u] : 0u;

        /* 1. Inside block comment */
        if (block_depth > 0) {
            if (r->nested_block && ch == '/' && nxt == '*') {
                block_depth++;
                i += 2u;
            } else if (ch == '*' && nxt == '/') {
                block_depth--;
                if (block_depth == 0) {
                    out[o++] = ' ';
                }
                i += 2u;
            } else {
                if (ch == '\n') {
                    out[o++] = '\n';
                    nl++;
                }
                i++;
            }
            continue;
        }

        /* 2. Inside Rust raw string r#"..."# */
        if (str_raw_rs) {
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

        /* 3. Inside Python triple-quoted string */
        if (str_triple) {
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
            if (r->sql_quotes && (str_delim == '\'' || str_delim == '"')) {
                if (ch == str_delim && nxt == str_delim) {
                    out[o++] = ch;
                    out[o++] = nxt;
                    i += 2u;
                    continue;
                }
                out[o++] = ch;
                if (ch == '\n') {
                    nl++;
                } else if (ch == str_delim) {
                    str_delim = 0u;
                }
                i++;
                continue;
            }
            if (r->backtick_raw && str_delim == '`') {
                out[o++] = ch;
                if (ch == '\n') {
                    nl++;
                } else if (ch == '`') {
                    str_delim = 0u;
                }
                i++;
                continue;
            }
            if (r->backtick_tpl && str_delim == '`') {
                if (ch == '\\' && i + 1u < len) {
                    out[o++] = ch;
                    out[o++] = nxt;
                    if (nxt == '\n') {
                        nl++;
                    }
                    i += 2u;
                    continue;
                }
                if (ch == '$' && nxt == '{' && tpl_depth < 64) {
                    out[o++] = '$';
                    out[o++] = '{';
                    tpl_braces[tpl_depth++] = 1;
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
                out[o++] = ch;
                if (ch == '\n') {
                    nl++;
                } else if (ch == '\'') {
                    str_delim = 0u;
                }
                i++;
                continue;
            }
            if (ch == '\\' && i + 1u < len) {
                out[o++] = ch;
                out[o++] = nxt;
                if (nxt == '\n') {
                    nl++;
                }
                i += 2u;
                continue;
            }
            out[o++] = ch;
            if (ch == '\n') {
                nl++;
                if (!r->sh_quotes) {
                    str_delim = 0u;
                }
            } else if (ch == str_delim) {
                str_delim = 0u;
            }
            i++;
            continue;
        }

        /* 5. Normal code state: JS template expression brace tracking */
        if (tpl_depth > 0) {
            if (ch == '{') {
                tpl_braces[tpl_depth - 1]++;
                out[o++] = ch;
                i++;
                continue;
            }
            if (ch == '}') {
                tpl_braces[tpl_depth - 1]--;
                out[o++] = ch;
                i++;
                if (tpl_braces[tpl_depth - 1] == 0) {
                    tpl_depth--;
                    str_delim = '`';
                }
                continue;
            }
        }

        /* 6. Line & block comments */
        if (r->slash_line && ch == '/' && nxt == '/') {
            i += 2u;
            while (i < len && src[i] != '\n') {
                if (src[i] == '\r' && i + 1u < len && src[i + 1u] == '\n') {
                    out[o++] = '\r';
                }
                i++;
            }
            continue;
        }
        if (r->slash_block && ch == '/' && nxt == '*') {
            block_depth = 1;
            i += 2u;
            continue;
        }
        if (r->hash_line && ch == '#') {
            i++;
            while (i < len && src[i] != '\n') {
                if (src[i] == '\r' && i + 1u < len && src[i + 1u] == '\n') {
                    out[o++] = '\r';
                }
                i++;
            }
            continue;
        }
        if (r->sql_dash && ch == '-' && nxt == '-') {
            i += 2u;
            while (i < len && src[i] != '\n') {
                if (src[i] == '\r' && i + 1u < len && src[i + 1u] == '\n') {
                    out[o++] = '\r';
                }
                i++;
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
        if (r->rs_syntax && (ch == 'r' || ch == 'b' || ch == 'c')) {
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
        if (r->sql_quotes && (ch == '\'' || ch == '"')) {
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
            if (r->cpp_digits && i > 0u && i + 1u < len &&
                isalnum((unsigned char)src[i - 1u]) &&
                isalnum((unsigned char)src[i + 1u])) {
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

static bool is_word_delim(uint8_t c) {
    return c <= ' ' || c == '"' || c == '\'' || c == '`' ||
           c == '(' || c == ')' || c == '[' || c == ']' ||
           c == '{' || c == '}' || c == '<' || c == '>' ||
           c == ',' || c == ';';
}

static bool is_pure_hex_token(const uint8_t *s, size_t len) {
    size_t start = 0u;
    if (len >= 2u && s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) {
        start = 2u;
    }
    if (start >= len) {
        return false;
    }
    for (size_t i = start; i < len; i++) {
        if (!ascii_is_hex(s[i])) {
            return false;
        }
    }
    return true;
}

static bool is_uuid_token(const uint8_t *s, size_t len) {
    /* Standard 8-4-4-4-12 UUID (36 chars) */
    if (len != 36u) {
        return false;
    }
    for (size_t i = 0; i < 36u; i++) {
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

static bool contains_ci(const uint8_t *hay, size_t hlen, const char *needle) {
    size_t nlen = strlen(needle);
    if (nlen == 0u || nlen > hlen) {
        return false;
    }
    size_t limit = hlen - nlen;
    for (size_t i = 0; i <= limit; i++) {
        size_t j = 0u;
        while (j < nlen &&
               ascii_tolower(hay[i + j]) == ascii_tolower((unsigned char)needle[j])) {
            j++;
        }
        if (j == nlen) {
            return true;
        }
    }
    return false;
}

static bool is_placeholder_token(const uint8_t *s, size_t len) {
    static const char *const PLACEHOLDERS[] = {
        "example",
        "placeholder",
        "dummy",
        "redacted",
        "changeme",
        "your_",
        "your-",
        "sample",
        "not_a_secret",
        "not-a-secret",
        "xxxx",
        "0000"
    };
    const size_t count = sizeof(PLACEHOLDERS) / sizeof(PLACEHOLDERS[0]);
    for (size_t i = 0; i < count; i++) {
        if (contains_ci(s, len, PLACEHOLDERS[i])) {
            return true;
        }
    }
    return false;
}

static int count_char_classes(const uint8_t *s, size_t len) {
    bool has_lower = false;
    bool has_upper = false;
    bool has_digit = false;
    bool has_sym = false;
    for (size_t i = 0; i < len; i++) {
        uint8_t c = s[i];
        if (c >= 'a' && c <= 'z') {
            has_lower = true;
        } else if (c >= 'A' && c <= 'Z') {
            has_upper = true;
        } else if (c >= '0' && c <= '9') {
            has_digit = true;
        } else {
            has_sym = true;
        }
    }
    return (int)has_lower + (int)has_upper + (int)has_digit + (int)has_sym;
}

static double shannon_entropy(const uint8_t *s, size_t len) {
    if (len == 0u) {
        return 0.0;
    }
    uint32_t counts[256] = {0};
    uint8_t seen[256];
    size_t n_seen = 0u;

    for (size_t i = 0; i < len; i++) {
        uint8_t b = s[i];
        if (counts[b] == 0u) {
            seen[n_seen++] = b;
        }
        counts[b]++;
    }

    double inv_n = 1.0 / (double)len;
    double h = 0.0;
    for (size_t i = 0; i < n_seen; i++) {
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
    if (is_pure_hex_token(tok, len)) {
        return false;
    }
    if (is_uuid_token(tok, len)) {
        return false;
    }
    if (is_placeholder_token(tok, len)) {
        return false;
    }
    if (count_char_classes(tok, len) < 2) {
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
    /* Return index of "://" if valid URI scheme precedes it, else len. */
    for (size_t i = 1u; i + 2u < len; i++) {
        if (w[i] == ':' && w[i + 1u] == '/' && w[i + 2u] == '/') {
            bool valid_scheme = (w[0] >= 'a' && w[0] <= 'z') || (w[0] >= 'A' && w[0] <= 'Z');
            for (size_t j = 1u; j < i && valid_scheme; j++) {
                uint8_t c = w[j];
                valid_scheme = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                               (c >= '0' && c <= '9') || c == '+' || c == '-' || c == '.';
            }
            if (valid_scheme) {
                return i;
            }
        }
    }
    return len;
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
        size_t auth_start = sep + 3u;
        size_t auth_end = auth_start;
        while (auth_end < len && w[auth_end] != '/' && w[auth_end] != '?' && w[auth_end] != '#') {
            auth_end++;
        }
        size_t at_pos = auth_end;
        for (size_t k = auth_start; k < auth_end; k++) {
            if (w[k] == '@') {
                at_pos = k;
                break;
            }
        }
        if (at_pos == auth_end) {
            return 0u; /* URL without creds -> skip */
        }
        size_t cred_start = auth_start;
        for (size_t k = auth_start; k < at_pos; k++) {
            if (w[k] == ':') {
                cred_start = k + 1u;
                break;
            }
        }
        return check_candidate_token(w + cred_start, at_pos - cred_start,
                                     file_path, line_no, emit_json) ? 1u : 0u;
    }

    /* Split on assignment '=' (not trailing base64 '=' padding) and ':' */
    uint64_t hits = 0u;
    size_t seg_start = 0u;
    for (size_t k = 0u; k <= len; k++) {
        bool is_split = (k == len);
        if (!is_split && w[k] == ':') {
            is_split = true;
        } else if (!is_split && w[k] == '=') {
            /* Split on '=' only if non-'=' chars follow (preserves trailing base64 '=' / '=='). */
            bool only_trailing_eq = true;
            for (size_t m = k + 1u; m < len; m++) {
                if (w[m] != '=') {
                    only_trailing_eq = false;
                    break;
                }
            }
            if (!only_trailing_eq) {
                is_split = true;
            }
        }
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

static uint64_t entropy_scan_line(const uint8_t *line, size_t len,
                                  const char *file_path, uint64_t line_no,
                                  bool emit_json) {
    uint64_t hits = 0u;
    size_t i = 0u;
    while (i < len) {
        while (i < len && is_word_delim(line[i])) {
            i++;
        }
        size_t start = i;
        while (i < len && !is_word_delim(line[i])) {
            i++;
        }
        if (i > start) {
            hits += scan_word_for_entropy(line + start, i - start,
                                          file_path, line_no, emit_json);
        }
    }
    return hits;
}

static uint64_t entropy_scan_buf(const uint8_t *buf, size_t len,
                                 const char *file_path, bool emit_json) {
    uint64_t hits = 0u;
    uint64_t line_no = 1u;
    size_t line_start = 0u;
    for (size_t i = 0u; i < len; i++) {
        if (buf[i] == '\n') {
            hits += entropy_scan_line(buf + line_start, i - line_start,
                                      file_path, line_no, emit_json);
            line_no++;
            line_start = i + 1u;
        }
    }
    if (line_start < len) {
        hits += entropy_scan_line(buf + line_start, len - line_start,
                                  file_path, line_no, emit_json);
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
            return false;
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
        if (!byte_buf_reserve(b, b->len + SMORT_CHUNK_SIZE)) {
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

static int cmd_version(void) {
    puts("{\"engine\":\"smort-accel\",\"lang\":\"c23\",\"ops\":[\"version\",\"strip-comments\",\"sha256\",\"entropy-scan\",\"bench-scan\"]}");
    return 0;
}

static int cmd_strip_comments(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "Usage: smort-accel strip-comments <ext>\n");
        return 2;
    }
    lang_rules rules = classify_ext(argv[2]);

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
    return 0;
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
    return rc;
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
    return rc;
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
        sha256_final(&ctx, digest);
        for (size_t k = 0u; k < 32u; k++) {
            digest_xor[k] ^= digest[k];
        }

        /* 2. Comment-strip preserving exact line count; count lines from stripped output
         *    so the optimizer must genuinely materialize the stripped buffer. */
        lang_rules rules = classify_ext(argv[i]);
        uint64_t nl = 0u;
        if (raw.len > 0u) {
            size_t stripped_len = strip_comments_buf(raw.data, raw.len, &rules, stripped.data, NULL);
            for (size_t k = 0u; k < stripped_len; k++) {
                if (stripped.data[k] == '\n') {
                    nl++;
                }
            }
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
    return rc;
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
