"""One teaching diagram for each system of the human body (see build_diagram_templates.py)."""
import math

from _geom import bone, body_details, ell, mirror, part, poly, rrect, smooth, spiral, tube, tube_open, wavy


def D(id_, title, system, keywords, vb, parts, details=()):
    return {"id": id_, "title": title, "system": system, "keywords": keywords, "viewBox": vb, "parts": parts, "details": list(details)}


# ------------------------------------------------------------------------------------------------------------------ digestive
def digestive():
    P = []
    P.append(part("Oesophagus", tube([(150, 14), (152, 90), (172, 136)], 14), 150, 40, "muscular tube from pharynx to stomach"))
    P.append(part("Liver", smooth([(52, 150), (120, 140), (176, 158), (170, 196), (118, 214), (70, 206), (48, 180)], True), 90, 178, "largest gland, makes bile"))
    P.append(part("Gallbladder", ell(140, 232, 10, 16), 140, 232, "stores and concentrates bile"))
    P.append(part("Stomach", smooth([(178, 128), (210, 134), (250, 172), (254, 214), (226, 246), (192, 238), (186, 208), (180, 172)], True), 226, 192, "mixes food with acid and pepsin"))
    P.append(part("Pancreas", tube([(196, 262), (232, 262), (268, 250), (296, 238)], 16), 280, 244, "exocrine enzymes and endocrine insulin"))
    P.append(part("Duodenum", tube([(184, 244), (166, 266), (174, 288), (200, 296)], 12), 168, 268, "C-shaped first part of the small bowel"))
    P.append(part("Small intestine (jejunum and ileum)", tube([(206, 306), (254, 308), (266, 330), (200, 338), (186, 356), (256, 362), (266, 384), (204, 390), (196, 408), (246, 412)], 14), 232, 360, "digestion and absorption"))
    P.append(part("Large intestine (colon)", tube([(122, 432), (98, 400), (94, 336), (98, 292), (132, 276), (200, 270), (270, 272), (304, 284), (308, 344), (302, 404), (270, 440), (232, 452), (204, 440)], 22), 306, 340, "absorbs water, forms faeces"))
    P.append(part("Caecum and appendix", ell(122, 444, 16, 14) + " " + tube([(122, 456), (116, 484)], 6), 118, 466, "appendix hangs from the caecum"))
    P.append(part("Rectum and anal canal", tube([(204, 440), (200, 478), (204, 512)], 16), 204, 490, "stores faeces, ends at the anus"))
    return D("digestive", "Digestive system: organs of the gut and its glands", "Digestive", ["digestive system", "gastrointestinal", "gastro-intestinal", "alimentary", "git ", "gut", "stomach", "intestine", "colon", "liver and gallbladder", "pancreas", "oesophagus", "esophagus", "bowel"], [0, 0, 400, 530], P)


# ------------------------------------------------------------------------------------------------------------------ urinary
def urinary():
    c = 180
    kid = [(112, 120), (142, 104), (152, 140), (148, 182), (130, 212), (108, 204), (96, 160)]
    P = [part("Aorta", tube([(168, 30), (168, 190), (168, 300)], 14), 168, 56, "gives off the renal arteries"),
         part("Inferior vena cava", tube([(194, 30), (194, 190), (194, 300)], 16), 194, 80, "receives the renal veins"),
         part("Adrenal gland", smooth([(116, 100), (136, 86), (146, 104), (126, 112)], True) + " " + smooth(mirror([(116, 100), (136, 86), (146, 104), (126, 112)], c), True), 126, 92, "sits on top of each kidney"),
         part("Kidney", smooth(kid, True) + " " + smooth(mirror(kid, c), True), 104, 170, "filters blood and makes urine"),
         part("Renal artery and vein", tube([(168, 150), (152, 148)], 8) + " " + tube([(194, 162), (212, 160)], 10), 160, 150, "short, straight to the aorta and IVC"),
         part("Ureter", tube([(140, 176), (144, 262), (152, 340), (168, 384)], 7) + " " + tube([(220, 176), (216, 262), (208, 340), (192, 384)], 7), 142, 280, "muscular tube; peristalsis carries urine down"),
         part("Urinary bladder", smooth([(146, 384), (180, 372), (214, 384), (228, 414), (180, 446), (132, 414)], True), 150, 412, "stores urine, detrusor muscle"),
         part("Urethra", tube([(180, 444), (180, 490)], 9), 180, 470, "short in females, long in males")]
    return D("urinary", "Urinary system: kidneys, ureters, bladder and urethra", "Urinary", ["urinary system", "renal system", "kidney", "kidneys", "ureter", "urinary bladder", "bladder", "urethra", "genitourinary", "renal anatomy"], [0, 0, 360, 500], P)


