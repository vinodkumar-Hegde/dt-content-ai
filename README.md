# Brain

A brain-inspired memory and reasoning system that runs entirely on this computer.
It learns from what you tell it, show it and say to it; stores everything in one local
j
Everything is open source and local: Ollama models for reasoning, sight and embeddings,
Whisper (faster-whisper) for hearing, Piper for voice, SQLite + NumPy for memory.
Nothing leaves the machine. The only downloads are the speech models, once, on first use.

## Run

```sh
./run.sh
```

Then open http://127.0.0.1:7700. Ollama must be running with these models
(`ollama pull <name>`): `qwen2.5:14b`, `gemma3:4b`, `nomic-embed-text`.

For employees on the office LAN, run `./run-lan.sh --setup` once, then
`./run-lan.sh` in another terminal. It adds password-protected local HTTPS while
the app stays on localhost. See [LAN.md](LAN.md) for the private login file and
the one-time certificate installation on employee devices.

## Where memory lives

`brain.config.json` is created on first run. Set `memory_path` to any folder (an external
drive works) or start with `BRAIN_MEMORY_PATH=/some/folder ./run.sh`.

```
<memory_path>/
  brain.db     every memory, synapse, concept, detection, decision (SQLite)
  media/       images the brain has seen
  models/      Whisper speech-recognition model
  voices/      Piper voice
```

Copy the folder to back the brain up or move it to another machine. Delete it to start blank.

## How it maps to a brain

| Region | What it does here |
| --- | --- |
| Thalamus | Takes in text, files and folders and splits them into passages |
| Visual cortex | A vision model describes images and reads text in them |
| Auditory cortex / Wernicke | Whisper turns speech into text; follow-ups are resolved in context |
| Hippocampus | Encodes each passage as an embedding, links it to similar memories, recalls by meaning + keywords + association |
| Amygdala | Scores importance and emotional tone; salient memories are recalled more readily |
| Neocortex | Extracts concepts and facts; during sleep, merges related episodes into durable knowledge |
| Anterior cingulate | Detects contradictions between new and existing memories, and outliers in data |
| Prefrontal cortex | Answers with citations, runs decisions, produces suggestions and insights |
| Basal ganglia | Reward learning: feedback strengthens or weakens the memories that were used |
| Default mode network | Sleep: consolidation, forgetting, and "dreaming" for new connections |
| Broca's area | Piper speaks the answers |

| Cerebellum | A neural network trained by gradient descent on this memory, which reshapes how questions are matched to memories |

## Training

Two kinds of learning happen, and both are stored in the memory folder.

**Memory plasticity** (always on): new memories, synapses that strengthen when memories are recalled
together, importance and strength that move with use and feedback, consolidation, forgetting.

**The trained recall network** (`brain/learning.py`, weights in `<memory_path>/recall_network.npz`):
a small neural network trained with gradient descent (Adam, contrastive loss). It learns which
memory answers which kind of question from three sources: practice questions the brain writes for
each memory as it integrates it, the real questions you ask paired with the memories the answer
cited, and your Helpful / Not helpful feedback. Train it from the Memory tab; it also trains
itself during sleep when enough new experience has built up.

Every session holds out 20% of the questions and reports accuracy on them before and after. A newly
trained network is adopted only if it ranks the right memory higher on those unseen questions.
On a small memory with distinct facts, plain recall is often already near-perfect and the session
will say "not adopted"; the network earns its place as memory grows and questions get harder to tell apart.

The large language model's own weights are not fine-tuned. That needs far more RAM than this
machine has free, and it would bake facts into weights where they cannot be inspected or forgotten.

## Using it

- **The avatar** is a medical tutor and the main screen. Click "Wake me up": it greets you out loud
  and starts listening. Just talk; it detects when you stop, thinks, and answers in speech with its
  lips following the audio. Click the avatar or press Esc to interrupt. The mic button turns
  hands-free listening on and off; you can always type. The camera button shows it something.
