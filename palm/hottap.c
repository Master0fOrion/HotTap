/* hottap.c - HotTap: a macro pad for the PC (like a Stream Deck). Included from main.c.
 * The PC sends the layout (pages, keys, icons, labels) from hottap.json.
 * PC -> Palm: A5 5A 'Y' len(2) np { nlen name nk { icon llen label } * nk } * np
 *             A5 5A 'Z' len(1) flags(1) (bit0 OBS connected, bit1 recording, bit2 live, bit3 recording paused)
 *                              np * mask(2) of lit keys, 4 strings len+text: rec, fps, cpu, scene
 * Palm -> PC: A5 5A 'X' page key   - key pressed
 *             A5 5A 'H' ver=0x81   - HotTap is ready (the PC answers with the layout)
 */

#define HP_MAX 8
#define HK_MAX 12
#define HL_LEN 14
typedef struct { UInt8 icon; char lbl[HL_LEN]; } HKey;
typedef struct { char name[HL_LEN]; UInt8 n; HKey k[HK_MAX]; } HPage;

static HPage  *gHp;
static UInt8   gHpN, gHpCur;
static UInt16  gHotOn[HP_MAX];
static UInt8   gHotFlags;
static char    gHotRec[12], gHotFps[8], gHotCpu[8], gHotScene[24];
static Boolean gHotReady, gHotPopup;
static UInt16  gLogoPh;
static UInt32  gLogoNext;

static Font fIco = {I30_H, I30_FIRST, I30_N, I30_off, I30_w, NULL, NULL};
static Font fLogo = {L84_H, L84_FIRST, L84_N, L84_off, L84_w, NULL, NULL};
static Font fMorph = {M84_H, M84_FIRST, M84_N, M84_off, M84_w, NULL, NULL};
static MemHandle gHotFH[3];

/* icon: two layers (glyph, colour); colour: 0 blue, 1 red, 2 dark, 3 green (terminal) */
static const UInt8 kIco[][4] = {
    {0, 0, 0, 0},       {'A', 0, 0, 0},     {'A', 0, 'B', 1},   {'C', 1, 0, 0},     /* 0 -, 1 mic, 2 mute, 3 rec */
    {'D', 0, 0, 0},     {'D', 1, 0, 0},     {'E', 0, 0, 0},     {'F', 0, 0, 0},     /* 4 web, 5 live, 6 chat, 7 scene */
    {'G', 0, 0, 0},     {'H', 0, 0, 0},     {'I', 0, 0, 0},     {'J', 0, 0, 0},     /* 8 play, 9 next, 10 vol, 11 shot */
    {'K', 0, 0, 0},     {'L', 2, 'M', 3},   {'N', 0, 0, 0},     {'O', 0, 0, 0},     /* 12 lock, 13 term, 14 calc, 15 prev */
    {'P', 0, 0, 0},     {'Q', 0, 0, 0},     {'R', 0, 0, 0},     {'S', 0, 0, 0},     /* 16 pause, 17 stop, 18 vol-, 19 vol+ */
    {'T', 0, 0, 0},     {'U', 0, 0, 0},     {'V', 0, 0, 0},     {'W', 0, 0, 0},     /* 20 star, 21 folder, 22 desk, 23 power */
    {'X', 0, 0, 0},     {'Y', 0, 0, 0},     {'Z', 0, 0, 0}};                        /* 24 cam, 25 replay, 26 gear */
#define ICO_N (sizeof(kIco) / 4)

static UInt16 IcoCol(UInt8 c) { return c == 1 ? H_RED : c == 2 ? H_DARK : c == 3 ? H_TERM : H_BLUE; }

/* ---------- geometry ---------- */
static RectangleType gCat, gNavL, gNavR, gBoard;
static Int16 gKX, gKY, gKW, gKH;
#define KGAP 6