# ------------------------------------------------------------------------------------------------------------------ reproductive
def female():
    c = 200
    tube_l = [(168, 152), (132, 134), (98, 150), (72, 172)]
    P = [part("Uterus", smooth([(200, 126), (238, 138), (252, 190), (242, 240), (216, 270), (184, 270), (158, 240), (148, 190), (162, 138)], True), 200, 160, "fundus, body and isthmus; thick myometrium"),
         part("Endometrial cavity", smooth([(200, 170), (222, 190), (212, 236), (200, 250), (188, 236), (178, 190)], True), 200, 212, "lined by the endometrium"),
         part("Fallopian tube", tube(tube_l, 10) + " " + tube(mirror(tube_l, c), 10), 118, 140, "fertilisation usually occurs in the ampulla"),
         part("Fimbriae", poly([(72, 172), (56, 184)]) + " " + poly([(72, 172), (54, 168)]) + " " + poly([(72, 172), (60, 156)]) + " " + poly(mirror([(72, 172), (56, 184)], c)) + " " + poly(mirror([(72, 172), (54, 168)], c)) + " " + poly(mirror([(72, 172), (60, 156)], c)), 56, 170, "finger-like ends sweep up the egg"),
         part("Ovary", ell(74, 212, 24, 15) + " " + ell(326, 212, 24, 15), 60, 218, "makes eggs, oestrogen and progesterone"),
         part("Cervix", rrect(184, 270, 32, 34, 8), 184, 288, "neck of the uterus"),
         part("Vagina", tube([(200, 304), (200, 426)], 44), 200, 380, "muscular canal to the outside")]
    return D("female-reproductive", "Female reproductive system", "Reproductive", ["female reproductive", "uterus", "ovary", "ovaries", "fallopian tube", "oviduct", "cervix", "vagina", "female genital", "gynaecological anatomy", "gynecological anatomy"], [20, 100, 360, 350], P)


def male():
    P = [part("Urinary bladder", ell(210, 100, 52, 40), 168, 78, "stores urine"),
         part("Seminal vesicle", smooth([(150, 124), (172, 116), (184, 130), (162, 146)], True) + " " + smooth([(270, 124), (248, 116), (236, 130), (258, 146)], True), 160, 130, "adds fructose-rich fluid to semen"),
         part("Prostate gland", ell(210, 172, 30, 24), 240, 168, "surrounds the urethra, adds alkaline fluid"),
         part("Vas deferens", tube([(150, 336), (138, 270), (146, 196), (178, 140)], 6), 138, 262, "carries sperm from the epididymis"),
         part("Urethra", tube([(210, 136), (210, 200), (210, 270), (212, 360), (214, 452)], 10), 214, 330, "carries urine and semen"),
         part("Penis", smooth([(186, 262), (240, 262), (244, 420), (226, 462), (200, 462), (182, 420)], True), 246, 360, "shaft and glans; erectile tissue"),
         part("Testis", ell(138, 376, 30, 22) + " " + ell(282, 376, 30, 22), 122, 392, "makes sperm and testosterone"),
         part("Epididymis", tube([(122, 352), (112, 378), (128, 398)], 8) + " " + tube([(298, 352), (308, 378), (292, 398)], 8), 108, 378, "sperm mature and are stored here"),
         part("Scrotum", smooth([(96, 330), (210, 320), (324, 330), (332, 400), (210, 430), (88, 400)], True), 330, 414, "keeps the testes below body temperature")]
    return D("male-reproductive", "Male reproductive system", "Reproductive", ["male reproductive", "testis", "testes", "prostate", "seminal vesicle", "vas deferens", "epididymis", "penis", "scrotum", "male genital"], [60, 30, 300, 460], P)


