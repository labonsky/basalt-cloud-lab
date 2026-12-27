# basalt-cloud-lab

Run [Basalt v0.11.0](https://github.com/jesdga95/basalt/releases/tag/v0.11.0) on the Debian 13 host. Both RTX 5090s share [DeepSeek V4.1 Flash 1214 STQ 3.250 bpw](https://huggingface.co/florian862-art/DeepSeek-V4.1-Flash-1214-STQ-Basalt) with direct NVMe reads and a 1M context (1,048,576 tokens shared by the prompt and reply). Split mode is the default.

## Install once

- Use the regular lab account with sudo, CUDA 13 cuBLAS and connected Tailscale. Allow 380 GiB free under home.
- [Park the cloud lab](https://github.com/labonsky/lifecycle-cloud-lab) before inference. The weights use about 217 GiB across RAM and VRAM.
- Run in Zellij. Installation checks the engine before downloading 374.4 GiB. Repeat install to resume. A successful download passes SHA-256 verification before use.

```fish
cd ~/projects
and git clone https://github.com/labonsky/basalt-cloud-lab.git
and cd basalt-cloud-lab
and python3 basalt.py install
```

## Start

```fish
cd ~/projects/basalt-cloud-lab
and python3 basalt.py start
```

- Wait for Ready. Startup checks authenticated local health and the Tailscale Serve mapping. The service survives logout and stays off after reboot.
- Open the printed HTTP address on FW13. Basalt uses port `18080`. Leave [Horizon](https://github.com/labonsky/cloud-lab/blob/main/docs/01-openstack.md#open-horizon) on `8080` even while parked. For the OpenAI API append `/v1`. Tailscale encrypts the connection between devices. The console and API share a key.
- Read the key privately on the host with `cat ~/.local/share/basalt-cloud-lab/api-key`. Paste it into the console and send a test message. Keep it out of Git and logs.

## Verified results

27 December 2026 · Basalt v0.11.0 · DeepSeek V4.1 Flash 1214 STQ 3.250 bpw · two RTX 5090s · one request at a time

**Keep split mode, direct NVMe reads and automatic CPU workers (15 on this host).** Installation, model checksum, chat over Tailscale, shutdown and restart all passed.

| Test | RAM (MT/s) | GPU mode | Conversation | JSON | Prose | Code |
|---|---:|---|---:|---:|---:|---:|
| GPU comparison | 3,600 | Single | 31.6 | 54.3 | 32.4 | 35.0 |
| GPU comparison | 3,600 | Peer | 42.3 | 69.0 | 46.2 | 49.7 |
| GPU comparison | 3,600 | Split | 50.6 | 157.0 | 54.0 | 63.2 |
| RAM comparison | 3,600 | Split | 49.3 | 147.7 | 50.9 | 58.4 |
| RAM comparison | 6,000 | Split | **67.5** | **197.3** | **68.1** | **76.2** |

Rates are generated tokens/s. GPU rows use medians of two warm runs. The separate RAM comparison used 15 workers, one warm run at 3,600 MT/s and the median of three at 6,000 MT/s. Code scores measure speed only. Replies reached the output limit.

- **Generation** rose 30–37% as measured RAM bandwidth rose from about 50 to 70 GB/s. At 6,000 MT/s, 16 workers tied 15 within measurement noise. Eight workers used 7–8% less CPU and GPU energy per token but averaged 2.3% lower throughput across the four workloads (geometric mean).
- **Time to first token** fell from 5.5 to 5.0 s for a 16K prompt. In a separate test at 6,000 MT/s, 1,500 new tokens averaged 3.19 s across four requests. Moving an estimated 115 GB at the measured 57.7 GB/s combined PCIe rate takes at least about 2 s. The remaining delay is unexplained.
- **Long context** reached 197K input tokens in one test at 3,600 MT/s. The model recalled a hidden fact, generated 47 tokens/s and began the follow-up in 0.4 s. The configured 1M ceiling remains untested at full length.

## Compare peer mode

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
- The model, environment and key remain under `~/.local/share/basalt-cloud-lab`.
- For startup failures use `sudo journalctl -u basalt-cloud-lab -u basalt-cloud-lab-serve -n 60 --no-pager`. Run stop to clean up an interrupted start.
