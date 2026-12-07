"""Builds content/sim_samples/stemi.json and saves it as a published sample case. Run: PYTHONPATH=. uv run python content/sim_samples/make_stemi.py"""
import json, pathlib
from brain import simcases

def A(id, cat, label, detail, minutes, result, kind, why, better="", sev=0, eff=None, dose="", req=(), block=()):
    d = {"id": id, "category": cat, "label": label, "detail": detail, "minutes": minutes, "result": result, "kind": kind, "effect": eff or {},
         "severity": sev, "why": why, "better": better, "requires": list(req), "blocked_if": list(block), "once": True}
    if dose: d["dose"] = dose
    return d

actions = [
 A("hx_pain","assess","Ask about the pain","onset, character, radiation, associated symptoms",2,"Heavy, crushing central chest pain for 40 minutes, radiating to the left arm and jaw, with sweating and nausea. Not relieved by rest. No similar episode before.","critical","Typical ischaemic pain lasting more than 20 minutes with autonomic features points to an acute coronary syndrome.","Take a focused history in under 2 minutes while the monitor is being attached.",-1),
 A("hx_risk","assess","Ask about risk factors and medicines","diabetes, hypertension, smoking, drugs, bleeding",2,"Diabetes and hypertension for 10 years, smokes 15 beedis a day, stopped his tablets a month ago. No bleeding, no recent surgery, no stroke, no known drug allergy.","helpful","Screening for contraindications to thrombolysis and antiplatelets is part of the first minutes.","Ask about bleeding, recent surgery, stroke and allergies before any antithrombotic.",0),
 A("hx_aortic","assess","Ask about tearing back pain and unequal arm pulses","screen for aortic dissection",2,"No tearing pain, pain not radiating to the back. Both arm pulses felt equal.","helpful","Aortic dissection must be considered before anticoagulants or thrombolytics.","",0),
 A("exam_general","assess","General examination","look, pulse, JVP, pallor",2,"Anxious, sweating, cold clammy skin. Pulse 110 thread-like. JVP not raised. No pallor, no oedema.","helpful","A rapid bedside look separates a shocked patient from a stable one.","",0),
 A("exam_chest","assess","Examine heart and lungs","auscultation",3,"Soft S1, S4 gallop, no murmur, no rub. Bilateral clear chest apart from a few basal crackles.","helpful","Gallop and basal crackles hint at early left ventricular dysfunction.","",0),
 A("monitor","assess","Attach cardiac monitor and pulse oximeter","continuous ECG and SpO2",2,"Continuous monitoring started: sinus rhythm with ST changes on the lead, frequent ventricular ectopics.","critical","Early VF is the commonest cause of death in the first hours; monitoring lets you act immediately.","Attach the monitor in the first minutes, keep a defibrillator beside the bed.",-1,{},"",()),
 A("ecg","investigate","12-lead ECG","within 10 minutes of arrival",5,"ST elevation of 3 mm in II, III, aVF with reciprocal ST depression in I and aVL. Inferior STEMI.","critical","The diagnosis of STEMI is made on the ECG. Door-to-ECG time must be 10 minutes or less.","Record the ECG within 10 minutes of arrival and have a senior read it.",-2,{"rhythm":"st_elev"}),
 A("ecg_right","investigate","Right-sided ECG (V4R)","check RV involvement",3,"ST elevation of 1.5 mm in V4R: right ventricular involvement. Avoid nitrates and diuretics; give fluids if hypotensive.","helpful","Inferior STEMI with RV infarct is preload dependent; nitrates can crash the pressure.","Do V4R in every inferior STEMI.",-1,{},"",("ecg",)),
 A("trop","investigate","Troponin I (high sensitivity)","send, but do not wait for it",30,"Troponin I 0.8 ng/mL (normal below 0.04). Rising.","helpful","Troponin supports the diagnosis but a STEMI is treated on ECG alone; never wait for the report.","Send troponin with the first blood draw and start treatment on the ECG.",0,{},"",("iv_access",)),
 A("cbc","investigate","CBC, creatinine, electrolytes, glucose","baseline before heparin and contrast",30,"Hb 13.5 g/dL, platelets 240,000, creatinine 1.1 mg/dL, K 4.2 mmol/L, random glucose 280 mg/dL.","helpful","Baseline haemoglobin, platelets and creatinine are needed before anticoagulation and contrast.","Draw all bloods with the IV cannula.",0,{},"",("iv_access",)),
 A("cxr","investigate","Portable chest X-ray","only if it does not delay",15,"Mild cardiomegaly, clear lung fields, normal mediastinum.","neutral","Useful to exclude other causes but it must not delay reperfusion.","Do it only after treatment has started.",1),
 A("echo","investigate","Bedside echocardiogram","wall motion and EF",10,"Inferior hypokinesia, EF about 45%, no pericardial effusion, no significant MR.","helpful","Echo adds information on LV function and mechanical complications.","Do it quickly after reperfusion is arranged.",0),
 A("ctpa","investigate","CT pulmonary angiogram","",45,"No pulmonary embolism. 45 minutes have gone.","unnecessary","The ECG already gives the diagnosis; this wastes critical time and exposes him to contrast.","Go straight to reperfusion.",2),
 A("ct_aorta","investigate","CT aortogram to exclude dissection","",45,"Aorta normal. The ischaemic myocardium has been waiting for 45 minutes.","unnecessary","Without features of dissection, imaging only adds delay.","Reserve for suspicion of dissection.",2),
 A("iv_access","support","Establish two IV lines and draw bloods","wide-bore cannula",3,"Two 18G cannulas in place, bloods sent.","helpful","IV access is required for most emergency drugs.","Place two lines at the start.",0),
 A("oxygen","support","Oxygen only if SpO2 below 90%","target 94-98%",1,"SpO2 94% on room air; oxygen not necessary, he is switched to nasal prongs 2 L/min for comfort.","neutral","Routine oxygen in normoxic patients may increase infarct size. Give only if SpO2 is below 90%.","Titrate oxygen to SpO2 94-98%.",0,{"spo2":1}),
 A("oxygen_high","support","High-flow oxygen by mask 10 L/min","for everyone with chest pain",2,"SpO2 goes to 100%. No benefit.","unnecessary","Hyperoxia can cause coronary vasoconstriction; not indicated when SpO2 is normal.","Oxygen only if SpO2 is below 90%.",1,{"spo2":3}),
 A("position","support","Sit him up and reassure","semi-recumbent, calm",1,"He breathes easier and anxiety settles a little.","helpful","Reassurance and position reduce sympathetic drive and breathlessness.","",0,{"hr":-4,"rr":-2}),
 A("nbm","support","Keep nil by mouth","possible PCI or CABG",1,"Kept nil by mouth except a sip with tablets.","helpful","He may need an emergency procedure.","",0),
 A("aspirin","treat","Aspirin","300 mg chewed stat",2,"He chews 300 mg aspirin. Pain unchanged but a key step is done.","critical","Aspirin reduces mortality in STEMI as much as streptokinase; give it at once unless allergic.","Aspirin 300 mg chewed within minutes of arrival.",-2,{},"Aspirin 300 mg chewed stat"),
 A("ticagrelor","treat","P2Y12 inhibitor loading","ticagrelor 180 mg or clopidogrel 600 mg",2,"Ticagrelor 180 mg given orally.","critical","Dual antiplatelet therapy before PCI cuts stent thrombosis and re-infarction. Clopidogrel 300 mg is used with fibrinolysis.","Ticagrelor 180 mg (or clopidogrel 600 mg) with aspirin, before the cath lab.",-2,{},"Ticagrelor 180 mg oral stat",("aspirin",)),
 A("heparin","treat","Unfractionated heparin","60 U/kg IV bolus (max 4000 U)",2,"UFH 4000 units IV given. ACT will be checked in the cath lab.","critical","Anticoagulation supports reperfusion and reduces thrombus propagation.","UFH 60 U/kg bolus (maximum 4000 U) then infusion 12 U/kg/h.",-1,{},"Unfractionated heparin 4000 U IV bolus",("iv_access","ecg")),
 A("atorva","treat","High-intensity statin","atorvastatin 80 mg",1,"Atorvastatin 80 mg given.","helpful","Early high-intensity statin stabilises plaque and lowers events.","",-1,{},"Atorvastatin 80 mg oral stat"),
 A("morphine","treat","Morphine for pain","2-4 mg IV, titrated, with antiemetic",2,"Pain eases from 9 to 4 out of 10. Pressure dips slightly.","helpful","Pain increases sympathetic tone and myocardial oxygen demand; use small titrated doses.","Morphine 2-4 mg IV slowly, only if pain persists and BP allows.",-1,{"sbp":-8,"hr":-6},"Morphine 2 mg IV slow, repeat as needed",("iv_access",)),
 A("ntg","treat","Sublingual nitroglycerin","0.4 mg",1,"Pain eases a little but BP falls to 82/50 and he turns paler. RV infarct makes him preload dependent.","harmful","In inferior MI with RV involvement or SBP below 90, nitrates cause profound hypotension.","Avoid nitrates when V4R shows RV infarct or SBP is below 90 mmHg; give fluid.",2,{"sbp":-18,"dbp":-10,"hr":10},"GTN 0.4 mg sublingual",("iv_access",),("ecg_right",)),
 A("bb","treat","Beta-blocker","metoprolol 5 mg IV",2,"Heart rate drops to 64 and BP to 78/48. He becomes drowsy.","harmful","Early IV beta-blockers are harmful in hypotension, bradycardia or acute heart failure.","Hold beta-blockers until he is haemodynamically stable; start oral later.",3,{"hr":-30,"sbp":-20,"dbp":-12},"Metoprolol 5 mg IV",("iv_access",)),
 A("nsaid","treat","Diclofenac for pain","75 mg IM",2,"Pain unchanged. Diclofenac raises the risk of re-infarction and bleeding.","harmful","NSAIDs increase mortality and re-infarction after MI and interfere with aspirin.","Use morphine, never NSAIDs.",2),
 A("fluid","treat","Normal saline bolus","250 mL over 15 minutes if hypotensive",2,"BP rises from 92/58 to 104/64. Crackles do not worsen.","helpful","RV infarct with low pressure responds to cautious fluid.","Give small boluses and reassess lungs.",-1,{"sbp":10,"dbp":6},"0.9% saline 250 mL IV bolus",("iv_access",),("ntg",)),
 A("lasix","treat","Furosemide","40 mg IV",2,"BP falls, passes little urine; the preload-dependent RV does not like this.","harmful","Diuretics in RV infarct drop preload and cardiac output.","Avoid in RV infarct unless frank pulmonary oedema.",1,{"sbp":-10},"Furosemide 40 mg IV",("iv_access",)),
 A("lytic","treat","Tenecteplase fibrinolysis","weight-based IV bolus",5,"Tenecteplase 40 mg bolus given. ST elevation falls by 60% at 90 minutes. Reperfusion arrhythmia is seen.","critical","If primary PCI cannot be done within 120 minutes of first medical contact, fibrinolysis within 30 minutes (door-to-needle) is the alternative.","Tenecteplase 0.5 mg/kg IV bolus (max 50 mg) within 30 min, plus clopidogrel 300 mg and enoxaparin; then transfer for angiography.",-2,{"hr":-10},"Tenecteplase 0.5 mg/kg IV bolus",("ecg","hx_risk"),("pci","lytic_skip")),
 A("lytic_skip","consult","Wait for the troponin before deciding","hold reperfusion",1,"Thirty minutes pass while he is observed. Pain continues.","harmful","Reperfusion must never wait for biomarkers in STEMI.","Treat on the ECG: time is muscle.",2),
 A("call_cardio","consult","Call the cardiologist / activate the cath lab","STEMI alert",3,"Cath lab is activated; the team will be ready in 30 minutes.","critical","Early activation of the PCI team shortens door-to-balloon time.","Activate the cath lab at the time of the ECG diagnosis; door-to-balloon 90 minutes or less.",-1,{},"",("ecg",)),
 A("call_icu","consult","Inform the CCU / ICU team","bed and ventilator back-up",3,"CCU bed arranged.","helpful","Arranging a monitored bed saves time later.","",0),
 A("defib","procedure","Keep a defibrillator charged at the bedside","pads on the chest",2,"Defibrillator pads attached and checked.","helpful","The first hours of STEMI carry the highest risk of VF.","Pads on and the defibrillator ready in every STEMI.",0),
 A("shock","procedure","Defibrillate","200 J biphasic, unsynchronised",2,"A shock is delivered. The rhythm returns to sinus with a pulse.","critical","VF is treated with immediate defibrillation, not drugs first.","Shock within 2 minutes of VF, then CPR 2 minutes.",-3,{"hr":-20,"sbp":25,"spo2":10,"rhythm":"sinus"},"Biphasic 200 J"),
 A("pci","procedure","Primary PCI","door-to-balloon 90 minutes",60,"Right coronary artery occluded proximally; a drug-eluting stent is placed with TIMI 3 flow. Chest pain gone, ST segments settle.","critical","Primary PCI within 90 minutes is the preferred reperfusion when available.","Transfer to the cath lab at once; door-to-balloon 90 minutes or less.",-3,{"hr":-20,"sbp":15,"rhythm":"sinus"},"",("aspirin","ticagrelor","heparin","ecg"),("lytic",)),
 A("intubate","procedure","Intubate and ventilate","",15,"He is intubated though he was breathing well; the sedation drops his pressure.","unnecessary","He has no respiratory failure, so intubation adds risk.","Reserve for respiratory failure or arrest.",2,{"sbp":-15}),
 A("admit_ccu","dispose","Admit to CCU","after reperfusion",10,"He is shifted to the CCU after reperfusion with continuous monitoring.","helpful","A reperfused STEMI needs 24-48 hours of monitored care.","Shift to CCU once reperfusion is done.",-1),
 A("admit_ward","dispose","Admit to the general ward","",10,"A ward bed for a STEMI with no monitor.","unnecessary","Early arrhythmias and heart failure need monitoring.","CCU is the right place.",1),
 A("discharge","dispose","Discharge with oral medicines","",5,"He goes home. He is brought back at night in cardiac arrest.","harmful","A STEMI patient must be admitted and reperfused.","Admit and reperfuse.",3),
]

