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
    "cancelled": {"en": "Okay, I won't.", "hi": "ठीक है, नहीं करूँगी।", "mr": "ठीक आहे, करणार नाही."},
    "ready": {"en": "Onyx is ready.", "hi": "ओनिक्स तैयार है।", "mr": "ओनिक्स तयार आहे."},
}


def say(key: str, lang: str) -> str:
    texts = _P.get(key, _P["error"])
    return texts.get(lang) or texts[config.DEFAULT_LANG]


# Questions before risky actions. {x} placeholders are the tool's arguments.
CONFIRM = {
    "delete_file": {
        "en": "Should I move {path} to the Recycle Bin? Say yes or no.",
        "hi": "क्या मैं {path} को रीसायकल बिन में डाल दूँ? हाँ या ना बोलिए।",
        "mr": "मी {path} रीसायकल बिनमध्ये टाकू का? हो किंवा नाही सांगा.",
    },
    "sleep_pc": {
        "en": "Should I put the PC to sleep? Say yes or no.",
        "hi": "क्या मैं पीसी को स्लीप में डाल दूँ? हाँ या ना?",
        "mr": "पीसी स्लीपमध्ये टाकू का? हो किंवा नाही?",
    },
    "wifi": {
        "en": "Should I turn Wi-Fi off? You'll lose internet. Yes or no?",
        "hi": "क्या मैं वाई-फ़ाई बंद कर दूँ? इंटरनेट चला जाएगा। हाँ या ना?",
        "mr": "वाय-फाय बंद करू का? इंटरनेट जाईल. हो किंवा नाही?",
    },
    "open_file": {
        "en": "{path} is a program. Should I run it? Yes or no?",
        "hi": "{path} एक प्रोग्राम है। क्या मैं इसे चलाऊँ? हाँ या ना?",
        "mr": "{path} हा प्रोग्राम आहे. तो चालवू का? हो किंवा नाही?",
    },
    "click_on": {
        "en": "Should I click {target} on the screen? Yes or no?",
        "hi": "क्या मैं स्क्रीन पर {target} पर क्लिक करूँ? हाँ या ना?",
        "mr": "स्क्रीनवर {target} वर क्लिक करू का? हो किंवा नाही?",
    },
}


def confirm_question(tool: str, args: dict, english: str, lang: str) -> str:
    """The spoken question; falls back to the tool's English description."""
    from pathlib import Path
    shown = {k: (Path(str(v)).name if k == "path" else v) for k, v in args.items()}  # names, not full paths
    t = CONFIRM.get(tool)
    if t:
        try:
            return (t.get(lang) or t["en"]).format(**shown)
        except (KeyError, IndexError):
            pass
    return f"Should I {english}? Say yes or no."
