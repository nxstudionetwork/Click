"""
Buddy's language layer. Customers write the way they talk: English, Telugu, Hindi, either in their own script or
romanised ("Chennai ki 3 days trip plan cheyyi", "naku airport ki cab kavali", "mujhe kal ke liye cab chahiye"),
often mixed with English. Buddy's understanding (rules, intent model, trip planner) works on English intent text, so
this module:

  detect(text)      → "te" | "hi" | "en" (+ whether it was native script), from script and common function words
  normalise(text)   → English intent text: phrase and word maps, number words, and postpositions turned into
                      prepositions ("Chennai lo" → "in chennai", "airport ki" → "to airport", "kavali" → "i need …")
  t(key, lang, **)  → Buddy's own conversational phrases in the customer's language (English, Telugu, Hindi — in the
                      script they wrote in)

No external service and no model: deterministic tables, so it is fast, testable and never sends text anywhere.
Names, prices and other facts in replies come from Click data and stay as they are.
"""

from __future__ import annotations

import re

TELUGU_SCRIPT = re.compile(r"[ఀ-౿]")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")

# Romanised function words that are distinctive enough to identify the language (not English words).
TE_MARKERS = {"cheyyi", "cheyyandi", "cheyandi", "chey", "kavali", "kaavali", "kavaali", "undali", "undaali", "naku", "naaku", "maaku", "manchi",
              "chala", "chaala", "rojulu", "rojula", "roju", "iddaru", "mugguru", "naluguru", "enti", "ekkada", "ela", "vellali", "vellaali",
              "chupinchu", "choopinchu", "chupi", "pampu", "teesuko", "ivvu", "takkuva", "ekkuva", "tinadaniki", "tindi", "bhojanam", "repu",
              "ellundi", "ippudu", "eeroju", "ninna", "lo", "ga", "kosam", "andi", "nenu", "memu", "mana", "kani", "inka", "tagginchu", "marchu",
              "vaddu", "sare", "avunu", "kaadu", "ledu", "unda", "undi", "ki", "ku", "rendu", "moodu", "naalugu", "aidu"}
HI_MARKERS = {"chahiye", "chaahiye", "karo", "kardo", "mujhe", "humein", "hume", "hamein", "mera", "meri", "mere", "hamara", "kahan", "kaha",
              "kitna", "kitne", "kab", "sasta", "saste", "accha", "acha", "achha", "badhiya", "bhai", "wala", "wali", "ghumna", "ghoomna",
              "jaana", "jana", "jaane", "khana", "kal", "parso", "aaj", "abhi", "log", "logon", "din", "raat", "mein", "ke", "liye", "ko", "se",
              "teen", "chaar", "paanch", "dikhao", "batao", "bhejo", "hatao", "badlo", "nahi", "haan", "thoda", "zyada", "kam", "sab", "chalo"}
_TE_STRONG = {"cheyyi", "cheyandi", "kavali", "kaavali", "undali", "naku", "naaku", "manchi", "rojulu", "iddaru", "mugguru", "lo", "ga", "vellali",
              "chupinchu", "choopinchu", "takkuva", "repu", "ellundi", "tagginchu", "marchu", "vaddu", "kosam"}
_HI_STRONG = {"chahiye", "karo", "kardo", "mujhe", "humein", "hume", "kahan", "sasta", "ghumna", "jaana", "liye", "mein", "dikhao", "batao",
              "hatao", "badlo", "logon", "kal", "din"}


def detect(text: str) -> tuple[str, bool]:
    """(language, native_script). English unless the script or at least one strong / two weak markers say otherwise."""
    if TELUGU_SCRIPT.search(text):
        return "te", True
    if DEVANAGARI.search(text):
        return "hi", True
    words = re.findall(r"[a-z]+", text.lower())
    te = sum(2 if w in _TE_STRONG else 1 for w in words if w in TE_MARKERS)
    hi = sum(2 if w in _HI_STRONG else 1 for w in words if w in HI_MARKERS)
    if max(te, hi) < 2:
        return "en", False
    return ("te" if te >= hi else "hi"), False


