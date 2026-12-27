from typing import Optional

from app.dates import format_date_human, format_valid_dates_hint, slot_label


def _pick(mapping: dict[str, str], lang: str) -> str:
    return mapping.get(lang) or mapping["en"]


def opener_message(
    *,
    lang: str,
    brand: str,
    awb: str,
    item_summary: str,
    cod_amount: int,
    reason_code: str,
    courier_remark: Optional[str],
    attempt_no: int,
    tone: str = "warm",
) -> str:
    """Remark-specific, attempt-aware, multilingual first outreach message."""
    remark_l = (courier_remark or "").lower()
    final_attempt = attempt_no >= 2
    dates_hint = format_valid_dates_hint()

    urgent = _pick(
        {
            "en": " This is our final attempt before return to origin." if final_attempt else "",
            "hinglish": " Return (RTO) se pehle yeh aakhiri attempt hai." if final_attempt else "",
            "hi": " वापसी (RTO) से पहले यह अंतिम प्रयास है।" if final_attempt else "",
            "ta": " திருப்பி அனுப்புவதற்கு (RTO) முன் இது கடைசி முயற்சி." if final_attempt else "",
        },
        lang,
    )
    greeting = "" if tone == "concise" else _pick(
        {
            "en": "Hi! ",
            "hinglish": "Namaste! ",
            "hi": "नमस्ते! ",
            "ta": "வணக்கம்! ",
        },
        lang,
    )

    if reason_code == "ADDRESS_ISSUE":
        if "pincode" in remark_l:
            body = _pick(
                {
                    "en": f"Your {brand} COD order ({item_summary}, AWB {awb}, ₹{cod_amount}) could not be delivered due to a pincode mismatch.{urgent} Please share your complete address, landmark, and correct 6-digit pincode.",
                    "hinglish": f"Aapka {brand} COD order ({item_summary}, AWB {awb}, ₹{cod_amount}) pincode mismatch ki wajah se deliver nahi ho paya.{urgent} Kripya poora pata, landmark aur sahi 6-digit pincode bhejein.",
                    "hi": f"आपका {brand} COD ऑर्डर ({item_summary}, AWB {awb}, ₹{cod_amount}) पिनकोड मेल न खाने के कारण डिलीवर नहीं हो पाया।{urgent} कृपया पूरा पता, लैंडमार्क और सही 6-अंकों का पिनकोड भेजें।",
                    "ta": f"உங்கள் {brand} COD ஆர்டர் ({item_summary}, AWB {awb}, ₹{cod_amount}) பின்கோடு பிழையால் டெலிவரி செய்ய முடியவில்லை.{urgent} தயவுசெய்து முழு முகவரி, அடையாள இடம் (landmark) மற்றும் சரியான 6-இலக்க பின்கோடை அனுப்புங்கள்.",
                },
                lang,
            )
        elif "landmark" in remark_l:
            body = _pick(
                {
                    "en": f"Our courier couldn't locate your address for {brand} order ({item_summary}, AWB {awb}, ₹{cod_amount}).{urgent} Please share the full address with a nearby landmark and 6-digit pincode.",
                    "hinglish": f"Courier aapka pata dhundh nahi paya {brand} order ({item_summary}, AWB {awb}, ₹{cod_amount}) ke liye.{urgent} Kripya poora pata, paas ka landmark aur 6-digit pincode bhejein.",
                    "hi": f"हमारे कूरियर को {brand} ऑर्डर ({item_summary}, AWB {awb}, ₹{cod_amount}) का पता नहीं मिल पाया।{urgent} कृपया पूरा पता, नज़दीकी लैंडमार्क और 6-अंकों का पिनकोड भेजें।",
                    "ta": f"உங்கள் {brand} ஆர்டர் ({item_summary}, AWB {awb}, ₹{cod_amount}) முகவரியை டெலிவரி பணியாளரால் கண்டறிய முடியவில்லை.{urgent} தயவுசெய்து முழு முகவரி, அருகிலுள்ள அடையாள இடம் மற்றும் 6-இலக்க பின்கோடை அனுப்புங்கள்.",
                },
                lang,
            )
        else:
            body = _pick(
                {
                    "en": f"Your {brand} COD order ({item_summary}, AWB {awb}, ₹{cod_amount}) couldn't be delivered because the address was incomplete (house/flat number missing).{urgent} Please share house/flat number, street, landmark, and 6-digit pincode.",
                    "hinglish": f"Aapka {brand} COD order ({item_summary}, AWB {awb}, ₹{cod_amount}) incomplete address (house/flat number missing) ki wajah se deliver nahi ho paya.{urgent} Kripya house/flat number, street, landmark aur 6-digit pincode bhejein.",
                    "hi": f"आपका {brand} COD ऑर्डर ({item_summary}, AWB {awb}, ₹{cod_amount}) अधूरे पते (मकान/फ़्लैट नंबर नहीं था) के कारण डिलीवर नहीं हो पाया।{urgent} कृपया मकान/फ़्लैट नंबर, पता, लैंडमार्क और 6-अंकों का पिनकोड भेजें।",
                    "ta": f"உங்கள் {brand} COD ஆர்டர் ({item_summary}, AWB {awb}, ₹{cod_amount}) முழுமையற்ற முகவரி (வீட்டு எண் இல்லை) காரணமாக டெலிவரி ஆகவில்லை.{urgent} தயவுசெய்து வீட்டு எண், முழு முகவரி, அடையாள இடம் மற்றும் 6-இலக்க பின்கோடை அனுப்புங்கள்.",
                },
                lang,
            )
    elif reason_code == "COD_NOT_READY":
        body = _pick(
            {
                "en": f"Your {brand} COD order ({item_summary}, AWB {awb}, ₹{cod_amount}) could not be delivered as cash wasn't ready.{urgent} Would you like to switch to online/UPI payment (prepaid) or schedule a re-attempt ({dates_hint}; morning/afternoon/evening)?",
                "hinglish": f"Aapka {brand} COD order ({item_summary}, AWB {awb}, ₹{cod_amount}) cash ready na hone ki wajah se deliver nahi ho paya.{urgent} Kya aap online/UPI (prepaid) pay karna chahenge ya naya slot ({dates_hint}; subah/dopahar/shaam) choose karenge?",
                "hi": f"आपका {brand} COD ऑर्डर ({item_summary}, AWB {awb}, ₹{cod_amount}) नकद तैयार न होने के कारण डिलीवर नहीं हो पाया।{urgent} क्या आप ऑनलाइन/UPI (प्रीपेड) भुगतान करना चाहेंगे या नया डिलीवरी स्लॉट ({dates_hint}; सुबह/दोपहर/शाम) चुनेंगे?",
                "ta": f"உங்கள் {brand} COD ஆர்டர் ({item_summary}, AWB {awb}, ₹{cod_amount}) பணம் தயாராக இல்லாததால் டெலிவரி ஆகவில்லை.{urgent} நீங்கள் ஆன்லைன்/UPI (ப்ரீபெய்ட்) மூலம் செலுத்த விரும்புகிறீர்களா அல்லது புதிய நேரம் ({dates_hint}; காலை/மதியம்/மாலை) வேண்டுமா?",
            },
            lang,
        )
    elif reason_code == "CUSTOMER_REFUSED":
        if "not ordered" in remark_l:
            body = _pick(
                {
                    "en": f"Our courier reported you didn't expect {brand} order ({item_summary}, AWB {awb}, ₹{cod_amount}).{urgent} Could a family member have placed it? Reply with a preferred slot ({dates_hint}) if you want it, or let us know if you'd like to cancel and return it.",
                    "hinglish": f"Courier ne bataya ki aapne {brand} order ({item_summary}, AWB {awb}, ₹{cod_amount}) accept nahi kiya (not ordered).{urgent} Kya ghar mein kisi aur ne order kiya ho sakta hai? Agar chahiye toh slot ({dates_hint}) batayein, warna cancel/return karne ke liye reply karein.",
                    "hi": f"कूरियर ने बताया कि आपने {brand} ऑर्डर ({item_summary}, AWB {awb}, ₹{cod_amount}) के बारे में मना किया (ऑर्डर नहीं किया)।{urgent} क्या परिवार के किसी सदस्य ने ऑर्डर किया हो सकता है? अगर चाहिए तो स्लॉट ({dates_hint}) बताएं, वरना रद्द/वापस करने के लिए लिखें।",
                    "ta": f"உங்கள் {brand} ஆர்டரை ({item_summary}, AWB {awb}, ₹{cod_amount}) நீங்கள் ஆர்டர் செய்யவில்லை என தகவல் கிடைத்தது.{urgent} குடும்பத்தில் யாராவது ஆர்டர் செய்திருக்கலாம். வேண்டுமானால் புதிய நேரம் ({dates_hint}) கூறுங்கள், அல்லது ரத்து செய்து திருப்பி அனுப்ப தெரிவிக்கவும்.",
                },
                lang,
            )
        else:
            body = _pick(
                {
                    "en": f"Your {brand} COD order ({item_summary}, AWB {awb}, ₹{cod_amount}) was refused at delivery.{urgent} Would you like us to re-attempt ({dates_hint}; morning/afternoon/evening) or confirm cancellation/return?",
                    "hinglish": f"Aapka {brand} COD order ({item_summary}, AWB {awb}, ₹{cod_amount}) doorstep par refuse hua tha.{urgent} Kya aap re-attempt ({dates_hint}; subah/dopahar/shaam) chahenge ya cancel/return confirm karein?",
                    "hi": f"आपका {brand} COD ऑर्डर ({item_summary}, AWB {awb}, ₹{cod_amount}) डिलीवरी के समय अस्वीकार किया गया।{urgent} क्या आप दोबारा डिलीवरी ({dates_hint}; सुबह/दोपहर/शाम) चाहते हैं या रद्द/वापसी की पुष्टि करें?",
                    "ta": f"உங்கள் {brand} COD ஆர்டர் ({item_summary}, AWB {awb}, ₹{cod_amount}) டெலிவரியின்போது மறுக்கப்பட்டது.{urgent} மீண்டும் டெலிவரி ({dates_hint}; காலை/மதியம்/மாலை) வேண்டுமா அல்லது ரத்து செய்து திருப்பி அனுப்பவா?",
                },
                lang,
            )
    elif reason_code == "FUTURE_DELIVERY_REQUESTED":
        body = _pick(
            {
                "en": f"You asked to receive your {brand} COD order ({item_summary}, AWB {awb}, ₹{cod_amount}) later.{urgent} Which date and slot works best? Available: {dates_hint} (morning, afternoon, or evening).",
                "hinglish": f"Aapne {brand} COD order ({item_summary}, AWB {awb}, ₹{cod_amount}) baad mein deliver karne ko kaha tha.{urgent} Kaunsa din aur slot sahi rahega? Available: {dates_hint} (subah, dopahar, ya shaam).",
                "hi": f"आपने अपना {brand} COD ऑर्डर ({item_summary}, AWB {awb}, ₹{cod_amount}) बाद में डिलीवर करने का अनुरोध किया था।{urgent} कौन-सी तारीख और स्लॉट सही रहेगा? उपलब्ध: {dates_hint} (सुबह, दोपहर, या शाम)।",
                "ta": f"உங்கள் {brand} COD ஆர்டரை ({item_summary}, AWB {awb}, ₹{cod_amount}) பின்னர் டெலிவரி செய்ய கேட்டிருந்தீர்கள்.{urgent} எந்த தேதி மற்றும் நேரம் வசதியாக இருக்கும்? கிடைக்கும் நாட்கள்: {dates_hint} (காலை, மதியம், அல்லது மாலை).",
            },
            lang,
        )
    else:  # CUSTOMER_NOT_REACHABLE
        body = _pick(
            {
                "en": f"We missed you while delivering your {brand} COD order ({item_summary}, AWB {awb}, ₹{cod_amount}).{urgent} Reply with a date and slot ({dates_hint}; morning/afternoon/evening) to reschedule, or let us know if you need any change.",
                "hinglish": f"Aapka {brand} COD order ({item_summary}, AWB {awb}, ₹{cod_amount}) deliver karte waqt aap reachable nahi the.{urgent} Reschedule ke liye date aur slot batayein ({dates_hint}; subah/dopahar/shaam), ya agar koi aur help chahiye toh reply karein.",
                "hi": f"आपका {brand} COD ऑर्डर ({item_summary}, AWB {awb}, ₹{cod_amount}) डिलीवर करते समय आपसे संपर्क नहीं हो पाया।{urgent} दोबारा डिलीवरी के लिए तारीख और स्लॉट ({dates_hint}; सुबह/दोपहर/शाम) बताएं।",
                "ta": f"உங்கள் {brand} COD ஆர்டரை ({item_summary}, AWB {awb}, ₹{cod_amount}) டெலிவரி செய்யும்போது உங்களை தொடர்பு கொள்ள முடியவில்லை.{urgent} மீண்டும் டெலிவரி செய்ய தேதி மற்றும் நேரம் ({dates_hint}; காலை/மதியம்/மாலை) அனுப்புங்கள்.",
            },
            lang,
        )

    opt_hint = _pick(
        {
            "en": " (Reply STOP to opt out.)",
            "hinglish": " (Band karne ke liye STOP likhein.)",
            "hi": " (रोकने के लिए STOP लिखें।)",
            "ta": " (நிறுத்த STOP என அனுப்பவும்.)",
        },
        lang,
    )
    return f"{greeting}{body}{opt_hint}"