# ------------------------------------------------------------------------------------------------------------------ endocrine, lymphatic: organs placed on the body
def endocrine():
    c = 150
    thy = ell(139, 104, 9, 14) + " " + ell(161, 104, 9, 14) + " M139 108 Q150 112 161 108 L161 114 Q150 118 139 114 Z"
    P = [part("Hypothalamus", ell(150, 38, 12, 7), 150, 38, "controls the pituitary"),
         part("Pituitary gland", ell(150, 54, 10, 8), 150, 56, "the master gland: ACTH, TSH, FSH, LH, GH, prolactin, ADH, oxytocin"),
         part("Pineal gland", ell(166, 44, 5, 5), 168, 44, "melatonin"),
         part("Thyroid gland", thy, 150, 104, "thyroxine and calcitonin"),
         part("Parathyroid glands", ell(133, 98, 3, 4) + " " + ell(133, 110, 3, 4) + " " + ell(167, 98, 3, 4) + " " + ell(167, 110, 3, 4), 130, 116, "parathyroid hormone raises calcium"),
         part("Thymus", ell(140, 138, 12, 18) + " " + ell(160, 138, 12, 18), 150, 152, "T-cell maturation, large in children"),
         part("Adrenal glands", smooth([(116, 204), (130, 192), (140, 206), (124, 214)], True) + " " + smooth([(184, 204), (170, 192), (160, 206), (176, 214)], True), 116, 206, "cortex: cortisol, aldosterone; medulla: adrenaline"),
         part("Pancreas (islets)", tube([(124, 224), (150, 228), (178, 222)], 12), 150, 238, "insulin and glucagon"),
         part("Ovaries (female)", ell(126, 296, 10, 7) + " " + ell(174, 296, 10, 7), 120, 300, "oestrogen and progesterone"),
         part("Testes (male)", ell(138, 380, 11, 14) + " " + ell(162, 380, 11, 14), 150, 396, "testosterone")]
    return D("endocrine", "Endocrine system: glands and where they lie", "Endocrine", ["endocrine system", "endocrine glands", "hormone glands", "pituitary", "adrenal", "parathyroid", "pineal", "endocrinology basics", "ductless glands"], [0, 0, 300, 650], P, body_details(c))


def lymphatic():
    c = 150
    P = [part("Tonsils and adenoids", ell(138, 82, 6, 8) + " " + ell(162, 82, 6, 8), 150, 82, "guard the throat"),
         part("Cervical lymph nodes", ell(124, 98, 6, 9) + " " + ell(176, 98, 6, 9) + " " + ell(120, 114, 5, 7) + " " + ell(180, 114, 5, 7), 112, 102, "drain the head and neck"),
         part("Thymus", ell(150, 138, 14, 18), 150, 134, "T-cell maturation"),
         part("Axillary lymph nodes", ell(90, 150, 12, 12) + " " + ell(210, 150, 12, 12), 82, 152, "drain the arm and breast"),
         part("Thoracic duct", tube([(150, 250), (152, 190), (156, 140), (164, 108)], 6), 154, 200, "drains most of the body into the left subclavian vein"),
         part("Right lymphatic duct", tube([(138, 118), (132, 108)], 5), 128, 118, "drains the right arm, head and chest"),
         part("Spleen", ell(196, 214, 14, 24), 200, 214, "filters blood, white pulp is lymphoid"),
         part("Cisterna chyli", ell(150, 252, 7, 11), 150, 252, "origin of the thoracic duct"),
         part("Mesenteric lymph nodes", ell(140, 290, 5, 5) + " " + ell(152, 284, 5, 5) + " " + ell(164, 292, 5, 5) + " " + ell(150, 300, 5, 5), 138, 296, "drain the gut, carry chyle"),
         part("Inguinal lymph nodes", ell(122, 348, 7, 7) + " " + ell(178, 348, 7, 7), 112, 352, "drain the leg and genitals"),
         part("Popliteal lymph nodes", ell(134, 520, 5, 6) + " " + ell(166, 520, 5, 6), 124, 522, "behind the knee")]
    return D("lymphatic", "Lymphatic system: nodes, ducts and organs", "Lymphatic", ["lymphatic system", "lymph node", "lymph nodes", "lymphatics", "thoracic duct", "spleen", "immune organs", "lymphoid"], [0, 0, 300, 650], P, body_details(c))


