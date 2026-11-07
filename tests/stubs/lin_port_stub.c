/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lin_port_stub.c - the smallest port: exactly the symbols of the seam contract in docs/BENCH.md ("The LIN_DRV_* contract"), with
 * empty bodies. Ours, written from that table and from the prototypes in upstream/mcux-lin_stack/include/lin_driver.h (which this
 * file includes, so a wrong signature does not compile). It is not a driver: nothing here moves a byte. tests/test_port_contract.py
 * links the core and a generated configuration with it and requires no undefined and no duplicate symbol, and that this file
 * defines the documented symbols and nothing else.
 *
 * The two functions marked (*) are reached only through the static inline wrappers of lin_driver.h: a compiler that does not
 * support `inline` (CodeWarrior for the S12, with -Dinline=) emits the wrappers and so needs them at link time.
 */
#include "lin_driver.h"

lin_status_t LIN_DRV_Init(uint32_t instance, lin_user_config_t *linUserConfig, lin_state_t *linCurrentState)
{
    (void)instance;
    (void)linUserConfig;
    (void)linCurrentState;
    return (lin_status_t)0;
}

lin_status_t LIN_DRV_Deinit(uint32_t instance)
{
    (void)instance;
    return (lin_status_t)0;
}

lin_callback_t LIN_DRV_InstallCallback(uint32_t instance, lin_callback_t function)
{
    (void)instance;
    return function;
}

lin_status_t LIN_DRV_EnableIRQ(uint32_t instance)
{
    (void)instance;
    return (lin_status_t)0;
}

lin_status_t LIN_DRV_DisableIRQ(uint32_t instance)
{
    (void)instance;
    return (lin_status_t)0;
}

void LIN_DRV_TimeoutService(uint32_t instance)
{
    (void)instance;
}

void LIN_SetTimeoutCounter(uint32_t instance, uint32_t timeoutValue)
{
    (void)instance;
    (void)timeoutValue;
}

lin_status_t LIN_DRV_MasterSendHeader(uint32_t instance, uint8_t id)
{
    (void)instance;
    (void)id;
    return (lin_status_t)0;
}

lin_status_t LIN_DRV_SendFrameData(uint32_t instance, const uint8_t *txBuff, uint8_t txSize)
{
    (void)instance;
    (void)txBuff;
    (void)txSize;
    return (lin_status_t)0;
}

lin_status_t LIN_DRV_ReceiveFrameData(uint32_t instance, uint8_t *rxBuff, uint8_t rxSize)
{
    (void)instance;
    (void)rxBuff;
    (void)rxSize;
    return (lin_status_t)0;
}

lin_status_t LIN_DRV_AbortTransferData(uint32_t instance)
{
    (void)instance;
    return (lin_status_t)0;
}

lin_status_t LIN_DRV_GetReceiveStatus(uint32_t instance, uint8_t *bytesRemaining)
{
    (void)instance;
    *bytesRemaining = 0U;
    return (lin_status_t)0;
}

lin_status_t LIN_DRV_GoToSleepMode(uint32_t instance)
{
    (void)instance;
    return (lin_status_t)0;
}

lin_status_t LIN_DRV_GotoIdleState(uint32_t instance)
{
    (void)instance;
    return (lin_status_t)0;
}

lin_status_t LIN_DRV_SendWakeupSignal(uint32_t instance)
{
    (void)instance;
    return (lin_status_t)0;
}

lin_node_state_t LIN_DRV_GetCurrentNodeState(uint32_t instance)
{
    (void)instance;
    return LIN_NODE_STATE_IDLE;
}

uint8_t LIN_ProcessParity(uint8_t PID, uint8_t typeAction)
{
    (void)typeAction;
    return PID;
}

/* (*) */
uint8_t LIN_MakeChecksumByte(const uint8_t *buffer, uint8_t sizeBuffer, uint8_t PID)
{
    (void)buffer;
    (void)sizeBuffer;
    return PID;
}

/* (*) */
lin_status_t LIN_AutoBaudCapture(uint32_t instance)
{
    (void)instance;
    return LIN_IFC_NOT_SUPPORT; /* what upstream's lin_driver.c returns for an instance without auto-baud capture */
}