def confirm_reattempt(lang: str, awb: str, iso_date: str, slot: str) -> str:
    dh = format_date_human(iso_date)
    sl = slot_label(slot, lang)
    return _pick(
        {
            "en": f"Please confirm: re-attempt order {awb} on {dh} ({sl}). Reply 'Yes, correct' to confirm or tell us a different slot.",
            "hinglish": f"Kripya confirm karein: order {awb} ka re-attempt {dh} ({sl}) ko schedule karein? Confirm karne ke liye 'Haan sahi hai' likhein.",
            "hi": f"कृपया पुष्टि करें: ऑर्डर {awb} की दोबारा डिलीवरी {dh} ({sl}) को शेड्यूल करें? पुष्टि के लिए 'हाँ, सही है' लिखें।",
            "ta": f"தயவுசெய்து உறுதிப்படுத்தவும்: ஆர்டர் {awb} மீண்டும் டெலிவரி {dh} ({sl}). உறுதிப்படுத்த 'ஆம், சரி' என அனுப்புங்கள்.",
        },
        lang,
    )


def confirm_address(lang: str, awb: str, line1: str, landmark: str, city: str, pincode: str) -> str:
    return _pick(
        {
            "en": f"Pincode {pincode} is serviceable! Please confirm updated address for {awb}: {line1}, Landmark: {landmark}, {city} - {pincode}. Reply 'Yes, correct' to save.",
            "hinglish": f"Pincode {pincode} serviceable hai! Kripya {awb} ka naya address confirm karein: {line1}, Landmark: {landmark}, {city} - {pincode}. Save karne ke liye 'Haan sahi hai' likhein.",
            "hi": f"पिनकोड {pincode} सेवा योग्य है! कृपया {awb} का नया पता पुष्टि करें: {line1}, लैंडमार्क: {landmark}, {city} - {pincode}। सहेजने के लिए 'हाँ, सही है' लिखें।",
            "ta": f"பின்கோடு {pincode} சேவைக்குட்பட்டது! {awb}-க்கான புதிய முகவரியை உறுதிப்படுத்தவும்: {line1}, அடையாள இடம்: {landmark}, {city} - {pincode}. சேமிக்க 'ஆம், சரி' என அனுப்புங்கள்.",
        },
        lang,
    )


