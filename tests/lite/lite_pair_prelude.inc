/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_pair_prelude.inc - helpers the lite build of bench_pair.c needs where the open core's bench reaches into the open core's own tables or functions (inserted
 * after `#define ERR_BIT` by tests/lite/adapt.py). Ours.
 */
l_u8 lu_checksum(const l_u8 *data, l_u8 n, l_u8 pid);
l_u8 lu_parity(l_u8 x, l_u8 type_action);
unsigned long lu_cs_enters(void);

/* the open core's l_ifc_goto_sleep is not part of the lite interface (interface-names.md): the application selects the go-to-sleep schedule, as the firmware does */
static void lite_goto_sleep(l_ifc_handle ifc)
{
    l_sch_set(ifc, LI0_GOTO_SLEEP_SCHEDULE, 0U);
}

/* the frame flags of both interfaces, through the application's names (the open core's bench copies its g_lin_frame_flag_handle_tbl) */
static void snap_flags(l_bool *out)
{
    out[0] = l_flg_tst_LI0_CmdA_flag();
    out[1] = l_flg_tst_LI0_CmdB_flag();
    out[2] = l_flg_tst_LI0_RespA_flag();
    out[3] = l_flg_tst_LI0_RespB_flag();
    out[4] = l_flg_tst_LI0_SpareA_flag();
    out[5] = l_flg_tst_LI0_CmdC_flag();
    out[6] = l_flg_tst_LI1_CmdA_flag();
    out[7] = l_flg_tst_LI1_CmdB_flag();
    out[8] = l_flg_tst_LI1_RespA_flag();
    out[9] = l_flg_tst_LI1_RespB_flag();
    out[10] = l_flg_tst_LI1_CmdC_flag();
}

static int flags_unchanged(const l_bool *before)
{
    l_bool now[16];
    unsigned i;

    memset(now, 0, sizeof(now));
    snap_flags(now);
    for (i = 0U; i < 11U; i++)
    {
        if ((now[i] != 0) != (before[i] != 0))
        {
            return 0;
        }
    }
    return 1;
}