# ---------------------------------------------------------------- version 2 fields (see brain/SIMCASE_SCHEMA.md): modality, delay, labs, report, ecg
def L(test, value, unit, ref, flag="N"):
    return {"test": test, "value": value, "unit": unit, "ref": ref, "flag": flag}

V2 = {
 "ecg": {"modality": "ecg", "minutes": 1, "delay": 4, "ecg": {"rate": 108, "rhythm": "sinus", "st_elevation": ["II", "III", "aVF"], "st_depression": ["I", "aVL"], "t_inversion": [], "q_waves": [], "note": "ST elevation is greatest in lead III, more than in lead II."}},
 "ecg_right": {"modality": "ecg", "minutes": 2, "delay": 3, "ecg": {"rate": 104, "rhythm": "sinus", "st_elevation": ["II", "III", "aVF", "V1"], "st_depression": ["I", "aVL"], "t_inversion": [], "q_waves": [], "note": "Right-sided leads: ST elevation of 1.5 mm in V4R."}},
 "trop": {"modality": "lab", "minutes": 1, "delay": 40, "labs": [L("Troponin I (high sensitivity)", "0.8", "ng/mL", "< 0.04", "C"), L("CK-MB", "62", "U/L", "< 25", "H")]},
 "cbc": {"label": "Complete blood count", "detail": "baseline before heparin and contrast", "modality": "lab", "minutes": 1, "delay": 25, "labs": [
     L("Haemoglobin", "13.5", "g/dL", "13.0 - 17.0"), L("Total leucocyte count", "12.4", "x10^3/uL", "4.0 - 11.0", "H"), L("Neutrophils", "74", "%", "40 - 75"), L("Lymphocytes", "20", "%", "20 - 40"),
     L("Platelet count", "240", "x10^3/uL", "150 - 410"), L("Haematocrit", "41", "%", "40 - 50"), L("MCV", "88", "fL", "83 - 101")]},
 "cxr": {"modality": "imaging", "minutes": 1, "delay": 15, "report": "Technique: Portable AP chest radiograph, supine. Findings: Mild cardiomegaly (cardiothoracic ratio about 0.54, AP film). Lung fields are clear with no consolidation, no effusion and no upper-lobe venous diversion. Mediastinum is not widened; aortic knuckle is normal. Costophrenic angles are sharp. Impression: Mild cardiomegaly without pulmonary oedema. No mediastinal widening."},
 "echo": {"modality": "imaging", "minutes": 1, "delay": 10, "report": "Technique: Bedside transthoracic echocardiogram, limited study. Findings: Inferior and inferoposterior wall hypokinesia, remaining segments contract normally. Left ventricular ejection fraction about 45% (visual estimate). Right ventricle mildly dilated with reduced free-wall motion. No pericardial effusion. Mild mitral regurgitation, no ventricular septal defect, no flail leaflet. Impression: Regional wall motion abnormality in the inferior territory with mildly impaired LV function and early RV involvement."},
 "ctpa": {"modality": "imaging", "minutes": 1, "delay": 45, "report": "Technique: CT pulmonary angiogram, contrast 70 mL. Findings: Pulmonary arteries opacify well, no filling defect. No pleural or pericardial effusion. Lung parenchyma is clear. Impression: No pulmonary embolism."},
 "ct_aorta": {"modality": "imaging", "minutes": 1, "delay": 45, "report": "Technique: CT aortogram, contrast 80 mL. Findings: Thoracic and abdominal aorta of normal calibre with no intimal flap, no intramural haematoma and no aneurysm. Impression: No aortic dissection."},
}
V2["ecg"]["result"] = "ST elevation of 3 mm in II, III, aVF with reciprocal ST depression in I and aVL. Inferior STEMI."
EXTRA = [
 {"id": "lytes", "category": "investigate", "modality": "lab", "label": "Urea, creatinine and electrolytes", "detail": "renal function before contrast", "minutes": 1, "delay": 25, "result": "", "kind": "helpful",
  "why": "Renal function and potassium are needed before contrast and before starting an ACE inhibitor.", "better": "Draw all bloods with the IV cannula.", "requires": ["iv_access"], "blocked_if": [], "once": True, "effect": {}, "severity": 0,
  "labs": [L("Sodium", "138", "mmol/L", "135 - 145"), L("Potassium", "4.2", "mmol/L", "3.5 - 5.0"), L("Chloride", "102", "mmol/L", "98 - 107"), L("Bicarbonate", "21", "mmol/L", "22 - 29", "L"), L("Urea", "34", "mg/dL", "15 - 40"), L("Creatinine", "1.1", "mg/dL", "0.7 - 1.3"), L("eGFR", "76", "mL/min/1.73 m2", "> 90", "L")]},
 {"id": "rbs", "category": "investigate", "modality": "lab", "label": "Random blood glucose", "detail": "glucometer at the bedside", "minutes": 1, "delay": 2, "result": "", "kind": "helpful",
  "why": "Hyperglycaemia is common in acute MI and is a risk marker; also excludes hypoglycaemia as the cause of sweating.", "better": "Check capillary glucose in every sweaty, unwell patient.", "requires": [], "blocked_if": [], "once": True, "effect": {}, "severity": 0,
  "labs": [L("Capillary blood glucose", "284", "mg/dL", "70 - 140", "H")]},
 {"id": "lipid", "category": "investigate", "modality": "lab", "label": "Lipid profile", "detail": "fasting not required", "minutes": 1, "delay": 60, "result": "", "kind": "neutral",
  "why": "Useful for secondary prevention, but it does not change the first hour.", "better": "Send with the first blood draw; act on it later.", "requires": ["iv_access"], "blocked_if": [], "once": True, "effect": {}, "severity": 0,
  "labs": [L("Total cholesterol", "238", "mg/dL", "< 200", "H"), L("LDL cholesterol", "162", "mg/dL", "< 100", "H"), L("HDL cholesterol", "34", "mg/dL", "> 40", "L"), L("Triglycerides", "208", "mg/dL", "< 150", "H")]},
 {"id": "abg", "category": "investigate", "modality": "lab", "label": "Arterial blood gas", "detail": "with lactate", "minutes": 2, "delay": 8, "result": "", "kind": "helpful",
  "why": "Lactate and base deficit show how poor the perfusion is.", "better": "Useful when the patient is shocked or breathless.", "requires": [], "blocked_if": [], "once": True, "effect": {}, "severity": 0,
  "labs": [L("pH", "7.36", "", "7.35 - 7.45"), L("pCO2", "34", "mmHg", "35 - 45", "L"), L("pO2", "78", "mmHg", "80 - 100", "L"), L("HCO3", "19", "mmol/L", "22 - 26", "L"), L("Lactate", "3.1", "mmol/L", "< 2.0", "H"), L("SaO2", "94", "%", "> 95", "L")]},
 {"id": "coag", "category": "investigate", "modality": "lab", "label": "PT/INR and aPTT", "detail": "baseline before heparin", "minutes": 1, "delay": 30, "result": "", "kind": "helpful",
  "why": "A baseline clotting profile guides anticoagulation.", "better": "Send with the first bloods; do not wait for it before heparin in STEMI.", "requires": ["iv_access"], "blocked_if": [], "once": True, "effect": {}, "severity": 0,
  "labs": [L("PT", "13.1", "s", "11.0 - 14.0"), L("INR", "1.0", "", "0.8 - 1.2"), L("aPTT", "29", "s", "26 - 38")]},
 {"id": "ecg_post_pci", "category": "investigate", "modality": "ecg", "label": "Repeat 12-lead ECG after PCI", "detail": "confirm reperfusion", "minutes": 1, "delay": 4, "kind": "helpful", "effect": {}, "severity": 0,
  "result": "ST segments have settled. Early Q waves and T inversion in III and aVF: evolving inferior infarct, reperfused.", "why": "A repeat ECG after reperfusion shows resolution of ST elevation, the bedside sign of success.", "better": "Repeat the ECG 60 to 90 minutes after reperfusion.", "requires": ["pci"], "blocked_if": [], "once": True,
  "ecg": {"rate": 82, "rhythm": "sinus", "st_elevation": [], "st_depression": [], "t_inversion": ["III", "aVF"], "q_waves": ["III", "aVF"], "note": "Compare with the first ECG."}},
 {"id": "ecg_post_lysis", "category": "investigate", "modality": "ecg", "label": "Repeat 12-lead ECG 90 minutes after lysis", "detail": "ST resolution", "minutes": 1, "delay": 4, "kind": "helpful", "effect": {}, "severity": 0,
  "result": "ST elevation has fallen by more than 50%: successful fibrinolysis.", "why": "Failure of ST resolution by 50% at 60 to 90 minutes means rescue PCI.", "better": "Repeat the ECG at 60 to 90 minutes after lysis.", "requires": ["lytic"], "blocked_if": [], "once": True,
  "ecg": {"rate": 76, "rhythm": "sinus", "st_elevation": ["aVF"], "st_depression": [], "t_inversion": ["III"], "q_waves": ["III"], "note": ""}},
]
for a in actions:
    if a["id"] in V2: a.update(V2[a["id"]])
