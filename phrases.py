"""Short spoken messages in each language."""
from __future__ import annotations

import config

_P = {
    "ollama_down": {
        "en": "I can't reach Ollama. Please start it and try again.",
        "hi": "Ollama चालू नहीं है। कृपया उसे शुरू करके फिर से कहिए।",
        "mr": "Ollama चालू नाही. कृपया ते सुरू करून पुन्हा सांगा.",
    },
    "no_model": {
        "en": "My language model isn't installed yet. Please run ollama pull.",
        "hi": "मेरा मॉडल अभी इंस्टॉल नहीं है। कृपया ollama pull चलाइए।",
        "mr": "माझं मॉडेल अजून इंस्टॉल नाही. कृपया ollama pull चालवा.",
    },
    "timeout": {
        "en": "That took too long. Please try again.",
        "hi": "बहुत देर लग गई। कृपया फिर से कोशिश कीजिए।",
        "mr": "खूप वेळ लागला. कृपया पुन्हा प्रयत्न करा.",
    },
    "error": {
        "en": "Sorry, something went wrong.",
        "hi": "माफ़ कीजिए, कुछ गड़बड़ हो गई।",
        "mr": "माफ करा, काहीतरी चुकलं.",
    },
    "tool_failed": {
        "en": "Sorry, that didn't work.",
        "hi": "माफ़ कीजिए, वह नहीं हो पाया।",
        "mr": "माफ करा, ते जमलं नाही.",
    },
    "yes": {"en": "Yes?", "hi": "जी?", "mr": "हो?"},
    "no_mic": {
        "en": "I can't find a microphone, so type your commands in the terminal.",
        "hi": "माइक्रोफ़ोन नहीं मिला, कृपया टर्मिनल में लिखिए।",
        "mr": "मायक्रोफोन सापडला नाही, कृपया टर्मिनलमध्ये लिहा.",
    },
    "stopped": {"en": "Stopped.", "hi": "रुक गई।", "mr": "थांबले."},
    "done": {"en": "Done.", "hi": "हो गया।", "mr": "झालं."},
    "cancelled": {"en": "Okay, I won't.", "hi": "ठीक है, नहीं करूँगी।", "mr": "ठीक आहे, करणार नाही."},
    "browser_credentials": {
        "en": "Please type that password or code in the browser yourself, then say done.",
        "hi": "कृपया वह पासवर्ड या कोड ब्राउज़र में खुद टाइप कीजिए, फिर 'हो गया' बोलिए।",
        "mr": "कृपया तो पासवर्ड किंवा कोड ब्राउझरमध्ये स्वतः टाइप करा, मग 'झालं' सांगा.",
    },
    "browser_captcha": {
        "en": "There's a CAPTCHA. Please solve it yourself, then say done.",
        "hi": "यहाँ कैप्चा है। कृपया उसे खुद भरिए, फिर 'हो गया' बोलिए।",
        "mr": "इथे कॅप्चा आहे. कृपया तो स्वतः सोडवा, मग 'झालं' सांगा.",
    },
    "browser_user": {
        "en": "Please do this in the browser yourself: {what}. Then say done.",
        "hi": "कृपया ब्राउज़र में यह खुद कर लीजिए: {what}। फिर 'हो गया' बोलिए।",
        "mr": "कृपया ब्राउझरमध्ये हे स्वतः करा: {what}. मग 'झालं' सांगा.",
    },
    "browser_pay": {
        "en": "This is the payment step. I don't pay for things, so I'll stop here and you can finish it yourself.",
        "hi": "यह पेमेंट का चरण है। मैं भुगतान नहीं करती, इसलिए यहीं रुक रही हूँ, आगे आप खुद कर लीजिए।",
        "mr": "ही पेमेंटची पायरी आहे. मी पैसे भरत नाही, म्हणून इथे थांबते, पुढे तुम्ही स्वतः करा.",
    },
    "browser_open": {"en": "Opening {x}.", "hi": "{x} खोल रही हूँ।", "mr": "{x} उघडते."},
    "browser_search": {"en": "Searching for {x}.", "hi": "{x} ढूँढ रही हूँ।", "mr": "{x} शोधते."},
    "browser_fill": {"en": "Filling in the form.", "hi": "फ़ॉर्म भर रही हूँ।", "mr": "फॉर्म भरते."},
    "speech_model_failed": {
        "en": "I couldn't load my speech model, so I can't hear you right now. Please type your commands. "
              "The first start needs internet to download it.",
        "hi": "मेरा स्पीच मॉडल लोड नहीं हो पाया, इसलिए अभी मैं सुन नहीं सकती। कृपया टाइप कीजिए। पहली बार इसे डाउनलोड करने के लिए इंटरनेट चाहिए।",
        "mr": "माझं स्पीच मॉडेल लोड झालं नाही, म्हणून आत्ता मी ऐकू शकत नाही. कृपया टाइप करा. पहिल्यांदा ते डाउनलोड करायला इंटरनेट लागतं.",
    },
    "mic_lost": {"en": "The microphone was disconnected. I'll keep trying.",
                 "hi": "माइक्रोफ़ोन डिस्कनेक्ट हो गया। मैं कोशिश करती रहूँगी।",
                 "mr": "मायक्रोफोन डिस्कनेक्ट झाला. मी प्रयत्न करत राहीन."},
    "mic_back": {"en": "The microphone is back.", "hi": "माइक्रोफ़ोन वापस आ गया।", "mr": "मायक्रोफोन परत आला."},
    "starting": {"en": "Starting up, one moment.", "hi": "शुरू हो रही हूँ, एक पल।", "mr": "सुरू होत आहे, एक क्षण."},
    "ready": {"en": "Onyx is ready.", "hi": "ओनिक्स तैयार है।", "mr": "ओनिक्स तयार आहे."},
}


def say(key: str, lang: str, **kw) -> str:
    texts = _P.get(key, _P["error"])
    text = texts.get(lang) or texts[config.DEFAULT_LANG]
    return text.format(**kw) if kw else text