static void HotGeom(void)
{
    Int16 W = gDispW, H = gDispH;
    RctSetRectangle(&gCat, W - 160, 0, 160, 30);
    if (gLand) {                                   /* keys 4x3 on the left, status board on the right, full height */
        RctSetRectangle(&gBoard, W - 126, 34, 122, H - 38);
        gKX = 4; gKY = 34;
        gKW = (W - 134 - 3 * KGAP) / 4;
        gKH = (H - 38 - 2 * KGAP - 3) / 3;
        RctSetRectangle(&gNavL, gBoard.topLeft.x, H - 34, 50, 30);
        RctSetRectangle(&gNavR, W - 54, H - 34, 50, 30);
    } else {                                       /* status board on top (slider open), keys 4x3, page row at the bottom */
        Int16 top = 34;
        if (H >= 400) { RctSetRectangle(&gBoard, 4, 34, W - 8, 64); top = 104; }
        else RctSetRectangle(&gBoard, 0, 0, 0, 0);
        gKX = 4; gKY = top;
        gKW = (W - 8 - 3 * KGAP) / 4;
        gKH = (H - 30 - top - 2 * KGAP - 3) / 3;
        RctSetRectangle(&gNavL, W - 112, H - 30, 46, 30);
        RctSetRectangle(&gNavR, W - 50, H - 30, 50, 30);
    }
}

static void KeyRect(Int16 i, RectangleType *r)
{
    RctSetRectangle(r, gKX + (i % 4) * (gKW + KGAP), gKY + (i / 4) * (gKH + KGAP), gKW, gKH);
}

/* ---------- drawing ---------- */
static void Glyph(Font *f, Int16 x, Int16 y, char ch, UInt16 col)
{
    char s[2];
    s[0] = ch; s[1] = 0;
    Text(f, x, y, s, col, 0);
}

/* rounded rectangle with a vertical gradient top -> bot */
static void RFillGrad(Int16 x, Int16 y, Int16 w, Int16 h, Int16 r, UInt16 top, UInt16 bot)
{
    Int16 j, d;
    for (j = 0; j < h; j++) {
        Int16 dy = (j < r) ? r - j : (j >= h - r ? j - (h - r - 1) : 0);
        d = 0;
        if (dy) {
            Int16 s = r;
            while (s > 0 && s * s > r * r - dy * dy) s--;
            d = r - s;
        }
        Rect(x + d, y + j, w - 2 * d, 1, Mix(top, bot, (UInt16)((Int32)j * 15 / (h - 1))));
    }
}

static void HTri(Int16 x, Int16 y, Boolean left, UInt16 col)       /* triangle 7x13 */
{
    Int16 j;
    for (j = 0; j < 7; j++) {
        Int16 len = 13 - 2 * j;
        Rect(left ? x + j : x + 6 - j, y + j, 1, len, col);
    }
}

static void Dot(Int16 cx, Int16 cy, Int16 r, UInt16 col) { RFill(cx - r, cy - r, 2 * r + 1, 2 * r + 1, r, col); }

static void HotHeader(void)
{
    Int16 tw = TextW(&fB17, "HotTap") + 18;
    Rect(0, 0, gDispW, 30, H_BG);
    RFill(0, 2, tw, 26, 6, H_BLUE);
    Rect(0, 15, tw, 13, H_BLUE);
    Rect(0, 26, gDispW, 2, H_BLUE);
    Text(&fB17, 8, 15 - B17_H / 2, "HotTap", H_WHITE, 0);
    if (gHotReady && gHpN) {
        const char *nm = gHp[gHpCur].name;
        Int16 x = gDispW - 6 - TextW(&fB17, nm);
        Rect(x - 18, 11, 13, 1, H_TXT);             /* v */
        { Int16 j; for (j = 1; j < 7; j++) Rect(x - 18 + j, 11 + j, 13 - 2 * j, 1, H_TXT); }
        Text(&fB17, x, 14 - B17_H / 2, nm, H_TXT, 0);
    }
}