# ------------------------------------------------------------------------------------------------------------------ nervous
def brain():
    P = [part("Frontal lobe", smooth([(80, 200), (70, 140), (100, 80), (170, 44), (216, 40), (226, 118), (206, 160), (192, 224), (120, 220)], True), 110, 140, "movement, planning, speech (Broca)"),
         part("Parietal lobe", smooth([(216, 40), (262, 38), (340, 62), (354, 100), (300, 150), (250, 168), (226, 118)], True), 280, 90, "sensation, spatial awareness"),
         part("Occipital lobe", smooth([(340, 62), (390, 110), (400, 170), (380, 210), (330, 222), (322, 180), (300, 150), (354, 100)], True), 372, 150, "vision"),
         part("Temporal lobe", smooth([(192, 224), (206, 160), (250, 168), (300, 150), (322, 180), (330, 222), (250, 232)], True), 250, 200, "hearing, memory, language (Wernicke)"),
         part("Cerebellum", ell(350, 262, 54, 34) + " M310 258 Q350 270 390 258 M312 272 Q350 284 388 272", 350, 262, "balance and coordination"),
         part("Brainstem", tube([(246, 232), (258, 292), (266, 352)], 34), 258, 300, "midbrain, pons and medulla"),
         part("Spinal cord", tube([(266, 352), (268, 420)], 20), 268, 395, "continues down from the medulla"),
         part("Central sulcus", "M244 44 Q236 100 252 160", 244, 90, "separates frontal and parietal lobes"),
         part("Lateral sulcus", "M180 214 Q250 190 316 166", 190, 214, "separates the temporal lobe below")]
    return D("brain", "Brain (side view) and spinal cord", "Nervous", ["brain", "cerebrum", "cerebral cortex", "lobes of the brain", "cerebellum", "brainstem", "nervous system", "central nervous system", "cns", "frontal lobe", "neuroanatomy"], [40, 20, 400, 420], P)


def spinal():
    leftg = [(200, 178), (176, 154), (142, 130), (116, 140), (124, 166), (150, 190), (152, 208), (128, 232), (104, 268), (124, 292), (166, 262), (200, 244)]
    grey = smooth(leftg + mirror(leftg, 200)[::-1], True)
    P = [part("Meninges (dura, arachnoid, pia)", ell(200, 200, 172, 142), 40, 200, "three layers round the cord"),
         part("White matter (ascending and descending tracts)", ell(200, 200, 150, 122), 70, 150, "dorsal columns, spinothalamic and corticospinal tracts"),
         part("Grey matter", grey, 200, 250, "nerve cell bodies: butterfly shaped"),
         part("Central canal", ell(200, 202, 6, 6), 200, 202, "contains CSF"),
         part("Dorsal (posterior) horn", "", 128, 140, "sensory: receives dorsal root fibres"),
         part("Ventral (anterior) horn", "", 120, 272, "motor: alpha motor neurons"),
         part("Dorsal root ganglion", ell(66, 96, 20, 14), 66, 96, "cell bodies of sensory neurons"),
         part("Dorsal root", tube([(112, 130), (96, 108), (74, 100)], 8), 100, 118, "sensory fibres enter here"),
         part("Ventral root", tube([(116, 286), (92, 312), (62, 330)], 8), 80, 322, "motor fibres leave here")]
    return D("spinal-cord", "Spinal cord: cross-section", "Nervous", ["spinal cord", "cross section of the spinal cord", "grey matter", "dorsal horn", "ventral horn", "spinal tracts", "dorsal root ganglion", "reflex arc"], [20, 40, 360, 330], P)


