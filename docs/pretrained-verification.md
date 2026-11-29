# Pinned CPU checkpoint re-verification

The dedicated GitHub workflow runs when its verification script changes on the
development branch, or via manual workflow dispatch when available. No paid
inference API is used. It downloads the exact recorded revisions for Toxic-BERT,
Falconsai image classification and CTranslate2 Whisper Tiny, checking the
previously recorded model weight digests and all four speech manifest entries.
It records observed configuration/tokenizer file digests as well; these are not
independently pre-approved hashes. The adapters load local files without remote
model code. Model files stay in the disposable runner workspace.

Run from p0 with the base, model, ONNX and audio requirements, CPU PyTorch,
torchvision, onnx, and a local FFmpeg build with flite:

```sh
python pretrained_verification.py /path/to/new/workspace pretrained-evidence.json
```

Use a new directory for each run and allow several gigabytes of storage. The
report distinguishes successful and failed checks, includes actual runtime
versions, elapsed times, model digests and measured text/ONNX parity. The
speech check reports only timing, language and coverage for generated benign
speech. Successful checks establish runtime compatibility, not moderation
accuracy, licensed representative evaluation or release approval.
