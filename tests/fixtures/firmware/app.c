/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware */
/* Fixture: a few lines of "application code" written for this repository, using the wrapper macros the way an application
   might (LR/LW/LFT/LFC paste l_<type>_<rd|wr>_<LIx>_<name>). Not derived from any firmware. */
#define LR(ch, t, v) ((ch) ? t##_rd_LI1_##v() : t##_rd_LI0_##v())
#define LW(ch, t, v, a) if (ch) { t##_wr_LI1_##v(a); } else { t##_wr_LI0_##v(a); }
#define LFT(ch, f) ((ch) ? l_flg_tst_LI1_##f##_flag() : l_flg_tst_LI0_##f##_flag())
#define LFC(ch, f) if (ch) { l_flg_clr_LI1_##f##_flag(); } else { l_flg_clr_LI0_##f##_flag(); }
#define XMIT(x) CmdFlag

void step(unsigned ch)
{
    unsigned v;

    v = LR(ch, l_u16, RespWord);
    LW(ch, l_u8, CmdByte, 3);                 /* plain write of a signal packed into two frames */
    v = LR(ch, l_u8, CmdByte_CmdA);           /* per-frame read of it */
    v = LR(ch, l_bool, RespFlag_RespB);
    if (LFT(ch, RespA)) { LFC(ch, RespA); }   /* frame flags */
    LW(ch, l_bool, XMIT(Flag), 1);            /* a name a firmware macro builds: cannot be resolved */
    v = LR(ch, l_u8, NoSuchSignal);           /* a typo */
    if (LFT(ch, CmdWord)) { v = 0; }          /* a signal used as a flag name: not a frame */
    /* v = LR(ch, l_u8, InAComment); */
    // v = LR(ch, l_u8, InALineComment);
    (void)v;
}