at = next(i for i, a in enumerate(actions) if a["id"] == "cbc") + 1
actions[at:at] = EXTRA
for a in actions:                                  # every other investigation: ordering costs about a minute
    if a["category"] == "investigate" and "modality" not in a: a["modality"] = "other"
for a in actions:
    if a["id"] == "pci":
        a["report"] = "Procedure: Primary PCI via right radial access. Findings: Left main normal. LAD and circumflex have mild luminal irregularities. The proximal right coronary artery is totally occluded with thrombus (TIMI 0). Aspiration and a 3.0 x 28 mm drug-eluting stent restore TIMI 3 flow with no residual stenosis. Impression: Single-vessel disease, culprit proximal RCA, successfully stented."
        a["modality"] = "imaging"


# ---------------------------------------------------------------- version 3: response (mechanism, onset, system deltas, marker), illustration keywords, extra drugs
NEW = [
 A("atropine","treat","Atropine","0.5 mg IV for bradycardia or heart block",1,"Heart rate rises further to 118 and he feels more palpitations.","unnecessary","Atropine helps symptomatic bradycardia or AV block in inferior MI; he is already tachycardic at 108.","Keep atropine for a heart rate below 50 with hypotension or heart block.",1,{"hr":10},"Atropine 0.5 mg IV",("iv_access",)),
 A("amiodarone","treat","Amiodarone","300 mg IV over 10 minutes for recurrent VT or VF",2,"Ventricular ectopics and runs of VT settle over the next minutes.","helpful","Amiodarone is used for recurrent VT or VF after the first shock; it does not replace reperfusion.","300 mg IV bolus after the third shock in VF, or over 10 minutes for stable VT; then reperfuse.",-1,{"hr":-6},"Amiodarone 300 mg IV",("iv_access",)),
 A("noradrenaline","treat","Noradrenaline infusion","0.05 to 0.3 microgram/kg/min if shock persists after fluid",3,"Mean pressure climbs to about 70 mmHg and his skin warms a little.","helpful","A vasopressor supports coronary and renal perfusion when hypotension persists after fluid in RV infarct or cardiogenic shock.","Start after a fluid challenge fails; target MAP 65 mmHg and move to reperfusion without delay.",-1,{"sbp":18,"dbp":10},"Noradrenaline 0.1 microgram/kg/min IV",("iv_access",)),
]
at2 = next(i for i, a in enumerate(actions) if a["id"] == "lasix") + 1
actions[at2:at2] = NEW