static void HotKey(Int16 i, Boolean pressed)
{
    RectangleType r;
    Int16 x, y, w, h, off = pressed ? 2 : 0;
    HPage *pg = &gHp[gHpCur];
    Boolean on = (gHotOn[gHpCur] >> i) & 1;
    UInt16 base, edge;
    KeyRect(i, &r);
    x = r.topLeft.x; y = r.topLeft.y; w = r.extent.x; h = r.extent.y;
    Rect(x, y, w, h + 3, H_BG);
    if (i >= pg->n) {                               /* empty slot: light frame */
        RFill(x, y, w, h, 9, H_PANB);
        RFill(x + 1, y + 1, w - 2, h - 2, 8, H_BG);
        AddDirty(x, y, w, h + 3);
        return;
    }
    base = pressed ? H_PRESS : (on ? H_ON : H_KEY);
    edge = on ? H_ONB : H_KEYB;
    if (!pressed) RFill(x, y + 3, w, h, 9, H_SHD);
    RFill(x, y + off, w, h, 9, edge);
    RFillGrad(x + 2, y + off + 2, w - 4, h - 4, 7, Mix(base, H_WHITE, 9), base);
    {
        const UInt8 *ic = kIco[pg->k[i].icon < ICO_N ? pg->k[i].icon : 0];
        Int16 gx = x + w / 2 - I30_H / 2, gy = y + off + (h - 18) / 2 - I30_H / 2;
        if (ic[0]) Glyph(&fIco, gx, gy, ic[0], IcoCol(ic[1]));
        if (ic[2]) Glyph(&fIco, gx, gy, ic[2], IcoCol(ic[3]));
    }
    Text(&fSmall, x + w / 2, y + off + h - 20, pg->k[i].lbl, H_TXT, 1);
    AddDirty(x, y, w, h + 3);
}

/* OBS board: a strip on top in portrait, a column on the right in landscape */
static void HotBoard(void)
{
    Int16 x = gBoard.topLeft.x, y = gBoard.topLeft.y, w = gBoard.extent.x, h = gBoard.extent.y;
    Boolean obs = gHotFlags & 1, rec = (gHotFlags & 2) != 0, live = (gHotFlags & 4) != 0;
    UInt16 rc = rec ? H_RED : H_GRY;
    if (w == 0) return;
    Rect(x, y, w, h, H_BG);
    RFill(x, y, w, h, 8, H_PANB);
    RFill(x + 1, y + 1, w - 2, h - 2, 7, H_PANEL);
    if (!gLand) {
        Dot(x + 20, y + 32, 9, rc);
        if (obs) Text(&fMid, x + 36, y + 32 - F22_H / 2, gHotRec[0] ? gHotRec : "00:00", rc, 0);
        else Text(&fSmall, x + 36, y + 24, "OBS offline", H_GRY, 0);
        Text(&fSmall, x + 172, y + 12, "LIVE", H_GRY, 1);
        Text(&fB17, x + 172, y + 32, obs ? (live ? "on" : "off") : "-", live ? H_RED : H_GRY, 1);
        Text(&fSmall, x + 222, y + 12, "FPS", H_GRY, 1);
        Text(&fB17, x + 222, y + 32, obs ? gHotFps : "-", H_TXT, 1);
        Text(&fSmall, x + 272, y + 12, "CPU", H_GRY, 1);
        Text(&fB17, x + 272, y + 32, gHotCpu, H_TXT, 1);
    } else {
        Int16 cx = x + w / 2;
        Text(&fSmall, cx, y + 8, "REC", H_GRY, 1);
        Dot(x + 14, y + 38, 6, rc);
        Text(&fMid, cx + 8, y + 26, obs ? (gHotRec[0] ? gHotRec : "00:00") : "--:--", rc, 1);
        Text(&fSmall, cx, y + 58, "LIVE", H_GRY, 1);
        Text(&fB17, cx, y + 74, obs ? (live ? "on" : "off") : "-", live ? H_RED : H_GRY, 1);
        Text(&fSmall, cx, y + 102, "FPS", H_GRY, 1);
        Text(&fB17, cx, y + 118, obs ? gHotFps : "-", H_TXT, 1);
        Text(&fSmall, cx, y + 146, "CPU", H_GRY, 1);
        Text(&fB17, cx, y + 162, gHotCpu, H_TXT, 1);
        Text(&fSmall, cx, y + 190, obs ? gHotScene : "OBS offline", H_GRY, 1);
    }
    AddDirty(x, y, w, h);
}

