# DocTutorials AI Tutor: technical overview

State of the project on 5 December 2026. This describes what exists in the code today, including what is unfinished.

## 1. What it is

A tutoring application for Indian medical students (MBBS, NEET PG, FMGE) that runs entirely on one machine with open-source models. It has two front ends served by one backend:

- **Student app** at `/`: tutor chat, adaptive practice ("My path"), timed tests, syllabus modules, image library, case simulator, 3-D atlas.
- **Admin** at `/admin`: content, knowledge sources, the learning engine, models, training and tuning.

Design rules that the code enforces:

- Medical facts shown to students come from verified sources (the admin's books or the keyed question bank), with the basis shown. The language model is not trusted to assert medicine on its own.
- AI-generated material is a draft until a named person reviews it.
- Anything done from the command line during development must also be possible from the admin.

## 2. Stack

| Layer | Technology |
|---|---|
| Language and runtime | Python 3.13 (`requires-python >=3.11,<3.14`), managed with `uv` |
| Web framework | FastAPI + Uvicorn, a single process on port 7700 |
| Database | SQLite, `memory/brain.db` (477 MB), WAL mode, autocommit |
| Language models | Ollama on the same machine, or any OpenAI-format server (vLLM) |
| Embeddings | `nomic-embed-text` (768 dimensions) through Ollama |
| Speech | faster-whisper (speech to text), Piper (text to speech) |
| Front end | Plain JavaScript ES modules, no framework, no build step |
| 3-D | three.js r160, GLTF with meshopt compression |
| Python packages | fastapi, uvicorn, httpx, numpy, pypdf, pillow, python-multipart, faster-whisper, piper-tts |
| Command-line tools used | ffmpeg, poppler (`pdfimages`, `pdftohtml`), tesseract, gltf-transform |
| Development hardware | Apple M4 Pro, 24 GB RAM |

Size: about 28,000 lines of Python and JavaScript, about 280 API routes, 7.9 GB of data.

## 3. Running it

```sh
ollama serve          # the model server must be up first
./run.sh              # uv run python -m brain.server  ->  http://127.0.0.1:7700
```

`run-lan.sh` and `run-ipad.sh` serve other devices on the local network (see `LAN.md`).

Settings are in `brain.config.json`. The ones that matter most:

| Key | Meaning | Current value |
|---|---|---|
| `reason_model`, `answer_model`, `medical_model` | Model for reasoning, chat answers, MCQ solving | `qwen3.5:9b` |
| `fast_model`, `vision_model` | Small jobs and image reading | `gemma3:4b` |
| `embed_model` | Search embeddings | `nomic-embed-text` |
| `reason_ctx`, `fast_ctx` | Context window per model (fixed, to avoid reloads) | 8192, 6144 |
| `verified_only` | Tutor answers only from verified material | `true` |
| `llm_backend` | `ollama` or `openai` | `ollama` |
| `openai_url`, `openai_key`, `openai_embed`, `openai_extra` | Address and options of an OpenAI-format server | unset |

## 4. Layout

```
brain/            Python backend (one module per subsystem)
web/              Student app, admin, and static assets (served at /static)
web/vendor/       three.js and fonts, vendored
content/          Seed files: syllabus, formulas
memory/           All runtime data
  brain.db        The database
  kb/             Uploaded books and extracted figures
  atlas3d/        3-D models and their catalogues
  motion/         Movement films and their tracking data
  backups/        Database copies, every 30 minutes, last 8 kept
finetune/         Datasets, adapters and runs of the Training lab
tools/            Build and import scripts (question bank, atlas, syllabus)
work/checkpoints/ Manual rollback checkpoints
```

## 5. Backend subsystems

### 5.1 Model client: `brain/llm.py`

Four calls used by everything else: `chat`, `chat_json` (schema-constrained output), `chat_stream`, `embed`. Two backends behind them:

- **Ollama** (`/api/chat`, `/api/embed`), with `think: false` for Qwen 3 models and a fixed context size per model.
- **OpenAI format** (`/chat/completions`, `/embeddings`, `/models`), with `response_format: json_schema` for structured output, server-sent events for streaming, and `chat_template_kwargs.enable_thinking = false` for Qwen 3 on vLLM. Extra per-server fields go in `openai_extra`.

The OpenAI path was tested against Ollama's own `/v1` endpoint, not against a real vLLM server.

### 5.2 Knowledge engine: `brain/kb.py`, `brain/kag.py`

- **Ingest:** PDF → text passages, de-duplicated by content hash, embedded. Currently 6 files, 8,214 passages. Interrupted ingests resume at startup.
- **Figures:** images pulled with `pdfimages`, paired with captions by page position (`pdftohtml -xml`), labels read with tesseract. Human edits to labels are preserved on re-read.
- **Retrieval:** hybrid of BM25 and embedding similarity, plus a bonus for passages reached through the knowledge graph.
- **Answering:** retrieve → generate with citations → a second model call judges the answer → code checks each claim against the cited passages.
- **Knowledge graph:** entity–relation triples extracted per passage (7,877 nodes, 9,268 links). Used only as an index to find passages; triples are never shown because extraction can reverse a relation.
- **Answer cache:** keyed by normalised question and knowledge-base version.
- **Gaps loop:** questions the books could not answer are logged for the admin and rechecked after each new upload.
- **Exam check:** runs real exam questions through the pipeline to measure it.

A file must be marked Verified by a named person before students get answers from it.

### 5.3 Learning engine: `brain/adaptive.py`

One skill per syllabus topic (316 topics, 19 subjects).

- **Ability model:** probability of a right answer is `0.25 + 0.75 · σ(θ − b)`, where θ is the student's ability on the topic and b the question's difficulty. θ moves by a gradient step after each answer, with a step size that shrinks as answers accumulate. A subject-level θ gives the starting point for untouched topics.
- **Question difficulty:** from every student's answers to that question, smoothed with a prior.
- **Question choice:** the unseen question whose predicted chance of success is nearest the target (70% by default).
- **Task kinds:** level check (10 questions across a subject), new topic, repair, revision, quick check (2 questions to skip a topic the level check suggests is known).
- **Mastery:** θ above an admin-set bar with a minimum number of answers.
- **Revision:** staged gaps of 1, 3, 7, 16, 35, 75, 150 days; a failed revision steps back. Passing a topic pushes back the revision of topics marked as its prerequisites.
- **Filing questions into topics:** pass 1 matches the bank's own topic label to a syllabus topic by embedding similarity, with a strict threshold and a required lead over the runner-up. Pass 2 files the remaining questions by nearest neighbours among filed questions, after a hold-out self-test; it files only above the lead threshold that gave 90% precision in that test.
- **Admin controls:** label filing, prerequisites (cycle-checked), eight rule settings, student list and reset, list of suspect questions.

No language model is involved in this subsystem.

### 5.4 Question bank and tests: `brain/bank.py`, `brain/tests.py`, `brain/exam.py`

187,007 MCQs imported from MedMCQA into SQLite with an FTS5 index; 134,854 remain after quality filters (duplicates, missing solutions, key mismatches, dental). Timed tests (grand, part, subject, topic, quick revision) with configurable marking; answers stay on the server until submission.

### 5.5 Tutor: `brain/mind.py`, `brain/medboard.py`, `brain/diagrams.py`

Routes each question to the knowledge engine first and returns the answer with its basis (citations, related figures, 3-D models). Also handles MCQ explanation, essay answers, and board-style output (mind maps, flowcharts, tables) streamed line by line.

### 5.6 Models and training: `brain/aiengine.py`, `brain/trainer.py`

- **AI engine:** assigns a model to each job, measures speed, runs accuracy tests on real NEET PG questions, holds the tuning settings, and chooses the model server.
- **Training lab:** builds a dataset from verified content and the bank, runs MLX LoRA fine-tuning as a subprocess, evaluates on held-out exam questions (never trained on), fuses the adapter and imports it into Ollama.

Measured on 100 real NEET PG questions: `qwen3.5:9b` 73% alone and 84% with bank references. The fine-tuning pipeline has been proven end to end on a small model only; it has not yet produced a real accuracy gain.

### 5.7 Content: `brain/syllabus.py`, `brain/modules.py`, `brain/studio.py`, `brain/sources.py`, `brain/validated.py`

Course → year → subject → topic → module, all in the database and editable from the admin. Modules are blocks of text, pictures with pins, videos, diagrams and questions, with draft, review and publish states.

### 5.8 Visual modules (development paused)

- **3-D atlas** (`brain/atlas3d.py`, `web/atlas3d.js`): models from HuBMAP HRA, BodyParts3D and Z-Anatomy, with layers, sections, labels, and a full admin workflow.
- **Anatomy in motion** (`brain/motion.py`, `web/motionplay.js`): short films with tracked structure labels and joint angles. Tracking is patch matching in numpy on frames decoded by ffmpeg.
- **Case simulator** (`brain/sim.py`, `brain/simcases.py`, `brain/admin_simcases.py`).

## 6. Database

One SQLite file. Only the server process writes to it; a second writer has corrupted it once.

| Area | Tables |
|---|---|
| Knowledge engine | `kb_docs`, `kb_chunks`, `kb_answers`, `kb_gaps`, `kb_edits`, `kg_nodes`, `kg_edges`, `kg_done` |
| Learning engine | `ad_label`, `ad_qtopic`, `ad_state`, `ad_subject`, `ad_qstat`, `ad_log`, `ad_prereq`, `ad_student`, `ad_session` |
| Teaching engine | `tc_help`, `tc_rev`, `tc_item`, `tc_fix`, `tc_rubric`, `tc_essay`, `tc_eval`, `tc_evalrun`, `schema_migrations` |
| Question bank and tests | `questions`, `questions_fts`, `tests` |
| Syllabus and content | `courses`, `nodes`, `topics`, `subtopics`, `blocks`, `materials`, `sources`, `images`, `mnemonics`, `cases`, `sim_cases` |
| 3-D and motion | `atlas_models`, `atlas_parts`, `kb_models`, `motion_items` |
| Tutor memory | `memories`, `memories_fts`, `chunks`, `concepts`, `relations`, `links`, `synapses`, `chats`, `projects` |
| Models and training | `eval_runs`, `train_runs` |
| Other | `kv` (settings and flags), `searches`, `suggestions`, `events`, `viz_cache` |

## 7. API

About 280 routes under `/api`. Admin routes are under `/api/admin`. Main groups, with route counts:

| Group | Routes | Purpose |
|---|---|---|
| `/api/admin/kb` | 23 | Upload, read, verify sources; figures; gaps; exam check; cache |
| `/api/admin/ai` | 18 | Model assignment, speed and accuracy tests, tuning, model server |
| `/api/admin/train` | 12 | Datasets, fine-tune runs, evaluation, deploy |
| `/api/admin/simcases` | 12 | Clinical scenario authoring |
| `/api/admin/motion` | 9 | Films: create, mark, track, review, publish |
| `/api/admin/anatomy3d` | 8 | 3-D atlas content management |
| `/api/admin/path` | 8 | Learning engine: filing, prerequisites, rules, students |
| `/api/admin/modules`, `/nodes`, `/courses`, `/topics`, `/studio` | 23 | Syllabus and module editing |
| `/api/path` | 5 | Student path: overview, start, answer, resume, settings |
| `/api/tests` | 7 | Timed tests |
| `/api/think`, `/api/board`, `/api/solve`, `/api/essay`, `/api/visualize` | 9 | Tutor answers and board output (streamed) |
| `/api/hear`, `/api/speak` | 2 | Speech in and out |

FastAPI serves interactive documentation of every route at `/docs`.

## 8. Front end

- **Student app:** `web/index.html` loads `web/app.js` (about 3,000 lines). Newer pages are separate modules loaded on demand: `path.js`, `atlas3d.js`, `motionplay.js`, `sim.js`.
- **Admin:** `web/studio.html`, one page with a sidebar; the Learning engine page is `web/pathadmin.js`.
- No bundler or transpiler. Files are served as written.

## 9. Known limits

- **Scale:** one process and SQLite suit one machine and a small group. Many concurrent students need Postgres, a job queue and separate workers.
- **Security:** no authentication or roles. Anyone who can reach the server can open the admin. Students are identified only by a random id in their browser.
- **Model server:** installing and removing models and the Training lab's deploy step work only with Ollama.
- **Memory:** on 24 GB the two chat models cannot be loaded together, so long background jobs and student answers compete.
- **Background jobs:** run inside the server process. Ingests and the knowledge-graph build resume after a restart; the question-filing pass does not.
- **Question coverage:** about a quarter of the usable bank is filed into topics so far, and about half the topics have the 15 questions the engine needs.
- **Bank quality:** MedMCQA contains wrong keys and mislabelled topics. The learning engine surfaces suspects only after students have answered them.
- **Version control:** the project is not in a git repository. Rollback relies on manual checkpoints in `work/checkpoints/`.
- **Tests:** the `tests/` folder is small; most verification so far has been scripted browser runs and simulated students.

## 10. Data sources and licences

| Source | Use | Licence |
|---|---|---|
| MedMCQA | Question bank | Check the dataset's terms before commercial use |
| HuBMAP Human Reference Atlas | 3-D organs | CC BY 4.0 |
| BodyParts3D | 3-D anatomy | CC BY 4.0 |
| Z-Anatomy | 3-D anatomy | CC BY-SA 4.0 (share-alike); non-commercial parts were removed |
| Nyxera0x/anatomy | Source of three motion films | MIT |
| three.js | 3-D rendering | MIT |
| Fonts in `web/vendor/fonts` | Handwriting styles | SIL OFL |
| Admin-uploaded textbooks | Knowledge engine | The uploader is responsible for the right to use them |

## 11. Teaching engine (added 5 December 2026): `brain/teach.py`, `brain/migrate.py`

What a student gets when they ask for help after a question, type a doubt, save something for revision, or write an essay.

**Division of work**

| Part | Decides | How |
|---|---|---|
| Verified books (`kb.answer(..., verified_only=True)`) | The medicine | Passages of verified files, a judging pass, and a per-sentence check in code |
| `teach.decide()` | The teaching step | Seven ordered rules, readable and switchable in Admin; no model call |
| `adaptive.answer()` | Whether an attempt counts | Only a first, unaided answer to an unseen question moves ability and question difficulty |
| Local model | The wording | Words a supported explanation; says which marking point a paragraph covers |

**Rule order:** direct question → one optional clarification after a wrong answer → comparison of two named options → one missing prerequisite → image task where a verified figure exists → "I guessed" keeps the answer and offers a check → otherwise explain the expected answer. After any of these: a different, unseen question on the same topic (reviewed questions first), or a recorded "transfer not assessed".

**Records kept:** every help request stores the rule, the facts it saw, the question put to the books, the passages and figure used, the source version, model calls and time (`tc_help`). The first attempt is never rewritten; `ad_log` marks each attempt as helped, repeated or guessed.

**Retry safety:** an answer sent twice returns the stored reply; help and essay marking are keyed by a client-made id; a follow-up runs in its own sitting so the open task keeps the question it had already chosen.

**Lessons before a task:** "Teach me first" lists the named things that topic's exam questions ask about most (knowledge-graph entities counted over the topic's question pool, kept only where verified books mention them). The chosen one is taught from every verified book through the same checked pipeline, then a question that asks about it is offered. `GET /api/teach/lessons`, `POST /api/teach/lesson`.