def R(mech, onset, systems, marker="", note=""):
    return {"mechanism": mech, "onset": onset, "systems": systems, "marker": marker, "note": note}
RESP = {
 "aspirin": R(["Aspirin irreversibly blocks COX-1 inside platelets", "Thromboxane A2 production falls", "Platelets stop clumping on the ruptured plaque"], 15, {"heart": 4, "perfusion": 3}, "platelet aggregation", "Chewed aspirin acts within 15 to 30 minutes."),
 "ticagrelor": R(["Ticagrelor blocks the P2Y12 receptor on platelets", "ADP can no longer amplify platelet activation", "The platelet plug and later stent thrombosis are less likely"], 30, {"heart": 4, "perfusion": 2}, "platelet reactivity", "Dual antiplatelet cover before PCI."),
 "heparin": R(["Heparin binds antithrombin III", "Factor Xa and thrombin are inhibited", "The coronary thrombus stops growing"], 5, {"heart": 3, "perfusion": 2}, "aPTT", "Weight-based dosing keeps bleeding low."),
 "atorva": R(["Atorvastatin blocks HMG-CoA reductase in the liver", "Cholesterol synthesis falls and LDL receptors rise", "Plaque inflammation settles and the plaque stabilises"], 90, {"heart": 2}, "LDL cholesterol", "The benefit builds over days but starts early."),
 "morphine": R(["Morphine binds mu-opioid receptors in brain and spinal cord", "Pain signals and sympathetic drive fall", "Heart rate and myocardial oxygen demand come down"], 3, {"heart": 3, "perfusion": -2, "brain": -1}, "pain score", "Titrate in small doses; watch the pressure."),
 "ntg": R(["Nitroglycerin releases nitric oxide in vascular smooth muscle", "Veins dilate and venous return to the right heart falls", "The infarcted right ventricle cannot fill: cardiac output and blood pressure collapse"], 2, {"heart": -8, "perfusion": -18, "brain": -5, "kidney": -4}, "blood pressure", "Nitrates are dangerous in RV infarct or SBP below 90."),
 "bb": R(["Metoprolol blocks beta-1 receptors in the heart", "Heart rate and contractility fall sharply", "A weak pump cannot keep up its output and the pressure falls"], 3, {"heart": -10, "perfusion": -16, "brain": -6, "kidney": -3}, "blood pressure", "Harmful in hypotension, bradycardia or acute heart failure."),
 "nsaid": R(["Diclofenac inhibits COX-1 and COX-2", "Prostacyclin falls and the balance tips towards clotting", "Re-infarction and bleeding risk rise and aspirin works less well"], 30, {"heart": -6, "perfusion": -3, "kidney": -4}, "platelet aggregation", "NSAIDs raise mortality after MI."),
 "fluid": R(["Saline expands the circulating volume", "Right ventricular filling pressure and stroke volume rise", "Blood pressure and organ perfusion improve"], 3, {"perfusion": 12, "kidney": 5, "brain": 2, "heart": 2}, "blood pressure", "RV infarct is preload dependent."),
 "lasix": R(["Furosemide blocks the Na-K-2Cl pump in the loop of Henle", "Salt, water and preload fall", "The preload-dependent right ventricle cannot fill and blood pressure falls"], 10, {"perfusion": -9, "heart": -5, "kidney": -4}, "blood pressure", "Avoid diuretics in RV infarct."),
 "lytic": R(["Tenecteplase binds fibrin inside the coronary thrombus", "Plasminogen is converted to plasmin", "Plasmin digests the fibrin mesh and the artery reopens"], 25, {"heart": 16, "perfusion": 8, "metabolic": 3}, "ST elevation", "Successful lysis shows as more than 50 percent ST resolution at 90 minutes."),
 "pci": R(["A guidewire crosses the occluded right coronary artery", "A balloon opens it and a drug-eluting stent holds it open", "TIMI 3 flow restores blood to the inferior wall"], 5, {"heart": 24, "perfusion": 10, "metabolic": 5, "kidney": 2}, "troponin", "Troponin still peaks, then plateaus: the infarct is limited."),
 "shock": R(["The shock depolarises every myocardial cell at once", "The chaotic re-entry circuits stop", "The sinus node regains control and the heart pumps again"], 0, {"heart": 25, "perfusion": 22, "brain": 12, "lungs": 5}, "heart rhythm", "Immediate defibrillation is the only treatment for VF."),
 "defib": R(["Self-adhesive pads connect the heart to the defibrillator", "The rhythm is analysed continuously", "A shock can be delivered within seconds of VF"], 0, {"heart": 2}, "", "Pads on in every STEMI."),
 "oxygen": R(["Oxygen is delivered through nasal prongs", "Alveolar oxygen rises a little", "There is no clinical gain when SpO2 is already 94 percent"], 1, {"lungs": 2}, "SpO2", "Give oxygen only if SpO2 is below 90 percent."),
 "oxygen_high": R(["High-flow oxygen raises arterial PO2 above normal", "Coronary arteries constrict (hyperoxic vasoconstriction)", "Myocardial blood flow falls with no gain"], 2, {"heart": -3, "perfusion": -2}, "coronary flow", "Hyperoxia may increase infarct size."),
 "intubate": R(["Induction drugs and positive pressure reduce venous return", "Preload and sympathetic tone fall", "Blood pressure drops in a man who was breathing well"], 2, {"perfusion": -10, "heart": -3}, "blood pressure", "Reserve intubation for respiratory failure or arrest."),
 "atropine": R(["Atropine blocks muscarinic receptors on the SA and AV nodes", "Vagal tone falls", "His heart rate is already 108, so more tachycardia raises oxygen demand"], 1, {"heart": -3, "perfusion": -1}, "heart rate", "Only for symptomatic bradycardia or AV block."),
 "amiodarone": R(["Amiodarone blocks potassium, sodium and calcium channels", "Action potential duration lengthens", "Ventricular ectopics and VT settle"], 10, {"heart": 8, "perfusion": 3}, "ventricular ectopics", "Does not replace reperfusion."),
 "noradrenaline": R(["Noradrenaline stimulates alpha-1 and beta-1 receptors", "Arteries constrict and the heart contracts harder", "Mean pressure and coronary and renal perfusion rise"], 2, {"perfusion": 14, "heart": 3, "kidney": 4, "brain": 4}, "blood pressure", "Use after fluid fails; target MAP 65 mmHg."),
}
ILL = {"aspirin": "pill", "ticagrelor": "pill", "atorva": "pill", "ntg": "pill", "morphine": "ampoule", "heparin": "vial", "lytic": "vial", "amiodarone": "ampoule", "atropine": "ampoule", "noradrenaline": "syringe", "fluid": "ivbag",
       "oxygen": "mask", "oxygen_high": "mask", "shock": "defibrillator", "defib": "pads", "pci": "carm", "intubate": "laryngo", "bb": "ampoule", "lasix": "ampoule", "nsaid": "ampoule"}