/* page row: "< 2/3 >" (+ OBS scene on the left in portrait) */
static void HotNav(void)
{
    char b[12];
    Int16 y = gNavL.topLeft.y, cx;
    if (gLand) {
        Rect(gBoard.topLeft.x + 2, y, gBoard.extent.x - 4, 28, H_PANEL);
        cx = gBoard.topLeft.x + gBoard.extent.x / 2;
        HTri(gBoard.topLeft.x + 12, y + 8, true, H_GRY);
        HTri(gBoard.topLeft.x + gBoard.extent.x - 20, y + 8, false, H_GRY);
        AddDirty(gBoard.topLeft.x, y, gBoard.extent.x, 30);
    } else {
        Rect(0, y, gDispW, 30, H_BG);
        cx = gDispW - 56;
        HTri(gDispW - 100, y + 8, true, H_GRY);
        HTri(gDispW - 14, y + 8, false, H_GRY);
        if (gHotFlags & 1) {
            char s[32];
            StrPrintF(s, "Scene: %s", gHotScene);
            Text(&fB17, 6, y + 15 - B17_H / 2, s, H_TXT, 0);
        }
        AddDirty(0, y, gDispW, 30);
    }
    StrPrintF(b, "%u/%u", gHpCur + 1, gHpN);
    Text(&fB17, cx, y + 15 - B17_H / 2, b, H_GRY, 1);
}

static void HotPopup(void)
{
    Int16 i, w = 170, x = gDispW - w - 2, y = 28, ih = 28;
    Rect(x, y, w, gHpN * ih + 4, H_BLUE);
    Rect(x + 2, y + 2, w - 4, gHpN * ih, H_WHITE);
    for (i = 0; i < gHpN; i++) {
        Boolean sel = i == gHpCur;
        if (sel) Rect(x + 2, y + 2 + i * ih, w - 4, ih, H_SEL);
        Text(&fB17, x + 12, y + 2 + i * ih + ih / 2 - B17_H / 2, gHp[i].name, sel ? H_WHITE : H_TXT, 0);
    }
    AddDirty(x, y, w, gHpN * ih + 4);
    Present();
}

static void HotDrawAll(Boolean intro)
{
    Int16 i;
    if (!gBits) return;
    HotGeom();
    Rect(0, 0, gDispW, gDispH, H_BG);
    HotHeader();
    HotBoard();
    HotNav();
    AddDirty(0, 0, gDispW, gDispH);
    if (intro) Present();
    for (i = 0; i < HK_MAX; i++) {
        HotKey(i, false);
        if (intro) { Present(); SysTaskDelay(2); }  /* keys appear one by one */
    }
    Present();
}

/* ---------- "HotTap Progress" dialog like HotSync's: handheld - arrows - PC, status, bar ---------- */
static Int16 gDlgX, gDlgY, gDlgW;
#define DLG_H 236
static const char *gHotStat = "";

static void DlgGeom(void)
{
    gDlgW = gDispW - 20 < 300 ? gDispW - 20 : 300;
    gDlgX = (gDispW - gDlgW) / 2;
    gDlgY = 30 + (gDispH - 30 - DLG_H) / 2;
}

/* arrow frame: 0..11 spin, 12..14 arrows cut across the circle, 15..16 hold, 17..18 back */
static void HotLogo(Int16 cx, Int16 cy)
{
    Int16 ph = gLogoPh % 20, x = cx - L84_H / 2, y = cy - L84_H / 2;
    char r, b;
    Rect(x, y, L84_H, L84_H, H_WHITE);
    if (ph < 12 || ph == 19) {
        Int16 k = ph == 19 ? 0 : ph, f = k % 6;
        Boolean sw = k >= 6;                          /* a 180 degree turn = the arrows swap colours */
        r = 'a' + f; b = 'g' + f;
        Glyph(&fLogo, x, y, r, sw ? H_BLUE : H_RED);
        Glyph(&fLogo, x, y, b, sw ? H_RED : H_BLUE);
    } else {
        Int16 m = ph <= 14 ? ph - 12 : ph <= 16 ? 2 : 18 - ph;
        Glyph(&fMorph, x, y, 'n' + m, H_RED);
        Glyph(&fMorph, x, y, 'q' + m, H_BLUE);
    }
    AddDirty(x, y, L84_H, L84_H);
}