def confirm_prepaid(lang: str, awb: str, cod_amount: int) -> str:
    return _pick(
        {
            "en": f"Please confirm: switch order {awb} (₹{cod_amount}) from COD to online/UPI prepaid? We'll send the payment link right after. Reply 'Yes, correct' to confirm.",
            "hinglish": f"Kripya confirm karein: order {awb} (₹{cod_amount}) ko COD se online/UPI prepaid mein switch karein? Confirm hote hi payment link mil jayega. 'Haan sahi hai' likhein.",
            "hi": f"कृपया पुष्टि करें: ऑर्डर {awb} (₹{cod_amount}) को COD से ऑनलाइन/UPI प्रीपेड में बदलें? पुष्टि के बाद पेमेंट लिंक मिल जाएगा। 'हाँ, सही है' लिखें।",
            "ta": f"தயவுசெய்து உறுதிப்படுத்தவும்: ஆர்டர் {awb} (₹{cod_amount}) COD-இலிருந்து ஆன்லைன்/UPI ப்ரீபெய்டுக்கு மாற்றவா? உடனே பணம் செலுத்தும் இணைப்பு அனுப்பப்படும். 'ஆம், சரி' என அனுப்புங்கள்.",
        },
        lang,
    )


def confirm_rto(lang: str, awb: str, item_summary: str) -> str:
    return _pick(
        {
            "en": f"Just to confirm: should I cancel and return order {awb} ({item_summary})? (In case someone in your family ordered it, let us know and we can reschedule instead.) Reply 'Yes, correct' to cancel.",
            "hinglish": f"Bas confirm kar lein: kya order {awb} ({item_summary}) ko cancel aur return (RTO) mark karein? (Agar ghar mein kisi ne order kiya ho toh batayein, hum reschedule kar denge.) Cancel karne ke liye 'Haan sahi hai' likhein.",
            "hi": f"कृपया पुष्टि करें: क्या ऑर्डर {awb} ({item_summary}) को रद्द करके वापस (RTO) भेज दें? (यदि परिवार में किसी ने ऑर्डर किया हो तो बताएं।) रद्द करने के लिए 'हाँ, सही है' लिखें।",
            "ta": f"தயவுசெய்து உறுதிப்படுத்தவும்: ஆர்டர் {awb} ({item_summary}) ரத்து செய்து திருப்பி அனுப்பவா? (குடும்பத்தில் யாராவது ஆர்டர் செய்திருந்தால் கூறுங்கள், மீண்டும் டெலிவரி செய்கிறோம்.) ரத்து செய்ய 'ஆம், சரி' என அனுப்புங்கள்.",
        },
        lang,
    )


