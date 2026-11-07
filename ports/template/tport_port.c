/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * tport_port.c - the template port: the 19 symbols the open core needs from a port (docs/BENCH.md, "The LIN_DRV_* contract"; tests/stubs/lin_port_stub.c is the same list with empty
 * bodies), written for the imaginary UART of tport_hal.h. Nothing here touches a register: every hardware access is a macro of tport_hal.h (the TODO numbers of that file).
 *
 * What is finished: the bookkeeping the contract asks of the driver (the state the core hands to LIN_DRV_Init, the node state, the events and their order, the timeout counter with
 * the core's own convention, sleep and wake), the parity and checksum functions, and the header half of the byte engine (break, sync byte, protected identifier). What is yours to write
 * (TODO 7): the data phases of the byte engine in tport_on_byte(), the error events, and the interrupt vectors that call tport_uart_isr(). The bench of tests/bench/ (docs/BENCH.md)
 * is how you will know they are right: it runs the same scenarios against the reference driver model and against a port that is linked in its place.
 *
 * C90 (no inline, no mixed declarations, no // comments): the compilers of the small parts this template is for are C90 compilers. The core's lin_driver.h uses `inline` and
 * `bool`; such a compiler needs -Dinline= and a <stdbool.h> (ports/shims/hc12/ has one).
 */
#include "lin_driver.h"

#include "tport_hal.h"

#if !defined(TPORT_MMIO)
volatile tport_u8 tport_regs[TPORT_INSTANCES][TPORT_REG_COUNT];
#endif

/* Contract item 1: success is 0 (the core compares with STATUS_SUCCESS). lin_status_t names LIN_SUCCESS as 2: returning that makes l_ifc_init fail. */
#define TPORT_OK ((lin_status_t)0)

#define TPORT_SYNC_BYTE 0x55U
#define TPORT_PID_DIAG_REQUEST 0x3CU  /* PID of id 60: classic checksum (LP-2.4) */
#define TPORT_PID_DIAG_RESPONSE 0x7DU /* PID of id 61: classic checksum */
#define TPORT_ID_INVALID 0xFFU        /* what LIN_ProcessParity returns for a PID with a wrong parity */

/* Per instance. The core owns the lin_state_t and hands it to LIN_DRV_Init; the driver keeps the pointer and keeps the node state in it current (contract item 2). */
static lin_state_t *tport_state[TPORT_INSTANCES];
static lin_callback_t tport_callback[TPORT_INSTANCES];
static uint8_t tport_own_header[TPORT_INSTANCES];     /* 1 while this node is a commander sending the header it reads back */
static uint8_t tport_timeout_armed[TPORT_INSTANCES];  /* LIN_SetTimeoutCounter armed a counter that has not expired */

/* ---- parity and checksum (pure functions; LIN_ProcessParity and LIN_MakeChecksumByte below are these) ------------------------------------------------------------------------ */

/* P0 = ID0 ^ ID1 ^ ID2 ^ ID4 in bit 6, P1 = ~(ID1 ^ ID3 ^ ID4 ^ ID5) in bit 7 (LP-2.3). */
static uint8_t tport_pid_make(uint8_t id)
{
    uint8_t p0;
    uint8_t p1;

    id = (uint8_t)(id & 0x3FU);
    p0 = (uint8_t)((id ^ (id >> 1) ^ (id >> 2) ^ (id >> 4)) & 1U);
    p1 = (uint8_t)((((id >> 1) ^ (id >> 3) ^ (id >> 4) ^ (id >> 5)) & 1U) ^ 1U);
    return (uint8_t)(id | (uint8_t)(p0 << 6) | (uint8_t)(p1 << 7));
}

/* The 6-bit id if both parity bits are right, TPORT_ID_INVALID if not. */
static uint8_t tport_pid_check(uint8_t pid)
{
    return (tport_pid_make(pid) == pid) ? (uint8_t)(pid & 0x3FU) : (uint8_t)TPORT_ID_INVALID;
}

/* Inverted sum with end-around carry; enhanced (the PID is added first) except for the PIDs of ids 60 and 61, which are classic (LP-2.4). */
static uint8_t tport_checksum(const uint8_t *data, uint8_t size, uint8_t pid)
{
    uint16_t sum = 0U;
    uint8_t i;

    if ((pid != TPORT_PID_DIAG_REQUEST) && (pid != TPORT_PID_DIAG_RESPONSE))
    {
        sum = pid;
    }
    for (i = 0U; i < size; i++)
    {
        sum = (uint16_t)(sum + data[i]);
        sum = (uint16_t)((sum & 0xFFU) + (sum >> 8));
    }
    return (uint8_t)(~sum);
}

/* ---- bookkeeping ------------------------------------------------------------------------------------------------------------------------------------------------------------------ */

/* The state of an instance that LIN_DRV_Init has set up, or 0. */
static lin_state_t *tport_ready(uint32_t instance)
{
    return (instance < TPORT_INSTANCES) ? tport_state[instance] : (lin_state_t *)0;
}

/* Contract item 3: set currentEventId and currentId (the 6-bit id, not the PID) and call the installed callback. Per frame the order is LIN_RECV_BREAK_FIELD_OK, then LIN_PID_OK
   (or LIN_PID_ERROR, LIN_SYNC_ERROR), then one of LIN_TX_COMPLETED, LIN_RX_COMPLETED, LIN_CHECKSUM_ERROR, LIN_READBACK_ERROR, LIN_FRAME_ERROR; a timeout is LIN_NO_EVENT with
   timeoutCounterFlag set. The callback runs in the caller's context (the UART interrupt, or the tick): it must not be called with the critical section held. */
static void tport_emit(uint32_t instance, lin_event_id_t event, uint8_t id)
{
    lin_state_t *st = tport_state[instance];
    lin_callback_t callback = tport_callback[instance];

    st->currentEventId = event;
    st->currentId = id;
    if (callback != (lin_callback_t)0)
    {
        callback(instance, st);
    }
}

/* Back to idle: no transfer in progress. (Sleep is left only by a wake-up: callers check for it first.) */
static void tport_go_idle(lin_state_t *st)
{
    st->currentNodeState = LIN_NODE_STATE_IDLE;
    st->isTxBusy = false;
    st->isRxBusy = false;
    st->isBusBusy = false;
}

/* ---- the seam: the 19 symbols ------------------------------------------------------------------------------------------------------------------------------------------------- */

/* keep the lin_state_t pointer (item 2), set the UART up for 19200 baud (TODO 3), return 0 (item 1). */
lin_status_t LIN_DRV_Init(uint32_t instance, lin_user_config_t *linUserConfig, lin_state_t *linCurrentState)
{
    tport_irq_state saved;

    if ((instance >= TPORT_INSTANCES) || (linUserConfig == (lin_user_config_t *)0) || (linCurrentState == (lin_state_t *)0))
    {
        return LIN_ERROR;
    }
    if (linUserConfig->baudRate != TPORT_BAUD)
    {
        return LIN_ERROR; /* the profile has one bit rate (LP-2.1): refuse another instead of running at the wrong one */
    }
    TPORT_CRITICAL_ENTER(saved);
    tport_state[instance] = linCurrentState;
    tport_own_header[instance] = 0U;
    tport_timeout_armed[instance] = 0U;
    linCurrentState->timeoutCounter = 0U;
    linCurrentState->timeoutCounterFlag = false;
    linCurrentState->currentEventId = LIN_NO_EVENT;
    tport_go_idle(linCurrentState);
    TPORT_UART_INIT(instance);
    TPORT_CRITICAL_EXIT(saved);
    return TPORT_OK;
}

/* release the instance; return 0 */
lin_status_t LIN_DRV_Deinit(uint32_t instance)
{
    lin_state_t *st = tport_ready(instance);
    tport_irq_state saved;

    if (st != (lin_state_t *)0)
    {
        TPORT_CRITICAL_ENTER(saved);
        TPORT_IRQ_DISABLE(instance);
        st->currentNodeState = LIN_NODE_STATE_UNINIT;
        tport_state[instance] = (lin_state_t *)0;
        TPORT_CRITICAL_EXIT(saved);
    }
    return TPORT_OK;
}

/* store the callback the driver calls for every event (item 3); return the previous one */
lin_callback_t LIN_DRV_InstallCallback(uint32_t instance, lin_callback_t function)
{
    lin_callback_t previous = (lin_callback_t)0;

    if (instance < TPORT_INSTANCES)
    {
        previous = tport_callback[instance];
        tport_callback[instance] = function;
    }
    return previous;
}

/* enable and disable the instance's interrupts (TODO 6a); return 0 */
lin_status_t LIN_DRV_EnableIRQ(uint32_t instance)
{
    if (instance < TPORT_INSTANCES)
    {
        TPORT_IRQ_ENABLE(instance);
    }
    return TPORT_OK;
}

lin_status_t LIN_DRV_DisableIRQ(uint32_t instance)
{
    if (instance < TPORT_INSTANCES)
    {
        TPORT_IRQ_DISABLE(instance);
    }
    return TPORT_OK;
}

/* Called every LIN_TIME_OUT_UNIT_US (500 us) by lin_lld_timeout_service, which your periodic timer interrupt calls (TODO 8). Counts the response timeout down while a response is
   being sent or received, with the core's own convention (`cnt-- > 0` before expiry): a counter set to N expires on the (N+1)th tick (item 6). On expiry: LIN_NO_EVENT with
   timeoutCounterFlag set, then idle. */
void LIN_DRV_TimeoutService(uint32_t instance)
{
    lin_state_t *st = tport_ready(instance);
    tport_irq_state saved;
    uint8_t expired = 0U;

    if (st == (lin_state_t *)0)
    {
        return;
    }
    TPORT_CRITICAL_ENTER(saved);
    if ((tport_timeout_armed[instance] != 0U) &&
        ((st->currentNodeState == LIN_NODE_STATE_RECV_DATA) || (st->currentNodeState == LIN_NODE_STATE_SEND_DATA)))
    {
        if (st->timeoutCounter > 0U)
        {
            st->timeoutCounter--;
        }
        else
        {
            tport_timeout_armed[instance] = 0U;
            st->timeoutCounterFlag = true;
            expired = 1U;
        }
    }
    TPORT_CRITICAL_EXIT(saved);
    if (expired != 0U)
    {
        tport_emit(instance, LIN_NO_EVENT, st->currentId);
        TPORT_CRITICAL_ENTER(saved);
        st->timeoutCounterFlag = false;
        if (st->currentNodeState != LIN_NODE_STATE_SLEEP_MODE)
        {
            tport_go_idle(st);
        }
        TPORT_CRITICAL_EXIT(saved);
    }
}

/* arm the timeout counter for the transfer in progress (item 6) */
void LIN_SetTimeoutCounter(uint32_t instance, uint32_t timeoutValue)
{
    lin_state_t *st = tport_ready(instance);
    tport_irq_state saved;

    if (st != (lin_state_t *)0)
    {
        TPORT_CRITICAL_ENTER(saved);
        st->timeoutCounter = timeoutValue;
        st->timeoutCounterFlag = false;
        tport_timeout_armed[instance] = 1U;
        TPORT_CRITICAL_EXIT(saved);
    }
}

/* Send break, sync and the PID of `id` (the driver adds the parity), ALSO FROM SLEEP (item 8, LP-11.6): the commander's own break wakes it and the bus, so a node in sleep is not
   refused. The node reads its own header back through the receiver: break, sync byte, PID (tport_on_break, tport_on_byte), so LIN_PID_OK fires on the node that sent it (item 4). */
lin_status_t LIN_DRV_MasterSendHeader(uint32_t instance, uint8_t id)
{
    lin_state_t *st = tport_ready(instance);
    tport_irq_state saved;

    if (st == (lin_state_t *)0)
    {
        return LIN_ERROR;
    }
    if ((st->currentNodeState != LIN_NODE_STATE_IDLE) && (st->currentNodeState != LIN_NODE_STATE_SLEEP_MODE))
    {
        return LIN_BUS_BUSY; /* a frame is in progress on this node. TODO 7e: also refuse while a byte of another node's frame is being received */
    }
    TPORT_CRITICAL_ENTER(saved);
    id = (uint8_t)(id & 0x3FU);
    st->currentId = id;
    st->currentPid = tport_pid_make(id);
    st->currentNodeState = LIN_NODE_STATE_SEND_BREAK_FIELD;
    st->isBusBusy = true;
    tport_own_header[instance] = 1U;
    TPORT_CRITICAL_EXIT(saved);
    TPORT_BREAK_SEND(instance); /* TODO 4a; the read-back of this break (TODO 5) is what continues the header */
    return TPORT_OK;
}

/* Send the response and its checksum (item 5), only after LIN_PID_OK (item 4): the core calls this from inside the callback. The first byte goes out now; the interrupt sends the
   rest as each byte is read back (TODO 7b). */
lin_status_t LIN_DRV_SendFrameData(uint32_t instance, const uint8_t *txBuff, uint8_t txSize)
{
    lin_state_t *st = tport_ready(instance);
    tport_irq_state saved;

    if ((st == (lin_state_t *)0) || (txBuff == (const uint8_t *)0) || (txSize == 0U) || (txSize > 8U))
    {
        return LIN_ERROR;
    }
    TPORT_CRITICAL_ENTER(saved);
    st->txBuff = txBuff;
    st->txSize = txSize;
    st->cntByte = 0U;
    st->checkSum = tport_checksum(txBuff, txSize, st->currentPid);
    st->isTxBusy = true;
    st->currentNodeState = LIN_NODE_STATE_SEND_DATA;
    TPORT_CRITICAL_EXIT(saved);
    TPORT_TX_PUT(instance, txBuff[0]);
    return TPORT_OK;
}

/* Receive rxSize data bytes and the checksum (items 4, 5, 7): the core calls this from inside the callback. state->rxSize holds the size that was asked for; the interrupt counts
   the bytes in state->cntByte (TODO 7a). */
lin_status_t LIN_DRV_ReceiveFrameData(uint32_t instance, uint8_t *rxBuff, uint8_t rxSize)
{
    lin_state_t *st = tport_ready(instance);
    tport_irq_state saved;

    if ((st == (lin_state_t *)0) || (rxBuff == (uint8_t *)0) || (rxSize == 0U) || (rxSize > 8U))
    {
        return LIN_ERROR;
    }
    TPORT_CRITICAL_ENTER(saved);
    st->rxBuff = rxBuff;
    st->rxSize = rxSize;
    st->cntByte = 0U;
    st->timeoutCounterFlag = false;
    st->isRxBusy = true;
    st->currentNodeState = LIN_NODE_STATE_RECV_DATA;
    TPORT_CRITICAL_EXIT(saved);
    return TPORT_OK;
}

/* Ignore the response of this frame (item 4) and go idle. A sleeping node stays asleep: only a wake-up leaves sleep. */
lin_status_t LIN_DRV_AbortTransferData(uint32_t instance)
{
    lin_state_t *st = tport_ready(instance);
    tport_irq_state saved;

    if (st == (lin_state_t *)0)
    {
        return LIN_ERROR;
    }
    TPORT_CRITICAL_ENTER(saved);
    if (st->currentNodeState != LIN_NODE_STATE_SLEEP_MODE)
    {
        tport_go_idle(st);
    }
    TPORT_CRITICAL_EXIT(saved);
    return TPORT_OK;
}

/* The data bytes still missing (item 7). The core raises its "partial response" timeout only if state->rxSize (the requested size) is larger than this, i.e. at least one byte arrived. */
lin_status_t LIN_DRV_GetReceiveStatus(uint32_t instance, uint8_t *bytesRemaining)
{
    lin_state_t *st = tport_ready(instance);

    if ((st == (lin_state_t *)0) || (bytesRemaining == (uint8_t *)0))
    {
        return LIN_ERROR;
    }
    *bytesRemaining = (st->cntByte < st->rxSize) ? (uint8_t)(st->rxSize - st->cntByte) : 0U;
    return TPORT_OK;
}

/* Enter sleep (state SLEEP_MODE, item 8): bytes are ignored until a wake-up pulse or a break. TODO 7f: if your UART needs another receive setup while asleep, do it here. */
lin_status_t LIN_DRV_GoToSleepMode(uint32_t instance)
{
    lin_state_t *st = tport_ready(instance);
    tport_irq_state saved;

    if (st == (lin_state_t *)0)
    {
        return LIN_ERROR;
    }
    TPORT_CRITICAL_ENTER(saved);
    tport_own_header[instance] = 0U;
    tport_timeout_armed[instance] = 0U;
    st->currentNodeState = LIN_NODE_STATE_SLEEP_MODE;
    st->isTxBusy = false;
    st->isRxBusy = false;
    st->isBusBusy = false;
    TPORT_CRITICAL_EXIT(saved);
    return TPORT_OK;
}

/* Force idle. Like the abort, it leaves a sleeping node asleep (the core calls it on a header timeout, not to wake). */
lin_status_t LIN_DRV_GotoIdleState(uint32_t instance)
{
    return LIN_DRV_AbortTransferData(instance);
}

/* A dominant pulse of 250 us to 5 ms (TODO 4b, item 8). The node is awake afterwards. */
lin_status_t LIN_DRV_SendWakeupSignal(uint32_t instance)
{
    lin_state_t *st = tport_ready(instance);
    tport_irq_state saved;

    if (st == (lin_state_t *)0)
    {
        return LIN_ERROR;
    }
    TPORT_CRITICAL_ENTER(saved);
    if (st->currentNodeState == LIN_NODE_STATE_SLEEP_MODE)
    {
        tport_go_idle(st);
    }
    TPORT_CRITICAL_EXIT(saved);
    TPORT_WAKE_PULSE(instance);
    return TPORT_OK;
}

/* the currentNodeState the driver keeps (item 2) */
lin_node_state_t LIN_DRV_GetCurrentNodeState(uint32_t instance)
{
    lin_state_t *st = tport_ready(instance);

    return (st != (lin_state_t *)0) ? st->currentNodeState : LIN_NODE_STATE_UNINIT;
}

/* Called by the core (lin_process_parity, through the inline wrapper LIN_DRV_ProcessParity). typeAction MAKE_PARITY (0): `PID` is an id, return the protected identifier.
   CHECK_PARITY (1): `PID` is a PID, return the 6-bit id if both parity bits are right and 0xFF if not (vectors: docs/BENCH.md). */
uint8_t LIN_ProcessParity(uint8_t PID, uint8_t typeAction)
{
    return (typeAction == CHECK_PARITY) ? tport_pid_check(PID) : tport_pid_make(PID);
}

/* (*) Reached only through the inline wrapper LIN_DRV_MakeChecksumByte: a compiler without `inline` emits the wrapper and then needs this at link time. Define all 19. */
uint8_t LIN_MakeChecksumByte(const uint8_t *buffer, uint8_t sizeBuffer, uint8_t PID)
{
    return tport_checksum(buffer, sizeBuffer, PID);
}

/* (*) Likewise. The profile has no auto-baud (LP-2.1) and the generated configuration installs no timer callback, so the core never calls this. */
lin_status_t LIN_AutoBaudCapture(uint32_t instance)
{
    (void)instance;
    return LIN_IFC_NOT_SUPPORT;
}

/* ---- the byte engine (TODO 7): the interrupt side ----------------------------------------------------------------------------------------------------------------------------- */

/* A break was detected (TODO 5). Asleep: the first break wakes the node: report LIN_WAKEUP_SIGNAL (item 8); this header is lost, which the standard allows. Awake: the header begins. */
static void tport_on_break(uint32_t instance, lin_state_t *st)
{
    if (st->currentNodeState == LIN_NODE_STATE_SLEEP_MODE)
    {
        tport_go_idle(st);
        tport_emit(instance, LIN_WAKEUP_SIGNAL, st->currentId);
        return;
    }
    st->currentNodeState = LIN_NODE_STATE_RECV_SYNC;
    st->isBusBusy = true;
    tport_emit(instance, LIN_RECV_BREAK_FIELD_OK, st->currentId); /* the core resets its frame timeout on this event */
    if (tport_own_header[instance] != 0U)
    {
        TPORT_TX_PUT(instance, TPORT_SYNC_BYTE); /* the commander's own break was read back: the sync byte follows it */
    }
}

/* A good byte (no framing error, no overrun) arrived. The header states are done; the data states are the work of TODO 7. */
static void tport_on_byte(uint32_t instance, lin_state_t *st, uint8_t byte)
{
    lin_event_id_t event;
    uint8_t id;

    switch (st->currentNodeState)
    {
    case LIN_NODE_STATE_RECV_SYNC:
        if (byte != TPORT_SYNC_BYTE)
        {
            /* on the node that sent it, a byte that is not what it sent is a read-back error (LP-2.6) */
            event = (tport_own_header[instance] != 0U) ? LIN_READBACK_ERROR : LIN_SYNC_ERROR;
            tport_own_header[instance] = 0U;
            tport_go_idle(st);
            tport_emit(instance, event, st->currentId);
        }
        else
        {
            st->currentNodeState = LIN_NODE_STATE_RECV_PID;
            if (tport_own_header[instance] != 0U)
            {
                TPORT_TX_PUT(instance, st->currentPid);
            }
        }
        break;
    case LIN_NODE_STATE_RECV_PID:
        if ((tport_own_header[instance] != 0U) && (byte != st->currentPid))
        {
            tport_own_header[instance] = 0U;
            tport_go_idle(st);
            tport_emit(instance, LIN_READBACK_ERROR, st->currentId);
            break;
        }
        tport_own_header[instance] = 0U;
        id = tport_pid_check(byte);
        if (id == TPORT_ID_INVALID)
        {
            tport_go_idle(st);
            tport_emit(instance, LIN_PID_ERROR, st->currentId);
        }
        else
        {
            st->currentPid = byte;
            /* Item 4: the core decides the response inside this callback, with LIN_DRV_SendFrameData (publisher), LIN_DRV_ReceiveFrameData (subscriber) or
               LIN_DRV_AbortTransferData (ignore); no call means no response, and the node goes idle. */
            tport_emit(instance, LIN_PID_OK, id);
            if (st->currentNodeState == LIN_NODE_STATE_RECV_PID)
            {
                tport_go_idle(st);
            }
        }
        break;
    case LIN_NODE_STATE_RECV_DATA:
        /* TODO 7a: store the byte in state->rxBuff[cntByte] while cntByte < rxSize; the byte after the last data byte is the checksum: compare it with tport_checksum(rxBuff, rxSize,
           currentPid) and emit LIN_RX_COMPLETED or LIN_CHECKSUM_ERROR, then go idle. A response that stops short is the timeout's business (LIN_DRV_TimeoutService). */
        break;
    case LIN_NODE_STATE_SEND_DATA:
        /* TODO 7b: the byte read back must equal the byte that was sent (txBuff[cntByte], then state->checkSum): if not, emit LIN_READBACK_ERROR and go idle (LP-2.6). Otherwise send the next
           byte (the checksum after the last data byte); when the checksum is read back, emit LIN_TX_COMPLETED and go idle. */
        break;
    case LIN_NODE_STATE_IDLE:
        /* TODO 7c: an awake, idle node reports EVERY byte it receives, so that the core's idle count restarts at the last transition of the bus (LP-11.9): the response bytes of a frame it
           ignored, the rest of a frame it abandoned. The event is LIN_NO_EVENT with timeoutCounterFlag clear. */
        break;
    default:
        /* SLEEP_MODE: a sleeping node ignores bytes until a wake-up pulse or a break (item 8). TODO 7c: a pulse of 250 us or more must wake the node, as a received byte with dominant data
           bits (0xF0 for a pulse of 250 us, 0x00 for 9 bit times) or as a break; one shorter than 150 us should not. */
        break;
    }
}

/* Call this from the interrupt vector of instance `instance` (TODO 8), e.g. `void UART1_IRQHandler(void) { tport_uart_isr(1U); }`. The status flags are read once; a break
   comes first, and the byte it produced (0x00 with a framing error on most UARTs) is not data. */
void tport_uart_isr(tport_u8 instance)
{
    lin_state_t *st = tport_ready(instance);
    uint8_t status;
    uint8_t byte;
    uint8_t broke = 0U;

    if (instance >= TPORT_INSTANCES)
    {
        return;
    }
    status = TPORT_STATUS(instance);
    if (st == (lin_state_t *)0)
    {
        /* LIN_DRV_Init has not run for this instance: drain the UART so that it stops asking */
        if ((status & TPORT_ST_RXNE) != 0U)
        {
            byte = TPORT_RX_GET(instance);
            (void)byte;
        }
        if (TPORT_BREAK_DETECTED(instance))
        {
            TPORT_BREAK_CLEAR(instance);
        }
        return;
    }
    if (TPORT_BREAK_DETECTED(instance))
    {
        TPORT_BREAK_CLEAR(instance);
        broke = 1U;
        tport_on_break(instance, st);
    }
    if ((status & TPORT_ST_RXNE) != 0U)
    {
        byte = TPORT_RX_GET(instance);
        if (broke != 0U)
        {
            /* the byte of the break: not data */
        }
        else if ((status & (TPORT_ST_FE | TPORT_ST_OVR)) != 0U)
        {
            /* TODO 7d: LIN_FRAME_ERROR for a framing error (stop bit not recessive), LIN_RX_OVERRUN for a byte lost; both end the frame in progress (LP-7.1) */
        }
        else
        {
            tport_on_byte(instance, st, byte);
        }
    }
}
