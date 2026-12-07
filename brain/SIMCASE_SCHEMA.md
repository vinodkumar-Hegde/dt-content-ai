# Clinical scenario ("case") format

One JSON object per case. Faculty author it in the Admin; the generator in `brain/sim.py` produces the same shape for diseases nobody has authored.
Stored by `brain/simcases.py` (id, subject, speciality, disease, title, status, reviewed_by are columns; everything else is the JSON body).

```jsonc
{
  "id": "abc123",                      // set by simcases.save
  "subject": "Medicine",               // Subject-wise grouping (Anatomy ... Medicine, Surgery, OBG, Paediatrics ...)
  "speciality": "Cardiology",
  "disease": "Acute myocardial infarction",
  "title": "Crushing chest pain in the market",
  "organ": "heart",                    // one of: heart lungs brain kidney liver stomach intestine pancreas thyroid bone eye ear skin blood uterus whole
  "patient": { "name": "Rajesh Kumar", "age": 58, "sex": "M", "occupation": "Shopkeeper", "setting": "Emergency department, district hospital",
               "background": "Hypertension and diabetes for 10 years, smoker, missed his medicines for a month.", "complaint": "Chest pain for 40 minutes" },
  "baseline": { "hr": 110, "sbp": 95, "dbp": 60, "spo2": 94, "rr": 24, "temp": 37.1, "gcs": 15, "rhythm": "sinus" },
                                       // rhythm: sinus | st_elev | af | vt | vf | brady | asystole | sinus_tach
  "intro": "It is 2 pm. A sweating man is brought in by relatives, clutching his chest. Triage nurse: 'He collapsed at the bus stand.'",
  "sections": {                        // SECTION-WISE content, plain text, shown to the student as the case unfolds / in the debrief
    "history": "...", "examination": "...", "investigations": "...", "management": "...", "pearls": "..."
  },
  "images": [ { "id": "img1", "file": "/media/xxxx.jpg", "caption": "12-lead ECG at presentation" } ],   // uploaded in Admin
  "actions": [                         // EVERYTHING the student may do. 25-45 per deep case, across all categories
    { "id": "ecg", "category": "investigate",   // assess | investigate | treat | procedure | consult | support | dispose
      "label": "12-lead ECG", "detail": "within 10 minutes of arrival", "minutes": 5,
      "result": "ST elevation in II, III, aVF with reciprocal changes in I, aVL.",   // what the student sees/learns when done
      "image": "img1",                 // optional: id from images[], shown with the result
      "kind": "critical",              // critical | helpful | neutral | unnecessary | harmful
      "effect": { "hr": 0, "sbp": 0, "dbp": 0, "spo2": 0, "rr": 0, "temp": 0, "rhythm": "st_elev" },   // change applied to the vitals (deltas; rhythm optional)
      "severity": 0,                   // change to the hidden severity score (-3 better ... +3 worse). Treat actions usually negative, harmful positive
      "why": "Diagnosis of STEMI is made on the ECG; every minute counts.",
      "better": "12-lead ECG within 10 minutes of arrival, read by a senior.",
      "requires": [], "blocked_if": [], "once": true,
      "dose": "Aspirin 300 mg chewed stat" }       // optional, for treat actions: drug, dose, route, frequency
  ],
  "events": [                          // LOGIC: things that happen if the student is slow or misses something
    { "id": "ev1", "at_minute": 20, "unless": ["aspirin", "ecg"], "narrative": "He becomes unresponsive. Monitor shows VF.",
      "effect": { "hr": 0, "sbp": 0, "spo2": -6, "rhythm": "vf" }, "severity": 3,
      "needs_action": ["defib"], "needs_within": 3 }   // optional: if none of needs_action done within needs_within minutes -> severity +3 more
  ],
  "endings": [                         // chosen at the end from the final severity and the score
    { "id": "full", "title": "Full recovery", "max_severity": 2, "narrative": "...walks out on day 5 on dual antiplatelets, statin and a cardiac rehab plan." },
    { "id": "comp", "title": "Recovers with complications", "max_severity": 5, "narrative": "..." },
    { "id": "bad", "title": "Deteriorates", "max_severity": 8, "narrative": "..." },
    { "id": "death", "title": "Dies", "max_severity": 10, "narrative": "..." }
  ],
  "ideal_path": [                      // the textbook sequence the debrief compares against; refer to action ids
    { "action": "ecg", "by_minute": 10, "why": "..." }
  ],
  "time_limit": 120,                   // minutes of case time before the situation is closed
  "verified": false                    // computed: true only when published AND reviewed_by is set
}
```