# ------------------------------------------------------------------------------------------------------------------ special senses
def eye():
    P = [part("Sclera", ell(262, 170, 120, 116), 262, 56, "tough white outer coat"),
         part("Choroid", "M196 92 A112 108 0 0 1 196 248", 268, 64, "vascular layer, nourishes the retina"),
         part("Retina", "M200 100 A104 100 0 0 1 200 240", 330, 96, "photoreceptors: rods and cones"),
         part("Cornea", "M158 120 Q112 172 158 224", 130, 172, "transparent, most of the refraction"),
         part("Iris", "M172 126 L180 152 M172 214 L180 188", 172, 130, "controls the pupil size"),
         part("Pupil", "", 178, 170, "the opening in the iris"),
         part("Lens", ell(194, 170, 10, 28), 194, 170, "adjusts focus by accommodation"),
         part("Ciliary body", "M184 100 L196 124 L172 122 Z M184 240 L196 216 L172 218 Z", 186, 100, "makes aqueous humour, holds the lens"),
         part("Anterior chamber (aqueous humour)", "", 160, 170, "between cornea and iris"),
         part("Vitreous humour", "", 270, 170, "jelly that fills the globe"),
         part("Fovea (macula)", ell(378, 168, 6, 12), 378, 168, "sharpest vision: only cones"),
         part("Optic disc (blind spot)", ell(374, 206, 5, 12), 374, 208, "no photoreceptors"),
         part("Optic nerve", tube([(378, 206), (410, 212), (444, 220)], 22), 430, 216, "cranial nerve II")]
    return D("eye", "Eye: horizontal section", "Special senses", ["eye", "eyeball", "retina", "cornea", "lens of the eye", "ophthalmic anatomy", "optic nerve", "iris", "vision pathway", "special senses"], [100, 30, 360, 290], P)


def ear():
    P = [part("Pinna (auricle)", smooth([(96, 150), (70, 170), (66, 214), (92, 250), (112, 232), (100, 200), (112, 176)]), 70, 200, "collects sound"),
         part("External auditory canal", tube([(112, 200), (180, 196)], 24), 140, 190, "about 2.5 cm long"),
         part("Tympanic membrane", "M180 178 Q190 196 182 216", 182, 178, "the eardrum"),
         part("Malleus", tube([(192, 174), (206, 170), (214, 188)], 6), 200, 166, "attached to the eardrum"),
         part("Incus", tube([(214, 188), (228, 196), (222, 212)], 6), 232, 192, "the middle ossicle"),
         part("Stapes", tube([(224, 206), (244, 204)], 7), 238, 214, "smallest bone, sits in the oval window"),
         part("Vestibule", ell(262, 176, 16, 14), 270, 164, "utricle and saccule: linear acceleration"),
         part("Semicircular canals", ell(280, 112, 28, 16) + " " + ell(300, 130, 16, 30) + " " + ell(264, 134, 12, 26), 280, 96, "rotation in three planes"),
         part("Cochlea", tube(spiral(310, 240, 36, 6, 2.5), 12), 310, 240, "organ of hearing: organ of Corti"),
         part("Vestibulocochlear nerve", tube([(344, 214), (398, 196), (446, 180)], 9), 410, 190, "cranial nerve VIII"),
         part("Eustachian (auditory) tube", tube([(216, 232), (262, 290), (300, 336)], 10), 250, 296, "equalises pressure, opens into the nasopharynx")]
    return D("ear", "Ear: external, middle and inner", "Special senses", ["ear", "inner ear", "middle ear", "cochlea", "ossicles", "tympanic membrane", "semicircular canals", "hearing", "auditory pathway", "ent anatomy"], [40, 60, 440, 300], P)


# ------------------------------------------------------------------------------------------------------------------ skin
def skin():
    epi = smooth([(20, 70), (100, 58), (180, 72), (260, 56), (340, 70), (440, 60)]) + " L440 100 L20 100 Z"
    P = [part("Epidermis", epi, 30, 82, "keratinised stratified squamous epithelium"),
         part("Dermis", "M20 100 L440 100 L440 240 L20 240 Z", 30, 170, "collagen, elastin, vessels, nerves, glands"),
         part("Hypodermis (subcutaneous fat)", "M20 240 L440 240 L440 380 L20 380 Z", 30, 310, "adipose tissue, insulation"),
         part("Hair shaft", tube([(128, 20), (130, 62)], 6), 130, 30, "dead keratin"),
         part("Hair follicle", tube([(130, 62), (134, 150), (130, 240)], 14) + " " + ell(130, 252, 16, 14), 134, 160, "bulb with the papilla at its base"),
         part("Sebaceous gland", ell(166, 140, 16, 10), 170, 140, "sebum, holocrine"),
         part("Arrector pili muscle", tube([(150, 124), (192, 88)], 5), 190, 92, "goose bumps"),
         part("Sweat gland", ell(330, 232, 18, 16) + " " + tube(wavy(330, 216, 322, 62, 6, 4), 5), 330, 232, "eccrine, coiled in the deep dermis"),
         part("Meissner corpuscle", ell(256, 122, 6, 11), 260, 122, "light touch, dermal papillae"),
         part("Blood vessels", tube([(40, 292), (220, 304), (420, 294)], 14), 60, 292, "arteries and veins in the hypodermis"),
         part("Pacinian corpuscle", ell(388, 316, 16, 24) + " " + ell(388, 316, 9, 15), 388, 316, "deep pressure and vibration")]
    return D("skin", "Skin: layers and structures", "Integumentary", ["skin", "dermis", "epidermis", "hair follicle", "integumentary system", "sweat gland", "sebaceous gland", "layers of the skin", "dermatology basics"], [0, 10, 460, 400], P)