**Personal revision (`tc_rev`):** the student's own prompt and note, recall before reveal, self-grade moves only that item's date. A delayed check uses a fresh question and is counted separately as retention.

**Essays (`tc_rubric`, `tc_essay`):** a marking list is built from verified passages (one search per heading in the question), each point tied to the passage that states it. Marking credits a point only where the student's own words are quoted. Structure advice is computed by counting. A list is a draft, and students are told so, until a named reviewer approves it.

**Corrections (`tc_fix`):** a reviewer drafts a change to a key, explanation or topic, previews it, and publishes a numbered version. The original is kept; stored explanations for that question are marked stale.

**Evaluation (`tc_eval`, `tc_evalrun`):** a replayable set of reviewed doubts, run with and without the knowledge graph on the same items, bypassing the answer cache. Reports passage found, answer supported, correct refusal, time, and right teaching step. Unreviewed items never produce accuracy figures; anything without data reads "not measured".

**Migrations:** `brain/migrate.py` runs numbered, additive changes once and records them in `schema_migrations`, after copying the database to `memory/backups/before-migration-N.db`. Rollback text for each is shown in Admin → Teaching engine → Database changes.

**Tests:** `.venv/bin/python3 tests/test_teaching.py` (44 checks against the running app, using pretend students and marked fixtures that it removes).

