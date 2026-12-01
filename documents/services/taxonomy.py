"""Knowledge-engineering layer: a taxonomy of standard legal certificates.

Each ``DocumentSchema`` captures what a human translator "knows" about a
document class:

* classification cues (title keywords in each language, structural markers
  such as a passport MRZ),
* the fields it contains, their semantic *kind* (which decides how a value is
  translated: names are transliterated, dates are re-formatted, numbers are
  copied verbatim, free text goes to machine translation),
* the label anchors that announce each field in every supported language,
* the layout zone where the field normally sits on the page (relative
  coordinates, 0..1), used to break ties between candidate lines and to lay
  the translated template out in the same position,
* the authoritative target-language label, so field labels are never sent
  through machine translation.

Adding a new certificate type means adding one ``DocumentSchema`` here; no
pipeline code changes.
"""
from dataclasses import dataclass, field
from typing import Optional

LANGS = ("en", "hy", "ru", "fr", "de")


def L(en, hy, ru, fr, de):
    return {"en": en, "hy": hy, "ru": ru, "fr": fr, "de": de}


@dataclass(frozen=True)
class FieldSpec:
    key: str
    kind: str                      # name | date | id | sex | place | country | text | area
    labels: dict                   # authoritative display label per language
    anchors: dict = field(default_factory=dict)  # extra anchor variants per language
    zone: Optional[tuple] = None   # (x0, y0, x1, y1) relative layout zone
    required: bool = False
    pattern: Optional[str] = None  # regex the value should satisfy

    def anchors_for(self, lang):
        out = [self.labels.get(lang, "")] + list(self.anchors.get(lang, []))
        return [a.lower() for a in out if a]


@dataclass(frozen=True)
class DocumentSchema:
    slug: str
    titles: dict
    keywords: dict                 # lang -> list of classification phrases
    fields: tuple
    has_mrz: bool = False
    description: str = ""
    mrz_format: str = "TD3"

    def field(self, key):
        for f in self.fields:
            if f.key == key:
                return f
        raise KeyError(key)

    def as_dict(self):
        return {
            "slug": self.slug,
            "titles": self.titles,
            "description": self.description,
            "has_mrz": self.has_mrz,
            "fields": [
                {"key": f.key, "kind": f.kind, "required": f.required, "zone": f.zone, "labels": f.labels}
                for f in self.fields
            ],
        }


# ---------------------------------------------------------------- shared fields
DATE_OF_BIRTH = FieldSpec(
    "date_of_birth", "date",
    L("Date of birth", "Ծննդյան ամսաթիվ", "Дата рождения", "Date de naissance", "Geburtsdatum"),
    anchors={"en": ["birth date", "born on"], "de": ["geburtstag"], "hy": ["ծննդյան օր"]},
    zone=(0.30, 0.30, 1.0, 0.60), required=True,
)
PLACE_OF_BIRTH = FieldSpec(
    "place_of_birth", "place",
    L("Place of birth", "Ծննդավայր", "Место рождения", "Lieu de naissance", "Geburtsort"),
    anchors={"en": ["born in", "birthplace"], "hy": ["ծննդյան վայր"]},
    zone=(0.30, 0.35, 1.0, 0.70),
)
SEX = FieldSpec(
    "sex", "sex",
    L("Sex", "Սեռ", "Пол", "Sexe", "Geschlecht"),
    anchors={"en": ["gender"]},
    zone=(0.30, 0.30, 1.0, 0.65),
)

