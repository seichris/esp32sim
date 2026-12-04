# Live viewer cost: the same replay with and without the browser (December 4, 2026)

Part of the realtime browser roadmap ([mikroverk/esp32sim#302](https://github.com/mikroverk/esp32sim/issues/302)),
measured in this fork only. The question: when the live page lags, is it the browser viewer
(streaming, page work) or the emulator and its pacing clock? This file holds numbers and hashes
only. Raw output (serial, screens, per-message timings) stays in `.local/bicino/viewer-bench/`.

```sh
./tools/bicino.py setup          # once: the cached firmware snapshot
python3 tools/bicino_viewer_bench.py --rounds 5 --seconds 20 --max-load 10
```

## Inputs

- Emulator: this fork at `81e092b1` plus `tools/bicino_viewer.mjs` and `tools/bicino_viewer_bench.py`
  (harness only). Native ARM64 release binary SHA-256 `af9eb1cc2923…`.
- Firmware: the cached snapshot from `tools/bicino.py setup` (`firmware.bin` SHA-256 `207d3688222d…`),
  on `waveshare-amoled175` with 16 MB flash, 8 MB PSRAM, BLE on and the USB console.
- Script: [touch.txt](touch.txt) (SHA-256 `127839c0be0d…`), 20 guest seconds, `--no-reboot`.
- Host: Apple M3 Pro, 11 cores, macOS 26.7.3, AC power. The viewer is a dedicated headless
  Chrome 158.0.8127.108 on the live page (`web/run.html`). Each run waited for the 1-minute load
  average to drop below 10, and it was 8.0–9.3 at start.

## Arms

The four arms run in a rotating order each round, so that no arm is always first.

| Arm | Command difference | What it isolates |
| --- | --- | --- |
| capture | no `--web`, unpaced | Execution cost alone, as `bicino.py run` does |
| realtime | `--realtime`, no web server | The pacing clock alone |
| web | `--web`, nobody connected | Pacing plus the per-push snapshot work |
| viewer | `--web` plus the headless page | Streaming and the page's handling |

All 20 runs retired 911,241,153 instructions. Each reached boot ready, did not panic, and stopped
at 20.0 guest seconds.

## Results: wall seconds / emulator CPU seconds

| Round | capture | realtime | web | viewer | viewer: Chrome CPU s, resyncs |
| ---: | --- | --- | --- | --- | --- |
| 1 | 14.06 / 13.86 | 25.09 / 16.30 | 23.06 / 13.50 | 23.62 / 15.41 | 3.36, 7 |
| 2 | 12.03 / 11.95 | 23.06 / 13.01 | 23.06 / 13.89 | 23.60 / 15.50 | 3.47, 7 |
| 3 | 27.00 / 26.82 | 29.13 / 27.18 | 23.06 / 13.52 | 24.30 / 21.26 | 3.86, 8 |
| 4 | 26.01 / 25.95 | 28.63 / 26.63 | 29.13 / 27.51 | 30.20 / 27.98 | 3.69, 20 |
| 5 | 26.34 / 26.23 | 28.62 / 26.49 | 28.63 / 26.97 | 32.35 / 27.43 | 3.86, 24 |

## Two regimes

The runs fall into two regimes, and arms should be compared only within one.

- **Fast regime.** This covers rounds 1–2 and the round-3 web run. The emulator used 12–14 CPU
  seconds for 20 guest seconds, which is 1.42–1.66× real time unpaced.
- **Slow regime.** From the round-3 viewer run on, the same instructions took 26–28 CPU seconds.
  The 1-minute load was similar in both regimes (8.7–9.3), and the cause was not identified.

The table below compares the arms within the fast regime.

| Arm | Wall s | Emulator CPU s |
| --- | --- | --- |
| capture | 12.0–14.1 | 11.9–13.9 |
| realtime | 23.06 (25.09 in round 1) | 13.0 (16.3) |
| web | 23.06 (×3) | 13.5–13.9 |
| viewer | 23.60–23.62 | 15.4–15.5 |

In the viewer runs, Chrome used another 3.4–3.5 CPU seconds.

## The viewer's stream

These figures come from the five viewer runs.

- **Messages:** 1,089–1,090 WebSocket messages, 2.76 MB in total.
- **Display frames:** 6 frames, each a 466×466 RGB565 frame of 434,317 bytes sent uncompressed.
  They make up 2.61 MB of the 2.76 MB. The median gap between frames was 2.3–3.5 s.
- **Page handling:** the display-frame handler took 1.7–1.9 ms at p50 and 2.6–4.8 ms at p95. All
  handlers together took 96–107 ms per run.
- **Presentation delay:** a frame message reached the next animation frame within 8.8–17.9 ms at
  p95.
- **Long tasks:** 0–1 per run.

## Finding

- **The viewer is not where the live page loses time in this replay.**
  - Paced wall time is the guest time plus what the pacing clock writes off.
    `rt_pace` (`esp-soc/src/machine.rs`) sleeps while the emulator is ahead.
  - When the emulator is more than 0.5 s behind, `rt_pace` moves the clock forward instead of
    catching up. This is a resync, and the lag it skips is never made up.
  - In the viewer runs, wall time minus 20 s is 0.51–0.54 s per resync.
  - The realtime arm, with no web server, and the web arm, with nobody connected, already take
    23.06 s.
- **Phases that run slower than real time cost wall time.** Faster phases cannot bank time to make
  up for it, even though the unpaced average is 1.4–1.7× real time.
- **The viewer adds little:** about 0.55 s of wall time (about one more resync), 1.6–1.9 CPU seconds
  in the emulator, and 3.4–3.9 CPU seconds in Chrome.
- **This replay is light on display frames:** 6 in 20 s.

## Not measured

- A navigation replay with continuous display updates. That would stream far more display frames,
  and it is the case where the uncompressed 434 KB frames could matter.
- A clean repeat entirely within one regime.
- Brave, which this README recommends for the live page.
- A visible, non-headless window.
- Which guest phases fall behind real time. The emulator's realtime log (`[rt] … window took`)
  would show this.

## Seen, not changed

- **Snapshot work with nobody connected.** `web_push` runs at the board's display push rate even
  with no clients connected. It drains the console and builds the push snapshots.
- **Uncompressed display frames.** Display frames go out as raw RGB565.
- **Resync design.** The resync writes off the lag instead of letting the guest catch up. That is
  intended (so that a client is not flooded), but it turns every slow phase into lost wall time.