Rules the engine follows (student side, `web/sim.js`):
* Case time starts at 0 and advances by each action's `minutes`. Severity starts from the baseline's seriousness (0-10 scale; >= 10 is death) and moves by action `severity` and event `severity`.
* An action whose `requires` are not all done, or whose `blocked_if` is done, is shown but disabled with the reason.
* An event fires once when time passes `at_minute` and none of `unless` has been done (an empty `unless` always fires).
* The debrief lists: critical actions done in time / late / missed, harmful or unnecessary actions taken, the ideal path with doses, the section-wise notes and the final ending.


## Version 2 additions (clinical workstation)

New OPTIONAL fields; old cases keep working (missing fields = old behaviour).

```jsonc
{
  "triage": "Brought in by relatives from the bus stand. Triage nurse: 'He collapsed and was sweating.'",   // all the student is told at minute 0. NO diagnosis, NO hints. (intro still works as a fallback)
  "actions": [
    { "id": "ecg", "category": "investigate", "modality": "ecg",       // modality: lab | imaging | ecg | other   (investigate only)
      "minutes": 1,                      // time the ORDER costs the clinician (investigations are ordered in about a minute)
      "delay": 8,                        // minutes until the RESULT is available; until then the result shows as Pending. Default by modality: ecg 5, lab 25, imaging 30
      "labs": [ { "test": "Troponin I", "value": "2.4", "unit": "ng/mL", "ref": "< 0.04", "flag": "H" } ],      // flag: N | H | L | C (critical). Grouped by action label as a panel
      "report": "Findings: ... Impression: ...",                        // radiology / echo / other formal report text
      "image": "img1",                  // optional uploaded picture (from images[])
      "ecg": { "rate": 108, "rhythm": "sinus", "st_elevation": ["II","III","aVF"], "st_depression": ["I","aVL"], "t_inversion": [], "q_waves": [], "note": "" }   // drawn as a 12-lead trace
    }
  ],
  "ideal_path": [ { "action": "ecg", "by_minute": 10, "why": "...", "outcome_if_done": "The STEMI is recognised at minute 8 and the cath lab is activated before he arrests." } ]
}
```

Engine rules added:
* Investigations: ordering advances the clock by `minutes` (about 1) and the result arrives after `delay`; results appear in the Labs / Imaging / ECG tabs when the clock passes ordered_at + delay (pending badge until then). Treat / procedure / consult actions advance the clock by their own `minutes`.
* NO clues before an action is taken: never show action kinds, a stability label or hints. Alarms on the monitor are fine (a real monitor shows them).
* Debrief shows the student's trajectory against the trajectory of the ideal path (simulated through the same effects), and for each missed/late ideal step the `outcome_if_done` ("if you had done this, the result would have been ...").

## Version 3 additions (journey, patient response, illustrations)

All OPTIONAL. Missing fields are derived by the student engine, so every existing case keeps working.

```jsonc
{
  "systems": { "heart": 60, "lungs": 80, "perfusion": 55, "brain": 90, "kidney": 85, "metabolic": 70 },   // starting health of each organ system, 0-100 (100 = normal). Derived from vitals/severity when absent.
  "actions": [
    { "id": "aspirin", "category": "treat",
      "response": {
        "mechanism": ["Aspirin blocks COX-1 inside platelets", "Thromboxane A2 production falls", "Platelets stop clumping on the ruptured plaque"],   // 2-4 short steps, played as an animated pathway when the drug is given
        "onset": 15,                      // minutes until the effect shows on the patient
        "systems": { "heart": 4, "perfusion": 3 },   // change to organ-system health once the effect has set in (-30..+30). Harmful actions use negative values
        "marker": "platelet aggregation",           // optional: the lab/biomarker the animation tracks
        "note": "Antiplatelet effect begins within 30 minutes of a chewed dose."
      },
      "illustration": "pill"             // optional keyword for the synthesised picture; an uploaded `image` always wins
    }
  ]
}
```

Student-side behaviour for v3:
* JOURNEY: after "Start the case" the centre shows a connected journey map (stages Arrival, Assessment, Investigations, Treatment, Procedure/Consult, Disposition) with curved connectors and arrowheads; each action the student takes becomes a node on its stage with a minute stamp, events appear as branch/alert nodes, pending results as dashed nodes that fill in when ready. The debrief reuses the same map with every decision opened up (reason, better way, outcome).
* PATIENT RESPONSE: a live "Patient" view of the six organ systems (animated, meaningful visuals, health meters and trends, an overall severity meter) that reacts when a treatment's `response.onset` has passed; when a drug/treatment is given its `mechanism` plays as an animated pathway.
* ILLUSTRATIONS: every order card, timeline entry, result, journey node and debrief decision carries a synthesised flat illustration chosen from the action's label/modality/report (CXR, CT, echo, angiogram, ECG, blood tubes, drug vials, devices ...). An uploaded `image` replaces it.