# ---------------------------------------------------------------- passport
PASSPORT = DocumentSchema(
    slug="passport",
    titles=L("Passport", "Անձնագիր", "Паспорт", "Passeport", "Reisepass"),
    description="ICAO 9303 TD3 passport data page (visual zone + machine readable zone).",
    has_mrz=True,
    keywords={
        "en": ["passport", "type/type", "country code"],
        "hy": ["անձնագիր", "հայաստանի հանրապետություն"],
        "ru": ["паспорт"],
        "fr": ["passeport"],
        "de": ["reisepass"],
    },
    fields=(
        FieldSpec("passport_type", "id", L("Type", "Տեսակ", "Тип", "Type", "Typ"),
                  zone=(0.30, 0.05, 0.55, 0.20)),
        FieldSpec("document_number", "id",
                  L("Passport No.", "Անձնագրի համար", "Номер паспорта", "N° du passeport", "Pass-Nr."),
                  anchors={"en": ["passport no", "passport number", "document no", "document number"],
                           "fr": ["passeport n", "numéro du passeport"], "de": ["passnummer"], "ru": ["№ паспорта"]},
                  zone=(0.60, 0.05, 1.0, 0.25), required=True, pattern=r"^[A-Z0-9<]{5,12}$"),
        FieldSpec("surname", "name",
                  L("Surname", "Ազգանուն", "Фамилия", "Nom", "Name"),
                  anchors={"en": ["last name", "family name"], "de": ["familienname"]},
                  zone=(0.30, 0.12, 1.0, 0.35), required=True),
        FieldSpec("given_names", "name",
                  L("Given names", "Անուն", "Имя", "Prénoms", "Vornamen"),
                  anchors={"en": ["given name", "first name", "first names"], "fr": ["prénom"], "de": ["vorname"],
                           "ru": ["имена"]},
                  zone=(0.30, 0.18, 1.0, 0.40), required=True),
        FieldSpec("nationality", "country",
                  L("Nationality", "Քաղաքացիություն", "Гражданство", "Nationalité", "Staatsangehörigkeit"),
                  anchors={"en": ["citizenship"], "ru": ["национальность"]},
                  zone=(0.30, 0.25, 1.0, 0.45)),
        DATE_OF_BIRTH,
        SEX,
        PLACE_OF_BIRTH,
        FieldSpec("date_of_issue", "date",
                  L("Date of issue", "Տրման ամսաթիվ", "Дата выдачи", "Date de délivrance", "Ausstellungsdatum"),
                  anchors={"en": ["issue date", "issued on"], "de": ["datum der ausstellung"]},
                  zone=(0.30, 0.45, 1.0, 0.80)),
        FieldSpec("date_of_expiry", "date",
                  L("Date of expiry", "Վավերականության ժամկետ", "Дата окончания срока действия",
                    "Date d'expiration", "Gültig bis"),
                  anchors={"en": ["expiry date", "date of expiration", "valid until"], "ru": ["действителен до"],
                           "hy": ["ուժի մեջ է մինչև"]},
                  zone=(0.30, 0.50, 1.0, 0.85), required=True),
        FieldSpec("authority", "text",
                  L("Authority", "Տվող մարմին", "Орган, выдавший документ", "Autorité", "Behörde"),
                  anchors={"en": ["issuing authority", "issued by"], "ru": ["кем выдан"], "hy": ["տրված է"]},
                  zone=(0.30, 0.55, 1.0, 0.85)),
        FieldSpec("issuing_state", "country",
                  L("Issuing state", "Տվող պետություն", "Государство выдачи", "État émetteur", "Ausstellungsstaat"),
                  anchors={"en": ["country code", "code of issuing state"]},
                  zone=(0.30, 0.05, 0.70, 0.20)),
    ),
)

