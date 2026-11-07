<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Architecture

How the pieces fit: the layers of the BSD core, the seam a port implements, what the generator must emit, and the generator's own structure. Derived from the BSD upstream sources
(`upstream/mcux-lin_stack`, commit in `upstream/UPSTREAM.md`); the statements about the seam are the ones `tests/test_port_contract.py` measures.

## 1. Layers of the BSD core

```
application            l_sig_*/l_flg_*/l_ifc_*/ld_*   (LIN 2.x API; headers lin_common_api.h, lin_commontl_api.h)
-----------------------------------------------------------------------------------------------------
coreapi/               lin_common_api.c  lin_common_proto.c  lin_lin21_proto.c  lin_j2602_proto.c
transport/             lin_commontl_api.c  lin_commontl_proto.c         (diagnostic transport layer)
diagnostic/            lin_diagnostic_service.c                         (ld_* diagnostic services)
-----------------------------------------------------------------------------------------------------
lowlevel/lin.c         lin_lld_*()   the core's low-level layer: 12 functions the layers above call, implemented here on top of the seam below
-----------------------------------------------------------------------------------------------------
the seam               LIN_DRV_*() and three helpers (section 2): what a port implements.
                       Upstream's lowlevel/lin_driver.c implements it as a thin wrapper over NXP's SDK `fsl_lin_lpuart` (LIN_LPUART_*)
-----------------------------------------------------------------------------------------------------
generated, per project lin_cfg.h / lin_cfg.c       <- what the generator emits
hardware               UART / SCI / LPUART
```

`lowlevel/lin.c` calls the `LIN_DRV_*` functions declared in `include/lin_driver.h`; upstream's `lowlevel/lin_driver.c` implements them over `fsl_lin_lpuart` (an SDK driver that is
not in the snapshot), so *as shipped* the core is bound to the LPUART. For any other UART a port implements the seam itself and replaces `lin_driver.c`; everything above the seam is
MCU-independent.

## 2. The port interface (the seam)

One instance per hardware interface, selected by the `instance` argument; the core maps an interface handle `iii` to a hardware instance through the generated `g_lin_virtual_ifc`. The seam is
**19 symbols**: 17 functions (the `LIN_DRV_*` calls, `LIN_SetTimeoutCounter` and `LIN_ProcessParity`) and the 2 helpers `LIN_MakeChecksumByte` and `LIN_AutoBaudCapture`. The table in
[`BENCH.md`](BENCH.md) (between its `port-contract` markers) says what each must do; `tests/test_port_contract.py` checks it against the core, and `tests/stubs/lin_port_stub.c` defines exactly these symbols with empty bodies.

| symbol | purpose |
|---|---|
| `LIN_DRV_Init` / `LIN_DRV_Deinit` | bring the UART/LIN peripheral up or down for an instance; `Init` keeps the `lin_state_t` it is given and returns 0 |
| `LIN_DRV_InstallCallback` | store the callback the driver calls for every event |
| `LIN_DRV_EnableIRQ` / `LIN_DRV_DisableIRQ` | the instance's interrupts |
| `LIN_DRV_TimeoutService` / `LIN_SetTimeoutCounter` | the tick, called every `TIME_OUT_UNIT_US`, and the counter it counts down while a response is in progress; expiry on tick n+1 |
| `LIN_DRV_MasterSendHeader` | commander: break, sync and PID of an id; also from sleep |
| `LIN_DRV_SendFrameData` / `LIN_DRV_ReceiveFrameData` / `LIN_DRV_AbortTransferData` | answer a header: publish a response with its checksum, subscribe to one, or ignore it |
| `LIN_DRV_GetReceiveStatus` | data bytes of the response still missing |
| `LIN_DRV_GoToSleepMode` / `LIN_DRV_GotoIdleState` | enter sleep, leave it for idle |
| `LIN_DRV_SendWakeupSignal` | a dominant pulse of 250 us to 5 ms |
| `LIN_DRV_GetCurrentNodeState` | the node state the driver keeps (idle, break, sync, PID, data, sleep, ...) |
| `LIN_ProcessParity` | make or check the parity bits of a PID |
| `LIN_MakeChecksumByte`, `LIN_AutoBaudCapture` | the checksum byte (enhanced, classic for ids 60 and 61); auto-baud capture (a port without it returns "not supported"); called only through `static inline` wrappers |

