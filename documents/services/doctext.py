"""Fixed wording of a certified translation, in each target language.

Kept apart from the renderers so a translator or lawyer can review and adjust the formulas in one place.
"""

LANGS = ("en", "hy", "ru", "fr", "de")

# language names in the forms each target language needs
EN = {"en": "English", "hy": "Armenian", "ru": "Russian", "fr": "French", "de": "German"}
HY = {"en": "անգլերեն", "hy": "հայերեն", "ru": "ռուսերեն", "fr": "ֆրանսերեն", "de": "գերմաներեն"}
HY_ABL = {"en": "անգլերենից", "hy": "հայերենից", "ru": "ռուսերենից", "fr": "ֆրանսերենից", "de": "գերմաներենից"}
RU_GEN = {"en": "английского", "hy": "армянского", "ru": "русского", "fr": "французского", "de": "немецкого"}
RU_ACC = {"en": "английский", "hy": "армянский", "ru": "русский", "fr": "французский", "de": "немецкий"}
RU_INS = {"en": "английским", "hy": "армянским", "ru": "русским", "fr": "французским", "de": "немецким"}
FR_FROM = {"en": "de l'anglais", "hy": "de l'arménien", "ru": "du russe", "fr": "du français", "de": "de l'allemand"}
FR_TO = {"en": "l'anglais", "hy": "l'arménien", "ru": "le russe", "fr": "le français", "de": "l'allemand"}
DE_DAT = {"en": "Englischen", "hy": "Armenischen", "ru": "Russischen", "fr": "Französischen", "de": "Deutschen"}
DE_ACC = {"en": "Englische", "hy": "Armenische", "ru": "Russische", "fr": "Französische", "de": "Deutsche"}

BLANK = "_______________________"


def translation_from(src, tgt):
    return {
        "en": f"Translation from {EN[src]} into {EN[tgt]}",
        "hy": f"Թարգմանություն {HY_ABL[src]} {HY[tgt]}",
        "ru": f"Перевод с {RU_GEN[src]} языка на {RU_ACC[tgt]} язык",
        "fr": f"Traduction {FR_FROM[src]} vers {FR_TO[tgt]}",
        "de": f"Übersetzung aus dem {DE_DAT[src]} ins {DE_ACC[tgt]}",
    }[tgt]


def translator_statement(src, tgt, name):
    name = name or BLANK
    return {
        "en": f"I, {name}, translator, hereby certify that I am competent to translate from {EN[src]} into "
              f"{EN[tgt]} and that the above is a complete and accurate translation of the attached original "
              f"document.",
        "hy": f"Ես՝ թարգմանիչ {name}, հավաստում եմ, որ վերոնշյալը կից բնօրինակ փաստաթղթի {HY_ABL[src]} "
              f"{HY[tgt]} ամբողջական և ճշգրիտ թարգմանությունն է։",
        "ru": f"Я, переводчик {name}, удостоверяю, что владею {RU_INS[src]} и {RU_INS[tgt]} языками и что "
              f"настоящий перевод с {RU_GEN[src]} языка на {RU_ACC[tgt]} язык выполнен мною полно и точно и "
              f"соответствует прилагаемому оригиналу документа.",
        "fr": f"Je soussigné(e), {name}, traducteur, certifie que la présente traduction {FR_FROM[src]} vers "
              f"{FR_TO[tgt]} est complète et fidèle au document original ci-joint.",
        "de": f"Ich, {name}, Übersetzer, bestätige hiermit, dass die vorstehende Übersetzung aus dem "
              f"{DE_DAT[src]} ins {DE_ACC[tgt]} vollständig und richtig ist und mit dem beigefügten "
              f"Originaldokument übereinstimmt.",
    }[tgt]


def notary_statement(tgt, notary, translator):
    notary, translator = notary or BLANK, translator or BLANK
    return {
        "en": f"I, {notary}, notary, certify the authenticity of the signature of the translator ({translator}) "
              f"above and that the translation has been checked against the original document.",
        "hy": f"Ես՝ նոտար {notary}, վավերացնում եմ վերևում դրված թարգմանչի ({translator}) ստորագրության "
              f"իսկությունը և հավաստում, որ թարգմանությունը համեմատվել է բնօրինակ փաստաթղթի հետ։",
        "ru": f"Я, нотариус {notary}, свидетельствую подлинность подписи переводчика ({translator}), "
              f"проставленной выше. Перевод сверен с оригиналом документа.",
        "fr": f"Je soussigné(e), {notary}, notaire, certifie l'authenticité de la signature du traducteur "
              f"({translator}) apposée ci-dessus et atteste que la traduction a été vérifiée par rapport au "
              f"document original.",
        "de": f"Ich, {notary}, Notar, beglaubige die Echtheit der vorstehenden Unterschrift des Übersetzers "
              f"({translator}) und bestätige, dass die Übersetzung mit dem Originaldokument abgeglichen wurde.",
    }[tgt]


