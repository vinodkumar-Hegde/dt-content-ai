"""Writes content/syllabus.json: the MBBS course as phase (year) > subject > topic.

The structure and topic headings follow the NMC (formerly MCI) competency-based undergraduate curriculum.
They were typed in from memory as a working draft, not copied from the official document: faculty should
check the list against the published curriculum and edit this file (then run it again).
"""
import json
from pathlib import Path

T = lambda s: [x.strip() for x in s.split(";") if x.strip()]

PHASES = [
    ("phase1", "1st year", "Phase I", {
        "Anatomy": T("General anatomy; Upper limb; Lower limb; Thorax; Abdomen and pelvis; Head and neck; Neuroanatomy; Histology; Embryology; Genetics; Radiological and surface anatomy"),
        "Physiology": T("General physiology; Haematology; Nerve and muscle physiology; Gastrointestinal physiology; Cardiovascular physiology; Respiratory physiology; Renal physiology; Endocrine physiology; Reproductive physiology; Neurophysiology; Special senses; Integrated physiology"),
        "Biochemistry": T("Cell and organelles; Enzymes; Carbohydrate chemistry and metabolism; Lipid chemistry and metabolism; Protein chemistry and amino acid metabolism; Acid-base, water and electrolyte balance; Molecular biology; Nutrition; Vitamins and minerals; Extracellular matrix; Oncogenesis and immunity; Organ function tests"),
    }),
    ("phase2", "2nd year", "Phase II", {
        "Pathology": T("Cell injury and adaptation; Amyloidosis; Inflammation; Healing and repair; Haemodynamic disorders and shock; Neoplasia; Immunopathology and AIDS; Infections and infestations; Genetic and paediatric diseases; Environmental and nutritional diseases; Anaemias; Leukocyte disorders; Lymph node and spleen; Haemorrhagic disorders; Blood banking and transfusion; Gastrointestinal tract; Hepatobiliary system; Respiratory system; Cardiovascular system; Urinary tract; Male genital tract; Female genital tract; Breast; Endocrine system; Bone and soft tissue; Skin; Central nervous system; Eye; Clinical pathology"),
        "Pharmacology": T("General pharmacology; Autonomic nervous system; Autacoids; Cardiovascular drugs; Diuretics; Drugs affecting blood; Respiratory system drugs; Gastrointestinal drugs; Central nervous system drugs; Endocrine pharmacology; Antimicrobial chemotherapy; Anticancer drugs and immunomodulators; Clinical pharmacology and prescription writing; Toxicology and drug interactions"),
        "Microbiology": T("General microbiology; Immunology; Bloodstream and cardiovascular infections; Gastrointestinal and hepatobiliary infections; Skin, soft tissue and musculoskeletal infections; Central nervous system infections; Respiratory tract infections; Genitourinary and sexually transmitted infections; Zoonotic and miscellaneous infections; Hospital infection control; Bacteriology; Virology; Mycology; Parasitology"),
    }),
    ("phase3a", "3rd year", "Phase III, Part 1", {
        "Forensic Medicine": T("Medical jurisprudence and ethics; Identification; Thanatology; Autopsy; Mechanical injuries and wounds; Firearm and regional injuries; Mechanical asphyxia; Sexual offences and forensic obstetrics; Forensic psychiatry; Forensic laboratory and trace evidence; General toxicology; Chemical toxicology; Plant toxicology and snake bite"),
        "Community Medicine": T("Concept of health and disease; Social and behavioural sciences; Environment and health; Health education and communication; Nutrition; Biostatistics; Epidemiology; Communicable diseases; Non-communicable diseases; Reproductive, maternal and child health; Occupational health; Geriatric health; Disaster management; Hospital waste management; Mental health; Health planning and management; National health programmes; Demography and family planning; Essential medicines; International health"),
        "ENT": T("Anatomy and physiology of ear, nose and throat; Diseases of the ear; Diseases of the nose and paranasal sinuses; Diseases of the pharynx; Diseases of the larynx; Head and neck; Clinical skills and tracheostomy"),
        "Ophthalmology": T("Visual acuity and refraction; Lids, adnexa and orbit; Conjunctiva; Cornea; Sclera; Uveal tract; Glaucoma; Lens and cataract; Retina and optic nerve; Neuro-ophthalmology and squint; Community ophthalmology and ocular injuries"),
    }),
    ("phase3b", "Final year", "Phase III, Part 2", {
        "Medicine": T("Heart failure; Acute myocardial infarction and ischaemic heart disease; Pneumonia; Fever and febrile syndromes; Liver disease; HIV; Rheumatologic problems; Hypertension; Anaemia; Acute kidney injury and chronic renal failure; Diabetes mellitus; Thyroid dysfunction; Common malignancies; Obesity; Gastrointestinal bleeding; Diarrhoeal disorders; Headache; Cerebrovascular accident; Movement disorders; Envenomation; Poisoning; Fluid, electrolyte and acid-base disorders; Nutritional and vitamin deficiencies; Geriatrics; Miscellaneous infections; Tuberculosis; Obstructive airway disease"),
        "Surgery": T("Metabolic response to injury; Shock; Blood and blood components; Burns; Wound healing and wound care; Surgical infections; Investigation of the surgical patient; Perioperative management; Nutrition and fluid therapy; Transplantation; Basic surgical skills; Minimally invasive surgery; Trauma; Skin and subcutaneous tissue; Developmental anomalies of face, mouth and jaws; Oropharyngeal cancer; Salivary glands; Thyroid and parathyroid; Adrenal glands; Pancreas; Breast; Chest, heart and lungs; Vascular diseases; Abdomen; Urinary system; Penis, testis and scrotum"),
        "Obstetrics & Gynaecology": T("Anatomy of the female reproductive tract; Physiology of conception; Development of fetus and placenta; Diagnosis of pregnancy; Maternal changes in pregnancy; Antenatal care; Complications in early pregnancy; Antepartum haemorrhage; Multiple pregnancy; Medical disorders in pregnancy; Labour; Abnormal lie and presentation; Operative obstetrics; Postpartum haemorrhage; Lactation; Puerperium; Medical termination of pregnancy; Contraception; Vaginal discharge; Puberty; Abnormal uterine bleeding; Amenorrhoea; Genital injuries and fistulae; Genital infections; Infertility; Uterine fibroids; PCOS and hirsutism; Uterine prolapse; Menopause; Lesions of the cervix; Lesions of the uterus and ovary"),
        "Paediatrics": T("Normal growth and development; Developmental delay and cerebral palsy; Behavioural problems; Adolescent health; Breastfeeding and complementary feeding; Malnutrition; Micronutrients; Fluid and electrolyte balance; IMNCI and national programmes; Immunisation; Normal and high-risk newborn; Genito-urinary system; Rheumatological problems; Cardiovascular system; Diarrhoeal diseases and dehydration; Malabsorption; Liver disorders; Paediatric emergencies; Respiratory system; Anaemia and haemato-oncology; Central nervous system; Allergy and asthma; Chromosomal abnormalities; Endocrinology; Vaccine-preventable diseases and tuberculosis"),
        "Orthopaedics": T("Skeletal trauma and polytrauma; Fractures; Musculoskeletal infection; Skeletal tuberculosis; Rheumatoid arthritis and inflammatory disorders; Degenerative disorders; Metabolic bone disorders; Poliomyelitis; Cerebral palsy; Bone tumours; Peripheral nerve injuries; Congenital lesions"),
        "Dermatology": T("Acne; Vitiligo; Papulosquamous disorders; Lichen planus; Scabies; Pediculosis; Fungal infections; Viral infections; Leprosy; Sexually transmitted diseases; HIV and the skin; Dermatitis and eczema; Vesiculobullous lesions; Urticaria and angioedema; Pyoderma; Collagen vascular disease; Nutritional deficiencies and the skin; Systemic diseases and the skin"),
        "Psychiatry": T("Introduction to psychiatry; Psychoactive substance use disorders; Psychotic disorders; Depression; Bipolar disorders; Anxiety disorders; Stress-related disorders; Somatoform disorders; Personality disorders; Psychosomatic disorders; Psychosexual and gender identity disorders; Childhood and adolescent disorders; Intellectual disability; Psychiatric disorders in the elderly; Psychiatric emergencies; Therapeutics"),
        "Anaesthesia": T("Anaesthesiology as a speciality; Cardiopulmonary resuscitation; Preoperative evaluation and medication; General anaesthesia; Regional anaesthesia; Post-anaesthesia recovery; Intensive care management; Pain and its management; Fluids; Patient safety"),
        "Radiology": T("Radiological investigations and radiation safety; Chest imaging; Abdominal imaging; Musculoskeletal imaging; Neuroimaging; Obstetric and gynaecological imaging; Interventional radiology; Radiotherapy"),
    }),
]

out = {"note": "Phase, subject and topic headings follow the NMC competency-based MBBS curriculum. Draft typed from memory: verify against the official document.",
       "phases": [{"id": i, "year": y, "name": n, "subjects": [{"name": s, "topics": t} for s, t in subs.items()]} for i, y, n, subs in PHASES]}
p = Path(__file__).resolve().parent.parent / "content" / "syllabus.json"
p.write_text(json.dumps(out, indent=1, ensure_ascii=False))
print(p, sum(len(s["topics"]) for ph in out["phases"] for s in ph["subjects"]), "topics")
