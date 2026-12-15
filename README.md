# bilanzanalyse-app

## Ziel 
Die bilanzanalytische Methoden werden in ein Tool umsetzen. So erhalten auch Bankpraktikanten, die über gewisse BWL-Grundkenntnisse verfügen, sich aber noch nicht eingehend mit der Bilanzanalyse befasst haben, Analyseempfehlungen. Anschließend erfolgt die Überprüfung durch erfahrene Fachleute.

## Fachlicher Geltungsbereich
- Kern sind IFRS-Konzernabschlüsse nichtfinanzieller Unternehmen. Erkenne Rechnungslegungsstandard, Abschlussart, Berichtsjahre, Währung und Einheit getrennt.
- Ein Geschäftsbericht kann zusätzlich einen HGB-Einzelabschluss enthalten. Vermische dessen Werte nicht mit Konzernwerten; ein Verweis auf § 315e HGB macht einen IFRS-Konzernabschluss nicht zum HGB-Abschluss.
- HGB erhält zunächst einen Hinweis auf den nicht unterstützten Bereich. Baue keine ungeprüfte HGB-Analyse als fertige Funktion ein.
- Formeln, Kennzahlenauswahl, Bereinigungen und A/B/C/D-Zuordnungen benötigen freigegebene Definitionen aus der Vorlesung. 
- Branchenwerte brauchen Quelle, Ausgabe, Bezugsjahr, Branche, Größenklasse und Definition. 
- Bilanzpolitik, ESG und Gesamturteil bleiben im Zielkonzept sichtbar; Vorschläge sind menschlich zu prüfen.

## Technischer Stand (Abgabeversion, 2026-12-15)
Python 3.11 und Streamlit. Die App erstellt aus einem IFRS-Konzernabschluss einen **Analysevorschlag zur fachlichen Prüfung** aus Kreditgebersicht – ohne Kreditscore und ohne Kreditvotum.

### Funktionen
- **Demofall** „Demofall adidas 2024 – hinterlegte Beispieldaten“ beim ersten Öffnen (ohne API-Aufruf, derselbe Rechenkern). „Eigenen Geschäftsbericht analysieren“ startet einen getrennten, leeren Fall.
- **PDF-Upload** (optional zusätzlich der Vorjahresbericht), Erkennung des Berichtsrahmens (IFRS/HGB, Konzern/Einzel, Jahr, Währung, Einheit, GuV-Verfahren); HGB-Einzelabschlüsse werden abgelehnt.
- **Mehrstufige KI-Extraktion** (Haupttabellen → gezielte Anhangseiten → Vorjahresbericht) mit begrenzter Textmenge, dokumentierten Seiten, Cache und technischer Fundstellenprüfung. Fehlende Werte bleiben „fehlt“ (nicht 0); Unterscheidung nicht separat / nicht anwendbar / Annahme.
- **Daten und Korrekturen**: automatische Übernahme, Korrektur mit Grund und Zeitstempel, Original bleibt erhalten.
- **Strukturbilanz** mit EK-Überleitung (Goodwill, aktive latente Steuern, Minderheitenergebnis, Dividende, stille Reserven nur auf Nutzereingabe) und Kontrollen.
- **Erfolgsspaltung A/B/C/D** mit Umbuchungsregister (vorgeschlagen/übernommen/verworfen, Überlappungsgruppen, Kontrolle A+B+C+D = EBT).
- **Kennzahlen** F1–F5, E1–E5 und ROI (Methodenprofil „Formelblatt 10.12.2026 – Arbeitsstand“), Zeitvergleich in Prozentpunkten, Kennzahlenauswahl für Anzeige und Bericht, Katalog der nicht umgesetzten Kennzahlen (F6–F10, E6–E8, Z1–Z12).
- **ROI-Baum** mit beiden Ästen für t und t−1, gekennzeichneten Restgrößen.
- **Branchenvergleich** mit versionierten Bundesbank-Datensätzen (`bilanzanalyse/referenzdaten/`), neutraler Abstand und Einschränkungen.
- **Würdigung** (Bilanzpolitik, ESG, offene Fragen) als menschliche Eingabe mit optionalem Beleg.
- **Export**: vollständiger PDF-Bericht (dieselben Ergebnisobjekte wie die Oberfläche; „vorläufig“ bei offenen Umbuchungen), JSON-Export/-Import ohne Schlüssel, CSV der Rohdaten.

