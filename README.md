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

## Compare peer mode

- Finish active requests before switching. Restart to apply the new limit. No reinstall is needed. A successful start does not verify a full 1M-token conversation.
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
