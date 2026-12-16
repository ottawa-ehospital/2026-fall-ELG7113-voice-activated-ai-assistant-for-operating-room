"""Translate a spoken French or Arabic command into English, locally, before tool selection.

Engines (TRANSLATION_ENGINE; "auto" tries them in this order and uses the first that works):
  argos     Argos Translate / CTranslate2, a small offline neural translator (optional install).
  llm       The same local Ollama model that picks tools, asked to translate. No extra install.
  glossary  A built-in phrase table for the assistant's command vocabulary. Works with nothing
            installed, so French/Arabic commands still run if Ollama is down. Narrow by design:
            it understands commands, not free text.

Nothing leaves the machine. English input is never translated.
"""
import asyncio
import logging
import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Callable, Optional

from fastapi.concurrency import run_in_threadpool

import config
from services import llm_service

logger = logging.getLogger(__name__)

LANGUAGE_NAMES = {"fr": "French", "ar": "Arabic"}
_ARABIC_RE = re.compile(r"[؀-ۿ]")


@dataclass
class Translation:
    text: str
    engine: str
    ms: int


def detect_language(text: str, hint: str = "en") -> str:
    """Arabic script is unambiguous, so typed Arabic works whatever the selector says. Latin-script
    French cannot be told from English reliably, so that relies on the selected language."""
    if _ARABIC_RE.search(text):
        return "ar"
    return hint if hint in ("en", "fr", "ar") else "en"


# --- glossary engine -----------------------------------------------------------------------


def _fold(text: str, lang: str) -> list[str]:
    if lang == "ar":
        t = unicodedata.normalize("NFC", text.lower())
        t = re.sub(r"[ً-ْٰـ]", "", t)  # diacritics, tatweel
        t = re.sub(r"[أإآٱ]", "ا", t)
        t = t.replace("ى", "ي").replace("ة", "ه")
        t = re.sub(r"[^ء-ي0-9a-z\s]", " ", t)
        tokens = t.split()
        out = []
        for tok in tokens:  # strip the article "al-" so one key covers both forms
            out.append(tok[2:] if tok.startswith("ال") and len(tok) > 4 else tok)
        return out
    t = "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))
    t = re.sub(r"[^a-z0-9\s]", " ", t.replace("'", " ").replace("’", " ").replace("-", " "))
    return t.split()


def _table(spec: str) -> dict[tuple[str, ...], str]:
    out = {}
    for line in spec.strip().splitlines():
        src, _, dst = line.partition("=")
        for variant in src.split("|"):
            if variant.strip():
                out[tuple(variant.split())] = dst.strip()
    return out


FR = _table("""
montre moi|montrez moi|affiche|affichez|ouvre|ouvrez|fais voir|fait voir|donne moi|donnez moi = show
quelle est|quel est|c est quoi|quelle etait|quel etait = what is
derniere|dernier|dernieres|actuelle|actuel|recente|recent = last
precedente|precedent|d avant|avant = previous
suivante|suivant|prochaine|prochain = next
premiere|premier = first
va a|aller a|passe a|passer a|saute a|atteins = go to
numero = number
tension arterielle|pression arterielle|tension|pression = blood pressure
frequence cardiaque|rythme cardiaque|pouls|battements = heart rate
saturation en oxygene|saturation|oxygene|sat = oxygen saturation
temperature|temperature corporelle = temperature
signes vitaux|constantes vitales|constantes|parametres vitaux = vitals
tomodensitometrie|scanner|tdm|scan = ct
radiographie|radio thoracique|radio|rayons x = xray
irm = mri
echographie = ultrasound
coupes = slices
coupe = slice
image|images = image
allergique|allergies|allergie = allergies
groupe sanguin = blood type
poids = weight
age = age
medicaments|traitements|traitement = medications
antecedents = history
pret|prete|prets = ready
a quelle heure = what time
depuis combien de temps|combien de temps = how long
commence|debute|demarre|commencee|debut = start
operation|intervention|chirurgie = operation
on opere = we have been operating
equipe = team
salle = room
agrafeuse = stapler
ciseaux = scissors
camera = camera
insufflateur = insufflator
pince = forceps
bistouri electrique|electrocautere = cautery
etat = status
instruments|instrument|materiel = instruments
bras = arm
hemoglobine = hemoglobin
hematocrite = hematocrit
plaquettes = platelets
creatinine = creatinine
potassium = potassium
glycemie|glucose|sucre = glucose
inr = inr
analyses|bilan sanguin|resultats de laboratoire|biologie = labs
fais pivoter|faites pivoter|pivote|pivoter|fais tourner|tourne|tournez|rotation|tourner = rotate
a gauche|gauche = left
a droite|droite = right
vers le haut|en haut|haut = up
vers le bas|en bas|bas = down
degres|degre = degrees
zoom avant|agrandis|agrandir|zoome|zoomer|rapproche|rapprocher|plus grand = zoom in
zoom arriere|reduis|reduire|dezoome|dezoomer|eloigne|eloigner|plus petit = zoom out
reinitialise|reinitialiser|remets|remettre|reset|recentre = reset the view
axiale|axial = axial
coronale|coronal = coronal
sagittale|sagittal = sagittal
trois d|en trois dimensions|tridimensionnelle|3d = 3d
volume = 3d
de face = front view
de dos|par derriere = back view
de cote = side view
de dessus|par dessus = top view
vue|affichage = view
a|au|aux|le|la|les|l|un|une|des|de|du|d|moi|me|s|il|elle|est|que|qu|en|sur|et|svp|s il vous plait|stp = 
""")