# Native-script words → romanised equivalents (then handled by the romanised tables below).
NATIVE = {
    # Telugu
    "చెన్నై": "chennai", "హైదరాబాద్": "hyderabad", "బెంగళూరు": "bengaluru", "గోవా": "goa", "విజయవాడ": "vijayawada", "మైసూరు": "mysuru",
    "ట్రిప్": "trip", "ప్రయాణం": "trip", "యాత్ర": "trip", "ప్లాన్": "plan", "చేయి": "cheyyi", "చెయ్యి": "cheyyi", "చేయండి": "cheyandi",
    "కావాలి": "kavali", "హోటల్": "hotel", "మంచి": "manchi", "క్యాబ్": "cab", "ఎయిర్‌పోర్ట్": "airport", "ఎయిర్పోర్ట్": "airport", "కి": "ki",
    "కు": "ku", "లో": "lo", "నాకు": "naku", "రోజులు": "rojulu", "రోజుల": "rojulu", "మంది": "mandi", "ఇద్దరు": "iddaru", "ముగ్గురు": "mugguru",
    "బడ్జెట్": "budget", "తక్కువ": "takkuva", "రేపు": "repu", "సినిమా": "movie", "భోజనం": "food", "ఆహారం": "food", "బుక్": "book",
    "రైడ్": "ride", "ఆటో": "auto", "గది": "room", "కోసం": "kosam", "చూపించు": "chupinchu", "మార్చు": "marchu", "వద్దు": "vaddu",
    "అవును": "avunu", "సరే": "sare", "రూపాయలు": "rupees",
    # Hindi
    "चेन्नई": "chennai", "हैदराबाद": "hyderabad", "बेंगलुरु": "bengaluru", "गोवा": "goa", "ट्रिप": "trip", "यात्रा": "trip", "प्लान": "plan",
    "करो": "karo", "कर": "kar", "दो": "do", "चाहिए": "chahiye", "होटल": "hotel", "अच्छा": "accha", "अच्छी": "accha", "कैब": "cab", "टैक्सी": "taxi",
    "एयरपोर्ट": "airport", "मुझे": "mujhe", "हमें": "humein", "के": "ke", "लिए": "liye", "की": "ki", "को": "ko", "में": "mein", "दिन": "din",
    "लोग": "log", "लोगों": "logon", "बजट": "budget", "सस्ता": "sasta", "सस्ती": "sasta", "कल": "kal", "आज": "aaj", "फिल्म": "movie",
    "खाना": "khana", "बुक": "book", "रात": "raat", "दिखाओ": "dikhao", "बदलो": "badlo", "हटाओ": "hatao", "हाँ": "haan", "हां": "haan", "रुपये": "rupees",
}

# Romanised phrases first (longest first), then words. Values are English intent words.
PHRASES = [
    (r"\bplan cheyyi\b|\bplan cheyandi\b|\bplan karo\b|\bplan kar do\b|\bplan kardo\b", "plan"),
    (r"\bbook cheyyi\b|\bbook cheyandi\b|\bbook karo\b|\bbook kar do\b|\bbook kardo\b", "book"),
    (r"\bke liye\b", "ki"),
    (r"\bkam karo\b|\btagginchu\b|\btakkuva cheyyi\b", "make it cheaper"),
    (r"\bbudget lo\b|\bbudget mein\b", "within budget"),
    (r"\bdo log\b", "2 people"), (r"\bdo din\b", "2 days"), (r"\bdo raat\b", "2 nights"),
    (r"\bek din\b", "1 day"), (r"\bokka roju\b", "1 day"),
]
WORDS = {
    # verbs / requests → handled by _shape
    "cheyyi": "", "cheyandi": "", "cheyyandi": "", "chey": "", "karo": "", "kardo": "", "kar": "", "andi": "", "please": "please",
    "chupinchu": "show", "choopinchu": "show", "chupi": "show", "dikhao": "show", "batao": "tell me",
    "marchu": "change", "badlo": "change", "vaddu": "remove", "hatao": "remove",
    # pronouns
    "naku": "i", "naaku": "i", "nenu": "i", "maaku": "we", "memu": "we", "mujhe": "i", "humein": "we", "hume": "we", "hamein": "we",
    "mera": "my", "meri": "my", "mere": "my", "hamara": "our", "mana": "our",
    # qualities
    "manchi": "good", "accha": "good", "acha": "good", "achha": "good", "badhiya": "nice", "chala": "very", "chaala": "very",
    "sasta": "cheap", "saste": "cheap", "takkuva": "cheap", "thoda": "a bit", "zyada": "more", "ekkuva": "more", "kam": "less",
    # time
    "repu": "tomorrow", "kal": "tomorrow", "ellundi": "day after tomorrow", "parso": "day after tomorrow", "eeroju": "today", "aaj": "today",
    "ippudu": "now", "abhi": "now",
    # units
    "rojulu": "days", "rojula": "days", "roju": "day", "din": "days", "raat": "nights", "mandi": "people", "log": "people", "logon": "people",
    "rupees": "rupees", "rupaye": "rupees",
    # numbers
    "iddaru": "2 people", "mugguru": "3 people", "naluguru": "4 people", "rendu": "2", "moodu": "3", "naalugu": "4", "aidu": "5",
    "teen": "3", "chaar": "4", "paanch": "5",
    # nouns
    "khana": "food", "tindi": "food", "bhojanam": "food", "sinima": "movie", "cinema": "movie", "gaadi": "cab", "ghumna": "trip", "ghoomna": "trip",
    # yes / no
    "avunu": "yes", "sare": "okay", "haan": "yes", "nahi": "no", "ledu": "no", "kaadu": "no",
    # fillers / postpositions handled by _shape
    "ga": "", "undali": "", "undaali": "", "kani": "but", "inka": "and", "kosam": "for", "bhai": "", "wala": "", "wali": "", "hai": "", "ho": "",
}
NEED = {"kavali", "kaavali", "kavaali", "chahiye", "chaahiye"}
TO_POST = {"ki", "ku", "ko"}  # "Chennai ki" → "to chennai"
IN_POST = {"lo", "mein", "me"}  # "Chennai lo" → "in chennai"


