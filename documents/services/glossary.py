"""Controlled legal / administrative terminology (en, hy, ru, fr, de).

The glossary is applied before any machine translation so that recurring
institutional terms are always rendered the same way, which is what a sworn
translator and notary expect. Extend it as reviewers correct output.
"""
TERMS = [
    # institutions
    {"en": "Republic of Armenia", "hy": "Հայաստանի Հանրապետություն", "ru": "Республика Армения",
     "fr": "République d'Arménie", "de": "Republik Armenien"},
    {"en": "Ministry of Internal Affairs", "hy": "Ներքին գործերի նախարարություն", "ru": "Министерство внутренних дел",
     "fr": "Ministère de l'Intérieur", "de": "Innenministerium"},
    {"en": "Police of the Republic of Armenia", "hy": "ՀՀ ոստիկանություն", "ru": "Полиция Республики Армения",
     "fr": "Police de la République d'Arménie", "de": "Polizei der Republik Armenien"},
    {"en": "Passport and Visa Department", "hy": "Անձնագրային և վիզաների վարչություն",
     "ru": "Паспортно-визовое управление", "fr": "Service des passeports et des visas",
     "de": "Pass- und Visaabteilung"},
    {"en": "Civil Registry Office", "hy": "Քաղաքացիական կացության ակտերի գրանցման գործակալություն",
     "ru": "Отдел ЗАГС", "fr": "Service de l'état civil", "de": "Standesamt"},
    {"en": "Ministry of Justice", "hy": "Արդարադատության նախարարություն", "ru": "Министерство юстиции",
     "fr": "Ministère de la Justice", "de": "Justizministerium"},
    {"en": "Cadastre Committee", "hy": "Կադաստրի կոմիտե", "ru": "Комитет кадастра", "fr": "Comité du cadastre",
     "de": "Katasterkomitee"},
    {"en": "Real Property Cadastre", "hy": "Անշարժ գույքի կադաստր", "ru": "Кадастр недвижимости",
     "fr": "Cadastre immobilier", "de": "Liegenschaftskataster"},
    {"en": "Ministry of Foreign Affairs", "hy": "Արտաքին գործերի նախարարություն", "ru": "Министерство иностранных дел",
     "fr": "Ministère des Affaires étrangères", "de": "Auswärtiges Amt"},
    # property terms
    {"en": "Ownership", "hy": "Սեփականության իրավունք", "ru": "Право собственности", "fr": "Pleine propriété",
     "de": "Eigentum"},
    {"en": "Joint ownership", "hy": "Համատեղ սեփականություն", "ru": "Совместная собственность",
     "fr": "Copropriété", "de": "Miteigentum"},
    {"en": "Residential apartment", "hy": "Բնակարան", "ru": "Жилая квартира", "fr": "Appartement d'habitation",
     "de": "Wohnung"},
    {"en": "Residential house", "hy": "Բնակելի տուն", "ru": "Жилой дом", "fr": "Maison d'habitation",
     "de": "Wohnhaus"},
    {"en": "Land plot", "hy": "Հողամաս", "ru": "Земельный участок", "fr": "Terrain", "de": "Grundstück"},
    {"en": "Non-residential premises", "hy": "Ոչ բնակելի տարածք", "ru": "Нежилое помещение",
     "fr": "Locaux non résidentiels", "de": "Gewerberaum"},
    {"en": "Street", "hy": "փողոց", "ru": "улица", "fr": "rue", "de": "Straße"},
    {"en": "Avenue", "hy": "պողոտա", "ru": "проспект", "fr": "avenue", "de": "Allee"},
    {"en": "Apartment", "hy": "բնակարան", "ru": "квартира", "fr": "appartement", "de": "Wohnung"},
    {"en": "Building", "hy": "շենք", "ru": "дом", "fr": "immeuble", "de": "Gebäude"},
    {"en": "District", "hy": "վարչական շրջան", "ru": "район", "fr": "district", "de": "Bezirk"},
    # places
    {"en": "Yerevan", "hy": "Երևան", "ru": "Ереван", "fr": "Erevan", "de": "Jerewan"},
    {"en": "Gyumri", "hy": "Գյումրի", "ru": "Гюмри", "fr": "Gyumri", "de": "Gjumri"},
    {"en": "Vanadzor", "hy": "Վանաձոր", "ru": "Ванадзор", "fr": "Vanadzor", "de": "Wanadsor"},
    {"en": "Armenia", "hy": "Հայաստան", "ru": "Армения", "fr": "Arménie", "de": "Armenien"},
    {"en": "Moscow", "hy": "Մոսկվա", "ru": "Москва", "fr": "Moscou", "de": "Moskau"},
    {"en": "Russia", "hy": "Ռուսաստան", "ru": "Россия", "fr": "Russie", "de": "Russland"},
    {"en": "Paris", "hy": "Փարիզ", "ru": "Париж", "fr": "Paris", "de": "Paris"},
    {"en": "Toulouse", "hy": "Թուլուզ", "ru": "Тулуза", "fr": "Toulouse", "de": "Toulouse"},
    {"en": "France", "hy": "Ֆրանսիա", "ru": "Франция", "fr": "France", "de": "Frankreich"},
    {"en": "Berlin", "hy": "Բեռլին", "ru": "Берлин", "fr": "Berlin", "de": "Berlin"},
    {"en": "Germany", "hy": "Գերմանիա", "ru": "Германия", "fr": "Allemagne", "de": "Deutschland"},
    {"en": "Kentron", "hy": "Կենտրոն", "ru": "Кентрон", "fr": "Kentron", "de": "Kentron"},
    {"en": "Arabkir", "hy": "Արաբկիր", "ru": "Арабкир", "fr": "Arabkir", "de": "Arabkir"},
    # boilerplate on certificates
    {"en": "Signature", "hy": "Ստորագրություն", "ru": "Подпись", "fr": "Signature", "de": "Unterschrift"},
    {"en": "Seal", "hy": "Կնիք", "ru": "Печать", "fr": "Sceau", "de": "Siegel"},
    {"en": "Place of seal", "hy": "Կ.Տ.", "ru": "М.П.", "fr": "Cachet", "de": "Siegel"},
    {"en": "Head of the registry office", "hy": "ՔԿԱԳ բաժնի պետ", "ru": "Руководитель органа ЗАГС",
     "fr": "Officier de l'état civil", "de": "Standesbeamter"},
    {"en": "Registrar", "hy": "Գրանցող", "ru": "Регистратор", "fr": "Conservateur", "de": "Registerführer"},
    {"en": "This certificate is issued for submission to the competent authorities",
     "hy": "Վկայականը տրվում է իրավասու մարմիններին ներկայացնելու համար",
     "ru": "Свидетельство выдано для предъявления в компетентные органы",
     "fr": "Le présent certificat est délivré pour être produit auprès des autorités compétentes",
     "de": "Diese Bescheinigung wird zur Vorlage bei den zuständigen Behörden ausgestellt"},
    {"en": "Certificate of state registration of rights", "hy": "Իրավունքների պետական գրանցման վկայական",
     "ru": "Свидетельство о государственной регистрации прав", "fr": "Certificat d'enregistrement des droits",
     "de": "Bescheinigung über die Eintragung von Rechten"},
    {"en": "Certificate of Birth", "hy": "Ծննդյան վկայական", "ru": "Свидетельство о рождении",
     "fr": "Acte de naissance", "de": "Geburtsurkunde"},
    {"en": "Birth Certificate", "hy": "Ծննդյան վկայական", "ru": "Свидетельство о рождении",
     "fr": "Acte de naissance", "de": "Geburtsurkunde"},
    {"en": "Passport", "hy": "Անձնագիր", "ru": "Паспорт", "fr": "Passeport", "de": "Reisepass"},
    {"en": "Certificate of Title", "hy": "Սեփականության վկայական", "ru": "Свидетельство о праве собственности",
     "fr": "Titre de propriété", "de": "Eigentumsurkunde"},
    {"en": "Type", "hy": "Տեսակ", "ru": "Тип", "fr": "Type", "de": "Typ"},
    {"en": "Country code", "hy": "Երկրի ծածկագիր", "ru": "Код государства", "fr": "Code du pays",
     "de": "Ländercode"},
]

