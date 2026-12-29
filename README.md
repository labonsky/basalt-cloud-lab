# basalt-cloud-lab

Install, start and stop DeepSeek V4.1 Flash or Mistral 5 Nano on the lab with Tailscale Serve. [Local AI on Wiki.js](https://labonsky.com/local-ai) is the documentation home.

## Install once

[Setup and model downloads](https://labonsky.com/local-ai/inference-engines/basalt#install-once)

For upgrades, update `VERSION` and `ARCHIVE_SHA256` together from the published Linux x64 release. The launcher checks new engine archives before extraction. It reuses existing installations.

## Start

[Start, switch, connect and troubleshoot](https://labonsky.com/local-ai/inference-engines/basalt)

## Optional DeepSeek lenses

With DeepSeek installed and Basalt stopped, run `python3 basalt.py install-lenses` once. Start with `python3 basalt.py start deepseek --lenses`. Select `deepseek` (stock), `deepseek-piecrust` or `deepseek-blaschke` per request. All three use the same STQ 3.250 pack. [Setup and recovery](https://labonsky.com/local-ai/inference-engines/basalt#optional-deepseek-lenses)

Run `python3 benchmark_lenses.py` against that server. For the standalone control, stop it, run `python3 basalt.py start deepseek` and use `python3 benchmark_lenses.py --stock`. Both benchmarks leave the server running.

## Verified results

- [DeepSeek benchmarks](https://labonsky.com/local-ai/benchmarks/deepseek)
- [Mistral 5 Nano benchmarks](https://labonsky.com/local-ai/benchmarks/mistral)