# ------------------------------------------------------------------------------------------------------------------ musculoskeletal
def skeleton():
    c = 180
    ribs = " ".join(f"M{c - 8} {y} Q{c - 52} {y + 6} {c - 58} {y + 36}" for y in (118, 136, 154, 172, 190)) + " " + " ".join(f"M{c + 8} {y} Q{c + 52} {y + 6} {c + 58} {y + 36}" for y in (118, 136, 154, 172, 190))
    verts = tube([(c, 96), (c, 330)], 14) + " " + " ".join(f"M{c - 9} {y} L{c + 9} {y}" for y in range(104, 330, 14))
    cl = [(c - 8, 108), (c - 56, 104), (c - 82, 112)]
    P = [part("Skull", ell(c, 50, 34, 42) + " M" + f"{c - 22} 80 Q{c} 100 {c + 22} 80", c, 40, "cranium and facial bones"),
         part("Vertebral column", verts, c, 250, "7 cervical, 12 thoracic, 5 lumbar, sacrum, coccyx"),
         part("Rib cage", ribs, c - 56, 150, "12 pairs of ribs"),
         part("Sternum", rrect(c - 9, 118, 18, 84, 7), c, 160, "manubrium, body and xiphoid"),
         part("Clavicle", tube(cl, 8) + " " + tube(mirror(cl, c), 8), c - 70, 108, "collar bone"),
         part("Scapula", smooth([(c - 92, 120), (c - 66, 118), (c - 70, 180), (c - 88, 150)], True) + " " + smooth(mirror([(c - 92, 120), (c - 66, 118), (c - 70, 180), (c - 88, 150)], c), True), c - 92, 140, "shoulder blade"),
         part("Humerus", bone((c - 96, 122), (c - 116, 230), 11, 9) + " " + bone((c + 96, 122), (c + 116, 230), 11, 9), c - 108, 180, "arm bone"),
         part("Radius and ulna", bone((c - 118, 238), (c - 138, 336), 6, 5) + " " + bone((c - 112, 238), (c - 128, 336), 6, 5) + " " + bone((c + 118, 238), (c + 138, 336), 6, 5) + " " + bone((c + 112, 238), (c + 128, 336), 6, 5), c - 130, 290, "forearm bones"),
         part("Hand bones", ell(c - 136, 360, 14, 22) + " " + ell(c + 136, 360, 14, 22), c - 138, 362, "carpals, metacarpals, phalanges"),
         part("Pelvis", smooth([(c - 62, 322), (c, 342), (c + 62, 322), (c + 72, 376), (c + 34, 412), (c, 388), (c - 34, 412), (c - 72, 376)], True), c - 66, 360, "two hip bones, sacrum and coccyx"),
         part("Femur", bone((c - 34, 408), (c - 44, 540), 14, 11) + " " + bone((c + 34, 408), (c + 44, 540), 14, 11), c - 40, 470, "the longest, strongest bone"),
         part("Patella", ell(c - 44, 552, 9, 11) + " " + ell(c + 44, 552, 9, 11), c - 54, 552, "largest sesamoid bone"),
         part("Tibia and fibula", bone((c - 44, 566), (c - 46, 662), 10, 8) + " " + bone((c - 62, 570), (c - 60, 658), 5, 5) + " " + bone((c + 44, 566), (c + 46, 662), 10, 8) + " " + bone((c + 62, 570), (c + 60, 658), 5, 5), c - 50, 616, "shin bone and the thin lateral bone"),
         part("Foot bones", ell(c - 46, 686, 22, 9) + " " + ell(c + 46, 686, 22, 9), c - 52, 688, "tarsals, metatarsals, phalanges")]
    return D("skeleton", "Skeleton: the main bones", "Musculoskeletal", ["skeleton", "skeletal system", "bones of the body", "axial skeleton", "appendicular skeleton", "bones", "osteology", "bone anatomy", "musculoskeletal system"], [0, 0, 360, 710], P)


