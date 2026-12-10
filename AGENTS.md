# This fork and upstream

This repository is `seichris/esp32sim` (remote `origin`), a fork of
`mikroverk/esp32sim` (remote `upstream`). Its `main` is the Bicino line: upstream
main plus a thin Bicino layer. Start work from `origin/main`. The old
`codex/bicino-175-prototype` branch is merged into it and retired.

- The Bicino layer is only what is Bicino's own: `tools/bicino*`,
  `examples/bicino175/`, `docs/evidence/bicino-development/`, these first two
  sections, and `--board bicino-175`. That board is upstream's 1.75 as Bicino
  mounts it: the view a quarter turn round, touches mapped into it, and the
  AXP2101 IRQ status write-1-to-clear. Upstream's `waveshare-amoled175` stays
  as upstream has it.
- Anything generic goes upstream first: a device model, a board, a CLI flag, a
  page fix. Use a topic branch off `upstream/main` and a pull request to
  `mikroverk/esp32sim`, under the checks and rules further down. Keep Bicino
  firmware, names, paths and logs out of it.
- When Bicino needs an upstream pull request before it merges, merge its topic
  branch into `main` through a fork pull request. Merge it as is (no squash, no
  cherry-pick), so the later sync sees the same commits. After review adds
  commits, merge the branch again. If upstream turns the change down or rewrites
  it, revert it here.
- Sync with upstream by merging `upstream/main` into a branch off `origin/main`
  and opening a fork pull request. Never rebase or force-push `main`: other
  branches, Codex's included, build on it. Before merging, run CI's checks, then
  the Bicino runner on the same firmware before and after. Compare
  `result.json`, the serial milestones and `screen.png`.
- In a conflict, upstream's version wins for anything upstream now has. Port
  only Bicino-only behaviour onto it, behind `bicino-175` or in `tools/`. Every
  fork-only copy of generic code is a future conflict.
- Firmware images, `.local/`, credentials and device data are never committed,
  here or upstream. Evidence here is reviewed summaries under `docs/evidence/`.

# Bicino prototype workflow

- For Bicino boot/UI debugging, start with `examples/bicino175/README.md`.
- `./tools/bicino.py run` reuses an existing firmware snapshot and produces
  `.local/bicino/latest/{result.json,serial.log,emulator.log,screen.png}`.
- `./tools/bicino.py start` serves the live screen/touch at `http://127.0.0.1:17500/`;
  `status`, `screen`, `input`, `restart` and `stop` control its owned session.
  Logs and manifests stay in `.local/bicino/live/`. Read `result.json` for bounded
  runs and `scenario-result.json` for navigation; never infer success from a PNG.
- Storage is explicit (`storage.mode`): the default substitutes `Storage::initSD`,
  `--full-storage-probe` is an empty socket, and `--sd-image` puts a card image
  (`tools/bicino_sdcard.py`) behind the real SDMMC driver. Keep no-card and
  populated-SD results apart.
- This is an on-demand tool. Do not add emulator builds to the normal firmware
  dev loop or required CI without an explicit request. Never hide simulator
  substitutions or report a simulated screen as physical-device validation.
- The board's clock starts at the host's time (`--rtc-epoch now`, the
  default). `SECONDS` gives a repeatable time and `none` a board without a
  battery; `result.json` and the live `manifest.json` record which.
- Keep firmware changes in `open-bike-computer`. Emulator support that is not
  Bicino's own goes upstream, as above; the capture runner and `bicino-175`
  belong in this fork. Do not flash devices from the runner.

# Checks before a pull request

