/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_carriers_scenarios.inc - the review's kill scenario for a responder with two response_error carriers (the lite core's
 * review, RV-LC-32), adopted unchanged in what it checks (the review's own copy: tests/review/lite/carriers_lc.inc). Added by tests/lite/adapt.py adapt_pair_two_carriers()
 * to the lite version of bench_pair.c built on tests/lite/fixtures/bus2carriers.ldf (RespError in RespA byte 0 bit 1 and in RespB byte 1 bit 1).
 */

/* ROW: { "every_carrier_carries_it", every_carrier_carries_it, 0U }, */
static int every_carrier_carries_it(void)
{
    /* RV-LC-32 (LD13; LP-7.2: the same value in every carrier, cleared by any successful carrier): after a read-back error in RespA, the next RespB carries
       response_error too; after RespA has gone out without error, neither does */
    vb_fault_t f = { 0, 1, -1, 3, 0x01U, 0xFFU, 0, 1U << HW1, 1 };          /* frame 1 (RespA): the responder reads data byte 1 back wrong */
    unsigned long i;
    int seen_set = 0;
    int seen_clear_after = 0;
    int ra_ok = 0;

    setup();
    CHECK(vb_add_fault(&f) >= 0);
    start_normal();
    vb_run_for_us(MS(200));
    for (i = 2UL; i < vb_frame_count(0U); i++)
    {
        const vb_frame_t *fr = vb_frame(0U, i);
        if ((fr->id == 16U) && (fr->nbytes == 9U) && ((fr->bytes[0] & 0x02U) == 0U))
        {
            ra_ok = 1;                                      /* a RespA without the bit: response_error is clear from here */
        }
        if ((fr->id == 17U) && (fr->nbytes == 3U))
        {
            if (!ra_ok && ((fr->bytes[1] & 0x02U) != 0U))
            {
                seen_set = 1;
            }
            if (ra_ok && ((fr->bytes[1] & 0x02U) == 0U))
            {
                seen_clear_after = 1;
            }
        }
    }
    CHECK(seen_set);
    CHECK(seen_clear_after);
    return 0;
}
