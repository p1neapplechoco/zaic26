# Final20 pretrained training review

The verified backup contains one completed epoch of actual BF16 Gemma4 12B LoRA training: **153 examples, 20 AdamW updates**, q/v rank8/alpha16/dropout0,5,193,728 trainable parameters across88 modules. The pretrained base remained frozen. This review used local artifacts and CPU optimizer/RNG inspection; it made no model-service, GPU, network or remote call.

| Teacher-forced validation | Before training | After20 updates |
| --- | ---: | ---: |
| Example mean cross entropy, 93 cases | 1.393112417 | 0.064896396 |
| Target-token mean cross entropy, 93 cases | 1.262081323 | 0.066178242 |

These are held-out JSON/EOT losses, **not pipeline accuracy**. All94 prospective pipeline questions, including the unchanged quarantined pharmacy case, must remain in the paired comparison. The final one-example group's loss is not aggregate train performance. No full-TRAIN, adapter public or paired pipeline accuracy is claimed here.

The57,464,908-byte archive SHA256 is `68ada4a05d15ae767ff4c68c24227e55d770a28b0cebc62b84ac8820ad6ed436`. Its15 regular members match both the extracted files and their manifest. Checkpoint, adapter identity, START, controls, preflight and completion identify the same experiment. CPU weights-only inspection confirms the full seeded153-ID prefix, 20 group history and176 finite AdamW moment states, each at step20; their shapes match all176 safetensors header entries. The adapter header has contiguous bounded offsets and exactly5,193,728 F32 parameters. Current worker/runner hashes match the recorded training code. No base or adapter weight tensor was loaded by this review.

The native manifest is `4801dd9eda4bfdf3744eaa2dfd83f199a897b49280296f9a22ffbba66268af32`. Frozen V48 source is `5f18c66a37389e85495748a8e4248b517cdb638dc962b5c2008e6ede2a0eaa5a` and model/tokenizer revision is `43c9d014b231474fa7212dbb48a762566c2b255d`. This is the explicit native re-export with232 exact/15 candidate-drift records out of247, not complete CPU/native prompt parity. Both inference arms need identical actual initial messages/schema/settings and the same153-row retrieval pool.

The private-HF stage retains the immutable checkpoint, receipts, controls/preflight, loss metrics, pinned native/export/source evidence and exact authored helper code/tests. It excludes raw data, caches, base weights, credentials, logs and stale global state. Historical source-preparation reviews describe their original scope; this review and TRAINING_COMPLETE are the authoritative completed-training evidence. The stage/config are prepared only; the parent owns any upload and serving evaluation.