- **Draw and explain.** Ask it to explain, compare, classify or draw something ("explain blood flow
  through the heart", "compare type 1 and type 2 diabetes", "classify the causes of anemia") and it
  teaches at a whiteboard: it draws one step, explains that step aloud, then draws the next.
  A broad topic ("explain rheumatoid arthritis") is taught over three pages with a different drawing
  on each, typically a mind map overview, a flowchart of the mechanism, then a table or tree; tabs on
  the board flip between finished pages. Name the drawing to get exactly that on one page: "mind map
  of…", "flowchart of…", "table comparing…", "graph of…".
  Drawing kinds: radial mind map, flowchart, cycle, classification tree, comparison table, graph, and labelled
  schematics of the heart, lungs, neuron and nephron. A schematic is only used when the question is
  about that organ; anything else gets a flowchart or tree, never a picture of a different organ. Replay re-teaches it, Save image downloads the board,
  and the finished board is kept in the transcript. Untick "Draw while explaining" for spoken answers only.
  Lessons are written by `reason_model`; the layout and drawing are done by `web/board.js`, so the
  model never chooses coordinates. To add a schematic, add an entry to `FIGURES` in `web/board.js`
  and its part names to `FIGURE_PARTS` in `brain/mind.py`.
- **Study from your own documents.** The document button next to the input uploads a PDF, notes,
  text or an audio/video recording. The tutor reads it, evaluates it (what it covers, who it suits,
  statements to double-check, what it leaves out), teaches an overview on the board, and offers a
  button per topic for a full lesson from that document. The **Source** selector pins answers and
  lessons to one document: it then answers only from it and says so when the document does not
  cover a question. "Everything I know" goes back to all memory. Long documents are sampled evenly
  for the overview, so a detail deep inside one may not appear in it; pinned questions still search
  the whole document. The fact-check is a second opinion, not a verdict: it catches real errors and
  also raises false alarms.
- **Admin portal and validated content (`/admin`).** How reviewed material reaches students:
  1. *Upload* (PDF, text, Markdown, HTML) with a subject. Nothing is fetched from the internet.
  2. *AI pipeline* (`brain/validated.py`): the text is split into sections; each becomes a topic card
     (definition, high-yield points, causes, clinical features, investigations, treatment,
     complications, mnemonic, flashcards) written only from that section.
  3. *Source check*: every point is compared with the section it came from; points whose words are
     not in the source are flagged in amber. Re-run on every save.
  4. *Review*: a professional edits the card beside its source text, attaches library images, and
     approves (name required) or rejects it.
  5. *Validated library*: an approved card is indexed and added to the tutor's memory. When a
     student opens or asks about that topic, the card is shown as an infographic page with its
     images; the spoken summary is read from the card, and follow-up answers are restricted to it.
  6. *Student demand*: every search is logged. Searches with no validated topic are ranked by
     frequency weighted towards recent days (high / medium / low) so faculty know what to add next.
     Each topic page suggests related validated topics to study next.
  The local portal has no login: anyone who can open the app on this machine can open `/admin`.
  The LAN gateway requires a username/password and blocks administrative access.
- **Navigation.** A left rail: Learn (tutor and board), Topics (validated), Images, Formulas,
  Practice, My notes, History, Admin. The older Decide / Analyze / Detect / Suggest / Memory pages
  still exist in the code but are no longer in the menu.
- **Image-first, instant answers.** A question is checked against the formula and image libraries
  before any model runs (`/api/lookup`, a few milliseconds). A formula is shown at once; matching
  images go on the board while the spoken answer is produced. Only an explicit request to draw
  (flowchart, mind map, table, graph, compare, classify) starts a whiteboard lesson, which is slower.
- **Formulas (Tools > Formulas).** `content/formulas.json`: 61 standard formulas across subjects with
  variables, a worked example, normal values and a key point. Written by hand, never generated.
- **Spotter quiz.** A random library image with its name hidden; reveal, then next. Uses the subject
  and type filters of the Images tab.
- **Subjects.** The home screen lists all 19 MBBS subjects with their image counts; a subject opens
  its images. The coverage table in the Images tab shows images, formulas and keyed MCQs per subject.
- **Presenter.** `web/presenter.js`: an animated voice orb that moves with the voice. Put
  `female.jpg` / `male.jpg` in `web/faculty/` to show a real portrait instead; video clips in
  `web/models/doctor_video/` still take priority. The illustrated and 3D doctors remain in the
  project but are not used.
- **3D is off.** `"use_3d": false` in `brain.config.json`; the atlas files remain on disk.
- **3D Atlas (Tools > 3D Atlas).** 19 models with 337 named structures from the BodyParts3D atlas:
  heart, lungs, brain, deep brain, skull, skeleton, spine, arteries, kidneys, digestive, endocrine,
  eye, orbit, larynx, male reproductive, and muscles of the upper limb, lower limb, trunk/neck and
  head. Open a model and tap a structure to light it up; names come from the atlas, not the AI.
  Not in this atlas: female reproductive organs, limb nerves, ear, skin, and several large muscles
  (latissimus dorsi, rectus abdominis, masseter, temporalis and the facial muscles).
  `tools/build_anatomy.py <folder with the BodyParts3D zips and lists>` rebuilds the models.
- **Image library (Tools > Images).** Pathology slides, gross specimens, blood films, clinical signs
  and radiographs from Wikimedia Commons, openly licensed only, each with the caption, author and
  licence from its source page. The tutor reads that caption; it does not interpret the picture.
  Every image starts "unreviewed": a teacher approves or rejects it in the app, and the board shows
  whether an image has been reviewed. Topics are listed in `content/image_topics.json` (a draft
  written for this project, not the official NMC competency list; edit it freely) and fetched by
  `tools/build_image_library.py`, which is slow on purpose because Wikimedia limits request rates.
  Say "show me an image of amyloidosis" to put one on the board. A coverage table shows, per
  subject, how many keyed MCQs and images exist.
- **Accuracy: where the medicine comes from.** A general local model recalling medicine from memory
  is not reliable, so the tutor is grounded in a real question bank instead: MedMCQA (Apache-2.0),
  187,005 AIIMS / NEET PG style MCQs with answer keys, about 140,000 with expert explanations; 4,183
  are from real NEET PG papers. `brain/bank.py` searches it by keyword in a few milliseconds.
  - *MCQs:* a question that is in the bank is solved to its key using the bank's explanation, even
    when pasted with the options in another order. A question not in the bank is solved with the
    three most related solved questions as references. Practice MCQs are drawn from the bank; the
    model never writes questions or options.
  - *Lessons and answers:* related solved questions are given to the model as trusted reference facts.
  - *Every answer shows its basis:* answer key, bank references, your document, your notes, or a
    warning that it is the model's own recall and should be verified.
  - `tools/eval_mcq.py` measures accuracy on real NEET PG questions for any model, with and without
    references. `tools/import_medmcqa.py` rebuilds the bank. The bank's keys are not perfect: a small
    share are known to be wrong, and its explanations vary in quality.
- **Exam practice (Exam button).** Choose NEET PG, FMGE, INI-CET or MBBS, a subject, and MCQ or essay.
  - *MCQs:* pick a question, commit to an answer, then "Solve on board": it marks the deciding clues,
    goes through every option (and when each wrong option would be right), circles the answer and
    writes the high-yield point. You can also paste an MCQ into the input, or photograph one.
  - *Essays:* it writes a structured model answer on a sheet; "Explain this essay" teaches that
    answer on the board.
  - *The bank* holds only what you import (paste, or a PDF/text file), plus practice questions the
    model writes, which are tagged "generated practice". Nothing is presented as an official
    previous-year question unless you imported it. If an imported question carries "Ans: B", the
    solver teaches to that key; without a key it decides the answer itself and says so.
- **Images.** Show it an X-ray, ECG, slide, diagram or a photographed question (camera or image
  button). The image goes on the board and it points out findings one by one. The markers show the
  approximate area only, and the vision model is general-purpose, not a radiology model.
- **Natural doctor (video).** `web/avatar_video.js` shows a real person: four short looping clips per
  tutor (idle, listen, think, speak) placed in `web/models/doctor_video/` with a `manifest.json`. It
  cross-fades between them as the tutor listens, thinks and speaks; while speaking it shows the
  speaking clip during voice and the idle clip in pauses. It follows the rhythm of speech, not
  individual words. See `web/models/doctor_video/README.md` for a 10-minute filming guide. With no
  clips installed, the illustrated doctor below is shown instead.
- **The doctor.** A flat-illustration 2D tutor (female or male; the voice changes with it) in
  `web/doctor2d.js`, built from the Avataaars illustration system by Pablo Stanley (free for personal
  and commercial use) and dressed as an Indian doctor: white coat, stethoscope, name badge, bindi or
  moustache. Expressions are real swaps between drawn eyes, brows and mouths, driven by what is
  happening: listening, thinking, speaking (lip shapes follow the audio), smiling when you come near,
  concern, a wink and wave on click, pointing at the board while teaching. The head nods and tilts
  and the eyes follow the pointer. `tools/build_doctor2d.py` regenerates the part data.
  The earlier 3D doctor (`web/avatar3d.js`, Rocketbox models) is still in the project but not used;
  change the import at the top of `web/app.js` to bring it back.
- **Look and feel.** DocTutorials logo and brand blue/navy; an app bar with source, language and
  tutor; the tutor in a card beside the whiteboard; starter prompts; "Lecture mode" hides the
  controls. The logo files in `web/` were taken from doctutorials.com.
- **Tutors per subject.** `tutors` in `brain.config.json` maps each of the 19 subjects to a tutor
  (`gender`, and an optional `name` shown in the header). Choosing a subject in the Exam tab brings
  that tutor in. Names are empty by default: put a real person's name there only with their consent.
- **3D anatomy.** Lessons can use real 3D models that turn on the board: heart (chambers, valves,
  great vessels, coronaries), lungs and airways, brain (lobes, cerebellum, brainstem), kidneys and
  urinary tract, digestive system, skeleton, vertebral column, major arteries, eyeball and endocrine
  glands. The atlas used has no usable muscles, peripheral nerves, female reproductive organs, ear or skin. One structure is lit at a time, the rest turn to glass so
  inner parts show, labels are pinned with leader lines, and a structure the lesson marks as diseased
  is shown in red. Ask for it ("show the lobes of the brain in 3D", "explain myocardial infarction on
  the 3D heart"); broad topics about these organs use it as page 1. Drag to rotate, wheel to zoom.
  Meshes: BodyParts3D, (c) The Database Center for Life Science, CC Attribution 4.0, simplified by
  `tools/build_anatomy.py`. The models show normal anatomy; pathology is shown by marking where the
  disease acts, not by a diseased-looking mesh.
  "Lecture mode" hides the input and controls so only the tutor, the board and the captions remain.
- **Languages.** English, English (India) and हिन्दी. In Hindi mode the board stays in English and
  the tutor speaks Hindi with English medical terms, as in Indian classrooms; lessons are written
  in English by `reason_model` and each spoken line is translated by `fast_model`. Voices are set
  per language and gender under `voices` in `brain.config.json`. Piper has no Indian-English voice,
  so English (India) uses a British one with Indian wording and accent-aware listening.
- **Check the medicine.** Lesson content comes from a general-purpose local model, not a medical one,
  and it does make mistakes. Treat it as a study aid to verify against a textbook, not as a reference.
- **Mind** (top right) opens the tools below, plus a transcript of the session.
- **Teach**: paste text, drop files (PDF, text, code, images, audio, video), or point it at a folder.
- **Decide**: gathers evidence, scores options against weighted criteria (the arithmetic is done in
  code, not by the model), argues against its own result, then recommends. Record the outcome later
  and it becomes a strong memory.
- **Analyze**: themes, patterns and gaps across memory; or statistics, correlations and outliers for a CSV.
- **Detect**: check any statement against memory; contradictions found during learning are listed here.
- **Suggest**: proactive suggestions, each tied to specific memories.
- **Memory**: search, inspect, forget; "Sleep and consolidate" runs consolidation on demand
  (it also happens by itself after 30 idle minutes).

## Tuning

All in `brain.config.json`:

- `answer_model`: answers everyday questions in the Ask tab. The default `gemma3:4b` replies in
  2 to 5 seconds. Tick "Think deeper" in the UI to answer with `reason_model` instead (about 3x slower,
  better on hard questions), or set `answer_model` to the same value as `reason_model` to always do that.
- `reason_model`: decisions, analysis, suggestions, consolidation, and the two background jobs that
  need care (judging contradictions, extracting facts you state). A bigger model here raises quality.
- `fast_model`: background tagging of new memories and resolving follow-up questions.
- `embed_model`: changing it requires re-encoding (the UI offers a button).
- `whisper_model`: `base` is fast; `small` or `medium` are more accurate, especially for accents.
- `piper_voice`: any voice from the Piper voice list, e.g. `en_GB-alba-medium`, `hi_IN-pratham-medium`.

## Code

```
brain/config.py   settings and the memory location
brain/llm.py      Ollama client
brain/memory.py   SQLite store, vector index, synapses, recall
brain/mind.py     perceive, think, decide, check, analyze, suggest, sleep
brain/senses.py   reading files, sight, hearing, voice
brain/exam.py     MCQ parsing and solving, question bank, model essays
brain/server.py   HTTP API
web/              the interface; viz.js draws the brain
```
