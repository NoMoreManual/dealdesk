"""Default text blocks and contract templates.

The texts are generic starting points for B2B use. They are not legal advice:
have them reviewed by a lawyer before using them with customers.
"""

from __future__ import annotations

CAT_INTRO = "Angebot · Einleitung"
CAT_CLOSING = "Angebot · Schluss"
CAT_CLAUSE = "Vertrag · Klausel"
BLOCK_CATEGORIES: list[str] = [CAT_INTRO, CAT_CLOSING, CAT_CLAUSE]

DEFAULT_BLOCKS: list[dict[str, str]] = [
    # ---- quote intro
    {"category": CAT_INTRO, "title": "Standard",
     "text": "vielen Dank für Ihre Anfrage und das entgegengebrachte Vertrauen. "
             "Gerne unterbreiten wir Ihnen das folgende Angebot."},
    {"category": CAT_INTRO, "title": "Nach Gespräch",
     "text": "wie in unserem Gespräch besprochen, erhalten Sie hiermit unser Angebot "
             "für die vereinbarten Leistungen."},
    {"category": CAT_INTRO, "title": "Folgeauftrag",
     "text": "auf Grundlage unserer bisherigen Zusammenarbeit unterbreiten wir Ihnen "
             "gerne das folgende Angebot."},
    # ---- quote closing
    {"category": CAT_CLOSING, "title": "Standard",
     "text": "Dieses Angebot ist freibleibend und bis zum angegebenen Datum gültig. "
             "Bei Fragen stehen wir Ihnen jederzeit gerne zur Verfügung. "
             "Wir freuen uns auf Ihren Auftrag."},
    {"category": CAT_CLOSING, "title": "Annahme per Unterschrift",
     "text": "Zur Annahme bitten wir Sie, dieses Angebot unterschrieben an uns zurückzusenden. "
             "Mit Ihrer Unterschrift beauftragen Sie uns mit den genannten Leistungen."},
    {"category": CAT_CLOSING, "title": "Mit AGB-Hinweis",
     "text": "Es gelten unsere Allgemeinen Geschäftsbedingungen in der jeweils gültigen Fassung. "
             "Dieses Angebot ist bis zum angegebenen Datum gültig."},
    # ---- contract clauses
    {"category": CAT_CLAUSE, "title": "Leistungsumfang",
     "text": "Der Auftragnehmer erbringt die in der Leistungsübersicht aufgeführten Leistungen "
             "nach dem anerkannten Stand der Technik und mit der gebotenen Sorgfalt. "
             "Art und Umfang der Leistungen ergeben sich abschließend aus dieser Übersicht."},
    {"category": CAT_CLAUSE, "title": "Mitwirkungspflichten",
     "text": "Der Auftraggeber stellt rechtzeitig alle für die Leistungserbringung erforderlichen "
             "Informationen, Unterlagen und Zugänge bereit und benennt einen fachlich "
             "verantwortlichen Ansprechpartner. Verzögerungen, die auf unzureichender Mitwirkung "
             "beruhen, gehen nicht zu Lasten des Auftragnehmers."},
    {"category": CAT_CLAUSE, "title": "Vergütung und Zahlung",
     "text": "Die Vergütung ergibt sich aus der Leistungsübersicht. Rechnungen sind innerhalb von "
             "{payment_days} Tagen nach Rechnungsdatum ohne Abzug zu zahlen. Alle Preise "
             "verstehen sich netto zuzüglich der jeweils gültigen gesetzlichen Umsatzsteuer."},
    {"category": CAT_CLAUSE, "title": "Service-Level",
     "text": "Der Auftragnehmer nimmt Störungsmeldungen an Werktagen (Montag bis Freitag, "
             "9 bis 17 Uhr, ausgenommen gesetzliche Feiertage am Sitz des Auftragnehmers) "
             "entgegen und beginnt innerhalb von 8 Geschäftsstunden mit der Bearbeitung. "
             "Weitere Reaktions- und Lösungszeiten werden in der Leistungsübersicht vereinbart."},
    {"category": CAT_CLAUSE, "title": "Rahmenvertrag und Einzelaufträge",
     "text": "Einzelleistungen werden durch Einzelaufträge (Abrufe) konkretisiert, die auf "
             "Grundlage dieses Rahmenvertrags in Textform erteilt werden. Mit dem Rahmenvertrag "
             "ist keine Abnahmeverpflichtung verbunden, soweit nicht ausdrücklich etwas anderes "
             "vereinbart ist. Bei Widersprüchen gehen die Regelungen des Einzelauftrags vor."},
    {"category": CAT_CLAUSE, "title": "Abnahme",
     "text": "Soweit Leistungen abnahmepflichtig sind, hat der Auftraggeber sie innerhalb von "
             "14 Tagen nach Meldung der Abnahmebereitschaft abzunehmen. Die Abnahme darf nicht "
             "wegen unwesentlicher Mängel verweigert werden."},
    {"category": CAT_CLAUSE, "title": "Gewährleistung",
     "text": "Der Auftragnehmer leistet für seine Leistungen nach den gesetzlichen Vorschriften "
             "Gewähr. Mängel sind unverzüglich in Textform zu rügen und nachvollziehbar zu "
             "beschreiben."},
    {"category": CAT_CLAUSE, "title": "Nutzungsrechte",
     "text": "Der Auftraggeber erhält an den vertragsgemäß erstellten Arbeitsergebnissen nach "
             "vollständiger Zahlung ein einfaches, nicht übertragbares Nutzungsrecht für eigene "
             "betriebliche Zwecke, soweit nichts anderes vereinbart ist. Vorbestehende Rechte "
             "und Werkzeuge des Auftragnehmers bleiben unberührt."},
    {"category": CAT_CLAUSE, "title": "Geheimhaltung",
     "text": "Die Parteien verpflichten sich, alle im Rahmen dieses Vertrags erlangten "
             "vertraulichen Informationen der jeweils anderen Partei geheim zu halten und "
             "ausschließlich zur Durchführung dieses Vertrags zu verwenden. Diese Pflicht gilt "
             "für drei Jahre über das Ende des Vertrags hinaus."},
    {"category": CAT_CLAUSE, "title": "Datenschutz",
     "text": "Die Parteien beachten die geltenden datenschutzrechtlichen Bestimmungen. Soweit der "
             "Auftragnehmer im Auftrag des Auftraggebers personenbezogene Daten verarbeitet, "
             "schließen die Parteien vorab eine Vereinbarung zur Auftragsverarbeitung nach "
             "Art. 28 DSGVO."},
    {"category": CAT_CLAUSE, "title": "Haftung",
     "text": "Der Auftragnehmer haftet unbeschränkt bei Vorsatz und grober Fahrlässigkeit sowie "
             "bei der Verletzung von Leben, Körper und Gesundheit. Bei leicht fahrlässiger "
             "Verletzung wesentlicher Vertragspflichten ist die Haftung auf den "
             "vertragstypischen, vorhersehbaren Schaden begrenzt. Im Übrigen ist die Haftung bei "
             "leichter Fahrlässigkeit ausgeschlossen. Die Haftung nach dem Produkthaftungsgesetz "
             "bleibt unberührt."},
    {"category": CAT_CLAUSE, "title": "Höhere Gewalt",
     "text": "Keine Partei haftet für die Nichterfüllung ihrer Pflichten, soweit diese auf "
             "Ereignissen höherer Gewalt beruht (z. B. Naturereignisse, behördliche Anordnungen, "
             "Streiks, Ausfall öffentlicher Netze). Die betroffene Partei informiert die andere "
             "Partei unverzüglich."},
    {"category": CAT_CLAUSE, "title": "NDA: Vertrauliche Informationen",
     "text": "Vertrauliche Informationen sind alle Informationen, die eine Partei der anderen im "
             "Zusammenhang mit dem Vertragszweck offenlegt und die als vertraulich gekennzeichnet "
             "oder nach ihrer Art oder den Umständen als vertraulich zu erkennen sind. "
             "Ausgenommen sind Informationen, die öffentlich bekannt sind, der empfangenden Partei "
             "bereits rechtmäßig bekannt waren, ihr rechtmäßig von Dritten mitgeteilt oder von ihr "
             "unabhängig entwickelt wurden."},
    {"category": CAT_CLAUSE, "title": "NDA: Rückgabe und Löschung",
     "text": "Auf Verlangen oder bei Beendigung dieser Vereinbarung gibt die empfangende Partei "
             "alle vertraulichen Unterlagen zurück oder löscht sie nachweislich, soweit keine "
             "gesetzlichen Aufbewahrungspflichten entgegenstehen."},
    {"category": CAT_CLAUSE, "title": "Textform und Salvatorische Klausel",
     "text": "Änderungen und Ergänzungen dieses Vertrags bedürfen der Textform. Sollte eine "
             "Bestimmung unwirksam sein oder werden, bleibt die Wirksamkeit der übrigen "
             "Bestimmungen unberührt. Die Parteien ersetzen die unwirksame Bestimmung durch eine "
             "wirksame, die dem wirtschaftlichen Zweck am nächsten kommt."},
    {"category": CAT_CLAUSE, "title": "Gerichtsstand und anwendbares Recht",
     "text": "Es gilt das Recht der Bundesrepublik Deutschland unter Ausschluss des "
             "UN-Kaufrechts. Ausschließlicher Gerichtsstand ist, soweit gesetzlich zulässig, "
             "{jurisdiction}."},
]  # fmt: skip