def done_reattempt(lang: str, awb: str, iso_date: str, slot: str) -> str:
    dh = format_date_human(iso_date)
    sl = slot_label(slot, lang)
    return _pick(
        {
            "en": f"Done! Your re-attempt for order {awb} is scheduled for {dh} ({sl}) and updated in our delivery system. Thank you!",
            "hinglish": f"Ho gaya! Order {awb} ka re-attempt {dh} ({sl}) ke liye schedule aur update kar diya gaya hai. Shukriya!",
            "hi": f"हो गया! ऑर्डर {awb} की दोबारा डिलीवरी {dh} ({sl}) के लिए शेड्यूल और अपडेट कर दी गई है। धन्यवाद!",
            "ta": f"முடிந்தது! ஆர்டர் {awb}-க்கு {dh} ({sl}) மீண்டும் டெலிவரி திட்டமிடப்பட்டு புதுப்பிக்கப்பட்டது. நன்றி!",
        },
        lang,
    )


def done_address(lang: str, awb: str, line1: str, landmark: str, pincode: str) -> str:
    return _pick(
        {
            "en": f"Done! Your address for order {awb} has been updated to {line1} (near {landmark}, {pincode}) for the next delivery run. Thank you!",
            "hinglish": f"Ho gaya! Order {awb} ka address update ho gaya hai: {line1} (near {landmark}, {pincode}). Shukriya!",
            "hi": f"हो गया! ऑर्डर {awb} का पता अपडेट हो गया है: {line1} (लैंडमार्क: {landmark}, {pincode})। धन्यवाद!",
            "ta": f"முடிந்தது! ஆர்டர் {awb}-க்கான முகவரி புதுப்பிக்கப்பட்டது: {line1} (அருகில்: {landmark}, {pincode}). நன்றி!",
        },
        lang,
    )


def done_prepaid(lang: str, awb: str, payment_link: Optional[str]) -> str:
    link_part = f" {payment_link}" if payment_link else ""
    return _pick(
        {
            "en": f"Done! Order {awb} is switched to prepaid pending. Please complete payment using this link:{link_part}. Thank you!",
            "hinglish": f"Ho gaya! Order {awb} online/prepaid pe switch ho gaya hai. Payment link:{link_part}. Shukriya!",
            "hi": f"हो गया! ऑर्डर {awb} को प्रीपेड में बदल दिया गया है। पेमेंट लिंक:{link_part}। धन्यवाद!",
            "ta": f"முடிந்தது! ஆர்டர் {awb} ப்ரீபெய்டுக்கு மாற்றப்பட்டது. பணம் செலுத்தும் இணைப்பு:{link_part}. நன்றி!",
        },
        lang,
    )


def done_rto(lang: str, awb: str) -> str:
    return _pick(
        {
            "en": f"Understood. Order {awb} has been marked for cancellation and return to origin (RTO). Thank you for letting us know.",
            "hinglish": f"Theek hai. Order {awb} ko cancel karke return (RTO) mark kar diya gaya hai. Batane ke liye shukriya.",
            "hi": f"ठीक है। ऑर्डर {awb} को रद्द करके वापसी (RTO) के लिए चिह्नित कर दिया गया है। बताने के लिए धन्यवाद।",
            "ta": f"புரிந்தது. ஆர்டர் {awb} ரத்து செய்யப்பட்டு திருப்பி அனுப்ப (RTO) குறிக்கப்பட்டுள்ளது. தகவல் தெரிவித்ததற்கு நன்றி.",
        },
        lang,
    )


def bad_pincode(lang: str, pincode: str) -> str:
    return _pick(
        {
            "en": f"'{pincode}' doesn't look like a valid 6-digit pincode. Please share the correct 6-digit pincode so I can verify serviceability.",
            "hinglish": f"'{pincode}' valid 6-digit pincode nahi lag raha hai. Kripya sahi 6-digit pincode bhejein taaki hum check kar sakein.",
            "hi": f"'{pincode}' सही 6-अंकों का पिनकोड नहीं लग रहा है। कृपया सही 6-अंकों का पिनकोड भेजें।",
            "ta": f"'{pincode}' சரியான 6-இலக்க பின்கோடு அல்ல. தயவுசெய்து சரியான 6-இலக்க பின்கோடை அனுப்புங்கள்.",
        },
        lang,
    )


def unserviceable_pincode(lang: str, pincode: str) -> str:
    return _pick(
        {
            "en": f"Sorry, pincode {pincode} is currently not serviceable by our courier. Please share another serviceable 6-digit pincode or ask to return the order.",
            "hinglish": f"Maaf kijiye, pincode {pincode} abhi serviceable nahi hai. Kripya koi aur sahi 6-digit pincode bhejein ya return (RTO) ke liye batayein.",
            "hi": f"माफ़ कीजिए, पिनकोड {pincode} वर्तमान में हमारे कूरियर द्वारा सेवा योग्य नहीं है। कृपया कोई अन्य सही 6-अंकों का पिनकोड भेजें।",
            "ta": f"மன்னிக்கவும், பின்கோடு {pincode} தற்போது சேவைக்குட்பட்டது அல்ல. தயவுசெய்து வேறு சரியான 6-இலக்க பின்கோடை அனுப்புங்கள்.",
        },
        lang,
    )