## 12. Which routes enforce verified sources (traced 5 December 2026, tightened 6 December)

| Route | What it draws on | Check |
|---|---|---|
| `/api/teach/help`, `/api/teach/essay/*` | Verified books only | Judge pass plus per-sentence check in code |
| `/api/think` (tutor chat) | Verified books first; text open on the page; a document the student pinned | Books path fully checked. On-screen text: told to add nothing from memory |
| `/api/board`, `/api/visualize`, `/api/board/essay` | Validated card → reviewed module → verified books (new) | Each line is checked in code against that material; a failed line is dropped with its sub-points, and the student is told lines were removed |
| The same three, when nothing verified matches | Admin setting **ai_fallback** (Tuning). On (default, as before): the model writes from general knowledge under a warning. Off: "not in the verified material yet", and the request goes to the admin's gaps list | None in fallback mode |
| `/api/board/similar` | ai_fallback on: model-written questions with a caution. Off: real bank questions on the same idea | Bank keys |
| `/api/lesson` | Verified memories and verified book passages; bank references no longer used under verified-only | Instruction only |
| `/api/check` | Verified memories only | |
| `/api/solve`, `/api/board/mcq` | Bank key where the question is in the bank; otherwise the model, labelled as its own answer | Label only |
| `/api/explain-image` | The vision model's reading of the student's own image. No longer stored in shared memory under verified-only | None: inherently unverified |
| `/api/board/explain`, `/api/node/explain` | The board or map already on screen | None |
| `/api/essay` | Model only. Nothing in the app calls it | None |

