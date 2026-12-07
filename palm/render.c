/* render.c - drawing on the Palm in the Palm OS 5.2 style. Included from main.c.
 * Draws into gBits (offscreen, RGB565, byte order gLE), a whole frame, then Present().
 * Screen: blue "TungStat" tab and "Page" popup trigger on top, bars/lists/graphs, page buttons and USB/BT below.
 * Portrait and landscape (rotated with the system button) use the same blocks in different layouts.
 * PC -> Palm  'S' n (id(1) value*10 int32)*n - sensor values (TungStat). */
#include "assets.h"
#include "hot_assets.h"

/* metric ids - same order as METRIC_IDS in the PC program (tungstat.py) */
enum { M_CPU, M_CPUT, M_CLK, M_PWR, M_VCORE, M_SOC, M_IOD, M_DIMM, M_GPU, M_GPUT,
       M_GCLK, M_GPWR, M_RAM, M_FAN, M_NETD, M_NETU,
       M_C0, M_DIET = M_C0 + 8, M_CPWR, M_SPWR, M_FCLK, M_UCLK, M_DRR, M_DRW,
       M_GMJT, M_GMEM, M_GVOLT, M_GFAN, M_VRAM, M_GMCL, M_GVRP,
       M_D1, M_FAN0 = M_D1 + 12, M_FAN1, M_FAN3, M_CHIP, M_COUNT };
static Int32 gVal[M_COUNT];         /* value * 10 (VCORE/SOC/GPU voltage in mV) */
static Boolean gNative;             /* at least one 'S' packet arrived */
static UInt16 gTheme;               /* kept in the prefs for compatibility, unused */

typedef struct { UInt8 h, first, n; const UInt16 *off; const UInt8 *w, *data; const char *chars; } Font;
static Font fBig = {F38_H, 0, 0, F38_off, F38_w, NULL, F38_chars};
static Font fMid = {F22_H, 0, 0, F22_off, F22_w, NULL, F22_chars};
static Font fSmall = {F14_H, F14_FIRST, F14_N, F14_off, F14_w, NULL, NULL};
static Font fB17 = {B17_H, B17_FIRST, B17_N, B17_off, B17_w, NULL, NULL};
static Font fR17 = {R17_H, R17_FIRST, R17_N, R17_off, R17_w, NULL, NULL};
static Font fB24 = {B24_H, B24_FIRST, B24_N, B24_off, B24_w, NULL, NULL};
#define NFONT 6
static MemHandle gFontH[NFONT];

/* glyphs live in 'Font' resources (68k globals are limited to 32 KB); a missing resource just disables that font */
static Boolean FontsInit(void)
{
    static const UInt16 ids[NFONT] = {F38_RES, F22_RES, F14_RES, B17_RES, R17_RES, B24_RES};
    Font *f[NFONT];
    Int16 i;
    f[0] = &fBig; f[1] = &fMid; f[2] = &fSmall; f[3] = &fB17; f[4] = &fR17; f[5] = &fB24;
    for (i = 0; i < NFONT; i++) {
        gFontH[i] = DmGetResource('Font', ids[i]);
        if (gFontH[i]) f[i]->data = (const UInt8 *)MemHandleLock(gFontH[i]);
    }
    return true;
}

static void FontsFree(void)
{
    Int16 i;
    for (i = 0; i < NFONT; i++)
        if (gFontH[i]) { MemHandleUnlock(gFontH[i]); DmReleaseResource(gFontH[i]); gFontH[i] = NULL; }
}

/* ---------- pixels ---------- */
static void Put(UInt8 *p, UInt16 c)
{
    if (gLE) { p[0] = (UInt8)c; p[1] = c >> 8; }
    else     { p[0] = c >> 8; p[1] = (UInt8)c; }
}

static UInt16 Get(const UInt8 *p)
{
    return gLE ? (p[0] | (p[1] << 8)) : ((p[0] << 8) | p[1]);
}

static UInt16 Mix(UInt16 bg, UInt16 fg, UInt16 a /* 0..15 */)
{
    UInt16 r = ((bg >> 11) * (15 - a) + (fg >> 11) * a) / 15;
    UInt16 g = (((bg >> 5) & 63) * (15 - a) + ((fg >> 5) & 63) * a) / 15;
    UInt16 b = ((bg & 31) * (15 - a) + (fg & 31) * a) / 15;
    return (r << 11) | (g << 5) | b;
}

static void Rect(Int16 x, Int16 y, Int16 w, Int16 h, UInt16 c)
{
    Int16 i, j;
    UInt8 hi, lo;
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > SCR_W) w = SCR_W - x;
    if (y + h > SCR_H) h = SCR_H - y;
    if (w <= 0 || h <= 0) return;
    hi = gLE ? (UInt8)c : c >> 8;
    lo = gLE ? c >> 8 : (UInt8)c;
    for (j = 0; j < h; j++) {
        UInt8 *p = gBits + (UInt32)(y + j) * gRowBytes + x * 2;
        i = 0;
        if (((UInt32)p & 2) && w) { *p++ = hi; *p++ = lo; i++; }
        {
            UInt32 *q = (UInt32 *)p, v2 = ((UInt32)hi << 24) | ((UInt32)lo << 16) | ((UInt32)hi << 8) | lo;
            for (; i + 1 < w; i += 2) *q++ = v2;
            p = (UInt8 *)q;
        }
        if (i < w) { *p++ = hi; *p++ = lo; }
    }
}