static void Check(Int16 cx, Int16 cy)            /* green check mark instead of the arrows */
{
    Int16 i, x = cx - L84_H / 2, y = cy - L84_H / 2;
    Rect(x, y, L84_H, L84_H, H_WHITE);
    for (i = 0; i < 16; i++) Rect(cx - 26 + i, cy - 2 + i, 9, 9, H_GRN);
    for (i = 0; i < 34; i++) Rect(cx - 10 + i, cy + 14 - i, 9, 9, H_GRN);
    AddDirty(x, y, L84_H, L84_H);
}

static void PalmPic(Int16 x, Int16 y)            /* handheld 36x54 with keys on its screen */
{
    Int16 i;
    RFill(x, y, 36, 54, 6, H_DARK);
    Rect(x + 4, y + 5, 28, 32, H_GRN);
    for (i = 0; i < 4; i++) Rect(x + 7 + (i % 2) * 12, y + 8 + (i / 2) * 14, 10, 12, i ? H_WHITE : H_ORG);
    Dot(x + 18, y + 45, 4, H_GRY);
}

static void PcPic(Int16 x, Int16 y)              /* monitor 50x48 */
{
    Rect(x, y, 50, 36, H_DARK);
    Rect(x + 4, y + 4, 42, 28, H_CPUB);
    Rect(x + 6, y + 6, 20, 4, Mix(H_CPUB, H_WHITE, 8));
    Rect(x + 20, y + 36, 10, 6, H_DARK);
    Rect(x + 12, y + 42, 26, 4, H_DARK);
}

static void DlgStatus(const char *st)
{
    Int16 x = gDlgX + 14 + TextW(&fSmall, "Status:") + 8, y = gDlgY + 36;
    gHotStat = st;
    Rect(x, y, gDlgX + gDlgW - 4 - x, 22, H_WHITE);
    Text(&fB17, x, y, st, H_TXT, 0);
    AddDirty(x, y, gDlgX + gDlgW - 4 - x, 22);
}

/* bar: frac 0..100 or a bouncing block (frac < 0) */
static void DlgBar(Int16 frac)
{
    Int16 w = gDlgW - 40, x = gDlgX + 20, y = gDlgY + 166;
    RFill(x - 2, y - 2, w + 4, 18, 4, H_TRKB);
    RFill(x, y, w, 14, 3, H_TRK);
    if (frac < 0) {
        Int16 bw = w / 4, p = gLogoPh % 20, off = (Int16)((Int32)(w - bw) * (p < 10 ? p : 20 - p) / 10);
        RFill(x + off, y, bw, 14, 3, H_BLUE);
    } else if (frac > 3) RFill(x, y, (Int16)((Int32)w * frac / 100), 14, 3, H_BLUE);
    AddDirty(x - 2, y - 2, w + 4, 18);
}

static Int16 LogoCx(void) { return gDlgX + gDlgW / 2; }
static Int16 LogoCy(void) { return gDlgY + 110; }

static void HotSplash(void)
{
    Int16 x, y, w;
    if (!gBits) return;
    HotGeom();
    DlgGeom();
    x = gDlgX; y = gDlgY; w = gDlgW;
    Rect(0, 0, gDispW, gDispH, H_BG);
    HotHeader();
    Rect(x, y, w, DLG_H, H_BLUE);                     /* Palm OS 5 modal dialog */
    Rect(x + 2, y + 26, w - 4, DLG_H - 28, H_WHITE);
    Text(&fB17, x + w / 2, y + 13 - B17_H / 2, "HotTap Progress", H_WHITE, 1);
    Text(&fSmall, x + 14, y + 40, "Status:", H_GRY, 0);
    PalmPic(x + 22, LogoCy() - 27);
    PcPic(x + w - 72, LogoCy() - 24);
    HotLogo(LogoCx(), LogoCy());
    DlgStatus(gOpen ? "Connecting..." : "Put Palm in cradle");
    DlgBar(gOpen ? -1 : 0);
    RFill(x + w / 2 - 44, y + DLG_H - 40, 88, 26, 12, H_BLUE);   /* Cancel */
    RFill(x + w / 2 - 42, y + DLG_H - 38, 84, 22, 10, H_WHITE);
    Text(&fB17, x + w / 2, y + DLG_H - 27 - B17_H / 2, "Cancel", H_BLUE, 1);
    AddDirty(0, 0, gDispW, gDispH);
    Present();
}