# ---------------------------------------------------------------- birth certificate
BIRTH_CERTIFICATE = DocumentSchema(
    slug="birth_certificate",
    titles=L("Birth Certificate", "Ծննդյան վկայական", "Свидетельство о рождении", "Acte de naissance",
             "Geburtsurkunde"),
    description="Civil-registry certificate of birth (ZAGS / ՔԿԱԳ / état civil style).",
    keywords={
        "en": ["birth certificate", "certificate of birth", "born on"],
        "hy": ["ծննդյան վկայական", "քաղաքացիական կացության"],
        "ru": ["свидетельство о рождении", "загс"],
        "fr": ["acte de naissance", "état civil"],
        "de": ["geburtsurkunde", "standesamt"],
    },
    fields=(
        FieldSpec("child_name", "name",
                  L("Full name of child", "Երեխայի անուն, ազգանուն", "Ф.И.О. ребёнка", "Nom de l'enfant",
                    "Name des Kindes"),
                  anchors={"en": ["name of child", "child's name", "full name"],
                           "ru": ["фамилия, имя, отчество", "ф.и.о."], "hy": ["անուն, ազգանուն, հայրանուն"]},
                  zone=(0.0, 0.15, 1.0, 0.35), required=True),
        DATE_OF_BIRTH,
        PLACE_OF_BIRTH,
        SEX,
        FieldSpec("father_name", "name",
                  L("Father", "Հայր", "Отец", "Père", "Vater"),
                  anchors={"en": ["father's name", "name of father"]},
                  zone=(0.0, 0.40, 1.0, 0.70)),
        FieldSpec("mother_name", "name",
                  L("Mother", "Մայր", "Мать", "Mère", "Mutter"),
                  anchors={"en": ["mother's name", "name of mother"]},
                  zone=(0.0, 0.45, 1.0, 0.75)),
        FieldSpec("registration_number", "id",
                  L("Record No.", "Ակտային գրառման համար", "Номер записи акта", "N° d'acte", "Registernummer"),
                  anchors={"en": ["registration no", "registration number", "record no", "record number",
                                  "certificate no"],
                           "ru": ["запись акта о рождении №", "номер записи"], "hy": ["գրանցման համար"]},
                  zone=(0.0, 0.65, 1.0, 0.95), required=True),
        FieldSpec("date_of_registration", "date",
                  L("Date of registration", "Գրանցման ամսաթիվ", "Дата регистрации", "Date d'enregistrement",
                    "Datum der Eintragung"),
                  anchors={"en": ["registered on", "date registered"]},
                  zone=(0.0, 0.65, 1.0, 0.95)),
        FieldSpec("issuing_authority", "text",
                  L("Registry office", "ՔԿԱԳ մարմին", "Орган ЗАГС", "Officier de l'état civil", "Standesamt"),
                  anchors={"en": ["issued by", "civil registry office"],
                           "hy": ["քաղաքացիական կացության ակտերի գրանցման մարմին"],
                           "ru": ["место государственной регистрации"]},
                  zone=(0.0, 0.70, 1.0, 1.0)),
    ),
)

