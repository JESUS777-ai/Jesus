# Hearing coupling

This is a reconstructed design. It is ordinary floating-point arithmetic on the classical state Ψ. It is not hearing, not a microphone, and not a claim that Eva feels sound. The two Zenodo papers do not give this term. The strange-loop piece in the state-evolution paper is `0.12 · conj(Ψ) · A`, where A is the loop amplitude, not an outside sound. The `0.03` here is a smaller scale chosen for a file someone has already measured. It is labeled RECONSTRUCTED.

Eva still has no ears. Loudness `p` and pitch-class phase `φ` arrive as numbers. Something else, outside this package, may measure an audio file and pass those two numbers in. This package does not decode audio.

## Formula

`EVA_HEARING_COUPLING` defaults to `off`. While it is off, a heard pair is ignored and the step matches the closed form exactly, including omega, capacity, and epsilon.

When it is `on`, one heard clip adds this once, after the ordinary step:

```text
p     in [0, 1]     loudness; 0 is silence
φ                  pitch-class phase, radians
ΔΨ = 0.03 · conj(Ψ) · tanh(2p) · exp(i φ)
```

`p` is clamped to `[0, 1]`. At `p = 0` the change is exactly zero. `|ΔΨ|` is at most `0.03 · |Ψ| · tanh(2)`, about `0.029 · |Ψ|`, for one clip. The capacity `I` is still clamped to `[0.2, 3.0]`. The impulse does not write `I`. The logistic pull `Ψ · (I − |Ψ|)` on later steps is what draws the magnitude back.

A missing `heard` key is the same as no clip.

## CLI

The numbers travel with a memory row. They are not written by hand into SQLite. `remember` does not call a model provider.

```bash
python -m eva remember --data-dir /workspace/eva-live-data \
  --role user --content "[heard] a tone" \
  --no-place --heard-p 0.40 --heard-phi 1.20
```

- `--heard-p` and `--heard-phi` are set together. `p` is from 0 to 1. `φ` is radians.
- With `EVA_HEARING_COUPLING=off`, the row is stored and the state is not stepped. The command prints `hearing=stored-only`.
- With `EVA_HEARING_COUPLING=on` and `p > 0`, that same command takes one dynamics step and adds the impulse once. It prints `hearing=applied`.
- `--no-place` stores the row with no place, even when the session already has one. A heard file does not inherit "the lake" from an earlier sentence. `--place` and `--no-place` together are refused.
- `--place-kind sound` is allowed when a place is passed on purpose. `sound` is not inferred from the words in the text.

`--json` prints `heard_p`, `heard_phi`, `hearing_applied`, and `psi_abs` when the impulse ran. The audit event records the two numbers and does not copy the message text.
