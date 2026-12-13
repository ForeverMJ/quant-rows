# quant-rows

Decode little-endian GGML quantized blocks into a caller-owned float buffer using safe Rust. The CLI extracts one named tensor from a GGUF v2/v3 model and streams its values as little-endian binary32. Neither the CLI nor the library links GGML. Each shipping row kernel has a reproducible comparison against the pinned GGML scalar C implementation.

## Use

Install from the GitHub release tag with Rust 1.90 or later.

```sh
cargo install --git https://github.com/ForeverMJ/quant-rows --tag v0.1.0 --locked
curl -fL https://huggingface.co/ggml-org/models/resolve/main/tinyllamas/stories15M-q4_0.gguf -o stories.gguf
quant-rows stories.gguf blk.0.attn_q.weight > attn-q.f32le
sha256sum attn-q.f32le
```

For the model with SHA-256 `66967fbece6dbe97886593fdbb73589584927e29119ec31f08090732d1861739`, the 82,944 output values hash to `72db5cf5a345a3dcfd65bc0aa6209116fcb0c5221d6031e1805fdd08eeba1887`. An independent executable using GGML's own GGUF reader and CPU conversion produces identical bytes. The CLI uses bounded tensor buffers, checks the target's bounds and writes to stdout. Check the exit status before consuming output; a late I/O or metadata error can leave a partial stream.

Use this Git dependency in a downstream Cargo project:

```toml
[dependencies]
quant-rows = { git = "https://github.com/ForeverMJ/quant-rows", tag = "v0.1.0" }
```

```rust
use quant_rows::{decode, Format};

let mut block = [0u8; 18];
block[..2].copy_from_slice(&0x3c00u16.to_le_bytes()); // unit scale
let mut values = [0.0; 32];
decode(Format::Q4_0, &block, &mut values).unwrap();
assert_eq!(values, [-8.0; 32]);
```

## Formats and performance

Every format emits 32 floats per block. The library rejects incomplete blocks, wrong output length, nonfinite scales or biases, and calls larger than 2^26 blocks. On an error the caller's output stays untouched. Empty input with empty output succeeds.

| Format | Input bytes per block | Measured input GiB/s |
|---|---:|---:|
| Q4_0 | 18 | 2.460 |
| Q4_1 | 20 | 2.293 |
| Q5_0 | 22 | 1.376 |
| Q5_1 | 24 | 1.585 |
| Q8_0 | 34 | 4.270 |

Single-thread warm-buffer measurements on an Intel i7-14700KF, Linux x86-64, Rust 1.90 release profile. Each measurement includes metadata validation and output writes, excludes file I/O, and uses 65,536 blocks per call for 32 repetitions. Reproduce with `cargo run --release --locked --example throughput`. These are local measurements; no speedup over a SIMD backend is claimed.

## Reproduce verification

On x86-64 Linux, install Git, GCC, binutils, Python 3.12 with venv/pip and Rust/Cargo 1.90.0. Run from a repository checkout:

```sh
./scripts/verify.sh
```

The command creates a cached Python verification environment, obtains the pinned source objects, checks frozen manifests, extracts each shipping method from the actual Rust module, runs its formal check and compiles a native C/Rust replay. It prints JSON and succeeds only if every candidate is proved under the contract and matches replay. To reuse existing Git objects pass `--ggml /path/to/ggml --candle /path/to/candle`. Set `QUANT_VERIFY_VENV` to reuse an existing verification environment. Cargo also needs access to its locked crates or an already populated cache.

The proof checks all 32 positions for arbitrary legal payloads under the verifier's little-endian, finite-metadata, exact-length, 64-bit row contract (up to 2^26 blocks). It compares compiled integer projections symbolically, checks output coverage, and checks ordered floating operations and their operands using a trusted source front end. The wire parser, GGUF reader, compiler and final binary are outside the formal claim. Each shipping method also matched 4,096 native rows / 4,255,872 float outputs. The independent end-to-end checks exercise the wire-to-float path for all five formats, including the real Q4_0 model tensor. See [shipping results](evidence/shipping.json), [wire/CLI results](evidence/gguf.json), [GGML revision](https://github.com/ggml-org/ggml/tree/4b326040f9303c302abf1ab9703261be2286b167) and [Candle revision](https://github.com/huggingface/candle/tree/27c71477232e245c413d7f8d8ce8d466d97fe5a5).

```sh
cargo test --locked
# Also requires CMake, make, C/C++ compilers and the model above:
./scripts/model_check.sh /path/to/ggml stories.gguf
```

## Frozen agent trial

The [public protocol commit](https://github.com/ForeverMJ/quant-rows/commit/e101a48a4b74bd404c28da1d878bb1628ff43939) predates generation. Five independent pure OpenCode sessions used openai/gpt-6.2-sol and received the original C kernel, type and contract. All five first drafts were byte-distinct from the archived corpus and matched native replay. Four proved; Q5_1 exceeded the verifier's integer-expression coverage. The shipping Q5_1 comes from an earlier proved candidate. No rules were added and no agent received feedback during the trial.

| First draft | Verdict | Reported tokens | Generation s | Validation s |
|---|---|---:|---:|---:|
| Q4_0 | proved | 1,448 | 7.33 | 10.87 |
| Q4_1 | proved | 1,537 | 8.88 | 10.28 |
| Q5_0 | proved | 1,652 | 8.56 | 11.06 |
| Q5_1 | unsupported | 1,683 | 9.82 | 10.44 |
| Q8_0 | proved | 1,369 | 7.15 | 10.15 |

Validation wall time per candidate includes builds and replay. Subscription billing supplied no request-level dollar price. The batch spent 7,689 tokens, or about 1,922 per accepted first draft including the unsuccessful attempt. This trial measures additional proposals for five known functions; measuring engineering cost across new functions or libraries requires a separate trial.

Re-score the archived candidates with `./scripts/verify.sh --blind`. Exit status 2 means that at least one proof remains unsupported; examine the per-candidate JSON. Candidate code, prior-duplicate checks, proof routes, usage and timing are in [the trial record](blind/results.json). The frozen generator prompt is available via `python3 verifier/make_prompt.py GGML CANDLE FORMAT --free`. The generator used the [Boulder orchestration library](https://github.com/ForeverMJ/boulder-swarm) and [text-only worker](scripts/worker.ts).

MIT. Upstream license notices are included in LICENSE-GGML and LICENSE-Candle.

To run fresh candidates, use the verification Python environment, Bun, the native OpenCode 1.18.33 executable, an authenticated OpenCode installation, and a Boulder checkout containing `src/orchestrator/agentLifecycle.ts` (tested at `518397f17cb5ec217bee6542298226d52d8700e0`). The runner creates a new output directory. It uses the OpenAI subscription configured in OpenCode, sends the public kernel prompts, and saves local event logs. Review generated Rust as trusted local code before using this experiment outside the controlled first-draft setting.

```sh
OPENCODE_BIN=/absolute/path/to/native/opencode python scripts/run_trial.py BOULDER GGML CANDLE NEW_OUTPUT_DIRECTORY
```
