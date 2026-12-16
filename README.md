# Dealdesk · NoMoreManual

Angebote, Verträge und Pipeline in demselben Design und mit derselben Architektur wie der Invoicer
(Streamlit + eigenes HTML/CSS/JS, Navy/Indigo/Teal, Hero-Banner, Spotlight, Count-up, Easter Egg).

## Seiten

| Seite | Inhalt |
|---|---|
| Dashboard | KPIs, Angebotsverlauf, Trichter, Top-Kunden, Handlungsbedarf, Vertragsabläufe, Kündigungsfristen, NoMoreManual-Effekt |
| Pipeline | Board (Entwurf, Versendet, Angenommen, Verloren), gewichtete Prognose, Gantt aller Vertragslaufzeiten |
| Angebote | Suche und Filter, Papier-Vorschau, Status, PDF + Word, Duplizieren, „Vertrag erstellen“ |
| Angebot erstellen | Positionen (inkl. optionaler), Rabatt, Textbausteine, Live-Prüfung und -Vorschau |
| Verträge | Laufzeit-Balken, Kündigungsfrist, Status, PDF + Word |
| Vertrag erstellen | 5 Vorlagen, Klausel-Bibliothek, Laufzeit/Verlängerung/Abrechnung, Übernahme aus Angebot |
| Kunden | Stammdaten und Kundenkarten mit Umsatz und Verträgen |
| Textbausteine | Einleitungen, Schlusstexte und Klauseln pflegen |
| Einstellungen | Absender, Bank, Nummernkreise, Gerichtsstand |

Ablauf: Angebot erstellen → Status „Angenommen“ → „Vertrag erstellen“ (Kunde, Positionen und Angebotsnummer werden übernommen, das Angebot zeigt danach die Vertragsnummer).

## Installation

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt          # online
# offline (Wheelhouse):
#   pip download -r requirements.txt -d wheelhouse   (auf einem Rechner mit Internet)
#   pip install --no-index --find-links wheelhouse -r requirements.txt
```

## Login einrichten

```bash
python scripts/hash_password.py        # gibt password_hash aus
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # dann Werte eintragen
```

Speicher: Ohne `[s3]` landen die Daten im lokalen Ordner `data/`. Mit `[s3]` (Supabase, MinIO, R2, AWS)
im Bucket. Gleiche Logik wie beim Invoicer, Einträge auch per Umgebungsvariable
(`AUTH_USERNAME`, `AUTH_PASSWORD_HASH`, `S3_BUCKET`, …).

## Starten

```bash
streamlit run app.py --server.port 8520 --server.baseUrlPath dealdesk
```

## Test

```bash
python tests/smoke_test.py     # Modelle, PDF/Word, Speicher, Analysen und alle Seiten (headless)
```

## Hinweis zu den Texten

Die mitgelieferten Klauseln und Vorlagen sind allgemeine Startvorlagen für B2B und keine Rechtsberatung.
Bitte vor dem Einsatz bei Kunden juristisch prüfen lassen (unter „Textbausteine“ anpassbar).
