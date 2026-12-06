# Independent packed-datapath replay

[`run_independent.py`](run_independent.py) generates image pairs and legal column schedules. Its oracle sums every pixel of every candidate window; it does not import the project's rolling-sum code. [`tb_independent_replay.sv`](tb_independent_replay.sv) drives public ports and checks the visible winner and the next-edge consumer sample.

```sh
python tests/independent_control/run_independent.py --self-check --out-dir build/independent
```

On a system without the bundled Windows tool paths, add `--iverilog /path/to/iverilog --vvp /path/to/vvp`. `--generate-only` checks the vectors, **not** the RTL. Real simulation produces commands, manifests, logs and observed CSVs in the chosen directory under `build/`.

The original bench was written against the public contract. The later vector revision deliberately poisons the unselected eye's load data, after the first revision missed a coupled write-enable fault. Default cases cover one and multiple lanes, ties, independent writes, bank wrap, spare-row prefetch, stalls, clear/drain and restart. Mature interior results are checked, not unspecified early border costs. This bench assumes a legal caller; illegal caller schedules and bus-write borders have [separate checks](../../docs/verification.md).