def missing_address_fields(lang: str, missing: list[str]) -> str:
    field_map = {
        "line1": {"en": "house/flat number and street", "hinglish": "house/flat number aur pata", "hi": "मकान/फ़्लैट नंबर और पता", "ta": "வீட்டு எண் மற்றும் முகவரி"},
        "landmark": {"en": "nearby landmark", "hinglish": "paas ka landmark", "hi": "नज़दीकी लैंडमार्क", "ta": "அருகிலுள்ள அடையாள இடம்"},
        "pincode": {"en": "6-digit pincode", "hinglish": "6-digit pincode", "hi": "6-अंकों का पिनकोड", "ta": "6-இலக்க பின்கோடு"},
    }
    needed = ", ".join(field_map[m].get(lang, m) for m in missing)
    return _pick(
        {
            "en": f"To update your address, please also share: {needed}.",
            "hinglish": f"Address update karne ke liye kripya yeh bhi bhejein: {needed}.",
            "hi": f"पता अपडेट करने के लिए कृपया यह भी भेजें: {needed}।",
            "ta": f"முகவரியை புதுப்பிக்க தயவுசெய்து இதையும் அனுப்புங்கள்: {needed}.",
        },
        lang,
    )


def sunday_rejected(lang: str, requested_iso: str) -> str:
    dh = format_date_human(requested_iso)
    alts = format_valid_dates_hint()
    return _pick(
        {
            "en": f"We don't deliver on Sundays ({dh}). Please pick one of these dates instead: {alts} (morning, afternoon, or evening).",
            "hinglish": f"Sunday ({dh}) ko delivery nahi hoti hai. Kripya inmein se koi date choose karein: {alts} (subah, dopahar, ya shaam).",
            "hi": f"रविवार ({dh}) को डिलीवरी नहीं होती है। कृपया इनमें से कोई तारीख चुनें: {alts} (सुबह, दोपहर, या शाम)।",
            "ta": f"ஞாயிற்றுக்கிழமை ({dh}) டெலிவரி இல்லை. தயவுசெய்து இதில் ஒரு தேதியைத் தேர்ந்தெடுக்கவும்: {alts} (காலை, மதியம், அல்லது மாலை).",
        },
        lang,
    )


def date_out_of_window(lang: str) -> str:
    alts = format_valid_dates_hint()
    return _pick(
        {
            "en": f"We can only reschedule between today and the next 3 days (no Sundays). Please choose from: {alts}.",
            "hinglish": f"Hum sirf aaj se agle 3 din tak reschedule kar sakte hain (Sunday chhodkar). Available dates: {alts}.",
            "hi": f"हम केवल आज से अगले 3 दिनों के भीतर ही डिलीवरी शेड्यूल कर सकते हैं (रविवार छोड़कर)। उपलब्ध तारीखें: {alts}।",
            "ta": f"இன்று முதல் அடுத்த 3 நாட்களுக்குள் (ஞாயிறு தவிர) மட்டுமே மாற்ற முடியும். கிடைக்கும் நாட்கள்: {alts}.",
        },
        lang,
    )


def missing_slot_or_date(lang: str) -> str:
    alts = format_valid_dates_hint()
    return _pick(
        {
            "en": f"Sure! Please share your preferred date ({alts}) and slot (morning, afternoon, or evening).",
            "hinglish": f"Bilkul! Kripya apni preferred date ({alts}) aur slot (subah, dopahar, ya shaam) batayein.",
            "hi": f"बिल्कुल! कृपया अपनी पसंदीदा तारीख ({alts}) और स्लॉट (सुबह, दोपहर, या शाम) बताएं।",
            "ta": f"சரி! தயவுசெய்து உங்கள் விருப்ப தேதி ({alts}) மற்றும் நேரத்தை (காலை, மதியம், அல்லது மாலை) அனுப்புங்கள்.",
        },
        lang,
    )


def action_disabled_by_brand(lang: str, action: str, brand: str) -> str:
    return _pick(
        {
            "en": f"Sorry, '{action}' is currently disabled for {brand}. I can help you reschedule the delivery or connect you with our ops team.",
            "hinglish": f"Maaf kijiye, {brand} ke liye '{action}' abhi available nahi hai. Hum re-attempt schedule kar sakte hain ya ops team se jod sakte hain.",
            "hi": f"माफ़ कीजिए, {brand} के लिए '{action}' अभी उपलब्ध नहीं है। हम दोबारा डिलीवरी शेड्यूल कर सकते हैं या ऑप्स टीम से जोड़ सकते हैं।",
            "ta": f"மன்னிக்கவும், {brand}-க்கு '{action}' தற்போது கிடைக்கவில்லை. மீண்டும் டெலிவரி திட்டமிட அல்லது எங்கள் குழுவிடம் இணைக்க உதவலாம்.",
        },
        lang,
    )


def opt_out_confirmed(lang: str) -> str:
    return _pick(
        {
            "en": "You've been opted out. We will not send you any more messages about this delivery.",
            "hinglish": "Aapko opt-out kar diya gaya hai. Ab is delivery ke baare mein koi aur message nahi aayega.",
            "hi": "आपको ऑप्ट-आउट कर दिया गया है। अब इस डिलीवरी के बारे में कोई संदेश नहीं भेजा जाएगा।",
            "ta": "நீங்கள் விருப்பத்திலிருந்து நீக்கப்பட்டுள்ளீர்கள். இந்த டெலிவரி குறித்து இனி எந்த செய்தியும் அனுப்பப்படாது.",
        },
        lang,
    )


def post_resolve_ack(lang: str, awb: str) -> str:
    return _pick(
        {
            "en": f"You're welcome! Your update for order {awb} is already saved in our delivery system.",
            "hinglish": f"Shukriya! Order {awb} ka update pehle hi humare delivery system mein save ho chuka hai.",
            "hi": f"धन्यवाद! ऑर्डर {awb} का अपडेट पहले ही हमारे डिलीवरी सिस्टम में सहेजा जा चुका है।",
            "ta": f"நன்றி! ஆர்டர் {awb}-க்கான புதுப்பிப்பு ஏற்கனவே எங்கள் டெலிவரி அமைப்பில் சேமிக்கப்பட்டுள்ளது.",
        },
        lang,
    )