Events flow upward through the callback installed with `LIN_DRV_InstallCallback`: the driver sets `currentEventId` (`LIN_RECV_BREAK_FIELD_OK`, `LIN_PID_OK`, `LIN_TX_COMPLETED`,
`LIN_RX_COMPLETED`, `LIN_CHECKSUM_ERROR`, `LIN_READBACK_ERROR`, `LIN_FRAME_ERROR`, `LIN_NO_EVENT` with the timeout flag, `LIN_WAKEUP_SIGNAL`, ...) and `currentId`, and calls it. `lowlevel/lin.c`
translates the event into a `lin_lld_event_id_t` (`LIN_LLD_PID_ERR`, `…_CHECKSUM_ERR`, `…_FRAME_ERR`, `…_READBACK_ERR`, `…_RX_COMPLETED`, `…_TX_COMPLETED`, `…_BUS_ACTIVITY_TIMEOUT`,
`…_NODATA_TIMEOUT`, `…_LAST_RESPONSE_SHORT_ERR`) for the protocol layers above through `lin_pid_resp_callback_handler(iii, event_id, id)`. The 12 `lin_lld_*` functions (`lin_lld_init`,
`lin_lld_deinit`, `lin_lld_int_enable`, `lin_lld_int_disable`, `lin_lld_get_state`, `lin_lld_tx_header`, `lin_lld_set_response`, `lin_lld_rx_response`, `lin_lld_ignore_response`,
`lin_lld_tx_wake_up`, `lin_lld_set_low_power_mode`, `lin_lld_timeout_service`) are the core's own layer between its protocol code and the seam: a port does not implement them.

A port is therefore: the 19 symbols, an ISR (or XGATE thread) that feeds bytes, breaks and errors in and the callback out, and a periodic timer calling `LIN_DRV_TimeoutService`. This is the work
item for each MCU row in [`HARDWARE-MATRIX.md`](HARDWARE-MATRIX.md); the rules, rule by rule, are in [`PORTING.md`](PORTING.md) section 3. The lite core has its own, smaller seam
(`lite/include/lite_seam.h`, [`SCOPE-LIN-CP-PROFILE.md`](SCOPE-LIN-CP-PROFILE.md) section 4).

## 3. The generator contract (`lin_cfg.h` / `lin_cfg.c`)

`lin.h` declares what the generated translation unit must define; `tests/test_compile.py` compiles the generator's output with the unmodified core and `tests/test_port_contract.py` links it.

* **Counts / switches (macros):** `LIN_NUM_OF_IFCS`, `LIN_NUM_OF_MASTER_IFCS`, `LIN_NUM_OF_SLAVE_IFCS`,
  `HARDWARE_INSTANCE_COUNT`, `LIN_NUM_OF_FRMS`, `LIN_NUM_OF_SCHD_TBL`, `LIN_FRAME_BUF_SIZE`, `LIN_FLAG_BUF_SIZE`,
  `MAX_LENGTH_SERVICE`, `TIME_OUT_UNIT_US`, and the `SUPPORT_*` feature switches (`SUPPORT_MASTER_MODE`,
  `SUPPORT_SLAVE_MODE`, `SUPPORT_PROTOCOL_21`, `SUPPORT_PROTOCOL_J2602`, `SUPPORT_TRANSPORT_LAYER`,
  `SUPPORT_DIAG_CLASS_II/III`, `SUPPORT_DIAG_SERVICE`).