Fachliche Entscheidungen und Konflikte: `docs/decisions.md`. Validierung: `docs/validierung.md`.

### Projektstruktur
- `app.py` – Einstiegspunkt (Navigation, Gestaltung)
- `bilanzanalyse/pdf_reader.py`, `report_frame.py` – PDF lesen, Berichtsrahmen, Seitenauswahl
- `bilanzanalyse/extraction.py`, `pipeline.py`, `prompts/extraction_v2.txt` – KI-Extraktion (Anthropic API, strukturierte Ausgabe) und Ablauf; keine Rechenlogik
- `bilanzanalyse/fields.py`, `models.py`, `units.py` – Feldkatalog mit stabilen IDs, Datenmodell, Einheiten
- `bilanzanalyse/methods.py` – Methodenprofil und Umbuchungsregeln
- `bilanzanalyse/calc/` – deterministischer Rechenkern (Strukturbilanz, Erfolgsspaltung, Kennzahlen, ROI-Baum); keine Modellaufrufe, kein `eval`
- `bilanzanalyse/industry.py`, `referenzdaten/` – Branchenvergleich
- `bilanzanalyse/demo/` – Demofall adidas (Rohwerte-CSV)
- `bilanzanalyse/pdf_export.py`, `summary.py`, `case_io.py`, `fmt.py` – Bericht, Zusammenfassung, JSON, Formatierung
- `bilanzanalyse/ui/` – Seiten und Gestaltung
- `tests/` – Rechenkern, Referenzvergleich, simulierte Extraktion, AppTest

### Lokal starten
Im Projektordner mit der bestehenden `.venv` (Python 3.11.2):

```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```

Danach `http://localhost:8501` öffnen (Port aus `.streamlit/config.toml`). Ein Neuladen der Browserseite startet eine neue Sitzung (wieder mit dem Demofall); Navigation über die Seitenleiste behält den Fall.

Tests:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Die Henkel-PDF-Tests erwarten die Dateien unter `../../Henkel/` oder in `BILANZ_TEST_PDF_DIR`; sonst werden sie übersprungen.

### Konfiguration (API-Zugang)
Die KI-Extraktion benötigt einen serverseitigen Schlüssel der Anthropic API (nicht die Anmeldung der VS-Code-Erweiterung).
1. `.streamlit/secrets.toml.example` nach `.streamlit/secrets.toml` kopieren (die Datei ist in `.gitignore`).
2. `ANTHROPIC_API_KEY` eintragen; optional `ANTHROPIC_MODEL` (Standard `claude-opus-5-5`) und `ANTHROPIC_EFFORT` (Standard `medium`).
3. Alternativ Umgebungsvariablen gleichen Namens setzen.

Ohne Schlüssel funktionieren Demofall, PDF-Rahmen, Korrekturen, alle Auswertungen und der Export; die Oberfläche zeigt, was fehlt. Ein fehlgeschlagener API-Aufruf wird nie durch Beispieldaten ersetzt. API-Aufrufe entstehen nur durch „Analyse starten“ bzw. „KI-Extraktion … starten“ (je Analyse eine Stufe für die Haupttabellen, eine für die Anhangseiten, optional eine für den Vorjahresbericht), nie durch Seitenwechsel oder Download.

### Bereitstellung in der Streamlit Community Cloud
- Einstiegspunkt: `app.py`; Abhängigkeiten: `requirements.txt` (einzige maßgebliche Datei); Python-Version: 3.11 (unter *Advanced settings* wählen).
- Secrets im TOML-Format unter *App settings → Secrets* eintragen (Inhalt wie `secrets.toml.example`).
- `.venv/`, `.streamlit/secrets.toml` und PDFs (außer unter `docs/`) sind per `.gitignore` ausgeschlossen.
- Jede Browser-Sitzung hat ihren eigenen Analysefall; Uploads werden nur im Arbeitsspeicher gehalten.