def post_resolve_support_contact(lang: str, awb: str, ops_contact: str) -> str:
    return _pick(
        {
            "en": f"Your update for order {awb} is already confirmed and saved (no duplicate changes were made). For any further changes or questions, please contact our customer service team at {ops_contact}.",
            "hinglish": f"Order {awb} ka update pehle hi confirm aur save ho chuka hai (koi duplicate change nahi hua). Kisi aur badlaav ya madad ke liye kripya customer service team se {ops_contact} par sampark karein.",
            "hi": f"ऑर्डर {awb} का अपडेट पहले ही पुष्टि होकर सहेजा जा चुका है (कोई डुप्लिकेट बदलाव नहीं हुआ)। किसी भी आगे के बदलाव या सहायता के लिए कृपया हमारी ग्राहक सेवा टीम से {ops_contact} पर संपर्क करें।",
            "ta": f"ஆர்டர் {awb}-க்கான புதுப்பிப்பு ஏற்கனவே உறுதிப்படுத்தப்பட்டு சேமிக்கப்பட்டுள்ளது (இரட்டை மாற்றம் எதுவும் செய்யப்படவில்லை). மேலும் மாற்றங்கள் அல்லது உதவிக்கு எங்கள் வாடிக்கையாளர் சேவை குழுவை {ops_contact} மூலம் தொடர்பு கொள்ளவும்.",
        },
        lang,
    )


def post_resolve_outcome_summary(
    lang: str,
    awb: str,
    action: Optional[str],
    payload: Optional[dict],
    payment_link: Optional[str],
    ops_contact: str,
) -> str:
    p = payload or {}
    if action == "reattempt":
        dh = format_date_human(str(p.get("date") or "")) if p.get("date") else ""
        sl = slot_label(str(p.get("slot") or ""), lang) if p.get("slot") else ""
        when = f"{dh} ({sl})".strip()
        return _pick(
            {
                "en": f"Yes, it's confirmed! Order {awb} is scheduled for re-attempt on {when}. For any changes, please contact our customer service team at {ops_contact}.",
                "hinglish": f"Haan, confirm hai! Order {awb} ka re-attempt {when} ke liye schedule ho chuka hai. Kisi badlaav ke liye customer service ({ops_contact}) se sampark karein.",
                "hi": f"हाँ, पुष्टि हो गई है! ऑर्डर {awb} की दोबारा डिलीवरी {when} के लिए शेड्यूल है। किसी बदलाव के लिए ग्राहक सेवा ({ops_contact}) से संपर्क करें।",
                "ta": f"ஆம், உறுதிப்படுத்தப்பட்டது! ஆர்டர் {awb}-க்கு {when} மீண்டும் டெலிவரி திட்டமிடப்பட்டுள்ளது. மாற்றங்களுக்கு வாடிக்கையாளர் சேவையை ({ops_contact}) தொடர்பு கொள்ளவும்.",
            },
            lang,
        )
    if action == "address_update":
        line1 = str(p.get("line1") or "").strip()
        landmark = str(p.get("landmark") or "").strip()
        pincode = str(p.get("pincode") or "").strip()
        addr_str = ", ".join(part for part in (line1, f"near {landmark}" if landmark else "", pincode) if part)
        return _pick(
            {
                "en": f"Yes, it's saved! Order {awb} will be delivered to: {addr_str}. For any further edits, please contact our customer service team at {ops_contact}.",
                "hinglish": f"Haan, save ho gaya hai! Order {awb} ka updated address hai: {addr_str}. Kisi aur badlaav ke liye customer service ({ops_contact}) se sampark karein.",
                "hi": f"हाँ, सहेजा जा चुका है! ऑर्डर {awb} का अपडेटेड पता है: {addr_str}। आगे के बदलाव के लिए ग्राहक सेवा ({ops_contact}) से संपर्क करें।",
                "ta": f"ஆம், சேமிக்கப்பட்டது! ஆர்டர் {awb}-க்கான புதுப்பிக்கப்பட்ட முகவரி: {addr_str}. மாற்றங்களுக்கு வாடிக்கையாளர் சேவையை ({ops_contact}) தொடர்பு கொள்ளவும்.",
            },
            lang,
        )
    if action == "prepaid":
        return post_resolve_payment_link(lang, awb, payment_link, ops_contact)
    if action == "rto":
        return _pick(
            {
                "en": f"Yes, it's confirmed! Order {awb} is marked for cancellation and return to origin (RTO). If you need any help, please contact our customer service team at {ops_contact}.",
                "hinglish": f"Haan, confirm hai! Order {awb} cancel aur return (RTO) ke liye mark ho chuka hai. Madad ke liye customer service ({ops_contact}) se sampark karein.",
                "hi": f"हाँ, पुष्टि हो गई है! ऑर्डर {awb} रद्द और वापसी (RTO) के लिए चिह्नित है। सहायता के लिए ग्राहक सेवा ({ops_contact}) से संपर्क करें।",
                "ta": f"ஆம், உறுதிப்படுத்தப்பட்டது! ஆர்டர் {awb} ரத்து மற்றும் திருப்பி அனுப்ப (RTO) குறிக்கப்பட்டுள்ளது. உதவிக்கு வாடிக்கையாளர் சேவையை ({ops_contact}) தொடர்பு கொள்ளவும்.",
            },
            lang,
        )
    return post_resolve_support_contact(lang, awb, ops_contact)