# ---------------------------------------------------------------- property deed
PROPERTY_DEED = DocumentSchema(
    slug="property_deed",
    titles=L("Certificate of Title to Real Property",
             "Անշարժ գույքի նկատմամբ իրավունքների պետական գրանցման վկայական",
             "Свидетельство о государственной регистрации права", "Titre de propriété", "Eigentumsurkunde"),
    description="Title deed / certificate of state registration of property rights.",
    keywords={
        "en": ["deed", "certificate of title", "title deed", "real property", "cadastral", "state registration"],
        "hy": ["անշարժ գույք", "կադաստր", "սեփականության իրավունք"],
        "ru": ["государственной регистрации права", "кадастровый", "недвижимого имущества"],
        "fr": ["titre de propriété", "cadastr", "acte de vente"],
        "de": ["grundbuch", "eigentumsurkunde", "flurstück"],
    },
    fields=(
        FieldSpec("certificate_number", "id",
                  L("Certificate No.", "Վկայականի համար", "Номер свидетельства", "N° du titre", "Urkundennummer"),
                  anchors={"en": ["title number", "deed no", "deed number", "certificate number"]},
                  zone=(0.0, 0.05, 1.0, 0.25), required=True),
        FieldSpec("owner_name", "name",
                  L("Owner", "Սեփականատեր", "Собственник", "Propriétaire", "Eigentümer"),
                  anchors={"en": ["right holder", "grantee", "registered owner"], "ru": ["правообладатель"],
                           "hy": ["իրավատեր"]},
                  zone=(0.0, 0.20, 1.0, 0.45), required=True),
        FieldSpec("property_address", "place",
                  L("Property address", "Գույքի հասցե", "Адрес объекта", "Adresse du bien", "Anschrift des Objekts"),
                  anchors={"en": ["address of property", "address", "location"], "ru": ["адрес"], "hy": ["հասցե"],
                           "fr": ["adresse"], "de": ["anschrift", "lage"]},
                  zone=(0.0, 0.25, 1.0, 0.55), required=True),
        FieldSpec("cadastral_number", "id",
                  L("Cadastral number", "Կադաստրային ծածկագիր", "Кадастровый номер", "Référence cadastrale",
                    "Katasternummer"),
                  anchors={"en": ["cadastral code", "parcel number", "parcel id"], "de": ["flurstück"]},
                  zone=(0.0, 0.30, 1.0, 0.60), required=True),
        FieldSpec("property_type", "text",
                  L("Type of property", "Նպատակային նշանակություն", "Назначение", "Nature du bien", "Nutzungsart"),
                  anchors={"en": ["property type", "intended use", "purpose"], "ru": ["вид объекта"]},
                  zone=(0.0, 0.35, 1.0, 0.65)),
        FieldSpec("area", "area",
                  L("Area", "Մակերես", "Площадь", "Superficie", "Fläche"),
                  anchors={"en": ["total area", "floor area"], "ru": ["общая площадь"], "hy": ["ընդհանուր մակերես"],
                           "fr": ["surface"]},
                  zone=(0.0, 0.40, 1.0, 0.70)),
        FieldSpec("right_type", "text",
                  L("Type of right", "Իրավունքի տեսակ", "Вид права", "Nature du droit", "Art des Rechts"),
                  anchors={"en": ["right type", "nature of right"]},
                  zone=(0.0, 0.45, 1.0, 0.75)),
        FieldSpec("date_of_registration", "date",
                  L("Date of registration", "Գրանցման ամսաթիվ", "Дата регистрации", "Date d'enregistrement",
                    "Datum der Eintragung"),
                  anchors={"en": ["registered on", "date registered"]},
                  zone=(0.0, 0.55, 1.0, 0.90), required=True),
        FieldSpec("registry_authority", "text",
                  L("Registering authority", "Գրանցող մարմին", "Регистрирующий орган", "Service d'enregistrement",
                    "Registerbehörde"),
                  anchors={"en": ["registered by", "registry"], "hy": ["կադաստրի կոմիտե"], "de": ["grundbuchamt"]},
                  zone=(0.0, 0.65, 1.0, 1.0)),
    ),
)

# ---------------------------------------------------------------- national ID card (TD1)
NATIONAL_ID = DocumentSchema(
    slug="national_id",
    titles=L("Identity Card", "Նույնականացման քարտ", "Удостоверение личности", "Carte nationale d'identité",
             "Personalausweis"),
    description="ICAO 9303 TD1 identity card (front + 3-line machine readable zone on the back).",
    has_mrz=True,
    mrz_format="TD1",
    keywords={
        "en": ["identity card", "id card", "national identity card", "personal number"],
        "hy": ["նույնականացման քարտ", "անձնական համար"],
        "ru": ["удостоверение личности", "идентификационная карта"],
        "fr": ["carte nationale d'identité", "carte d'identité"],
        "de": ["personalausweis", "identity card"],
    },
    fields=(
        FieldSpec(
            "document_number", "id", L("Card No.", "Քարտի համար", "Номер карты", "N° de la carte", "Ausweisnummer"),
            anchors={"en": ["card number", "card no", "document no", "document number"]},
            zone=(0.0, 0.0, 1.0, 0.3), required=True, pattern=r"^[A-Z0-9<]{5,12}$"),
        PASSPORT.field("surname"),
        PASSPORT.field("given_names"),
        PASSPORT.field("nationality"),
        DATE_OF_BIRTH,
        SEX,
        PLACE_OF_BIRTH,
        FieldSpec("personal_number", "id",
                  L("Personal No.", "Անձնական համար", "Личный номер", "N° personnel", "Persönliche Nummer"),
                  anchors={"en": ["personal number", "public service number", "social card no"],
                           "hy": ["հանրային ծառայությունների համարանիշ"]},
                  zone=(0.0, 0.3, 1.0, 0.9)),
        PASSPORT.field("date_of_expiry"),
        PASSPORT.field("issuing_state"),
    ),
)