static void HotShow(void)
{
    if (gHotReady) HotDrawAll(false);
    else HotSplash();
}

/* from the event loop: arrows and bouncing block until the PC sends the layout */
static void HotTick(void)
{
    static Boolean lastOpen;
    if (gHotReady || !gBits || TimGetTicks() < gLogoNext) return;
    gLogoNext = TimGetTicks() + 7;
    if (lastOpen != gOpen) { lastOpen = gOpen; HotSplash(); }
    if (!gOpen) return;
    gLogoPh++;
    HotLogo(LogoCx(), LogoCy());
    DlgBar(-1);
    Present();
}

/* layout received: exchange (cross), the bar fills, check mark, the dialog closes */
static void HotConnected(void)
{
    Int16 i;
    if (!gBits) return;
    DlgStatus("Loading keys...");
    for (i = 0; i <= 10; i++) {
        gLogoPh = i < 3 ? 12 + i : i < 8 ? 14 : 10 + i;
        HotLogo(LogoCx(), LogoCy());
        DlgBar(i * 10);
        Present();
        SysTaskDelay(4);
    }
    Check(LogoCx(), LogoCy());
    DlgStatus("Done.");
    Present();
    SysTaskDelay(40);
}

/* Cancel in the dialog quits the app */
static void HotCancel(Int16 x, Int16 y)
{
    EventType e;
    if (x < gDlgX + gDlgW / 2 - 50 || x > gDlgX + gDlgW / 2 + 50 || y < gDlgY + DLG_H - 46 || y > gDlgY + DLG_H) return;
    MemSet(&e, sizeof(e), 0);
    e.eType = appStopEvent;
    EvtAddEventToQueue(&e);
}

static void HotPage(Int16 step)
{
    if (!gHotReady || !gHpN) return;
    gHotPopup = false;
    gHpCur = (gHpCur + gHpN + step) % gHpN;
    HotDrawAll(true);
}

static void SendX(UInt8 page, UInt8 key)
{
    UInt8 p[5];
    p[0] = 0xA5; p[1] = 0x5A; p[2] = 'X'; p[3] = page; p[4] = key;
    Send(p, 5);
}

static void HotPen(Int16 x, Int16 y)
{
    Int16 i;
    RectangleType r;
    if (!gHotReady || !gHpN) { HotCancel(x, y); return; }
    if (gHotPopup) {                                 /* pick a page from the list */
        Int16 lx = gDispW - 172, k = (y - 30) / 28;
        gHotPopup = false;
        if (x >= lx && y >= 30 && k >= 0 && k < gHpN) gHpCur = (UInt8)k;
        HotDrawAll(false);
        return;
    }
    if (RctPtInRectangle(x, y, &gCat)) { gHotPopup = true; HotPopup(); return; }
    if (RctPtInRectangle(x, y, &gNavL)) { HotPage(-1); return; }
    if (RctPtInRectangle(x, y, &gNavR)) { HotPage(1); return; }
    for (i = 0; i < gHp[gHpCur].n; i++) {
        KeyRect(i, &r);
        if (RctPtInRectangle(x, y, &r)) {
            WinHandle win = FrmGetWindowHandle(FrmGetActiveForm());
            Boolean down = true, in = true, was = true;
            Int16 px, py;
            HotKey(i, true);
            Present();
            while (down) {                           /* like a real button: released outside = not pressed */
                EvtGetPenNative(win, &px, &py, &down);
                if (down) in = RctPtInRectangle(px, py, &r);
                if (in != was) { HotKey(i, in); Present(); was = in; }
                SysTaskDelay(1);
            }
            EvtFlushPenQueue();
            if (in) SendX(gHpCur, (UInt8)i);
            HotKey(i, false);
            Present();
            return;
        }
    }
}