# ---- added in v4: administrative units, civil-registry and passport vocabulary --------------------------
TERMS += [
    # Armenian regions (marzer) and Yerevan districts
    {"en": "Shirak", "hy": "Շիրակ", "ru": "Ширак", "fr": "Shirak", "de": "Schirak"},
    {"en": "Lori", "hy": "Լոռի", "ru": "Лори", "fr": "Lorri", "de": "Lori"},
    {"en": "Kotayk", "hy": "Կոտայք", "ru": "Котайк", "fr": "Kotayk", "de": "Kotajk"},
    {"en": "Ararat", "hy": "Արարատ", "ru": "Арарат", "fr": "Ararat", "de": "Ararat"},
    {"en": "Armavir", "hy": "Արմավիր", "ru": "Армавир", "fr": "Armavir", "de": "Armawir"},
    {"en": "Aragatsotn", "hy": "Արագածոտն", "ru": "Арагацотн", "fr": "Aragatsotn", "de": "Aragazotn"},
    {"en": "Gegharkunik", "hy": "Գեղարքունիք", "ru": "Гегаркуник", "fr": "Gegharkunik", "de": "Gegharkunik"},
    {"en": "Syunik", "hy": "Սյունիք", "ru": "Сюник", "fr": "Syunik", "de": "Sjunik"},
    {"en": "Vayots Dzor", "hy": "Վայոց ձոր", "ru": "Вайоц Дзор", "fr": "Vayots Dzor", "de": "Wajoz Dsor"},
    {"en": "Tavush", "hy": "Տավուշ", "ru": "Тавуш", "fr": "Tavush", "de": "Tawusch"},
    {"en": "Ajapnyak", "hy": "Աջափնյակ", "ru": "Ачапняк"},
    {"en": "Avan", "hy": "Ավան", "ru": "Аван"},
    {"en": "Davtashen", "hy": "Դավթաշեն", "ru": "Давташен"},
    {"en": "Erebuni", "hy": "Էրեբունի", "ru": "Эребуни"},
    {"en": "Kanaker-Zeytun", "hy": "Քանաքեր-Զեյթուն", "ru": "Канакер-Зейтун"},
    {"en": "Malatia-Sebastia", "hy": "Մալաթիա-Սեբաստիա", "ru": "Малатия-Себастия"},
    {"en": "Nor Nork", "hy": "Նոր Նորք", "ru": "Нор-Норк"},
    {"en": "Nork-Marash", "hy": "Նորք-Մարաշ", "ru": "Норк-Мараш"},
    {"en": "Nubarashen", "hy": "Նուբարաշեն", "ru": "Нубарашен"},
    {"en": "Shengavit", "hy": "Շենգավիթ", "ru": "Шенгавит"},
    {"en": "Abovyan", "hy": "Աբովյան", "ru": "Абовян", "fr": "Abovian", "de": "Abowjan"},
    {"en": "Vagharshapat", "hy": "Վաղարշապատ", "ru": "Вагаршапат", "fr": "Vagharshapat", "de": "Wagharschapat"},
    {"en": "Kapan", "hy": "Կապան", "ru": "Капан", "fr": "Kapan", "de": "Kapan"},
    {"en": "Hrazdan", "hy": "Հրազդան", "ru": "Раздан", "fr": "Hrazdan", "de": "Hrasdan"},
    # address vocabulary
    {"en": "Region", "hy": "մարզ", "ru": "область", "fr": "région", "de": "Provinz"},
    {"en": "City", "hy": "քաղաք", "ru": "город", "fr": "ville", "de": "Stadt"},
    {"en": "Village", "hy": "գյուղ", "ru": "село", "fr": "village", "de": "Dorf"},
    {"en": "Community", "hy": "համայնք", "ru": "община", "fr": "communauté", "de": "Gemeinde"},
    {"en": "Lane", "hy": "նրբանցք", "ru": "переулок", "fr": "ruelle", "de": "Gasse"},
    {"en": "Blind alley", "hy": "փակուղի", "ru": "тупик", "fr": "impasse", "de": "Sackgasse"},
    {"en": "House", "hy": "տուն", "ru": "дом", "fr": "maison", "de": "Haus"},
    {"en": "Floor", "hy": "հարկ", "ru": "этаж", "fr": "étage", "de": "Stockwerk"},
    # institutions
    {"en": "Migration and Citizenship Service", "hy": "Միգրացիայի և քաղաքացիության ծառայություն",
     "ru": "Служба миграции и гражданства", "fr": "Service des migrations et de la citoyenneté",
     "de": "Dienst für Migration und Staatsbürgerschaft"},
    {"en": "Ministry of Internal Affairs of the Republic of Armenia",
     "hy": "Հայաստանի Հանրապետության ներքին գործերի նախարարություն",
     "ru": "Министерство внутренних дел Республики Армения",
     "fr": "Ministère de l'Intérieur de la République d'Arménie",
     "de": "Innenministerium der Republik Armenien"},
    {"en": "Ministry of Justice of the Republic of Armenia",
     "hy": "Հայաստանի Հանրապետության արդարադատության նախարարություն",
     "ru": "Министерство юстиции Республики Армения",
     "fr": "Ministère de la Justice de la République d'Arménie",
     "de": "Justizministerium der Republik Armenien"},
    {"en": "Civil Status Acts Registration Agency", "hy": "Քաղաքացիական կացության ակտերի գրանցման գործակալություն",
     "ru": "Агентство регистрации актов гражданского состояния", "fr": "Agence d'enregistrement des actes d'état civil",
     "de": "Agentur für die Registrierung von Personenstandsurkunden"},
    {"en": "Cadastre Committee of the Republic of Armenia", "hy": "Հայաստանի Հանրապետության կադաստրի կոմիտե",
     "ru": "Комитет кадастра Республики Армения", "fr": "Comité du cadastre de la République d'Arménie",
     "de": "Katasterkomitee der Republik Armenien"},
    {"en": "Notary", "hy": "Նոտար", "ru": "Нотариус", "fr": "Notaire", "de": "Notar"},
    {"en": "Apostille", "hy": "Ապոստիլ", "ru": "Апостиль", "fr": "Apostille", "de": "Apostille"},
    # passport / civil registry phrases
    {"en": "Photo", "hy": "Լուսանկար", "ru": "Фотография", "fr": "Photo", "de": "Lichtbild"},
    {"en": "Holder's signature", "hy": "Տիրոջ ստորագրություն", "ru": "Подпись владельца",
     "fr": "Signature du titulaire", "de": "Unterschrift des Inhabers"},
    {"en": "Valid until", "hy": "Վավեր է մինչև", "ru": "Действителен до", "fr": "Valable jusqu'au", "de": "Gültig bis"},
    {"en": "Date of issue", "hy": "Տրման ամսաթիվ", "ru": "Дата выдачи", "fr": "Date de délivrance",
     "de": "Ausstellungsdatum"},
    {"en": "Issued by", "hy": "Տրված է", "ru": "Кем выдан", "fr": "Délivré par", "de": "Ausgestellt von"},
    {"en": "Copy", "hy": "Պատճեն", "ru": "Копия", "fr": "Copie", "de": "Abschrift"},
    {"en": "Duplicate", "hy": "Կրկնօրինակ", "ru": "Повторное", "fr": "Duplicata", "de": "Zweitschrift"},
    {"en": "Male", "hy": "Արական", "ru": "Мужской", "fr": "Masculin", "de": "Männlich"},
    {"en": "Female", "hy": "Իգական", "ru": "Женский", "fr": "Féminin", "de": "Weiblich"},
    {"en": "Citizen of the Republic of Armenia", "hy": "Հայաստանի Հանրապետության քաղաքացի",
     "ru": "Гражданин Республики Армения", "fr": "Citoyen de la République d'Arménie",
     "de": "Staatsbürger der Republik Armenien"},
    {"en": "Record of birth", "hy": "Ծննդյան ակտային գրառում", "ru": "Запись акта о рождении",
     "fr": "Acte de naissance", "de": "Geburtseintrag"},
    {"en": "Record of marriage", "hy": "Ամուսնության ակտային գրառում", "ru": "Запись акта о заключении брака",
     "fr": "Acte de mariage", "de": "Eheeintrag"},
    {"en": "Certificate of Marriage", "hy": "Ամուսնության վկայական", "ru": "Свидетельство о заключении брака",
     "fr": "Acte de mariage", "de": "Eheurkunde"},
    {"en": "Marriage Certificate", "hy": "Ամուսնության վկայական", "ru": "Свидетельство о заключении брака",
     "fr": "Acte de mariage", "de": "Eheurkunde"},
    {"en": "Identity Card", "hy": "Նույնականացման քարտ", "ru": "Удостоверение личности",
     "fr": "Carte d'identité", "de": "Personalausweis"},
    {"en": "Real Property Cadastre", "hy": "Անշարժ գույքի կադաստր", "ru": "Кадастр недвижимости",
     "fr": "Cadastre immobilier", "de": "Liegenschaftskataster"},
    {"en": "Certificate of Title", "hy": "Սեփականության վկայական", "ru": "Свидетельство о праве собственности",
     "fr": "Titre de propriété", "de": "Eigentumsurkunde"},
    {"en": "Square metres", "hy": "քառակուսի մետր", "ru": "квадратных метров", "fr": "mètres carrés",
     "de": "Quadratmeter"},
]


def _key(s):
    return " ".join(s.lower().split())


_INDEX = {}
for _row in TERMS:
    for _lang, _text in _row.items():
        _INDEX.setdefault((_lang, _key(_text)), _row)


def lookup(text, source_lang, target_lang):
    row = _INDEX.get((source_lang, _key(text)))
    if row is None:
        # glossary terms are often printed in English on bilingual certificates
        row = _INDEX.get(("en", _key(text)))
    return row.get(target_lang) if row else None


def phrases_for(source_lang):
    """All glossary phrases of a language, longest first (for in-sentence replacement)."""
    out = [(row[source_lang], row) for row in TERMS if source_lang in row]
    return sorted(out, key=lambda t: -len(t[0]))


def terms_in(texts, source_lang, target_lang):
    """Glossary entries whose source phrase occurs in any of the texts (to pin terminology for MT engines)."""
    import re
    blob = " \n ".join(t for t in texts if t).lower()
    out = []
    for phrase, row in phrases_for(source_lang):
        if target_lang in row and re.search(rf"(?<!\w){re.escape(phrase.lower())}(?!\w)", blob):
            out.append((phrase, row[target_lang]))
    return out