# ---------------------------------------------------------------- marriage certificate
MARRIAGE_CERTIFICATE = DocumentSchema(
    slug="marriage_certificate",
    titles=L("Marriage Certificate", "Ամուսնության վկայական", "Свидетельство о заключении брака",
             "Acte de mariage", "Eheurkunde"),
    description="Civil-registry certificate of marriage.",
    keywords={
        "en": ["marriage certificate", "certificate of marriage", "contracted a marriage"],
        "hy": ["ամուսնության վկայական", "ամուսնություն"],
        "ru": ["свидетельство о заключении брака", "заключили брак"],
        "fr": ["acte de mariage", "mariage"],
        "de": ["eheurkunde", "eheschließung", "heiratsurkunde"],
    },
    fields=(
        FieldSpec("spouse_1_name", "name", L("Husband", "Ամուսին", "Муж", "Époux", "Ehemann"),
                  anchors={"en": ["spouse 1", "groom", "name of husband"]}, zone=(0.0, 0.15, 1.0, 0.45),
                  required=True),
        FieldSpec("spouse_1_dob", "date", L("Husband's date of birth", "Ամուսնու ծննդյան ամսաթիվ",
                                            "Дата рождения мужа", "Date de naissance de l'époux",
                                            "Geburtsdatum des Ehemanns"),
                  anchors={"en": ["date of birth of husband"]}),
        FieldSpec("spouse_2_name", "name", L("Wife", "Կին", "Жена", "Épouse", "Ehefrau"),
                  anchors={"en": ["spouse 2", "bride", "name of wife"]}, zone=(0.0, 0.25, 1.0, 0.55),
                  required=True),
        FieldSpec("spouse_2_dob", "date", L("Wife's date of birth", "Կնոջ ծննդյան ամսաթիվ", "Дата рождения жены",
                                            "Date de naissance de l'épouse", "Geburtsdatum der Ehefrau"),
                  anchors={"en": ["date of birth of wife"]}),
        FieldSpec("date_of_marriage", "date", L("Date of marriage", "Ամուսնության ամսաթիվ",
                                                "Дата заключения брака", "Date du mariage",
                                                "Datum der Eheschließung"),
                  anchors={"en": ["married on", "date of registration of marriage"]}, required=True),
        FieldSpec("place_of_marriage", "place", L("Place of marriage", "Ամուսնության վայր",
                                                  "Место заключения брака", "Lieu du mariage",
                                                  "Ort der Eheschließung")),
        FieldSpec("surname_after_marriage", "name", L("Surname after marriage", "Ազգանունը ամուսնությունից հետո",
                                                      "Фамилия после заключения брака",
                                                      "Nom après le mariage", "Familienname nach der Eheschließung"),
                  anchors={"en": ["surnames after marriage", "name after marriage"]}),
        BIRTH_CERTIFICATE.field("registration_number"),
        BIRTH_CERTIFICATE.field("issuing_authority"),
    ),
)

GENERIC = DocumentSchema(
    slug="generic",
    titles=L("Document", "Փաստաթուղթ", "Документ", "Document", "Dokument"),
    description="Fallback: no structured fields, every line is translated as free text.",
    keywords={},
    fields=(),
)

SCHEMAS = {s.slug: s for s in (PASSPORT, NATIONAL_ID, BIRTH_CERTIFICATE, MARRIAGE_CERTIFICATE, PROPERTY_DEED,
                                GENERIC)}


def get_schema(slug):
    return SCHEMAS.get(slug, GENERIC)


def type_choices():
    from django.utils.translation import get_language, gettext as _
    lang = (get_language() or "en")[:2]
    return [("auto", _("Recognise automatically"))] + [(s.slug, s.titles.get(lang) or s.titles["en"])
                                                       for s in SCHEMAS.values()]