for a in actions:
    if a["id"] in RESP: a["response"] = RESP[a["id"]]
    if a["id"] in ILL: a["illustration"] = ILL[a["id"]]

events = [
 {"id":"ev_vf","at_minute":25,"unless":["monitor","aspirin","ecg"],"narrative":"He suddenly stops talking and slumps. The unmonitored patient is found pulseless; the rhythm on the defibrillator is VF.","effect":{"hr":60,"sbp":-70,"spo2":-10,"rhythm":"vf"},"severity":3,"needs_action":["shock"],"needs_within":3},
 {"id":"ev_vt","at_minute":35,"unless":["lytic","pci","defib","call_cardio"],"narrative":"Runs of ventricular tachycardia appear on the monitor and he becomes breathless. The pain has not resolved because the artery is still blocked.","effect":{"hr":40,"sbp":-18,"rhythm":"vt"},"severity":2,"needs_action":["shock"],"needs_within":6},
 {"id":"ev_late","at_minute":50,"unless":["pci","lytic"],"narrative":"An hour into the case there is still no reperfusion. His pressure falls and breathlessness grows: the muscle is dying.","effect":{"sbp":-20,"spo2":-5,"hr":15},"severity":2},
 {"id":"ev_reperf","at_minute":55,"unless":[],"narrative":"After reperfusion, a brief run of accelerated idioventricular rhythm appears and settles by itself: a classic reperfusion sign.","effect":{"hr":-5},"severity":0},
 {"id":"ev_bleed","at_minute":70,"unless":["call_icu"],"narrative":"The nurse notices oozing at the cannula sites and a small gum bleed: the combined antithrombotics need watching.","effect":{"sbp":-6,"hr":8},"severity":1},
]
endings = [
 {"id":"full","title":"Full recovery","max_severity":2,"narrative":"Reperfusion was achieved in time. He is chest-pain-free, EF 50%, and walks out on day 4 on aspirin, ticagrelor, atorvastatin 80 mg, ramipril and a beta-blocker, with a cardiac rehabilitation plan and strict advice to stop smoking."},
 {"id":"comp","title":"Recovers with complications","max_severity":5,"narrative":"Reperfusion came late. He survives but is left with a weakened heart (EF 35%), needs diuretics and an ICD assessment, and stays two weeks in hospital."},
 {"id":"bad","title":"Deteriorates","max_severity":8,"narrative":"Delay and harmful drugs cause cardiogenic shock and repeated arrhythmias. He needs ventilation, inotropes and an intra-aortic balloon pump, with a very uncertain outlook."},
 {"id":"death","title":"Dies","max_severity":10,"narrative":"The arrhythmia and shock are not reversed. He dies despite resuscitation. Earlier ECG, antiplatelets and reperfusion would have changed this."},
]
ideal = [
 {"action":"monitor","by_minute":5,"why":"Monitor and defibrillator ready so VF is caught at once."},
 {"action":"ecg","by_minute":10,"why":"12-lead ECG within 10 minutes of arrival: inferior STEMI."},
 {"action":"aspirin","by_minute":20,"why":"Aspirin 300 mg chewed."},
 {"action":"ticagrelor","by_minute":25,"why":"Ticagrelor 180 mg (or clopidogrel 600 mg for PCI; 300 mg with fibrinolysis)."},
 {"action":"call_cardio","by_minute":25,"why":"Activate the cath lab at once; door-to-balloon 90 minutes or less."},
 {"action":"heparin","by_minute":30,"why":"UFH 60 U/kg IV bolus (max 4000 U)."},
 {"action":"pci","by_minute":90,"why":"Primary PCI within 90 minutes; if more than 120 minutes away, tenecteplase within 30 minutes of arrival."},
]

