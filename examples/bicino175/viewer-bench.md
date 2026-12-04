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

## Results in run order: wall seconds / emulator CPU seconds

| Run | Round | Arm | Wall s | Emulator CPU s | Viewer: Chrome CPU s, resyncs |
| ---: | ---: | --- | ---: | ---: | --- |
| 1 | 1 | capture | 14.06 | 13.86 | |
| 2 | 1 | realtime | 25.09 | 16.30 | |
| 3 | 1 | web | 23.06 | 13.50 | |
| 4 | 1 | viewer | 23.62 | 15.41 | 3.36, 7 |
| 5 | 2 | realtime | 23.06 | 13.01 | |
| 6 | 2 | web | 23.06 | 13.89 | |
| 7 | 2 | viewer | 23.60 | 15.50 | 3.47, 7 |
| 8 | 2 | capture | 12.03 | 11.95 | |
| 9 | 3 | web | 23.06 | 13.52 | |
| 10 | 3 | viewer | 24.30 | 21.26 | 3.86, 8 |
| 11 | 3 | capture | 27.00 | 26.82 | |
| 12 | 3 | realtime | 29.13 | 27.18 | |
| 13 | 4 | viewer | 30.20 | 27.98 | 3.69, 20 |
| 14 | 4 | capture | 26.01 | 25.95 | |
| 15 | 4 | realtime | 28.63 | 26.63 | |
| 16 | 4 | web | 29.13 | 27.51 | |
| 17 | 5 | capture | 26.34 | 26.23 | |
| 18 | 5 | realtime | 28.62 | 26.49 | |
| 19 | 5 | web | 28.63 | 26.97 | |
| 20 | 5 | viewer | 32.35 | 27.43 | 3.86, 24 |

## The timing is bimodal

- **Runs 1–9:** the same 911,241,153 instructions took 11.9–16.3 emulator CPU seconds. Unpaced
  capture took 12.0–14.1 s.
- **Run 10:** the switch happened during this run (21.3 CPU seconds).
- **Runs 11–20:** 25.9–28.0 CPU seconds. Unpaced capture took 26.0–27.0 s, about twice the first
  regime.
- **Cause not identified.** The 1-minute load average before each run was 8.0–9.3 in both regimes,
  so it does not explain the switch.
- **Medians across all five rounds are not used.** They would mix the two regimes.

## Adjacent-run comparisons

Only runs that directly follow each other are compared.

| Pair (runs) | Change | Wall | Emulator CPU | Regime |
| --- | --- | ---: | ---: | --- |
| 3 → 4 | web → viewer | +0.56 s | +1.91 s | fast |
| 6 → 7 | web → viewer | +0.54 s | +1.61 s | fast |
| 9 → 10 | web → viewer | +1.24 s | +7.74 s | switch inside run 10: not attributable |
| 19 → 20 | web → viewer | +3.72 s | +0.47 s | slow, a single pair |
| 5 → 6 | realtime → web (nobody connected) | 0.00 s | +0.88 s | fast |
| 18 → 19 | realtime → web (nobody connected) | +0.01 s | +0.47 s | slow |
| 2 → 3 | realtime → web (nobody connected) | −2.02 s | −2.80 s | fast; run 2 is the slowest fast-regime paced run, unexplained |

Runs 5–7 are the cleanest sequence: realtime 23.06 s, web 23.06 s, then viewer 23.60 s.

## Not established

- **Comparisons across the two regimes.** These need a repeat on a quiet host.
- **Comparisons between this campaign and any other.** That includes the 2-second smoke run and
  the README's earlier capture times.

## The viewer's stream

These figures come from the five viewer runs. They counted messages and timed the page's handlers.

- **Messages:** 1,089–1,090 WebSocket messages, 2.76 MB in total.
- **Display frames:** 6 frames, each 466×466 RGB565 sent uncompressed at 434,317 bytes. Together
  they make up 2.61 MB of the 2.76 MB. The median gap between frames was 2.3–3.5 s.
- **Handlers:** the display-frame handler took 1.7–1.9 ms at p50 and 2.6–4.8 ms at p95. All
  handlers together took 96–107 ms per run.
- **To the next animation frame:** p95 of 8.8–17.9 ms.
- **Long tasks:** 0–1 per run.

## Finding (from adjacent runs only)

### The pacing clock

`rt_pace` (`esp-soc/src/machine.rs`) sleeps while the emulator is ahead.

- When the emulator is more than 0.5 s behind, `rt_pace` moves the clock forward instead of catching
  up. This is a resync.
- Paced wall time is therefore the guest time plus the lag skipped at each resync. In every viewer
  run, the wall time minus 20 s comes to 0.51–0.54 s per resync.
- A phase that runs slower than real time costs wall time that faster phases cannot bank back.

### Fast regime (runs 3 → 4 and 6 → 7)

- **The pacing clock alone accounts for 23.06 s.** That is 3 s over the guest time, already without
  a web server (run 5), and the web server with nobody connected adds nothing (run 6).
- **The viewer adds little:** 0.54–0.56 s of wall time (about one more resync) and 1.6–1.9 CPU
  seconds in the emulator. Chrome used another 3.4–3.5 CPU seconds.

### Slow regime (runs 19 → 20)

- **The single pair shows a larger cost:** the viewer added 3.72 s of wall time but only 0.47 s of
  emulator CPU.
- **One pair is not enough to say whether this is the viewer's cost when the emulator is already
  behind.**

### Stream volume

This replay draws few display frames: 6 in 20 s.

## Not measured

- A navigation replay with continuous display updates. That would stream far more display frames,
  and it is the case where the uncompressed 434 KB frames could matter.
- A repeat on a quiet host, entirely within one regime, with more adjacent viewer pairs.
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