def normalise(text: str) -> str:
    """English intent text for a (possibly) Telugu / Hindi / mixed message. English text passes through unchanged."""
    lang, native = detect(text)
    if lang == "en":
        return text
    s = text
    if native:
        for k in sorted(NATIVE, key=len, reverse=True):
            s = s.replace(k, f" {NATIVE[k]} ")
    s = s.lower()
    s = re.sub(r"(\d)\s*(k)\b", r"\1000", s)  # 20k → 20000 before words are mapped
    for rx, rep in PHRASES:
        s = re.sub(rx, rep, s)
    tokens = re.findall(r"₹?[\w']+|[^\s\w]", s)
    out: list[str] = []
    need, places = False, []
    i = 0
    while i < len(tokens):
        w = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        if w in NEED:
            need = True
        elif nxt in TO_POST and w.isalpha() and w not in WORDS:
            places.append(f"to {w}")
            i += 1
        elif nxt in IN_POST and w.isalpha() and w not in WORDS:
            places.append(f"in {w}")
            i += 1
        elif w in TO_POST or w in IN_POST:
            pass
        elif w in WORDS:
            if WORDS[w]:
                out.append(WORDS[w])
        else:
            out.append(w)
        i += 1
    body = " ".join(out)
    body = re.sub(r"\s+([,.!?])", r"\1", body)
    english = " ".join(x for x in [("i need" if need and not re.match(r"^(i|we)\b", body) else ""), body, *places] if x)
    if need and re.match(r"^(i|we)\b", body):
        english = re.sub(r"^(i|we)\b", r"\1 need", english, count=1)
    return re.sub(r"\s+", " ", english).strip()