Formal tests (`/api/tests`) write nothing to the learning engine's tables.

## 12a. Mastery learning (added 6 December 2026): `brain/mastery.py`, `brain/srcmap.py`

Built from the reference the product owner supplied, *The Math Academy Way*. Page numbers are the book's.

- **Lessons of knowledge points** (p74-75, p397). A topic's knowledge points are the named things its exam questions ask about most (`teach.lesson_menu`: knowledge-graph entities counted over the topic's question pool), those with at least five questions, up to four per lesson. Each point opens with a worked example (a real question shown with its key and explanation, beside the verified books' text on that point), then practice. Two right with the last one right passes the point; three wrong, or five without passing, stops the lesson there. Worked examples are recorded in `ad_shown` and never used to test that student.
- **Remediation** (p76). A lesson stopped twice at the same point makes the topics it rests on due for review at once.
- **Weighted links and implicit repetition** (p364-367). `ad_prereq.weight` is the share of the earlier topic exercised by the later one. Passing work on a topic pushes back the revision of what it encompasses by weight × gap; failing a review pulls forward the topics built on it. Weights are set by a person; `mastery.suggest_links` proposes some from the question bank (the share of the later topic's questions that name the earlier topic's distinctive points) and applies none.
- **Level check** spreads evidence one link each way: right on a topic raises untested topics it rests on; wrong lowers untested topics that rest on it (p375-379, in a much reduced form).
- **Quiz** (p293, p403-405). Offered every two days once three topics are known: ten unseen questions across known topics, 75 seconds each, no help and no feedback until submitted. Every answer is recorded as unaided evidence; each missed topic is made due for review that day.
- **"I don't know"** on every question; a wrong answer in under 2.5 seconds earns no points.
- **Sources by Subject → Topic → Sub-topic** (`srcmap.py`, Admin → Sources). Each passage is filed under a topic of its source's subject by nearest neighbours among that topic's filed exam questions, after a per-subject hold-out self-test (files only above the margin that gave 90%), plus a fixed minimum lead of 0.5 chosen by reading samples. About 30% of passages are filed; unfiled passages are still searched. Sub-topics are the knowledge points above.
- **Sources from the web.** A YouTube address plus a pasted transcript, or transcript files (`.srt`, `.vtt`, text with times), are read with the minute of each passage kept. Fetching captions or sound from the address alone needs the `yt-dlp` tool on the machine.
- **Tests:** `tests/test_mastery.py` (26 checks). It can run against a copy: `APP=http://localhost:7701 DB=/path/brain.db`.

Not taken from the book: knowledge points written by experts with their own key prerequisites, expert-set encompassing weights across the whole graph, the compressed diagnostic that places a student across hundreds of topics in 20 to 60 questions, per-topic learning speed, repetition compression, and XP as minutes.

## 12b. Mind map, flowchart and table questions (added 6 December 2026): `brain/mapq.py`

A question is a map of one sub-topic with some boxes emptied; the student puts the removed words back (tap or drag). Student page: My learning → Maps and tables (`web/mapq.js`, `web/mapq.css`). Admin page: Check and verify → Maps and tables (`web/mapsadmin.js`).

- **Building a map** (`mapq.build`). Passages on the sub-topic are retrieved from verified books only; from each, the 1,150 characters around where the sub-topic is named are kept. The model writes the map from exactly that text (mind map: the board's outline format; flowchart and table: stricter prompts in `mapq.py`).
- **Two checks, then a person.** (1) In code, `_in_books`: every number, every range such as "C5-T1" and every word of four letters or more in a line must be in that text; a failing line is dropped with what hangs under it. (2) `_judge`: the model reads the numbered lines against the text and rejects any the text does not say about that very thing. (3) The map is stored as `draft` until a named person approves it. Students may practise on drafts and are told a teacher has not checked them; approved maps are asked first and show the reviewer's name. A map with too little left is stored as `empty` and not retried until the sources change.
- **A question** (`mapq.make`). About 45% of the boxes (3 to 6) are emptied; the answer key is kept in `mq_try` and never sent before the answer. Marking is box by box; words under the same parent of a mind map may go in any order. The first answer stands.
- **Speed.** A ready map is served at once and the next two are built in the background; only when none is ready does the student wait (about 20 to 60 seconds). Building pauses the background knowledge-graph reader (`kag.hold`).
- **Tables:** `mq_map` (one per sub-topic and kind; `lines` as JSON), `mq_try` (one per question served). Created by the module, additive.
- **Routes:** `/api/mapq/subjects|next|answer`; `/api/admin/mapq` (list), `/api/admin/mapq/topics`, `/api/admin/mapq/build`, `POST|DELETE /api/admin/mapq/{id}`.
- **Does not change** the student's ability estimate: these answers are kept apart from the exam-question evidence.
- **Tests:** `tests/test_maps.py`.

## 12d. Image analyser and "Read the image" questions (added 6 December 2026): `brain/figlab.py`

Every figure extracted from a source is read once by the analyser (table `fig_info`), automatically (`autopilot` step 6, about 20 seconds a figure, verified books first).

- **What is recorded and where it comes from.** `kind`, `region`, `shows`, `features`: the local vision model (`vision_model`, gemma3:4b) given the pixels only. `stats`: measured with PIL (size, greyscale, background) and used to correct an impossible kind. `key`: what the figure shows in the book's own words (the caption without its number; `_key`), never written by a model. Each feature is compared with the book's words for that figure (caption, printed labels, text of its page) and flagged `book` true or false; only `book` features are ever asked. A picture the model judges not medical is stored as `not_medical` and not asked.
- **A question** (`figlab.make`, table `fq_try`): the figure with its caption hidden and up to three steps. *Recognise*: the right `key` among keys of other figures of the same family of kinds, nearest pages first. *Look closer*: a `book` feature of this figure among features of other figures. *Apply it*: a bank MCQ whose stem or options share the key's main words, with the bank's own key and explanation. Answer keys stay on the server; the caption is sent only after step 1.
- **Review.** Admin → Check and verify → Image analysis: kind and description editable, features tickable, approve under a name, reject, read again. Unapproved figures of verified books are asked with a notice; approved ones first.
- **Limits, stated plainly.** The vision model is small and general: it separates kinds of image well enough to group them, it misses sometimes (an fMRI read as a chart), and its features are often generic. It supplies no diagnosis; the book does. It supplies no diagnosis; the book does.
- **Specialist scan models** (`brain/scanlab.py`, added the same day). PyTorch 2.15, MONAI 1.6 and TorchXRayVision 1.5 are in the environment (`uv add`). They run in a separate process (`python -m brain.scanlab chest <images>`), so the app never imports PyTorch and starts the same without them. First task, `chest`: figures the vision step calls a radiograph and whose region, description or caption names the chest are prepared with MONAI transforms and read by the TorchXRayVision DenseNet-121 (18 findings, each a probability). The result is kept in `fig_info.stats.scan` and shown to the admin; a finding at 0.62 or more is added to the features marked `by: chest model`, and like every feature is asked only if the book's words say the same. Non-chest scans are marked as having no specialist model yet. Measured on this data: a brain CT forced through the chest model returned "lung opacity 77%", which is why the gate and the book check exist. New tasks (MONAI bundles for CT or MRI) are added to `scanlab.TASKS`.
- **Routes:** `/api/imagelab/subjects|next|answer`; `/api/admin/imagelab`, `POST /api/admin/imagelab/{chunk_id}`, `POST /api/admin/imagelab/{chunk_id}/again`. **Tests:** `tests/test_imagelab.py`.

## 13. Not built yet

- Authentication, student ownership across devices, and admin roles. Required before a shared pilot; today a student is a random id in one browser.
- Per-sentence checking on `/api/lesson`, `/api/solve` (model path) and `/api/board/explain`; today they are grounded by instruction or labelled only.
- "Save to revision" from inside the tutor chat (it exists on My path: after a question, an explanation, an essay, and the doubt box).
- An importer for open-licensed external content in the admin.
- A fine-tuned model of our own. Deliberately deferred until the evaluation shows a recurring failure that sources, retrieval or rules do not fix.
- Deployment beyond one machine.

## 12c. Automatic work after a source is added (added 6 December 2026): `brain/autopilot.py`

The admin adds a source and verifies it; nothing else needs pressing. `autopilot.keeper()` (started in the app's lifespan) looks every two minutes for what is missing and starts it: figures of a PDF not yet found and labelled (`kb.resume_pictures`, which carries on from the last 200-page span recorded in kv `pics_upto:<doc>`), passages not yet filed under topics, exam questions added since the last sort, and first maps and tables for topics of verified books that have none. Half-read sources and the knowledge graph already resumed at start-up. `autopilot.status()` is returned as `auto` by `/api/admin/sources/tree` and drawn as the "Done for you, automatically" strip on Admin → Processing. Model-heavy steps wait while a source is still being read.

## 12e. Review, repeats and levels (2026-12-06)

- **Per-source review.** `srcmap.review(doc)` lists what the app made from one source in the order it happened (Text, Repeats left out, Data model, Pictures, Image analysis, Maps and tables, Your approval). The opened source in Processing shows it as a strip; approving is the last card.
- **Repeats.** While a source is read, a passage is left out if the subject already has it: identical text, or (`kb._twin`) cosine ≥ 0.95 with an earlier passage and ≥ 80% of the same words. Both tests must agree, so two books explaining one thing in their own words are both kept. A picture is left out if its 64-bit look fingerprint (`kb._ahash`) is within 2 bits of a figure from another source of the subject. Counts are kept in kv `repeats:<doc>`.
- **Maps are prepared ahead.** `mapq.make` never writes a map for a waiting student; it serves a ready one or says none is ready. Maps come from the admin's Build button and the autopilot.
- **Levels.** `mapq.level(owner, skill)` → 1 Starter, 2 Standard, 3 Stretch, from the student's answers on that topic's exam questions and their last maps on it. It sets how many boxes are emptied and whether headings are. Topics the student is weak in are served first.
- **Admin navigation.** One menu: Overview and the eight stages. `structure.engine()` feeds "Everything in the engine" on the Overview, which opens every other page; each of those shows a bar back to its stage.

## 12f. Clinical calculations (2026-12-06)

A language model pattern-matches laboratory values; it does not compute. A student's test showed it: on a DKA vignette the app answered "triple disorder with respiratory alkalosis" without working out the expected PaCO2. So calculation is code (`brain/clincalc.py`), never the model:

- `extract` reads values from the stem only (never the options), tolerating LaTeX and markdown; each value has a believable range.
- `work` applies every formula in `FORMULAS` that has its inputs, shows the arithmetic and compares with the range (anion gap, albumin correction, delta gap, Winter's formula, corrected sodium, osmolality, corrected calcium, DKA criteria, potassium-before-insulin, bicarbonate).
- `options` crosses out each answer option that contradicts a computed result, quoting the numbers. One option left standing is the answer; otherwise it says it cannot choose.
- `kb.answer` calls `clincalc.solve` first. When it applies, the model is asked only what the books say about the condition (a separate lookup that never contains the options), and that is appended with its citations.
- Admin: Answer settings → Clinical calculations lists every formula with its reference; a doctor approves it by name or switches it off. Unapproved formulas are used but every answer says so.
- `tests/test_clincalc.py` (27 checks) includes the original failing question and variants where one number changes the answer.

To cover a new kind of calculation: add the formula to `FORMULAS`, compute it in `work`, add its option rules, add test cases.

## 12g. Reasoning for exam questions (2026-12-06, measured and still limited)

`brain/reasoner.py`, called by `kb.answer` for questions with answer options or clinical cases, after `clincalc`.

1. Evidence: book passages for the case and for each option (meaning search), plus the verified passages that contain each option's most specific word (`_named`). Calculated results are included as certain evidence.
2. Reasoning: the model writes steps and a verdict per option, each naming evidence numbers.
3. Judge: each step and each "fits"/"ruled out" claim is checked alone (`JUDGE`) against all the evidence; the judge names the supporting passage, which becomes the citation. Arithmetic on the case's own numbers counts as supported.
4. Gates: a calculated contradiction always stands; exactly one option must fit; the question is asked again with options reordered (the same full reasoning) and the same option must win; every step and claim must pass the judge. Any failure gives no letter.

Measured on 12 real bank questions with known keys (`bench2` through the admin route, traces kept):

| run | answered | right | wrong | declined |
|---|---|---|---|---|
| first | 0 | 0 | 0 | 12 |
| after tracing, lexical evidence, reordered check | 0 | 0 | 0 | 12 |
| after per-claim judge with arithmetic allowance | 1 | 1 | 0 | 11 |
| after judge over all evidence with citation | 2 | 2 | 0 | 10 |

Average time rose to about 136 s per question in the last run. The judge is correct on clean inputs (checked directly); the limit is that the passages retrieved for specific exam facts often do not contain them. Next steps: retrieval at the level of single facts, and fewer judge calls per claim.