AR = _table("""
ارني|اظهر|اعرض|افتح|عرض|اريد = show
ما هو|ما هي|ما|كم = what is
اخير|اخيره|اخر|اخره|حالي|حاليه|الان = last
سابق|ما قبل|قبل = previous
تالي|تاليه|قادمه|قادم|التالي = next
اول|اولي|الاولي = first
اذهب الي|انتقل الي|اذهب|انتقل|اقفز الي = go to
رقم = number
ضغط دم|ضغط = blood pressure
معدل ضربات قلب|ضربات قلب|نبض|نبضات = heart rate
تشبع اكسجين|اشباع اكسجين|نسبه اكسجين|اكسجين|اوكسجين = oxygen saturation
درجه حراره|حراره|درجه حرارته = temperature
علامات حيويه|مؤشرات حيويه|مؤشرات = vitals
اشعه مقطعيه|تصوير مقطعي|مقطعيه|مقطعي|سي تي = ct
اشعه سينيه|اشعه اكس|اشعه = xray
رنين مغناطيسي|رنين = mri
موجات فوق صوتيه|سونار = ultrasound
شرائح|شرايح = slices
شريحه|مقطع = slice
صوره|صور = image
حساسيه = allergies
فصيله دم|زمره دم = blood type
وزن = weight
عمر|سن = age
ادويه|ادويته = medications
تاريخ مرضي = history
متي|في اي ساعه = what time
كم مضي|منذ متي|كم من الوقت|منذ كم = how long
بدات|بدا|بدء|بدايه|ابتدات = start
عمليه|جراحه = operation
فريق = team
غرفه = room
دباسه = stapler
مقص = scissors
كاميرا = camera
جهاز نفخ|منفاخ = insufflator
ملقط = forceps
جاهز|جاهزه = ready
حاله = status
ادوات|اجهزه|معدات = instruments
هيموجلوبين = hemoglobin
هيماتوكريت = hematocrit
صفائح دمويه|صفيحات|صفائح = platelets
كرياتينين = creatinine
بوتاسيوم = potassium
جلوكوز|سكر = glucose
اي ان ار = inr
تحاليل|نتائج مخبريه|مختبر = labs
ادر|دور|تدوير|ادار|لف|استدر = rotate
يسار|يساري = left
يمين|يميني = right
اعلي|فوق|للاعلي = up
اسفل|تحت|للاسفل = down
درجه|درجات = degrees
تكبير|كبر|قرب|اقترب|تقريب = zoom in
تصغير|صغر|ابعد|ابتعد = zoom out
اعاده ضبط|اعد ضبط|اعاده تعيين|اعد تعيين|اعاده = reset the view
محوري|محوريه = axial
اكليلي|تاجي = coronal
سهمي = sagittal
ثلاثي ابعاد|ثلاثيه ابعاد|ثلاثي|حجمي|حجم = 3d
من امام|امامي|امام = front view
من خلف|خلفي|خلف = back view
جانبي|من جانب = side view
علوي|من اعلي = top view
عرض|منظر = view
من|في|هذا|هذه|ال|لي|الي = 
""")

FR_NUM = {"zero": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
          "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16,
          "vingt": 20, "vingts": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60, "cent": 100}
AR_NUM = {"صفر": 0, "واحد": 1, "واحده": 1, "احد": 1, "اثنان": 2, "اثنين": 2, "اثنا": 2, "اثني": 2, "ثلاثه": 3,
          "اربعه": 4, "خمسه": 5, "سته": 6, "سبعه": 7, "ثمانيه": 8, "تسعه": 9, "عشره": 10, "عشر": 10,
          "عشرين": 20, "عشرون": 20, "ثلاثين": 30, "اربعين": 40, "خمسين": 50, "ستين": 60}