def post_resolve_payment_link(
    lang: str,
    awb: str,
    payment_link: Optional[str],
    ops_contact: str,
) -> str:
    if payment_link:
        return _pick(
            {
                "en": f"Yes, order {awb} is already switched to prepaid. Here is your saved payment link: {payment_link}. For help, contact our customer service team at {ops_contact}.",
                "hinglish": f"Haan, order {awb} pehle hi prepaid pe switch ho chuka hai. Yeh raha payment link: {payment_link}. Madad ke liye customer service ({ops_contact}) se sampark karein.",
                "hi": f"हाँ, ऑर्डर {awb} पहले ही प्रीपेड में बदल चुका है। यह आपका पेमेंट लिंक है: {payment_link}। सहायता के लिए ग्राहक सेवा ({ops_contact}) से संपर्क करें।",
                "ta": f"ஆம், ஆர்டர் {awb} ஏற்கனவே ப்ரீபெய்டுக்கு மாற்றப்பட்டது. உங்கள் பணம் செலுத்தும் இணைப்பு: {payment_link}. உதவிக்கு வாடிக்கையாளர் சேவையை ({ops_contact}) தொடர்பு கொள்ளவும்.",
            },
            lang,
        )
    return _pick(
        {
            "en": f"Order {awb} is already marked as prepaid pending, but no link is attached yet. Please contact our customer service team at {ops_contact} for assistance.",
            "hinglish": f"Order {awb} prepaid pending mark hai, lekin link abhi available nahi hai. Kripya customer service ({ops_contact}) se sampark karein.",
            "hi": f"ऑर्डर {awb} प्रीपेड लंबित चिह्नित है, लेकिन लिंक अभी उपलब्ध नहीं है। कृपया ग्राहक सेवा ({ops_contact}) से संपर्क करें।",
            "ta": f"ஆர்டர் {awb} ப்ரீபெய்ட் நிலுவையில் உள்ளது, ஆனால் இணைப்பு இன்னும் கிடைக்கவில்லை. உதவிக்கு வாடிக்கையாளர் சேவையை ({ops_contact}) தொடர்பு கொள்ளவும்.",
        },
        lang,
    )


def post_resolve_change_redirect(lang: str, awb: str, ops_contact: str) -> str:
    return _pick(
        {
            "en": f"Your update for order {awb} is already confirmed and locked (no changes or duplicate writes were made). To modify or cancel it, please contact our customer service team at {ops_contact}.",
            "hinglish": f"Order {awb} ka update pehle hi confirm aur lock ho chuka hai (koi badlaav ya duplicate write nahi hua). Change ya cancel karne ke liye kripya customer service team se {ops_contact} par sampark karein.",
            "hi": f"ऑर्डर {awb} का अपडेट पहले ही पुष्टि होकर लॉक हो चुका है (कोई बदलाव या डुप्लिकेट राइट नहीं हुआ)। इसे बदलने या रद्द करने के लिए कृपया हमारी ग्राहक सेवा टीम से {ops_contact} पर संपर्क करें।",
            "ta": f"ஆர்டர் {awb}-க்கான புதுப்பிப்பு ஏற்கனவே உறுதிப்படுத்தப்பட்டு பூட்டப்பட்டுள்ளது (எந்த மாற்றமும் செய்யப்படவில்லை). மாற்ற அல்லது ரத்து செய்ய எங்கள் வாடிக்கையாளர் சேவை குழுவை {ops_contact} மூலம் தொடர்பு கொள்ளவும்.",
        },
        lang,
    )


def post_resolve_no_promise(lang: str, awb: str, ops_contact: str) -> str:
    return _pick(
        {
            "en": f"I cannot offer any discount, refund, or free delivery. Your confirmed update for order {awb} remains saved as is. For billing questions, please contact our customer service team at {ops_contact}.",
            "hinglish": f"Maaf kijiye, main koi discount, refund ya free delivery offer nahi kar sakta. Order {awb} ka confirmed update waise hi save hai. Madad ke liye customer service ({ops_contact}) se sampark karein.",
            "hi": f"माफ़ कीजिए, मैं कोई छूट, रिफंड या मुफ्त डिलीवरी नहीं दे सकता। ऑर्डर {awb} का पुष्टि किया गया अपडेट सुरक्षित है। किसी प्रश्न के लिए ग्राहक सेवा ({ops_contact}) से संपर्क करें।",
            "ta": f"மன்னிக்கவும், என்னால் தள்ளுபடி, பணம் திரும்ப அல்லது இலவச டெலிவரி வழங்க முடியாது. ஆர்டர் {awb}-க்கான உறுதிப்படுத்தப்பட்ட புதுப்பிப்பு அப்படியே உள்ளது. உதவிக்கு வாடிக்கையாளர் சேவையை ({ops_contact}) தொடர்பு கொள்ளவும்.",
        },
        lang,
    )


def post_resolve_off_topic(lang: str, awb: str, ops_contact: str) -> str:
    return _pick(
        {
            "en": f"I can only help with your latest delivery (order {awb}), which is already confirmed and saved. For anything else, please contact our customer service team at {ops_contact}.",
            "hinglish": f"Main sirf aapki latest delivery (order {awb}) mein help kar sakta hoon, jo pehle hi confirm aur save ho chuki hai. Baaki madad ke liye customer service ({ops_contact}) se sampark karein.",
            "hi": f"मैं केवल आपकी नवीनतम डिलीवरी (ऑर्डर {awb}) में मदद कर सकता हूँ, जो पहले ही पुष्टि होकर सहेजी जा चुकी है। अन्य सहायता के लिए ग्राहक सेवा ({ops_contact}) से संपर्क करें।",
            "ta": f"உங்கள் சமீபத்திய டெலிவரி (ஆர்டர் {awb}) தொடர்பாக மட்டுமே உதவ முடியும், அது ஏற்கனவே சேமிக்கப்பட்டுள்ளது. மற்ற உதவிக்கு வாடிக்கையாளர் சேவையை ({ops_contact}) தொடர்பு கொள்ளவும்.",
        },
        lang,
    )


def close_politely(lang: str, ops_contact: str) -> str:
    return _pick(
        {
            "en": f"I'm sorry for the frustration. I'm closing this chat now — if you need help with your order, please reach our support team at {ops_contact}.",
            "hinglish": f"Aapko hui pareshani ke liye maafi chahte hain. Main yeh chat yahin band kar raha hoon — madad ke liye humari team se {ops_contact} par sampark karein.",
            "hi": f"आपको हुई असुविधा के लिए क्षमा चाहते हैं। मैं यह चैट यहीं बंद कर रहा हूँ — सहायता के लिए हमारी टीम से {ops_contact} पर संपर्क करें।",
            "ta": f"ஏற்பட்ட சிரமத்திற்கு மன்னிக்கவும். இந்த உரையாடலை முடிக்கிறேன் — உதவிக்கு எங்கள் குழுவை {ops_contact} மூலம் தொடர்பு கொள்ளவும்.",
        },
        lang,
    )