- Run what CI runs, with the newest stable Rust (`rustup update stable`): CI lints and tests with it, so an older local toolchain can pass where CI fails. [CONTRIBUTING.md](CONTRIBUTING.md) lists the commands; [.github/workflows/ci.yml](.github/workflows/ci.yml) is the full set.
- Both Clippy steps must pass with warnings denied: `cargo clippy --workspace --all-targets -- -D warnings` and `cargo clippy --release --target wasm32-unknown-unknown -p esp32sim-wasm --features jit-tests -- -D warnings`. Clippy runs before the tests in CI, so a lint failure hides every test result.
- Run the tests as CI does, ignored tests included: `ESP32SIM_ROM_DIR=<roms> cargo test --release --workspace -- --include-ignored --skip external_`.
- A test that needs inputs only a developer machine has (a local firmware build, an objdump listing, hardware) gets both `#[ignore = "<the input it needs>"]` and an `external_*` name, and fails with a message naming what it needs. The ignore keeps a plain `cargo test` green; the name keeps it out of CI, which runs ignored tests and skips only `external_*`. Keep `external` out of every other test's name: `--skip` matches substrings, so CI would skip that test silently.
- Golden outputs are bit-identical. Regenerate them (`UPDATE_GOLDENS=1`) only for an intentional change, and say in the pull request which goldens changed and why.
- In the pull request, list the checks you ran and their results.
- Register, bit, interrupt-source and clock values cite the Espressif header and its ESP-IDF version, checked against the version the firmware uses (Arduino-ESP32 2.x = IDF 4.4, 3.x = IDF 5.x); say where versions differ. Copied code keeps no "verified on silicon" notes from another chip.
- Code not in use costs nothing: with a feature flag off, instruction counts and console output are unchanged. After touching the bus, `device_set!`, interrupt routing or per-tick work, compare median CPU time against main on the hello demos (and pocket-tank for the S3 core) with identical instruction counts; CONTRIBUTING.md has the command.
- Code style: see "Code style" in CONTRIBUTING.md. Never run rustfmt on whole files (the tree isn't rustfmt-formatted); match the dense style of the file you edit, and never let guest-controlled values panic the emulator.
- Before adding a shared piece (a register block such as IO_MUX, a `device_set!` entry, a `Board` method), check open pull requests that touch the same files; build on the one that adds it rather than adding a copy.

# Maintaining pull requests

- Small, clearly correct review fixes may go straight onto the contributor's branch (maintainer edits) instead of a review round trip. Add commits; never force-push a contributor's branch.
- After 14 days with no reply or push following a review, a maintainer may finish the pull request: small fixes on the contributor's branch; larger rework merged and fixed in a follow-up, or redone in a new pull request that keeps their commits or adds a `Co-authored-by:` trailer. Leave a note on the pull request saying what changed and why.
- After 90 days without activity, close the pull request with a note; it can be reopened. A contributor asking for more time stops the clock.
- Changes to a contributor's pull request go through the same checks and claim verification as a review.

# Experiment history

- Before proposing, implementing or benchmarking an ESP32-S3 execution, browser-speed or timing experiment, search [docs/experiments.md](docs/experiments.md) by mechanism and aliases.
- Cite the existing experiment ID and say what materially differs before retrying: mechanism, workload, correctness contract or measurement quality. A renamed branch is not a new experiment. Inspect preserved patches before rebuilding them.
- Record the outcome in the same entry, keeping earlier results, with revisions, inputs, exact work and output checks, conditions, uncertainty, adoption and a receipt. Negative results count. Use a new stable ID only for a materially different idea and cross-reference related IDs. Do not start a second list.

# Evidence retention and privacy

- Keep curated evidence needed to reproduce or challenge a conclusion: source revisions, commands, inputs, artifact hashes, numeric samples, correctness checks, relevant machine/software configuration and limitations. Retain negative results.
- Minimize personal information before committing. Omit application/process inventories, command lines unrelated to the experiment, login names, hostnames, email addresses, device identifiers and session details. Keep aggregate load or anonymous CPU samples when needed to explain measurement noise. `/Users/alice` and `/home/alice` are normalized labels, not host identities.
- Review text, JSON, scripts and compressed profiles. Require caller-supplied remote targets in reusable harnesses. Do not retain raw private captures just because they were collected; do not add private originals or backups to Git.
- Evidence is reproducible facts: commands, inputs, hashes, numbers, outcomes. No agent-session narrative; cite commits that exist in this repository or name the public repository. A new `docs/experiments.md` row goes directly below the previous one (a blank line ends the table).
- Document redactions and their effect on evidence. Preserve measured values and historical artifact hashes; when sanitizing an existing receipt, record its original and sanitized file hashes so provenance remains explicit. Follow [the evidence guide](docs/evidence/README.md) and run `node tools/check-evidence-privacy.mjs` before publishing. The pattern check supplements manual review.

# GitHub pull request stacks

- Use `gh stack` when one pull request depends on another. Setting a PR's base branch alone does not register a native GitHub stack. If GitHub reports stacked pull requests as disabled for the repository, stack by ancestry and name the base pull request at the top of each description.
- For existing PRs, use `gh stack link --remote origin --base main <bottom-PR-URL> <top-PR-URL>` in dependency order, bottom to top. Follow any explicitly requested remote or base instead.
- For new stacks, use `gh stack init` and `gh stack submit`; inspect their current `--help` before acting.
- After linking existing PRs remotely, use `gh stack checkout <stack-number>` to import local tracking, then `gh stack view --json` to verify it. An untracked-branch error from `view` alone does not prove that the remote stack is absent.
- Verify the native GitHub stack registration before describing PRs as stacked. Distinguish branch ancestry from GitHub's stack feature.
- Do not rewrite published branch history merely to register an existing stack.
- If merge commits prevent `gh stack modify`, preserve published history and use `gh stack link` to add new PRs. When local tracking needs a clean refresh, use `gh stack unstack --local` followed by `gh stack checkout <stack-number>`; the `--local` flag leaves the GitHub stack intact.