/* rounded rectangle: corners of radius r cut along a circle */
static void RFill(Int16 x, Int16 y, Int16 w, Int16 h, Int16 r, UInt16 c)
{
    Int16 j, d;
    if (r * 2 > h) r = h / 2;
    for (j = 0; j < h; j++) {
        Int16 dy = (j < r) ? r - j : (j >= h - r ? j - (h - r - 1) : 0);
        d = 0;
        if (dy) {   /* d = r - sqrt(r^2 - dy^2) */
            Int16 s = r;
            while (s > 0 && s * s > r * r - dy * dy) s--;
            d = r - s;
        }
        Rect(x + d, y + j, w - 2 * d, 1, c);
    }
}

/* ---------- text ---------- */
static Int16 GlyphIdx(const Font *f, char ch)
{
    Int16 i;
    if (ch == '\xb0') ch = 0x7f;                     /* ° */
    if (!f->chars) return (ch >= f->first && ch < f->first + f->n) ? ch - f->first : -1;
    for (i = 0; f->chars[i]; i++) if (f->chars[i] == ch) return i;
    return -1;
}

static Int16 TextW(const Font *f, const char *s)
{
    Int16 w = 0, g;
    for (; *s; s++) if ((g = GlyphIdx(f, *s)) >= 0) w += f->w[g];
    return w;
}

/* align: 0 - left at x, 1 - centered, 2 - right; returns the width */
static Int16 Text(const Font *f, Int16 x, Int16 y, const char *s, UInt16 c, Int16 align)
{
    Int16 tw = TextW(f, s), g, gx, gy, w, rb;
    if (!f->data) return tw;
    if (align == 1) x -= tw / 2; else if (align == 2) x -= tw;
    for (; *s; s++) {
        if ((g = GlyphIdx(f, *s)) < 0) continue;
        w = f->w[g];
        rb = (w + 1) / 2;
        for (gy = 0; gy < f->h; gy++) {
            const UInt8 *src = f->data + f->off[g] + gy * rb;
            Int16 py = y + gy;
            UInt8 *row;
            if (py < 0 || py >= SCR_H) continue;
            row = gBits + (UInt32)py * gRowBytes;
            for (gx = 0; gx < w; gx++) {
                UInt16 a = (gx & 1) ? (src[gx >> 1] & 15) : (src[gx >> 1] >> 4);
                Int16 px = x + gx;
                if (!a || px < 0 || px >= SCR_W) continue;
                Put(row + px * 2, a == 15 ? c : Mix(Get(row + px * 2), c, a));
            }
        }
        x += w;
    }
    return tw;
}

static void Fmt(char *buf, Int32 v10, Int16 dec)   /* v10 = value*10 */
{
    Int32 a = v10 < 0 ? -v10 : v10;
    if (dec) StrPrintF(buf, "%s%ld.%ld", v10 < 0 ? "-" : "", a / 10, a % 10);
    else StrPrintF(buf, "%s%ld", v10 < 0 ? "-" : "", (a + 5) / 10);
}

/* TungSign / HotTap: no stats screens, an 'S' packet is skipped */
static UInt16 gPage;
#define PAGES 8
static Boolean gFull, gNative;
static void RenderNative(void) {}
static void RenderSplash(const char *msg) {}
static void SplashTick(void) {}
static Boolean NativePage(Int16 step) { return false; }
static void ToggleTheme(void) {}
static void StatPen(Int16 x, Int16 y) {}
static void RecvStats(void)
{
    Int16 n = GetB(PKT_TIMEOUT), i;
    for (i = 0; n > 0 && i < n * 5; i++) if (GetB(PKT_TIMEOUT) < 0) return;
}

/* ---------- prefs: page and signature pen kept between launches ---------- */
typedef struct { UInt16 theme, page, penW, ink, line; } TsPrefs;

static void PrefsLoad(void)
{
    TsPrefs p;
    UInt16 sz = sizeof(p);
    p.penW = 1; p.ink = 0; p.line = 1;
    if (PrefGetAppPreferences(prefCreator, 0, &p, &sz, true) != noPreferenceFound && sz >= 4) {
        gTheme = p.theme;
        gPage = p.page < PAGES ? p.page : 0;
        gPenW = p.penW <= 2 ? p.penW : 1;
        gInk = p.ink ? 1 : 0;
        gLine = p.line ? 1 : 0;
    }
}

static void PrefsSave(void)
{
    TsPrefs p;
    p.theme = gTheme;
    p.page = gPage;
    p.penW = gPenW; p.ink = gInk; p.line = gLine;
    PrefSetAppPreferences(prefCreator, 0, 1, &p, sizeof(p), true);
}