* **Tables:** `g_lin_node_attribute_array` (responder attributes), `g_lin_master_data_array`,
  `g_lin_tl_descriptor_array`, `g_lin_protocol_user_cfg_array`, `g_lin_protocol_state_array`,
  `g_lin_frame_data_buffer`, `g_lin_flag_handle_tbl`, `g_lin_frame_flag_handle_tbl`,
  `g_lin_frame_updating_flag_tbl`, `g_lin_virtual_ifc`, `g_lin_hardware_ifc`, `timerGetTimeIntervalCallbackArr`,
  `g_buffer_backup_data`. By default (`state_in_cfg = false`) `lowlevel/lin.c` defines the per-interface state arrays (`g_lin_tl_descriptor_array`, `g_lin_protocol_state_array`,
  `g_lin_master_data_array`) and the generator does not emit them.
* **Callouts:** `lin_tl_callback_handler` and `ld_read_by_id_callout` belong to the transport and diagnostic layers, which a profile build (`SUPPORT_TRANSPORT_LAYER 0`) compiles out: the link of
  `tests/test_port_contract.py` needs only the symbols of section 2.

The generator emits this contract (`src/lingen/emit_core.py`) and, for `core.kind = "lite"`, the lite core's tables (`src/lingen/emit_lite.py`); [`GENERATOR.md`](GENERATOR.md) describes both, and
how each object is placed in memory. The application-facing names (`spec/interface-names.md`) are generated into `lin_app_names.h`, so an application includes only that header.

## 4. Semantic model (inside the generator)

```
LDF text ──► lexer.py, ldf.py (LIN 2.2A configuration-language grammar, restricted to the LIN-CP subset) ──► model:
                nodes, signals (scalar/byte-array, init values), frames (unconditional), schedule tables, node attributes
TOML text ──► config.py ──► per-interface settings: which node on which interface, role, hardware instance, baud, time bases,
                idle timeout, core kind and patches, placement of objects, inert interfaces
model ──► model.py: validators V-01 to V-23 (frame-ID/PID, signal bit ranges, byte packing, schedule slot timing vs. time base,
                idle window, placement keys) and the global layout (frame handles, buffer and flag offsets, schedule handles)
       ──► emit_core.py (lin_cfg.h, lin_cfg.c), emit_lite.py (lite_cfg.h, lite_cfg.c), emit_names.py (lin_app_names.h), emit_json.py (frames.json)
```

A construct outside the profile stops the generator with `file:line: unsupported (outside the LIN-CP profile): <construct>`; nothing is ignored silently. The C tables carry
frame ids as bare numbers, so a swapped id would not be visible in them: the generator writes the ID and PID of every frame to `frames.json`, and the test suite asserts them against
the standard's table (`tests/test_frames_json.py`, `tests/test_pid.py`).

## 5. Profile and the reduced core

The stack implements a small profile of LIN ([`SCOPE-LIN-CP-PROFILE.md`](SCOPE-LIN-CP-PROFILE.md)): unconditional frames, schedule tables, flags, sleep/wake,
fixed baud, no transport or diagnostics. Two cores meet it and share the generator's semantic model and the test bench:
(A) the BSD core with its unused features switched off, whose interface is §2–§3; (B) `lin-cp-lite`, a minimal core with its own seam (11 operations down, 2 entry points up and a
critical-section pair) and static tables, with (A) as a differential oracle. The generator therefore emits through a small emitter interface, one emitter per core, and `core.kind`
(`"open"` or `"lite"`) in the configuration chooses.

## 6. Language and layout

* Generator: Python 3, standard library only, own small output writers (`cwriter.py`; no template engine). Tests with `unittest`.
* `src/` the generator, `lite/` the lite core, `ports/<mcu>/` low-level ports and `ports/template/`, `tests/` host tests and the virtual LIN bus, `spec/` the specification
  (profile, LDF subset, model, configuration, interface names, lite core), `patches/` the changes to the vendored core, `upstream/` the vendored BSD core.