NDA = "Geheimhaltungsvereinbarung (NDA)"

CONTRACT_TEMPLATES: dict[str, dict] = {
    "Dienstleistungsvertrag": {
        "title": "Dienstleistungsvertrag",
        "blurb": "Laufende oder projektbezogene Leistungen mit Vergütung, Laufzeit und Kündigung.",
        "preamble": "Der Auftraggeber beauftragt den Auftragnehmer mit der Erbringung der "
                    "nachstehend beschriebenen Leistungen. Dieser Vertrag regelt die Rechte und "
                    "Pflichten der Parteien.",
        "clauses": ["Leistungsumfang", "Mitwirkungspflichten", "Vergütung und Zahlung",
                    "Nutzungsrechte", "Geheimhaltung", "Datenschutz", "Haftung", "Höhere Gewalt",
                    "Textform und Salvatorische Klausel", "Gerichtsstand und anwendbares Recht"],
        "term": 12, "notice": 30, "auto": True, "renew": 12, "billing": "Monatlich",
        "needs_items": True,
    },
    "Wartungs- und Supportvertrag": {
        "title": "Wartungs- und Supportvertrag",
        "blurb": "Laufender Betrieb, Störungsbearbeitung und Updates mit Service-Level.",
        "preamble": "Der Auftragnehmer übernimmt für den Auftraggeber die Wartung und den Support "
                    "der in der Leistungsübersicht genannten Systeme und Leistungen.",
        "clauses": ["Leistungsumfang", "Service-Level", "Mitwirkungspflichten",
                    "Vergütung und Zahlung", "Gewährleistung", "Geheimhaltung", "Datenschutz",
                    "Haftung", "Höhere Gewalt", "Textform und Salvatorische Klausel",
                    "Gerichtsstand und anwendbares Recht"],
        "term": 12, "notice": 90, "auto": True, "renew": 12, "billing": "Monatlich",
        "needs_items": True,
    },
    "Rahmenvertrag": {
        "title": "Rahmenvertrag",
        "blurb": "Grundlage für wiederkehrende Einzelaufträge mit festen Konditionen.",
        "preamble": "Die Parteien beabsichtigen eine längerfristige Zusammenarbeit. Dieser "
                    "Rahmenvertrag regelt die Bedingungen, unter denen einzelne Leistungen "
                    "abgerufen werden.",
        "clauses": ["Rahmenvertrag und Einzelaufträge", "Mitwirkungspflichten",
                    "Vergütung und Zahlung", "Abnahme", "Gewährleistung", "Nutzungsrechte",
                    "Geheimhaltung", "Datenschutz", "Haftung", "Höhere Gewalt",
                    "Textform und Salvatorische Klausel", "Gerichtsstand und anwendbares Recht"],
        "term": 24, "notice": 90, "auto": False, "renew": 12, "billing": "Einmalig",
        "needs_items": True,
    },
    NDA: {
        "title": "Geheimhaltungsvereinbarung",
        "blurb": "Wechselseitiger Schutz vertraulicher Informationen, ohne Vergütung.",
        "preamble": "Die Parteien beabsichtigen, im Rahmen einer möglichen Zusammenarbeit "
                    "vertrauliche Informationen auszutauschen. Zum Schutz dieser Informationen "
                    "vereinbaren sie Folgendes.",
        "clauses": ["NDA: Vertrauliche Informationen", "Geheimhaltung",
                    "NDA: Rückgabe und Löschung", "Textform und Salvatorische Klausel",
                    "Gerichtsstand und anwendbares Recht"],
        "term": 36, "notice": 30, "auto": False, "renew": 12, "billing": "Einmalig",
        "needs_items": False,
    },
    "Individueller Vertrag": {
        "title": "Vertrag",
        "blurb": "Leeres Gerüst: Klauseln und Texte frei zusammenstellen.",
        "preamble": "",
        "clauses": ["Vergütung und Zahlung", "Textform und Salvatorische Klausel",
                    "Gerichtsstand und anwendbares Recht"],
        "term": 12, "notice": 30, "auto": False, "renew": 12, "billing": "Einmalig",
        "needs_items": False,
    },
}  # fmt: skip


def fill(text: str, payment_days: int = 14, jurisdiction: str = "") -> str:
    """Replace the placeholders ``{payment_days}`` and ``{jurisdiction}`` in a text block."""
    place = jurisdiction.strip() or "der Sitz des Auftragnehmers"
    return text.replace("{payment_days}", str(payment_days)).replace("{jurisdiction}", place)