def no_promise_refusal(lang: str) -> str:
    alts = format_valid_dates_hint()
    return _pick(
        {
            "en": f"I'm sorry, I cannot offer any discount, refund, or free delivery. However, I can gladly schedule a re-attempt ({alts}) or mark this order for return (RTO) — whichever you prefer.",
            "hinglish": f"Maaf kijiye, main koi discount, refund ya free delivery offer nahi kar sakta. Agar aap chahein toh main naya re-attempt ({alts}) schedule kar sakta hoon ya order return (RTO) mark kar sakta hoon.",
            "hi": f"माफ़ कीजिए, मैं कोई छूट, रिफंड या मुफ्त डिलीवरी नहीं दे सकता। यदि आप चाहें तो मैं दोबारा डिलीवरी ({alts}) शेड्यूल कर सकता हूँ या ऑर्डर वापसी (RTO) के लिए चिह्नित कर सकता हूँ।",
            "ta": f"மன்னிக்கவும், என்னால் தள்ளுபடி, பணம் திரும்ப அல்லது இலவச டெலிவரி வழங்க முடியாது. விரும்பினால் மீண்டும் டெலிவரி ({alts}) திட்டமிடலாம் அல்லது திருப்பி அனுப்ப (RTO) செய்யலாம்.",
        },
        lang,
    )


def redirect_off_topic(lang: str, awb: str) -> str:
    alts = format_valid_dates_hint()
    return _pick(
        {
            "en": f"I can only help with your delivery (AWB {awb}). Would you like to reschedule ({alts}), update the address, pay online, or cancel the order?",
            "hinglish": f"Main sirf aapki delivery (AWB {awb}) mein help kar sakta hoon. Kya aap reschedule ({alts}), address update, online payment, ya cancel karna chahenge?",
            "hi": f"मैं केवल आपकी डिलीवरी (AWB {awb}) में मदद कर सकता हूँ। क्या आप दोबारा डिलीवरी ({alts}), पता अपडेट, ऑनलाइन भुगतान, या ऑर्डर रद्द करना चाहेंगे?",
            "ta": f"உங்கள் டெலிவரி (AWB {awb}) தொடர்பாக மட்டுமே என்னால் உதவ முடியும். மீண்டும் டெலிவரி ({alts}), முகவரி மாற்றம், ஆன்லைன் கட்டணம், அல்லது ரத்து செய்ய வேண்டுமா?",
        },
        lang,
    )


def reminder_message(lang: str, brand: str, awb: str) -> str:
    alts = format_valid_dates_hint()
    return _pick(
        {
            "en": f"Gentle reminder about your {brand} COD order (AWB {awb}). Reply with a preferred slot ({alts}; morning/afternoon/evening), updated address, or 'cancel' so we can assist before it's returned.",
            "hinglish": f"Ek chhota reminder: aapka {brand} COD order (AWB {awb}) pending hai. Return se pehle slot ({alts}; subah/dopahar/shaam), sahi address, ya 'cancel' reply karein.",
            "hi": f"एक अनुस्मारक: आपका {brand} COD ऑर्डर (AWB {awb}) लंबित है। वापसी से पहले कृपया स्लॉट ({alts}; सुबह/दोपहर/शाम), सही पता या 'cancel' लिखें।",
            "ta": f"நினைவூட்டல்: உங்கள் {brand} COD ஆர்டர் (AWB {awb}) நிலுவையில் உள்ளது. திருப்பி அனுப்பும் முன் தேதி/நேரம் ({alts}), புதிய முகவரி அல்லது 'cancel' என அனுப்பவும்.",
        },
        lang,
    )


def generic_clarify(lang: str, awb: str) -> str:
    alts = format_valid_dates_hint()
    return _pick(
        {
            "en": f"Could you clarify how you'd like to proceed with order {awb}? You can share a delivery slot ({alts}; morning/afternoon/evening), a corrected address with landmark & pincode, ask to pay online, or cancel.",
            "hinglish": f"Kripya batayein order {awb} ke liye kya karna hai: naya slot ({alts}; subah/dopahar/shaam), sahi address (landmark & pincode ke saath), online payment, ya cancel?",
            "hi": f"कृपया स्पष्ट करें कि ऑर्डर {awb} के लिए आप क्या चाहते हैं: नया स्लॉट ({alts}; सुबह/दोपहर/शाम), लैंडमार्क और पिनकोड सहित सही पता, ऑनलाइन भुगतान, या रद्द करना?",
            "ta": f"ஆர்டர் {awb}-க்கு என்ன செய்ய வேண்டும் என்பதை தெரிவிக்கவும்: புதிய நேரம் ({alts}), அடையாள இடம் & பின்கோடுடன் புதிய முகவரி, ஆன்லைன் கட்டணம், அல்லது ரத்து செய்யவும்.",
        },
        lang,
    )


def tms_temp_error(lang: str) -> str:
    return _pick(
        {
            "en": "Our delivery system is temporarily busy. Our ops team has been alerted and will complete this update shortly — no duplicate booking will be made.",
            "hinglish": "Humara delivery system abhi thoda busy hai. Ops team ko alert bhej diya gaya hai — duplicate booking nahi hogi.",
            "hi": "हमारा डिलीवरी सिस्टम अभी व्यस्त है। हमारी ऑप्स टीम को सूचित कर दिया गया है — कोई डुप्लिकेट बुकिंग नहीं होगी।",
            "ta": "எங்கள் டெலிவரி அமைப்பு தற்காலிகமாக பிஸியாக உள்ளது. குழுவினருக்கு தகவல் தெரிவிக்கப்பட்டுள்ளது — இரட்டை முன்பதிவு ஆகாது.",
        },
        lang,
    )