def muscles():
    c = 150
    P = [part("Sternocleidomastoid", smooth([(c - 30, 92), (c - 18, 90), (c - 6, 112), (c - 20, 116)], True) + " " + smooth([(c + 30, 92), (c + 18, 90), (c + 6, 112), (c + 20, 116)], True), c - 24, 100, "rotates and flexes the neck"),
         part("Trapezius", smooth([(c - 44, 100), (c - 12, 96), (c - 62, 124)], True) + " " + smooth([(c + 44, 100), (c + 12, 96), (c + 62, 124)], True), c - 54, 108, "elevates the scapula"),
         part("Deltoid", ell(c - 82, 128, 17, 22) + " " + ell(c + 82, 128, 17, 22), c - 84, 124, "abducts the arm"),
         part("Pectoralis major", smooth([(c - 6, 124), (c - 62, 128), (c - 64, 164), (c - 8, 176)], True) + " " + smooth([(c + 6, 124), (c + 62, 128), (c + 64, 164), (c + 8, 176)], True), c - 40, 148, "adducts and medially rotates the arm"),
         part("Biceps brachii", ell(c - 96, 188, 12, 34) + " " + ell(c + 96, 188, 12, 34), c - 100, 190, "flexes the elbow, supinates"),
         part("Forearm flexors", smooth([(c - 100, 232), (c - 116, 240), (c - 112, 316), (c - 104, 300)], True) + " " + smooth([(c + 100, 232), (c + 116, 240), (c + 112, 316), (c + 104, 300)], True), c - 112, 276, "flex the wrist and fingers"),
         part("Rectus abdominis", " ".join(rrect(c - 18 + dx, 186 + r * 30, 16, 26, 5) for r in range(4) for dx in (0, 20)), c, 230, "flexes the trunk, six-pack"),
         part("External oblique", smooth([(c - 22, 190), (c - 66, 200), (c - 62, 280), (c - 24, 270)], True) + " " + smooth([(c + 22, 190), (c + 66, 200), (c + 62, 280), (c + 24, 270)], True), c - 52, 244, "rotates and flexes the trunk"),
         part("Quadriceps femoris", smooth([(c - 40, 360), (c - 6, 364), (c - 8, 480), (c - 30, 482), (c - 44, 430)], True) + " " + smooth([(c + 40, 360), (c + 6, 364), (c + 8, 480), (c + 30, 482), (c + 44, 430)], True), c - 26, 420, "four heads, extends the knee"),
         part("Tibialis anterior", ell(c - 28, 560, 8, 40) + " " + ell(c + 28, 560, 8, 40), c - 30, 558, "dorsiflexes the foot"),
         part("Gastrocnemius", ell(c - 36, 536, 9, 30) + " " + ell(c + 36, 536, 9, 30), c - 40, 520, "plantar-flexes the foot (seen from the side)")]
    return D("muscular", "Muscular system: the main superficial muscles (front)", "Musculoskeletal", ["muscular system", "muscles of the body", "superficial muscles", "muscle groups", "myology", "main muscles"], [0, 0, 300, 650], P, body_details(c))