/* ---------- receive ---------- */
static Boolean GetStr(char *dst, Int16 max)
{
    Int16 n = GetB(PKT_TIMEOUT), i, c;
    if (n < 0) return false;
    for (i = 0; i < n; i++) {
        if ((c = GetB(PKT_TIMEOUT)) < 0) return false;
        if (i < max - 1) dst[i] = (char)c;
    }
    dst[n < max - 1 ? n : max - 1] = 0;
    return true;
}

static void HotRecvLayout(void)
{
    UInt16 len;
    Int16 np, p, nk, k, ic;
    Boolean first = !gHotReady;
    if (!GetW(&len) || !gHp) return;
    if ((np = GetB(PKT_TIMEOUT)) < 0) return;
    for (p = 0; p < np; p++) {
        HPage tmp, *pg = p < HP_MAX ? &gHp[p] : &tmp;
        if (!GetStr(pg->name, HL_LEN)) return;
        if ((nk = GetB(PKT_TIMEOUT)) < 0) return;
        pg->n = nk < HK_MAX ? nk : HK_MAX;
        for (k = 0; k < nk; k++) {
            HKey dummy, *key = k < HK_MAX ? &pg->k[k] : &dummy;
            if ((ic = GetB(PKT_TIMEOUT)) < 0) return;
            key->icon = (UInt8)ic;
            if (!GetStr(key->lbl, HL_LEN)) return;
        }
    }
    gHpN = np < HP_MAX ? np : HP_MAX;
    if (gHpCur >= gHpN) gHpCur = 0;
    gHotReady = gHpN > 0;
    gHotPopup = false;
    if (!gHotReady) return;
    if (first) HotConnected();                       /* Progress dialog: exchange, bar, check mark */
    HotDrawAll(true);
}

static void HotRecvStatus(void)
{
    Int16 len = GetB(PKT_TIMEOUT), i, c, np;
    UInt16 on[HP_MAX];
    UInt8 old = gHotFlags;
    if (len < 1 || (c = GetB(PKT_TIMEOUT)) < 0) return;
    gHotFlags = (UInt8)c;
    if ((np = GetB(PKT_TIMEOUT)) < 0) return;
    for (i = 0; i < np; i++) {
        UInt16 m;
        if (!GetW(&m)) return;
        if (i < HP_MAX) on[i] = m;
    }
    if (!GetStr(gHotRec, sizeof(gHotRec)) || !GetStr(gHotFps, sizeof(gHotFps)) ||
        !GetStr(gHotCpu, sizeof(gHotCpu)) || !GetStr(gHotScene, sizeof(gHotScene))) return;
    EvtResetAutoOffTimer();
    if (!gHotReady || gHotPopup || !gBits) return;
    HotBoard();
    HotNav();
    for (i = 0; i < np && i < HP_MAX; i++) {
        if (i == gHpCur) {
            Int16 k;
            for (k = 0; k < gHp[i].n; k++)
                if (((on[i] ^ gHotOn[i]) >> k) & 1) { gHotOn[i] = on[i]; HotKey(k, false); }
        }
        gHotOn[i] = on[i];
    }
    (void)old;
    Present();
}

static void HotInit(void)
{
    static const UInt16 ids[3] = {I30_RES, L84_RES, M84_RES};
    Font *f[3];
    Int16 i;
    f[0] = &fIco; f[1] = &fLogo; f[2] = &fMorph;
    for (i = 0; i < 3; i++) {
        gHotFH[i] = DmGetResource('Font', ids[i]);
        if (gHotFH[i]) f[i]->data = (const UInt8 *)MemHandleLock(gHotFH[i]);
    }
    gHp = MemPtrNew(sizeof(HPage) * HP_MAX);
    if (gHp) MemSet(gHp, sizeof(HPage) * HP_MAX, 0);
    gHpCur = gPage < HP_MAX ? (UInt8)gPage : 0;
}

static void HotFree(void)
{
    Int16 i;
    gPage = gHpCur;
    for (i = 0; i < 3; i++)
        if (gHotFH[i]) { MemHandleUnlock(gHotFH[i]); DmReleaseResource(gHotFH[i]); gHotFH[i] = NULL; }
    if (gHp) MemPtrFree(gHp);
}
