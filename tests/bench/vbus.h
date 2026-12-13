/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * vbus.h - virtual LIN bus and UART driver model for the host bench (Phase 4). Ours, written from the LIN 2.2A
 * transfer rules and from the documented behaviour of the LIN_DRV_* functions in upstream/mcux-lin_stack/include/
 * lin_driver.h; no NXP SDK source was used (the SDK UART driver is not in the snapshot).
 *
 * What it is: a discrete-event model of one or more LIN buses at byte granularity (break, sync, PID, data, checksum;
 * wired-AND arbitration; read-back), plus an implementation of the LIN_DRV_* API on top of it, so the upstream
 * lowlevel/lin.c, the protocol core and the generated lin_cfg.c run unmodified. Time is virtual (nanoseconds); the
 * periodic timer interrupt (lin_lld_timeout_service) and the commanders' schedule tick (l_sch_tick) are driven by
 * vb_run_for_us().
 *
 * What it assumes (the SDK driver source is not available, so these are choices of ours, listed in docs/BENCH.md):
 * break = 13 bit times + 1 delimiter; response space = VB_RESPONSE_SPACE_BITS; a break wakes a sleeping node and
 * starts a header (or, with the first-header switch at 'lost', only wakes it), and a commander in sleep may send one
 * (LP-11.6: its own break wakes it; an earlier version of this model refused, which was our assumption, not the open
 * core's); a missing response yields no driver event (only a partial one times out).
 */
#ifndef VBUS_H
#define VBUS_H

#include "lin.h"

#define VB_MAX_BUSES 2U
#define VB_BIT_NS 52083ULL            /* one bit at 19200 bit/s */
#define VB_RESPONSE_SPACE_BITS 4U     /* default; vb_set_response_space_bits() changes it */
#define VB_MAX_FRAMES_LOG 4096U

typedef unsigned long long vb_time_t;

/* One completed (or aborted) frame as seen on a bus, for the tests to inspect. */
typedef struct
{
    unsigned bus;
    unsigned long frame_no;          /* 0-based count of breaks on this bus */
    vb_time_t break_start_ns;
    l_u8 id;                         /* frame identifier, 0xFF if the PID byte was never seen or had bad parity */
    l_u8 pid;                        /* PID byte as on the wire */
    l_u8 nbytes;                     /* wire bytes after the PID (data + checksum) */
    l_u8 bytes[9];
} vb_frame_t;

/* Faults, applied to the wire byte before it is delivered. byte_index counts bytes after the break:
   0 = sync, 1 = PID, 2.. = data and checksum. */
typedef struct
{
    int bus;                          /* bus id */
    long frame_no;                    /* frame to hit, or -1 for any */
    int id;                           /* frame id to hit (known once the PID has been seen), or -1 for any */
    int byte_index;                   /* -1: the break itself (suppress it) */
    l_u8 xor_mask;                    /* flip these bits ... */
    l_u8 and_mask;                    /* ... and clear bits not in this mask (0xFF: none) */
    int drop;                         /* VB_FAULT_*: 0 none, 1 the byte never arrives, 2 it arrives as a framing error, 3 as a receive overrun */
    unsigned listeners;               /* bit i: hardware instance i sees the fault; 0xFFFFFFFF: everyone, transmitter included */
    int remaining;                    /* how many times to apply (-1: forever) */
} vb_fault_t;

/* vb_fault_t.drop: the byte never arrives (VB_FAULT_DROP, any other non-zero value of earlier versions), or the listener gets a framing error
   (bad stop bit: LIN_FRAME_ERROR, the frame is abandoned) or a receive overrun (LIN_RX_OVERRUN, the byte is lost) in its place. Transmitters get
   the read-back rule instead. */
#define VB_FAULT_NONE 0
#define VB_FAULT_DROP 1
#define VB_FAULT_FRAMING 2
#define VB_FAULT_OVERRUN 3
#define VB_MAX_FAULTS 32U

void vb_reset(void);
/* Attach hardware instance 'hw' to bus 'bus'. Call before l_ifc_init. */
void vb_attach(unsigned hw, unsigned bus);
/* Call l_sch_tick(ifc) every period_us of virtual time (a commander's application tick). */
void vb_set_sch_tick(l_ifc_handle ifc, unsigned long period_us);
/* Advance virtual time, firing bus events, timer ticks (every TIME_OUT_UNIT_US) and schedule ticks in order. */
void vb_run_for_us(unsigned long us);
vb_time_t vb_now_ns(void);

/* Wake-up model (ISO 17987-2 5.3). A sleeping node wakes on a dominant pulse longer than VB_WAKE_DETECT_NS at its rising
   edge; the wake-up pulse the core sends through LIN_DRV_SendWakeupSignal lasts VB_WAKE_SEND_NS (the standard allows 250 us to 5 ms
   for generation). A break is also a wake-up (the standard lets a node treat the header that wakes it as lost): what happens to
   that first header is a model switch, 'first header after a wake-up break', set per run with the environment variable
   VB_FIRST_HEADER=processed|lost or by vb_set_first_header_after_wake() after vb_reset(). Default: lost (the stricter case for
   the commander side). The node that sends the header is never a listener that loses it. */
#define VB_WAKE_DETECT_NS 150000ULL
#define VB_WAKE_SEND_NS 400000ULL
#define VB_FIRST_HEADER_LOST 0
#define VB_FIRST_HEADER_PROCESSED 1
void vb_set_first_header_after_wake(int mode);
int vb_first_header_after_wake(void);
/* A dominant pulse of length_us on 'bus', starting after_us from now, driven by something that is not under test (another
   node's transceiver, a tester). Sleeping nodes wake at its rising edge if it is longer than VB_WAKE_DETECT_NS; awake nodes
   ignore it (model limit: on hardware a pulse of 13 bit times or more reads as a break to an awake UART). The bus is busy while
   it lasts. */
void vb_inject_pulse(unsigned bus, unsigned long after_us, unsigned long length_us);

/* Idle bits between the PID and the first response byte (LIN allows slack up to T_Response_Maximum). */
void vb_set_response_space_bits(unsigned bits);
/* Phase of the periodic timer interrupt against the bus: the first tick comes this long after reset. */
void vb_set_timer_phase_ns(vb_time_t ns);

/* Returns the slot index, or -1 when all VB_MAX_FAULTS slots are in use (the fault is then NOT added: a scenario must check). */
int vb_add_fault(const vb_fault_t *f);
/* How many times the fault in that slot has been applied (to one listener, one byte); 0 for a free slot or after the slot was reused. */
unsigned long vb_fault_hits(int index);
/* Dominant bits of the break (default 13, the standard's minimum; the delimiter adds one). Frame start times in the log stay the schedule's. */
void vb_set_break_bits(unsigned bits_of_break);
/* An autobaud driver raises LIN_BAUDRATE_ADJUSTED after every sync byte; the model does when this is on (off by default). */
void vb_set_baudrate_adjusted_events(int on);
/* Deliver a driver event to the core as the driver would (the callback runs, the event counters count it). timeout_flag and rx_size are the
   state fields the core reads for LIN_NO_EVENT and short responses; the previous values are restored afterwards. */
void vb_inject_event(unsigned hw, lin_event_id_t ev, l_u8 id, int timeout_flag, l_u8 rx_size);
void vb_clear_faults(void);
/* A muted instance listens but never drives the bus (a dead or non-responding node). */
void vb_set_mute(unsigned hw, int mute);

/* Observation. */
/* The end of the last byte or pulse the model has put on bus 'bus': the end of the latest byte, break or injected pulse that was delivered, or is still to be
   and that nothing has cancelled (0 if the bus has been silent since vb_reset). Meaningful once vb_now_ns() has passed it. A transmission that a read-back error,
   a new break or an abort cut short does not count beyond its last byte (RV-B-15: before, the end of everything ever scheduled counted, so a response that a
   node began and a read-back error cancelled left this value late by the bytes never sent). It stands in for "the last transition of the bus signal", from which
   the standard measures the idle window of LP-8.3 (ISO 17987-6 PT-CT 64: 4 s < t < 10 s); a UART byte ends with its stop bit, so this is up to one bit time
   later than the byte's last edge. Used by the idle-window scenarios (V-19 revision 7). */
vb_time_t vb_last_transition_ns(unsigned bus);
unsigned long vb_frame_count(unsigned bus);
const vb_frame_t *vb_frame(unsigned bus, unsigned long n);
unsigned long vb_log_count(void);
const vb_frame_t *vb_log_entry(unsigned long n);

/* Driver events delivered to the core per instance, for tests (what the driver reported). */
typedef struct
{
    unsigned long count[16];          /* indexed by lin_event_id_t */
    vb_time_t last_ns[16];            /* virtual time of the latest event of each kind */
    /* LP-11.9, RV-F-29 and RV-B-15: a byte received while the node is awake and idle (the response bytes of a frame the node takes no part
       in), and every data byte of a response the node is receiving (the checksum has its own event), reaches the core as LIN_NO_EVENT without the timeout flag,
       so that its idle count restarts at the last transition of the bus. These events are counted here and NOT in count[LIN_NO_EVENT], which keeps meaning the
       timer service's timeouts (and injected events). */
    unsigned long idle_bytes;
    vb_time_t idle_byte_last_ns;
} vb_events_t;
const vb_events_t *vb_events(unsigned hw);
/* 1 when hardware instance `hw` is an external node (vbus_ext.h: a port's register models, the lite core's seam driver), 0 when it is the built-in driver model. A port's
   engine reports bus activity once per tick that saw a byte (its CPU side's LIN_NO_EVENT, which its models note in idle_bytes), not at the end of each byte as the model does. */
int vb_is_external(unsigned hw);

#endif /* VBUS_H */

/* Scripted bus participants that are not the core under test (a fixed responder, a fixed commander). Times are
   offsets from the current virtual time. */
void vb_script_responder(unsigned bus, l_u8 id, const l_u8 *data, l_u8 len);   /* answers every header with this id */
void vb_script_frame(unsigned bus, unsigned long after_us, l_u8 id, const l_u8 *data, l_u8 len); /* header + response (len 0: header only) */