# ------------------------------------------------------------------------------------------------------------------ circulation overview
def circulation():
    P = [part("Heart", smooth([(200, 220), (228, 196), (262, 214), (258, 250), (200, 300), (142, 250), (138, 214), (172, 196)], True), 200, 246, "pumps both circuits"),
         part("Aorta", tube([(214, 214), (214, 160), (240, 120), (280, 140), (284, 330), (284, 520)], 14), 284, 300, "oxygenated blood to the body"),
         part("Superior vena cava", tube([(184, 40), (184, 130), (190, 212)], 12), 160, 120, "deoxygenated blood from the head and arms"),
         part("Inferior vena cava", tube([(150, 520), (150, 330), (188, 292)], 14), 130, 420, "deoxygenated blood from the trunk and legs"),
         part("Pulmonary artery", tube([(190, 214), (150, 176), (96, 150)], 10) + " " + tube([(210, 214), (252, 176), (306, 150)], 10), 150, 176, "the only artery that carries deoxygenated blood"),
         part("Lungs (capillary beds)", ell(70, 140, 38, 62) + " " + ell(332, 140, 38, 62), 70, 120, "gas exchange"),
         part("Pulmonary veins", tube([(84, 196), (150, 232), (176, 246)], 10) + " " + tube([(318, 196), (252, 232), (224, 246)], 10), 130, 236, "the only veins that carry oxygenated blood"),
         part("Head and arms", ell(200, 18, 34, 14), 232, 18, "systemic capillaries"),
         part("Abdominal organs and liver", ell(200, 420, 56, 36), 200, 420, "portal circulation through the liver"),
         part("Kidneys", ell(100, 380, 18, 26) + " " + ell(300, 380, 18, 26), 100, 380, "receive about 20% of cardiac output"),
         part("Legs", ell(200, 540, 70, 18), 200, 540, "systemic capillaries")]
    return D("circulation", "Circulation: systemic and pulmonary circuits", "Cardiovascular", ["circulation", "systemic circulation", "pulmonary circulation", "circulatory system", "cardiovascular system", "blood flow", "blood vessels", "great vessels", "portal circulation"], [20, 0, 340, 560], P)


# ------------------------------------------------------------------------------------------------------------------ cell
def cell():
    P = [part("Plasma membrane", ell(230, 200, 200, 160) + " " + ell(230, 200, 193, 153), 60, 140, "phospholipid bilayer with proteins and cholesterol"),
         part("Nucleus", ell(230, 190, 66, 58) + " " + ell(230, 190, 60, 52), 230, 140, "DNA, bounded by a double membrane with pores"),
         part("Nucleolus", ell(238, 196, 20, 17), 244, 200, "makes ribosomal RNA"),
         part("Rough endoplasmic reticulum", smooth(wavy(150, 130, 150, 270, 8, 3)) + " " + smooth(wavy(166, 120, 166, 280, 8, 3)) + " " + smooth(wavy(182, 112, 182, 288, 8, 3)), 152, 270, "ribosomes on it make secreted proteins"),
         part("Smooth endoplasmic reticulum", tube_open(wavy(320, 260, 380, 300, 10, 2), 12), 360, 300, "lipids, steroids, detoxification, calcium store"),
         part("Golgi apparatus", " ".join(f"M{300 + i * 8} {110 + i * 4} Q{350 + i * 8} {96 + i * 4} {390 + i * 8} {116 + i * 4}" for i in range(4)), 350, 100, "modifies and packages proteins"),
         part("Mitochondrion", ell(136, 330, 36, 20) + " M112 330 Q124 318 136 330 T160 330", 136, 330, "makes ATP: double membrane, cristae"),
         part("Lysosome", ell(330, 150, 11, 11) + " " + ell(352, 168, 9, 9), 334, 150, "digestive enzymes"),
         part("Ribosomes", " ".join(ell(x, y, 3.5, 3.5, 10) for x, y in ((290, 240), (300, 254), (284, 262), (310, 236), (296, 276))), 290, 250, "make proteins"),
         part("Centrosome (centrioles)", rrect(268, 316, 28, 9, 3) + " " + rrect(286, 308, 9, 28, 3), 282, 322, "organises the spindle in mitosis"),
         part("Cytoplasm (cytosol)", "", 240, 270, "the gel in which organelles sit"),
         part("Vesicle", ell(210, 330, 12, 12), 212, 334, "carries material between organelles")]
    return D("cell", "Animal cell: organelles", "Cell biology", ["cell", "animal cell", "organelle", "organelles", "cell biology", "mitochondria", "golgi", "endoplasmic reticulum", "nucleus", "plasma membrane", "cell structure"], [20, 20, 420, 360], P)


SYSTEMS = [digestive, urinary, female, male, endocrine, lymphatic, brain, spinal, eye, ear, skin, skeleton, muscles, circulation, cell]