# --- Buddy's own phrases ------------------------------------------------------------------------------------------
# "te" / "hi" are romanised (how most people type); "te_native" / "hi_native" are used when the customer wrote in script.
PHRASEBOOK: dict[str, dict[str, str]] = {
    "trip_start": {
        "en": "Absolutely. {city} is ready. 😄 Before I start throwing hotels and rides at you — let’s build this properly.",
        "te": "Sare! {city} trip plan chestanu. 😄 Mundu konchem details kavali.",
        "hi": "Bilkul! {city} ka trip plan karte hain. 😄 Pehle thodi details chahiye.",
        "te_native": "సరే! {city} ట్రిప్ ప్లాన్ చేస్తాను. 😄 ముందు కొన్ని వివరాలు కావాలి.",
        "hi_native": "बिल्कुल! {city} का ट्रिप प्लान करते हैं। 😄 पहले थोड़ी जानकारी चाहिए।",
    },
    "ask_city": {
        "en": "Where are we going? Tell me the city.",
        "te": "Ekkadiki veltunnaru? City cheppandi.",
        "hi": "Kahan ja rahe hain? Shehar bataiye.",
        "te_native": "ఎక్కడికి వెళ్తున్నారు? సిటీ చెప్పండి.",
        "hi_native": "कहाँ जा रहे हैं? शहर बताइए।",
    },
    "ask_people": {
        "en": "How many people are travelling?",
        "te": "Entha mandi travel chestunnaru?",
        "hi": "Kitne log travel kar rahe hain?",
        "te_native": "ఎంత మంది ప్రయాణిస్తున్నారు?",
        "hi_native": "कितने लोग यात्रा कर रहे हैं?",
    },
    "ask_days": {
        "en": "How many days are you staying?",
        "te": "Enni rojulu untaru?",
        "hi": "Kitne din rukenge?",
        "te_native": "ఎన్ని రోజులు ఉంటారు?",
        "hi_native": "कितने दिन रुकेंगे?",
    },
    "ask_dates": {
        "en": "When do you leave?",
        "te": "Eppudu bayaluderutaru?",
        "hi": "Kab nikal rahe hain?",
        "te_native": "ఎప్పుడు బయలుదేరుతారు?",
        "hi_native": "कब निकल रहे हैं?",
    },
    "ask_style": {
        "en": "Got it. What kind of trip are we building? Pick a style — or mix them (“business hotel, cheap rides”), or just tell me a budget.",
        "te": "Ok. Ela trip kavali? Oka style select cheyandi — leda mix cheyandi (“luxury hotel, cheap cab”), leda budget cheppandi.",
        "hi": "Theek hai. Kaisa trip chahiye? Ek style chuniye — ya mix kijiye (“luxury hotel, sasti cab”), ya budget bataiye.",
        "te_native": "సరే. ఎలాంటి ట్రిప్ కావాలి? ఒక స్టైల్ ఎంచుకోండి — లేదా మిక్స్ చేయండి, లేదా బడ్జెట్ చెప్పండి.",
        "hi_native": "ठीक है। कैसा ट्रिप चाहिए? एक स्टाइल चुनिए — या मिक्स कीजिए, या बजट बताइए।",
    },
    "ask_origin": {
        "en": "Where are you starting from? I’ll look at buses, trains and flights.",
        "te": "Ekkadi nunchi bayaluderutunnaru? Bus, train, flight chustanu.",
        "hi": "Kahan se nikal rahe hain? Bus, train aur flight dekhta hoon.",
        "te_native": "ఎక్కడి నుంచి బయలుదేరుతున్నారు? బస్, ట్రైన్, ఫ్లైట్ చూస్తాను.",
        "hi_native": "कहाँ से निकल रहे हैं? बस, ट्रेन और फ्लाइट देखता हूँ।",
    },
    "plan_ready": {
        "en": "Here’s your {city} plan. Prices come from live Click results — exact where Click can price it, marked “estimate” where it can’t yet.",
        "te": "Idigo mee {city} plan. Prices anni live Click results nunchi — exact kakapothe “estimate” ani rasanu.",
        "hi": "Ye raha aapka {city} plan. Prices live Click results se hain — jo exact nahi, unpe “estimate” likha hai.",
        "te_native": "ఇదిగో మీ {city} ప్లాన్. ధరలు లైవ్ Click ఫలితాల నుంచి — ఖచ్చితం కాని వాటికి “estimate” అని ఉంది.",
        "hi_native": "ये रहा आपका {city} प्लान। कीमतें लाइव Click नतीजों से हैं — जो पक्की नहीं, उन पर “estimate” लिखा है।",
    },
    "plan_updated": {
        "en": "Done — updated {what}. Everything else is as it was.",
        "te": "Ayyindi — {what} update chesanu. Migatavi alage unnayi.",
        "hi": "Ho gaya — {what} update kar diya. Baaki sab waisa hi hai.",
        "te_native": "అయ్యింది — {what} అప్‌డేట్ చేశాను. మిగతావి అలాగే ఉన్నాయి.",
        "hi_native": "हो गया — {what} अपडेट कर दिया। बाकी सब वैसा ही है।",
    },
    "confirm_which": {
        "en": "Ready to go: {items}. Tap confirm and I’ll do exactly these — nothing else.",
        "te": "Ready: {items}. Confirm nokkandi — ivi matrame chestanu.",
        "hi": "Taiyaar: {items}. Confirm dabaiye — sirf yahi karunga.",
        "te_native": "సిద్ధం: {items}. Confirm నొక్కండి — ఇవి మాత్రమే చేస్తాను.",
        "hi_native": "तैयार: {items}. Confirm दबाइए — सिर्फ़ यही करूँगा।",
    },
    "nothing_to_book": {
        "en": "Nothing in the plan is waiting to be booked right now.",
        "te": "Plan lo book cheyyadaniki emi ledu.",
        "hi": "Plan mein abhi book karne ko kuch nahi hai.",
        "te_native": "ప్లాన్‌లో బుక్ చేయడానికి ఏమీ లేదు.",
        "hi_native": "प्लान में अभी बुक करने को कुछ नहीं है।",
    },
}


def key_for(lang: str, native: bool) -> str:
    return f"{lang}_native" if native and lang in ("te", "hi") else lang if lang in ("te", "hi") else "en"


def t(key: str, lang: str = "en", **kw) -> str:
    row = PHRASEBOOK[key]
    return (row.get(lang) or row.get(lang.split("_")[0]) or row["en"]).format(**kw)