AR_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _numbers(tokens: list[str], lang: str) -> list[str]:
    """Collapse runs of number words into digits: 'vingt deux' -> '22', 'ثلاثه وعشرين' -> '23'."""
    table = FR_NUM if lang == "fr" else AR_NUM
    out: list[str] = []
    run: list[int] = []

    def flush() -> None:
        if run:
            vals = list(run)
            if lang == "fr" and len(vals) >= 2 and vals[0] == 4 and vals[1] == 20:
                vals = [80] + vals[2:]  # quatre-vingt(s)
            out.append(str(sum(vals)))
            run.clear()

    for tok in tokens:
        if lang == "ar":
            tok = tok.translate(AR_INDIC)
            if tok.startswith("و") and tok[1:] in table:
                tok = tok[1:]
            if tok == "و" and run:
                continue
        if tok in table:
            run.append(table[tok])
        else:
            flush()
            out.append(tok)
    flush()
    return out


def glossary_translate(text: str, lang: str) -> Optional[str]:
    """Phrase-table translation of command vocabulary. None when nothing in the text was recognised."""
    if lang not in ("fr", "ar"):
        return None
    table = FR if lang == "fr" else AR
    tokens = _numbers(_fold(text, lang), lang)
    longest = max(len(k) for k in table)
    out: list[str] = []
    hits = 0
    i = 0
    while i < len(tokens):
        for n in range(min(longest, len(tokens) - i), 0, -1):
            key = tuple(tokens[i:i + n])
            if key in table:
                if table[key]:
                    out.append(table[key])
                hits += 1
                i += n
                break
        else:
            out.append(tokens[i])  # unknown word (or a digit): keep it
            i += 1
    if hits == 0:
        return None
    return re.sub(r"\s+", " ", " ".join(out)).strip()


# --- argos / llm engines ---------------------------------------------------------------------


def argos_available(lang: str) -> bool:
    try:
        from argostranslate import translate as at
    except ImportError:
        return False
    try:
        langs = {lg.code: lg for lg in at.get_installed_languages()}
        return lang in langs and "en" in langs and langs[lang].get_translation(langs["en"]) is not None
    except Exception:  # noqa: BLE001
        return False


def _argos(text: str, lang: str) -> str:
    from argostranslate import translate as at
    return at.translate(text, lang, "en").strip()


TRANSLATE_PROMPT = (
    "You translate short spoken commands from {language} into English for a surgical team's voice assistant. "
    "Medical context: operating room, patient vitals, CT/X-ray slices, labs, instruments, 3D image rotation and zoom. "
    "Speech recognition may contain errors; translate the most likely intended command. "
    "Reply with ONLY the English translation, no quotes, no notes. Keep numbers as digits."
)


async def _llm(text: str, lang: str) -> str:
    out = await llm_service.complete(TRANSLATE_PROMPT.format(language=LANGUAGE_NAMES[lang]), text, max_tokens=60)
    lines = out.strip().splitlines()
    out = lines[0].strip().strip('"“”«»\' ').strip() if lines else ""
    if not out:
        raise llm_service.LLMError("empty translation")
    return out


def status(lang: str) -> tuple[bool, str]:
    """(available, engine description). The glossary is always there, so French/Arabic always have a path."""
    engines = []
    if config.TRANSLATION_ENGINE in ("auto", "argos") and argos_available(lang):
        engines.append("argos")
    if config.TRANSLATION_ENGINE in ("auto", "llm") and config.INTENT_MODE != "rules":
        engines.append("llm")
    engines.append("glossary")
    return True, "+".join(engines)


async def translate_to_english(text: str, lang: str) -> Optional[Translation]:
    """English text for `text`, or None if no engine could translate it (the caller then uses the
    original text). Never raises."""
    if lang not in LANGUAGE_NAMES:
        return None
    started = time.perf_counter()
    chosen = config.TRANSLATION_ENGINE
    order: list[tuple[str, Callable]] = []
    if chosen in ("auto", "argos") and argos_available(lang):
        order.append(("argos", lambda: run_in_threadpool(_argos, text, lang)))
    if chosen in ("auto", "llm", "argos") and config.INTENT_MODE != "rules":
        order.append(("llm", lambda: _llm(text, lang)))

    async def glossary():
        return glossary_translate(text, lang)

    order.append(("glossary", glossary))
    for name, run in order:
        try:
            result = await asyncio.wait_for(run(), timeout=config.TRANSLATION_TIMEOUT_S)
        except (asyncio.TimeoutError, llm_service.LLMError) as exc:
            logger.warning("translation engine %s failed: %s", name, exc)
            continue
        except Exception as exc:  # noqa: BLE001 - an engine bug must not break the command
            logger.warning("translation engine %s crashed: %s", name, exc)
            continue
        if result:
            return Translation(result, name, int((time.perf_counter() - started) * 1000))
    return None
