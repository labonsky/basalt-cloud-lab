# basalt-cloud-lab

Run one model at a time with [Basalt v0.11.0](https://github.com/jesdga95/basalt/releases/tag/v0.11.0) on both RTX 5090s. Both models use a 1M context (1,048,576 tokens shared by the prompt and reply), the same API key and the same Tailscale Serve address.

| Model | Install once | Start | Defaults |
|---|---|---|---|
| [DeepSeek V4.1 Flash 1214 STQ 3.250 bpw](https://huggingface.co/florian862-art/DeepSeek-V4.1-Flash-1214-STQ-Basalt) | `python3 basalt.py install deepseek` | `python3 basalt.py start deepseek` | Split, direct NVMe reads |
| [Mistral 5 Nano Preview MXFP4](https://huggingface.co/jesdga/Mistral-5-Nano-Basalt) | `python3 basalt.py install mistral` | `python3 basalt.py start mistral` | Tensor, INT8 KV, `--spec 4`, one slot, text only |

Omitting the model selects DeepSeek. Install only the packs you want. Run `python3 basalt.py stop` before switching models or installing another pack.

## Install once

- Use the regular Debian 13 account with sudo, CUDA 13 cuBLAS and connected Tailscale. [Park the cloud lab](https://github.com/labonsky/lifecycle-cloud-lab) before inference.
- Allow about 380 GiB for DeepSeek or 61 GiB for Mistral including spare space. Run in Zellij. Repeat the same install command to resume an interrupted download.
- New downloads pass SHA-256 verification before use. The installer reuses files already in `~/.local/share/basalt-cloud-lab/models/`. If you already have the verified `Mistral-5-Nano-Preview-MXFP4.basalt` there and the engine is installed, skip installation.

```fish
cd ~/projects
and git clone https://github.com/labonsky/basalt-cloud-lab.git
and cd basalt-cloud-lab
and python3 basalt.py install mistral
```

## Start

```fish
cd ~/projects/basalt-cloud-lab
and python3 basalt.py start mistral
```

- To switch back to an installed DeepSeek pack, finish any active requests, run `python3 basalt.py stop`, then `python3 basalt.py start deepseek`.
- Wait for Ready. Startup checks authenticated local health and the Tailscale Serve mapping. The service survives logout and stays off after reboot.
- Open the printed HTTP address on FW13. Basalt uses port `18080`. Leave [Horizon](https://github.com/labonsky/cloud-lab/blob/main/docs/01-openstack.md#open-horizon) on `8080` even while parked. For the OpenAI API append `/v1`. Tailscale encrypts the connection between devices. The console and API share a key.
- Read the key privately on the host with `cat ~/.local/share/basalt-cloud-lab/api-key`. Paste it into the console and send a test message. Keep it out of Git and logs.

## Compare DeepSeek peer mode

- Finish active requests before switching. Restart to change modes. No reinstall is needed.
- Use the same prompt in fresh chats with the same output limit for both modes. Compare time to first token and decode tokens per second. Leave direct NVMe reads enabled so the 150 GiB Engram table stays on disk.

```fish
cd ~/projects/basalt-cloud-lab
and git pull --ff-only
and python3 basalt.py stop
and python3 basalt.py start --peer
```

- To return to split mode, stop and run `python3 basalt.py start` without `--peer`.

## Stop

```fish
python3 ~/projects/basalt-cloud-lab/basalt.py stop
```

- Stop before restarting the cloud lab. This ends requests, releases the engine and closes its temporary tailnet listener. Other Serve rules stay in place.
- The installed packs, environment and key remain under `~/.local/share/basalt-cloud-lab`.
- For startup failures use `sudo journalctl -u basalt-cloud-lab -u basalt-cloud-lab-serve -n 60 --no-pager`. Run stop to clean up an interrupted start.

## Verified results

[DeepSeek](#gpu-placement-and-memory-speed) · [Mistral 5 Nano](#mistral-5-nano-benchmarks)

27 December 2026 · Basalt v0.11.0 · DeepSeek V4.1 Flash 1214 STQ 3.250 bpw · Ryzen 9 9950X3D · 256 GB DDR5 · two RTX 5090s

**Keep split mode, direct NVMe reads, one request, default speculation and automatic CPU placement (15 workers).** Installation, model checksum, Tailscale chat, shutdown and restart passed. The launcher needed no tuning changes.

### GPU placement and memory speed

Generation rates in tokens/s. Compare rows within each test. The two split baselines at 3,600 MT/s came from separate runs.

| Test | RAM (MT/s) | GPU mode | Conversation | JSON | Prose | Code | First token, 16K |
|---|---:|---|---:|---:|---:|---:|---:|
| GPU comparison | 3,600 | Single | 31.6 | 54.3 | 32.4 | 35.0 | 7.1 s |
| GPU comparison | 3,600 | Peer | 42.3 | 69.0 | 46.2 | 49.7 | 6.7 s |
| GPU comparison | 3,600 | Split | 50.6 | 157.0 | 54.0 | 63.2 | 5.5 s |
| RAM comparison | 3,600 | Split | 49.3 | 147.7 | 50.9 | 58.4 | 5.5 s |
| RAM comparison | 6,000 | Split | **67.5** | **197.3** | **68.1** | **76.2** | **5.0 s** |

- GPU comparison used two warm passes. `--gpu-share 11,9` still placed the split at layer 20. Both cards negotiated PCIe 5.0 x8 under load. Direct GPU-to-GPU access was unavailable.
- The 15-worker RAM comparison used one warm generation pass and two latency passes at 3,600 MT/s, then three warm passes at 6,000 MT/s. Read bandwidth rose from about 50 to 70 GB/s and generation improved 30–37%. CPU power rose from 135 to 176 W. A 1,500-token follow-up improved from 4.1 to 3.9 s.
- At 3,600 MT/s, tracing attributed 35–63% of generation time to waiting for CPU expert work. Tracing overhead was below measurement resolution. The wait share was not measured again at 6,000 MT/s.

### Worker count and energy

At 6,000 MT/s, 15 workers had the highest measured geometric mean across conversation, JSON, prose and code. Sixteen tied within measurement noise. Eight used 7–8% less combined CPU and GPU energy per token. Each run had three warm passes.

| Workers | Mean tokens/s | Change vs 15 (reported 95% range) | CPU W | Runs |
|---:|---:|---:|---:|---:|
| 8 | 90.0 | −2.3% (−5.4 to +0.8%) | 133 | 1 |
| 14 | 90.4 | −1.9% (−3.5 to −0.2%) | 172 | 1 |
| **15** | **92.2** | Baseline | 174 | 3 |
| 16 | 92.0 | −0.2% (−1.9 to +1.5%) | 173 | 2 |
| 17 | 90.9 | −1.4% (−2.8 to +0.1%) | 174 | 1 |
| 32 | 87.8 | −4.8% (−6.5 to −2.9%) | 183 | 1 |

### CCD pinning

The separate affinity test used shorter replies. Compare only within this test. Each CCD is an eight-core CPU chiplet. The V-Cache CCD has 96 MB of L3 and the frequency CCD has 32 MB. Rows B–E used eight workers. Rates and geometric means are in tokens/s. Energy covers CPU and GPUs.

| Test | Expert workers | Host thread | Conversation | JSON | Prose | Code | Geometric mean |
|---|---|---|---:|---:|---:|---:|---:|
| A | 15, both CCDs | Automatic | 69.3 | 172.0 | 61.8 | 73.1 | **85.7** |
| B | V-Cache | Automatic | 62.8 | 168.3 | 63.3 | 73.4 | 83.7 |
| C | Frequency | Automatic | 65.1 | 171.8 | 60.5 | 71.1 | 83.3 |
| D | V-Cache | Frequency | 64.4 | 171.7 | 61.2 | 74.3 | 84.2 |
| E | Frequency | V-Cache | 65.1 | 171.8 | 60.0 | 74.8 | 84.2 |
| Control | 8, both CCDs | Automatic | — | — | — | — | 83.6 |

| Test | Warm passes | First token (s) | CPU W | J/token | Change vs A | Reported 95% range |
|---|---:|---:|---:|---:|---:|---:|
| A | 3 | 0.69 | 178 | 6.00 | Baseline | — |
| B | 4 | 0.70 | 137 | 5.56 | −2.9% | −5.2 to −0.7% |
| C | 4 | 0.70 | 142 | 5.69 | −3.7% | −5.7 to −1.7% |
| D | 4 | 0.70 | 138 | **5.49** | −2.5% | −5.0 to +0.1% |
| E | 4 | 0.70 | 143 | 5.62 | −2.3% | −4.8 to +0.3% |
| Control | 2 | — | — | — | — | — |

The change estimates and ranges come from the benchmark report. They differ from ratios of the rounded geometric means above.

- **No measurable pinning advantage.** The eight-worker control fell within the pinned range. D and E tied to one decimal place. D used 8.5% less energy per token than A, with no clear lead over B.
- **No clear V-Cache advantage.** The reported difference was +0.9% (95% range −1.0 to +2.8%). Both CCDs ran at 5.3–5.4 GHz. A separate baseline check showed 93–94% L3 misses on V-Cache and 92–93% on the other CCD. The counter froze during the main run, so no B–E miss rates are available.
- **Host placement** changed little. In B and C the unpinned host already ran on the opposite CCD 97% of the time. Explicit separation changed throughput by +0.4% and +1.5%, within noise. GPU utilization stayed near 56% and 46%, at about 145 W and 128 W.
- A ran first in a separate process with the host thread observed on the frequency CCD. B–E rotated in one process. Basalt returned to 15 automatic workers and passed health and Tailscale checks.

### Prompt latency and context

At 6,000 MT/s, each row averages two fresh and two cached requests. Transfer volumes are estimates from sampled GPU counters (roughly ±10%). Copy floors assume the measured combined PCIe rate of 57.7 GB/s.

| New tokens | First token | Data to GPUs | Minimum copy time |
|---:|---:|---:|---:|
| 32 | 0.36 s | 10 GB | 0.2 s |
| 128 | 1.09 s | 32 GB | 0.6 s |
| 512 | 2.44 s | 77 GB | 1.3 s |
| 1,500 | 3.19 s | 115 GB | 2.0 s |
| 8,192 | 4.22 s | 159 GB | 2.8 s |

- The 1,500-token transfer alone requires about 2 s at peak bandwidth. The remaining delay is unresolved. Limited overlap between copies and computation is a hypothesis.
- With up to 21K cached tokens, 32 new tokens took 0.2–0.6 s. At 3,600 MT/s, one 197K-token prompt took 50 s to first token, recalled a hidden fact and generated 47 tokens/s. The follow-up began in 0.4 s. The full 1M ceiling remains untested.

### Other comparisons

Separate console benchmarks in tokens/s, one run each. Lowering the configured limit showed no consistent benefit on these short workloads.

| GPU mode | Context limit | Conversation | JSON | Prose | Prefill (16K) |
|---|---:|---:|---:|---:|---:|
| Peer | 1M | 41.7 | 68.8 | 47.8 | 2,715 |
| Split | 1M | 51.1 | 164.4 | 56.0 | 3,054 |
| Split | 128K | 49.9 | 169.9 | 54.6 | 3,089 |

- **Speculation.** At 3,600 MT/s, `--spec 3` cut JSON from 147.7 to 108.6 tokens/s (−26%). Conversation improved in only one of two runs.
- **Concurrency.** Four requests at 3,600 MT/s delivered 45 tokens/s combined in one run. Two requests were not tested.
- **Correctness.** All checked complete JSON objects passed. Code replies reached the output cap, so code rates measure speed only.

<details>
<summary>Initial 3,600 MT/s screening, one warm pass per setting</summary>

Generation in tokens/s. The later repeated worker tests take precedence.

| Setting | Conversation | JSON | Prose | Code | CPU W |
|---|---:|---:|---:|---:|---:|
| 15 workers | 49.3 | 147.7 | 50.9 | 58.4 | 135 |
| 8 workers | 48.9 | 148.4 | 53.3 | 63.8 | 107 |
| 24 workers | 50.3 | 146.4 | 50.2 | 60.4 | 141 |
| 31 workers | 48.9 | 144.4 | 50.8 | 61.0 | 145 |
| Speculation window 3 | 56.9 | 108.6 | 52.6 | 59.7 | 130 |

</details>

## Mistral 5 Nano benchmarks

27–28 December 2026 · Basalt v0.11.0 · `Mistral-5-Nano-Preview-MXFP4.basalt` (59.2 GB, SHA-256 verified) · two RTX 5090s · DDR5 at 6,000 MT/s

**Use tensor for one text request, pool with one slot per GPU for aggregate throughput, and one GPU for the fastest single-prompt prefill.** The launcher uses tensor mode for Mistral. Pool, one GPU and peer were benchmark alternatives. Mistral split mode is unavailable and tensor mode does not support images.

### One request at a time

`basalt-bench` medians of three runs with `--kv int8 --spec 4 --seed 1 -r 3`, 15 workers, default affinity and vision off. All rates are tokens/s. The 16K and 64K fixtures contained 14,856 and 59,331 Mistral tokens. Context is the configured ceiling. No test approached 1M tokens.

| GPU mode | Limit | Conversation | JSON | Prose | Prefill 16K | Prefill 64K |
|---|---:|---:|---:|---:|---:|---:|
| Tensor | 128K | 487 | 2,044 | 503 | 13,194 | 13,188 |
| Tensor | 256K | 488 | 2,045 | 501 | 13,170 | 13,164 |
| Tensor | 1M | 502 | 2,067 | 485 | 13,194 | 13,164 |
| One GPU | 128K | 356 | 1,746 | 363 | 14,946 | 16,162 |
| One GPU | 256K | 369 | 1,729 | 369 | 14,916 | 16,101 |
| One GPU | 1M | 366 | 1,746 | 358 | 14,871 | 16,062 |
| Peer | 128K | 370 | 1,285 | 334 | 14,409 | 16,083 |
| Peer | 256K | 371 | 1,289 | 335 | 14,055 | 15,971 |
| Peer | 1M | 376 | 1,315 | 345 | 13,089 | 15,503 |

- Changing the limit had little consistent effect on these prompts. Peer 16K prefill fell 9% from 128K to 1M.
- Draft acceptance was 46–52% for conversation, 45–55% for prose and 97–98% for repetitive JSON. JSON accepted 12–18 tokens per step, an unusually favorable workload.
- At a 1M limit, tensor conversation and prose rates were roughly 7× the earlier DeepSeek rates at 6,000 MT/s, and JSON roughly 10×. The scripts differed. No answer-quality comparison was run.

### Expert residency

Startup residency counts distinct experts out of 14,848, including the drafter. CPU share measures conversation lookups. The last two columns are **full-context projections** from `--gpu-plan`. KV is per GPU for tensor and on the main GPU for peer.

| Mode | Limit | GPU at start | CPU lookups | GPU when full (plan) | KV GiB (plan) |
|---|---:|---:|---:|---:|---:|
| Tensor | 128K | 98.1% | 0.02% | 97.3% | 0.89 |
| Tensor | 256K | 98.1% | 0.02% | 96.2% | 1.69 |
| Tensor | 1M | 98.0% | 0.02% | 85.6% | 6.49 |
| One GPU | 128K | 53% | 5.4% | 51% | 1.08 |
| One GPU | 256K | 53% | 5.5% | 49% | 1.88 |
| One GPU | 1M | 53% | 5.6% | 39% | 6.67 |
| Peer | 128K | 100% | 0% | 100% | 1.00 |
| Peer | 256K | 100% | 0% | 100% | 1.80 |
| Peer | 1M | 100% | 0.02% | ≤91% | 6.59 |

- Tensor placed 7,280 experts on each GPU, except GPU 0 at 1M (7,271). No duplicates. This left 288–297 off GPU. Peer placed 9,715 on GPU 1 and 7,743, 7,482 or 5,945 on GPU 0, including duplicates. The planner projects complete peer residency through 712,704 tokens.
- Tensor and one GPU kept about 46 GiB of expert copies pinned in RAM. Copies alone do not indicate CPU execution. No expert spill to NVMe occurred. Total RAM use was about 55 GiB for tensor, 54 for one GPU, 29–34 for peer and 104 for pool.
- Conversation power averaged about 225/219 W for tensor, 288 W for one GPU and 303/82 W for peer. Tensor had about 5 GiB free per GPU during generation and 0.7 GiB at peak 64K prefill.
- Tensor kept both GPUs 91–98% busy. Peer reached 95–99% on GPU 0 and 10–31% on GPU 1. At 128K, GPU 1 handled 14–39% of peer decode lookups. Transfers between GPUs went through pinned host memory. Their contribution to latency was not isolated.

### Concurrent requests

Separate `basalt serve` test at a 1M limit. Medians of three runs with four prompts requesting 1,000 output tokens each. Rates are **total tokens/s**, including queueing and server overhead. Compare only within this table.

| Workload | Pool 1 slot/GPU | Pool 2 slots/GPU | One GPU 4 slots | Tensor 1 slot |
|---|---:|---:|---:|---:|
| 1 request at a time | 355 | 286 | 298 | 491 |
| 2 at once | 635 | 361 | 355 | 496 |
| 4 at once | 634 | 557 | 410 | 466 |
| Prefill, 2 at once | 22,980 | 12,610 | 12,355 | 12,687 |
| Median first token, 2 at once | 0.17 s | 0.29 s | 0.29 s | 1.02 s |
| Median first token, 4 at once | 1.51 s | 0.44 s | 0.65 s | 1.66 s |

- Pool runs a copy per GPU. With four requests, two slots per GPU cut median time to first token from 1.51 to 0.44 s while throughput fell from 634 to 557 tokens/s.
- Adding the second slot reduced GPU expert capacity from 272 to 201 of 512 per layer per card. Two simultaneous requests often landed on the same GPU in that configuration. `--pool-spread`, FP8 KV, drafting off, vision and GPU 1 alone remain untested.
