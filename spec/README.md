# spec/

The specifications: facts, requirements and tables for the generator, the cores and the ports. Requirement ids (`LP-n.m`), gap ids (`G-n`), validator ids (`V-n`) and test ids (`T:name`) are stable; the code and the tests cite them.
`interface-names.md` lists every identifier carried over for source compatibility.

| File | What |
|---|---|
| `lincp-profile.md` | behaviour of a LIN-CP node: wire, schedule runner, signals, flags, status, sleep/wake, dual interfaces, contexts, port contract, capacities, known gaps of the open core, test index (`LP-n.m`) |
| `ldf-subset.md` | the LDF grammar subset, what is accepted and ignored, canonical `unsupported` errors |
| `model.md` | entities, exact time arithmetic, PID/checksum/packing vectors, generated-name rules, validators `V-01..V-23`, `frames.json` content |
| `lite-core.md` | `lin-cp-lite`, the minimal core of track B: budgets, the seam, the generator contract, the differential run |
| `config.md` | the generator's configuration file, including `inert` interfaces |
| `interface-names.md` | the single list of identifiers carried over from the legacy flow |