OUT = {
 "monitor": "VF or VT would have been caught the moment it began and a shock delivered within seconds, so a rhythm problem no longer decides the outcome.",
 "ecg": "The inferior STEMI is recognised within about 8 minutes of arrival. Every later step (antiplatelets, cath lab call, reperfusion) can start at once and the muscle loss is limited.",
 "aspirin": "Aspirin on board before reperfusion lowers the risk of early re-occlusion and in-hospital death by about a quarter, at a cost of two minutes.",
 "ticagrelor": "With dual antiplatelet cover in place, the stent is far less likely to clot in the first 24 hours.",
 "call_cardio": "The cath lab is warm and the team is waiting at the door when he arrives, so door-to-balloon stays inside 90 minutes.",
 "heparin": "The coronary thrombus does not propagate while he waits for the lab; the artery is easier to open and procedural bleeding is lower with correct weight-based dosing.",
 "pci": "The occluded right coronary artery is opened by about minute 70. Chest pain settles, EF stays near 50%, and he is discharged on day 4 with no heart failure.",
}
for s_ in ideal:
    if s_["action"] in OUT: s_["outcome_if_done"] = OUT[s_["action"]]

# real, openly licensed images (Wikimedia Commons, stored in memory/library and registered in the images table)
IMAGES = [
 {"id": "img_ecg_inf", "file": "/library/cx-ecg-inferior-mi.jpg", "caption": "Example 12-lead ECG of an acute inferior myocardial infarction: ST elevation in II, III and aVF", "credit": "Glenlarson, CC BY-SA 3.0 (Wikimedia Commons, File:ECG 001.jpg)"},
 {"id": "img_cxr", "file": "/library/cx-cxr-normal-pa.jpg", "caption": "Example of a normal chest radiograph (PA, erect); labels Dx and Sin mean right and left", "credit": "Mikael Haggstrom, CC0 (Wikimedia Commons, File:Normal posteroanterior (PA) chest radiograph (X-ray).jpg)"},
 {"id": "img_echo", "file": "/library/cx-echo-a4c.jpg", "caption": "Apical four-chamber echocardiogram view (example image)", "credit": "Public domain (Wikimedia Commons, File:Echocardiogram 4chambers.jpg)"},
]
REAL = {"ecg": "img_ecg_inf", "cxr": "img_cxr", "echo": "img_echo"}
for a in actions:
    if a["id"] in REAL: a["image"] = REAL[a["id"]]