T = {
    "en": {
        "document": "Document", "photo": "[Photograph of the holder]", "mrz": "Machine-readable zone",
        "page": "Page {n} of {m}", "end": "End of translation", "draft": "DRAFT — NOT CERTIFIED",
        "revoked": "CERTIFICATE REVOKED", "translator_heading": "Translator's certification",
        "notary_heading": "Notarial certification", "translator": "Translator", "notary": "Notary",
        "signature": "Signature", "date": "Date", "seal": "L.S.", "seal_label": "Seal",
        "cert_no": "Certificate No.", "e_signature": "Electronic signature (Ed25519)", "key": "Notary key",
        "fingerprint": "Content fingerprint (SHA-256)",
        "verify": "This certification is signed electronically. To check it, scan the QR code or open:",
        "annex": "Annex: copy of the original document", "annex_page": "Original, page {n} of {m}",
        "not_certified": "This translation has not been certified yet.",
        "revoked_note": "This certification was revoked on {date}. Reason: {reason}",
    },
    "hy": {
        "document": "Փաստաթուղթ", "photo": "[Տիրոջ լուսանկարը]", "mrz": "Մեքենայաընթեռնելի գոտի",
        "page": "Էջ {n}/{m}", "end": "Թարգմանության վերջ", "draft": "ՆԱԽԱԳԻԾ — ՎԱՎԵՐԱՑՎԱԾ ՉԷ",
        "revoked": "ՎԿԱՅԱԳԻՐԸ ՉԵՂԱՐԿՎԱԾ Է", "translator_heading": "Թարգմանչի հավաստում",
        "notary_heading": "Նոտարական վավերացում", "translator": "Թարգմանիչ", "notary": "Նոտար",
        "signature": "Ստորագրություն", "date": "Ամսաթիվ", "seal": "Կ.Տ.", "seal_label": "Կնիք",
        "cert_no": "Վկայագրի համար", "e_signature": "Էլեկտրոնային ստորագրություն (Ed25519)",
        "key": "Նոտարի բանալի", "fingerprint": "Բովանդակության հեշ (SHA-256)",
        "verify": "Սույն վավերացումը ստորագրված է էլեկտրոնային եղանակով։ Ստուգելու համար սկանավորեք QR կոդը "
                  "կամ բացեք՝",
        "annex": "Հավելված՝ բնօրինակ փաստաթղթի պատճեն", "annex_page": "Բնօրինակ, էջ {n}/{m}",
        "not_certified": "Թարգմանությունը դեռ վավերացված չէ։",
        "revoked_note": "Սույն վավերացումը չեղարկվել է {date}։ Պատճառը՝ {reason}",
    },
    "ru": {
        "document": "Документ", "photo": "[Фотография владельца]", "mrz": "Машиночитаемая зона",
        "page": "Страница {n} из {m}", "end": "Конец перевода", "draft": "ПРОЕКТ — НЕ ЗАВЕРЕНО",
        "revoked": "УДОСТОВЕРЕНИЕ ОТОЗВАНО", "translator_heading": "Удостоверение переводчика",
        "notary_heading": "Нотариальное удостоверение", "translator": "Переводчик", "notary": "Нотариус",
        "signature": "Подпись", "date": "Дата", "seal": "М.П.", "seal_label": "Печать",
        "cert_no": "Номер удостоверения", "e_signature": "Электронная подпись (Ed25519)", "key": "Ключ нотариуса",
        "fingerprint": "Отпечаток содержания (SHA-256)",
        "verify": "Настоящее удостоверение подписано электронной подписью. Для проверки отсканируйте QR-код "
                  "или откройте:",
        "annex": "Приложение: копия оригинала документа", "annex_page": "Оригинал, страница {n} из {m}",
        "not_certified": "Перевод ещё не заверен.",
        "revoked_note": "Удостоверение отозвано {date}. Причина: {reason}",
    },
    "fr": {
        "document": "Document", "photo": "[Photographie du titulaire]", "mrz": "Zone de lecture automatique",
        "page": "Page {n} sur {m}", "end": "Fin de la traduction", "draft": "PROJET — NON CERTIFIÉ",
        "revoked": "CERTIFICATION RÉVOQUÉE", "translator_heading": "Attestation du traducteur",
        "notary_heading": "Certification notariale", "translator": "Traducteur", "notary": "Notaire",
        "signature": "Signature", "date": "Date", "seal": "L.S.", "seal_label": "Sceau",
        "cert_no": "N° de certification", "e_signature": "Signature électronique (Ed25519)",
        "key": "Clé du notaire", "fingerprint": "Empreinte du contenu (SHA-256)",
        "verify": "La présente certification est signée électroniquement. Pour la vérifier, scannez le code QR "
                  "ou ouvrez :",
        "annex": "Annexe : copie du document original", "annex_page": "Original, page {n} sur {m}",
        "not_certified": "Cette traduction n'est pas encore certifiée.",
        "revoked_note": "Cette certification a été révoquée le {date}. Motif : {reason}",
    },
    "de": {
        "document": "Dokument", "photo": "[Lichtbild des Inhabers]", "mrz": "Maschinenlesbare Zone",
        "page": "Seite {n} von {m}", "end": "Ende der Übersetzung", "draft": "ENTWURF — NICHT BEGLAUBIGT",
        "revoked": "BEGLAUBIGUNG WIDERRUFEN", "translator_heading": "Bestätigung des Übersetzers",
        "notary_heading": "Notarielle Beglaubigung", "translator": "Übersetzer", "notary": "Notar",
        "signature": "Unterschrift", "date": "Datum", "seal": "L.S.", "seal_label": "Siegel",
        "cert_no": "Beglaubigungsnr.", "e_signature": "Elektronische Signatur (Ed25519)",
        "key": "Schlüssel des Notars", "fingerprint": "Inhalts-Fingerabdruck (SHA-256)",
        "verify": "Diese Beglaubigung ist elektronisch signiert. Zur Prüfung den QR-Code scannen oder öffnen:",
        "annex": "Anlage: Kopie des Originaldokuments", "annex_page": "Original, Seite {n} von {m}",
        "not_certified": "Diese Übersetzung ist noch nicht beglaubigt.",
        "revoked_note": "Diese Beglaubigung wurde am {date} widerrufen. Grund: {reason}",
    },
}
