# How fine-tuning fits in

The tutor already learns from verified content in two ways that need no training run:

1. **Retrieval.** Published modules, validated topics and verified sources are searched at question time, and the
   answer is written from them. Nothing else reaches students (see `verified_only` in `brain.config.json`).
2. **The recall network**, retrained from the Memory tab ("Train internal models"), which learns which passage answers
   which kind of question.

Retrieval is the right tool for **facts**: it can be corrected the moment a doctor edits a module. Fine-tuning changes the
model's weights, so a wrong fact in the training data becomes hard to remove. Use fine-tuning for **style and format**
(how a board answer is written, how a flowchart outline looks, how an MCQ is explained), not as the place facts live.

## Steps (not run by me: needs the `mlx-lm` package and a base model download of several GB)

1. Verify sources in the Memory tab and publish modules. Only verified and published content is used.
2. Build the training files:
   `PYTHONPATH=. uv run python tools/make_finetune_data.py`  → `finetune/train.jsonl`, `finetune/valid.jsonl`
3. Train a LoRA adapter on Apple Silicon (a 3B-7B base is realistic on 32 GB; start small):
   ```
   uv pip install mlx-lm
   uv run mlx_lm.lora --model Qwen/Qwen2.5-7B-Instruct --train --data finetune --iters 600 --batch-size 2 --adapter-path adapters
   ```
4. Try it, then load it in Ollama: write a `Modelfile` with `FROM <base>` and `ADAPTER ./adapters`, then
   `ollama create doctutorials-tutor -f Modelfile`, and set `answer_model` in `brain.config.json` to that name.
5. Compare it against the current model on the NEET PG evaluation (`tools/eval_mcq.py`) before using it. Keep the
   current model if the number does not improve.

You need a few hundred examples at the very least; thousands are better.