case = {"subject":"Medicine","speciality":"Cardiology","disease":"Acute myocardial infarction","title":"Crushing chest pain in the market","organ":"heart",
 "patient":{"name":"Rajesh Kumar","age":58,"sex":"M","occupation":"Shopkeeper","setting":"Emergency department, district hospital","background":"Hypertension and diabetes for 10 years, smokes beedis, missed his medicines for a month.","complaint":"Chest pain for 40 minutes"},
 "systems":{"heart":52,"lungs":86,"perfusion":62,"brain":96,"kidney":84,"metabolic":68},"baseline":{"hr":108,"sbp":96,"dbp":60,"spo2":95,"rr":22,"temp":37.0,"gcs":15,"rhythm":"sinus"},"start_severity":5,
 "triage":"2 pm. Brought in by his two sons from the bus stand. The triage nurse: 'He was fine this morning, then he went grey and sweaty and held his chest. That was about forty minutes ago.' He is anxious, clammy and does not want to lie flat. The nearest cath lab is a 25 minute drive.",
 "intro":"It is 2 pm. A grey, sweating man is wheeled in by his sons, clutching his chest. The triage nurse says: 'Doctor, he collapsed at the bus stand and has been like this for forty minutes.' The nearest cath lab is 25 minutes away.",
 "sections":{"history":"Typical ischaemic pain: central, heavy, more than 20 minutes, radiating to the arm or jaw, with sweating, nausea and breathlessness. Always ask about diabetes, hypertension, smoking, family history, bleeding, recent surgery, stroke and drug allergy before any antithrombotic. Diabetics may present with atypical or silent pain.",
 "examination":"Look for sweating, pallor, pulse, BP in both arms, JVP (raised in RV infarct), S3 or S4, murmur of MR, crackles. Cold clammy skin with low pressure suggests cardiogenic shock.",
 "investigations":"12-lead ECG within 10 minutes: ST elevation of at least 1 mm in two contiguous limb leads (2 mm in V2-V3 in men). Inferior MI: add V4R. Troponin confirms but never delays treatment. Bedside echo for wall motion and complications.",
 "management":"Aspirin 300 mg chewed, ticagrelor 180 mg (or clopidogrel 600 mg), heparin 60 U/kg. Reperfusion: primary PCI within 90 minutes of first contact; if not available within 120 minutes give tenecteplase within 30 minutes. High-intensity statin, morphine for pain, oxygen only if SpO2 below 90%. Avoid nitrates in RV infarct or SBP below 90, avoid NSAIDs, delay beta-blockers in shock.",
 "pearls":"Time is muscle: door-to-ECG 10 min, door-to-needle 30 min, door-to-balloon 90 min. Inferior MI with hypotension and clear lungs: think RV infarct, give fluids. Reperfusion arrhythmia (AIVR) is benign. Complications: VF in the first 48 hours, mitral regurgitation, VSD, free wall rupture, Dressler syndrome."},
 "images":IMAGES,"actions":actions,"events":events,"endings":endings,"ideal_path":ideal,"time_limit":120}
pathlib.Path(__file__).with_name("stemi.json").write_text(json.dumps(case, indent=1))
case["id"] = "698f8698d57e"
print(simcases.save(case, status="published", reviewed_by="")["id"], len(actions))
