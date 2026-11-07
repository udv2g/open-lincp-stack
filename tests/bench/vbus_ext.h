/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * vbus_ext.h - the hook that lets a node that is NOT the bench's driver model sit on the virtual bus: a register-level model of a real UART with a
 * port's byte engine on top (tests/ports/s12x-xgate/). The bus (wired-AND of the byte slots, faults, scripted nodes, the frame log, virtual time) is
 * unchanged; for a hardware instance with an external node the bus calls the node's functions below instead of running its own driver logic, and the
 * node puts its break, bytes and pulses on the bus with the vb_ext_tx_* calls. Ours, written for the first port (docs/BENCH.md).
 *
 * With nothing registered, vbus.c behaves exactly as before; building it with -DVB_EXTERNAL_DRIVER leaves out the bench's own LIN_DRV_* functions
 * (the port provides them).
 */
#ifndef VBUS_EXT_H
#define VBUS_EXT_H

#include "vbus.h"

/* What a byte delivered to an external node carries besides its value (vb_ext_ops_t.on_byte, `flags`). */
#define VB_EXT_FRAMING 1U        /* the stop bit read dominant: the UART reports a framing error with the byte */
#define VB_EXT_OVERRUN 2U        /* the byte is lost on top of an unread one: the UART sets its overrun flag and keeps the old data */
#define VB_EXT_DROPPED 4U        /* only for the node that sent the byte: its echo never came back (the bus was not driven: a bit error at the first bit) */

typedef struct
{
    /* A break (dominant for the bus's break length, then the delimiter) ended at t_end on the node's bus; t_start is when it began. `own`: the node
       sent it. Called for every external node on the bus, in the order of the hardware instance numbers. */
    void (*on_break)(void *ctx, vb_time_t t_start, vb_time_t t_end, int own);
    /* The node sent a break and the bus did not carry it (a fault suppressed it): its bit-error detector fires at t_end. */
    void (*on_break_lost)(void *ctx, vb_time_t t_start, vb_time_t t_end);
    /* A byte slot ended at `t_end`: `wire` is what the bus carried (wired-AND of every sender, faults applied for this node), `sent` what this node sent
       in this slot (only meaningful when own), `idx` the byte's position after the break (0 sync, 1 PID, 2.. response). */
    void (*on_byte)(void *ctx, vb_time_t t_end, l_u8 wire, unsigned flags, l_u8 sent, int own, int idx);
    /* A dominant pulse of len_ns that ended (rising edge) at t_end, put there by something that is not a node under test (vb_inject_pulse). */
    void (*on_pulse)(void *ctx, vb_time_t t_end, vb_time_t len_ns);
} vb_ext_ops_t;

/* Register (or replace) the external node of hardware instance `hw`; the instance must have been attached to a bus with vb_attach(). Call after vb_reset(). */
void vb_ext_register(unsigned hw, const vb_ext_ops_t *ops, void *ctx);
/* The bus a hardware instance is attached to, or -1. */
int vb_ext_bus_of(unsigned hw);
/* So that vb_events(), vb_inject_event() and the benches' state checks work for an external node: its driver state and callback, and the events it reported. */
void vb_ext_bind_state(unsigned hw, lin_state_t *st);
void vb_ext_bind_callback(unsigned hw, lin_callback_t cb);
void vb_ext_note_event(unsigned hw, lin_event_id_t ev);
/* Run fn(ctx, a, b) at virtual time t (never earlier than now). Ties with bus events and the timers run in the order they were scheduled, after the bus. */
typedef void (*vb_ext_fn)(void *ctx, unsigned a, unsigned long long b);
void vb_ext_at(vb_time_t t, vb_ext_fn fn, void *ctx, unsigned a, unsigned long long b);
/* Called instead of lin_lld_timeout_service on every TIME_OUT_UNIT_US tick (the PIT model); and once from vb_reset(). */
void vb_ext_set_tick_hook(void (*fn)(vb_time_t now));
void vb_ext_set_reset_hook(void (*fn)(void));

/* The node's transmissions. Return 0 when they are on the bus, 1 when the node is muted (vb_set_mute: it does not drive the bus; nothing was scheduled). */
int vb_ext_tx_break(unsigned hw, vb_time_t t_start);            /* a break from t_start; its delimiter ends it, the bus delivers it at t_start + (break bits + 1) bit times */
int vb_ext_tx_byte(unsigned hw, vb_time_t t_end, l_u8 val);     /* one byte whose slot ends at t_end */
/* Withdraw everything this node has scheduled and not yet delivered (the UART aborted or was reset). */
void vb_ext_tx_cancel(unsigned hw);
/* Added for the lite core's seam driver model (tests/lite/lite_uart.c): the node's own wake-up pulse (a dominant pulse of len_ns, delivered at its rising
   edge to every external node on the bus through on_pulse, and to a built-in driver as before; it does not mark the bus busy, as the built-in model's own pulse
   does not; 1 if the node is muted), the response space and the autobaud
   switch as the bench has them set, and a byte received while idle counted apart from the events (vb_events_t.idle_bytes). */
int vb_ext_tx_pulse(unsigned hw, vb_time_t len_ns);
unsigned vb_ext_response_space_bits(void);
int vb_ext_baudrate_adjusted_events(void);
int vb_ext_is_muted(unsigned hw);              /* vb_set_mute() is on for this instance */
void vb_ext_note_idle_byte(unsigned hw);
/* The bus-busy rule of the built-in model (LIN_DRV_MasterSendHeader refuses while now < this): the end of everything scheduled on the bus so far, a transmission that was cancelled included.
   Not vb_last_transition_ns(), which since RV-B-15 stops at the last byte that is or will be on the wire (an external node's header request must be refused exactly when the model's is). */
vb_time_t vb_ext_busy_until_ns(unsigned bus);
/* Dominant bits of the break and of a byte, in nanoseconds (the bench's constants). */
vb_time_t vb_ext_bit_ns(void);
unsigned vb_ext_break_bits(void);

#endif /* VBUS_EXT_H */
