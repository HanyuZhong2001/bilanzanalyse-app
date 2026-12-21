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

## Technischer Stand (2026-12-21)
Python 3.11 und Streamlit. Die App erstellt aus einem IFRS-Konzernabschluss einen **Analysevorschlag zur fachlichen Prüfung** aus Kreditgebersicht – ohne Kreditscore und ohne Kreditvotum. Ablauf und Navigation folgen den fünf Schritten der Konzeption (Abbildung 1); Rechenregeln nach Formelblatt, ergänzt um die Vorgaben des Dozenten vom 18.12.2026.

### Ablauf (Abbildung 1)
1. **Daten einlesen** – Geschäftsbericht (PDF) hochladen; KI (GWDG SAIA, `gemma-4-31b-it`) liest Pflichtfelder mit Seite und Textstelle aus; der Mensch prüft jeden Wert anhand der Fundstelle und setzt „geprüft und übernommen“; automatische Prüfung auf Widersprüche. Widersprüchliche Rahmenangaben (z. B. GuV-Verfahren) entscheidet der Mensch, vorher wird nichts berechnet.
2. **Daten aufbereiten** – Strukturbilanz nach festen Regeln einschließlich **verpflichtender stiller Reserven/Lasten bei Finanzinstrumenten** (fehlende Angaben: „nicht ermittelbar“, Ergebnis vorläufig, nie 0); Erfolgsspaltung A–D, jeder C/D-Vorschlag wird einzeln bestätigt.
3. **Kennzahlen berechnen** – Vergleichsbranche wählen (App schlägt vor, Mensch wählt); F1–F5, E1–E5, ROI im Zeit- und Branchenvergleich mit Pfeil, Farbe und Satz in Alltagssprache. Bilanzgrößen als **Jahresendwerte**, eine einheitliche F2-Definition; Hinweis auf abweichende Bezugsjahre der Branchenwerte.
4. **ROI-Baum** für beide Jahre; der Mensch bewertet die Ergebnisse.
5. **Prüfung und Freigabe** – Vier-Augen-Prinzip ohne Benutzerkonten (Namen, Rolle per Schalter, Status Entwurf/in Prüfung/freigegeben/Rückfrage, Prüfliste; gleiche Namen verhindern die Freigabe). Der PDF-Bericht steht nach der Freigabe bereit; JSON-Export dient der Übergabe und Sicherung.

Optional können Rohwerte statt per PDF über die Excel-/CSV-Vorlage der App importiert werden (Startseite, „Alternative“); sie haben keine PDF-Belege und werden in Schritt 1 ebenso geprüft. Für Tests gibt es in Schritt 1 eine Sammelbestätigung „Testbetrieb“; vorgesehen ist die Einzelbestätigung.

### Grenzen (Version 1)
- Daten liegen nur in der Browsersitzung (Streamlit `session_state`): Neuladen der Seite beginnt eine leere Sitzung. Sicherung und Übergabe per JSON-Export/-Import.
- Vier-Augen-Prinzip ohne Benutzerkonten: Bearbeitung und Prüfung in derselben Sitzung oder Übergabe per JSON.
- KI-Extraktion über die GWDG-SAIA-API: Laufzeit und Verfügbarkeit hängen vom Dienst ab; Extraktionsqualität nicht systematisch validiert, daher Bestätigung jedes Werts.
- Nur IFRS-Konzernabschlüsse; Branchendaten nur für Textilien und chemische Erzeugnisse.

Eine neue Browsersitzung (auch nach Neuladen der Seite) beginnt ohne Analysefall; der **Demofall** „adidas 2024 – hinterlegte Beispieldaten“ wird nur per Button geladen. Methodik und bewusste Entscheidungen stehen an einer Stelle (`bilanzanalyse/definitions.py`, `METHODOLOGY`; in der App unter „Prüfliste und Freigabe“ und im PDF-Bericht).

Fachliche Entscheidungen und Konflikte: `docs/decisions.md`. Validierung: `docs/validierung.md`.

### Projektstruktur
- `app.py` – Einstiegspunkt (Navigation, Gestaltung)
- `bilanzanalyse/pdf_reader.py`, `report_frame.py` – PDF lesen, Berichtsrahmen, Seitenauswahl
- `bilanzanalyse/extraction.py`, `pipeline.py`, `prompts/extraction_v2.txt` – KI-Extraktion und Ablauf; keine Rechenlogik
- `bilanzanalyse/llm_providers.py`, `config.py`, `prompts/saia_json_v1.txt` – Provider-Abstraktion (GWDG SAIA, optional Anthropic), Konfiguration und Verbindungsdiagnose
- `bilanzanalyse/definitions.py`, `trace.py` – fachliche Definitionen mit Quelle/Status und Herleitung Kennzahl → Größe → Rohwert → Beleg
- `bilanzanalyse/fields.py`, `models.py`, `units.py` – Feldkatalog mit stabilen IDs, Datenmodell, Einheiten
- `bilanzanalyse/methods.py` – Methodenprofil und Umbuchungsregeln
- `bilanzanalyse/workflow.py` – Schrittstatus, Prüfstatus der Werte, Vier-Augen-Freigabe (keine KI, keine Oberfläche)
- `bilanzanalyse/laientexte.py` – Pfeil, Farbe und Textbausteine in Alltagssprache (Entwurf, vom Team zu überarbeiten)
- `bilanzanalyse/calc/` – deterministischer Rechenkern (Strukturbilanz, Erfolgsspaltung, Kennzahlen, ROI-Baum); keine Modellaufrufe, kein `eval`
- `bilanzanalyse/industry.py`, `referenzdaten/` – Branchenvergleich
- `bilanzanalyse/demo/` – Demofall adidas (Rohwerte-CSV)
- `bilanzanalyse/table_import.py` – optionaler Import über die Excel-/CSV-Vorlage (eigenes Format, keine PDF-Belege)
- `bilanzanalyse/pdf_export.py`, `summary.py`, `case_io.py`, `fmt.py` – Bericht, Zusammenfassung, JSON, Formatierung
- `bilanzanalyse/ui/` – Seiten und Gestaltung
- `tests/` – Rechenkern, Referenzvergleich, simulierte Extraktion, AppTest

### Lokal starten
Im Projektordner mit der bestehenden `.venv` (Python 3.11.2):

```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```

Danach `http://localhost:8501` öffnen (Port aus `.streamlit/config.toml`). Ein Neuladen der Browserseite startet eine neue, leere Sitzung; Navigation über die Seitenleiste behält den Fall.

Tests:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Die Henkel-PDF-Tests erwarten die Dateien unter `../../Henkel/` oder in `BILANZ_TEST_PDF_DIR`; sonst werden sie übersprungen.

### Konfiguration (API-Zugang)
Standard-Provider der KI-Extraktion ist **GWDG SAIA / Chat AI** (OpenAI-kompatible Schnittstelle). Ein vorhandener Anthropic-Zugang bleibt optional nutzbar (`LLM_PROVIDER = "anthropic"`). Es gibt keinen automatischen Wechsel zwischen den Providern.

1. Lokal die Datei `.streamlit/secrets.toml` öffnen (von Git ignoriert; fehlt sie, `.streamlit/secrets.toml.example` dorthin kopieren).
2. Den GWDG-Schlüssel zwischen die Anführungszeichen bei `GWDG_API_KEY = ""` eintragen. `SAIA_MODEL = "gemma-4-31b-it"`, `SAIA_TIMEOUT = 1000`, `SAIA_MAX_TOKENS = 32000` (wie in den Secrets der Streamlit Community Cloud; Extraktionsqualität nicht systematisch validiert).
3. App neu starten. Unter „Start und Bericht“ → „Eigenen Geschäftsbericht analysieren“ → „API-Verbindung prüfen“ die Verbindung testen (vier Schritte; keine Berichtsinhalte).

Priorität je Einstellung: Streamlit Secrets → Umgebungsvariable gleichen Namens → Standardwert. Weitere Einstellungen (Zeitlimit, Antwortlänge, Temperatur, JSON-Modus) stehen kommentiert in der Vorlage. Schlüssel werden nie angezeigt oder protokolliert.

**Datenfluss (SAIA):** Übertragen wird nur der Text der automatisch ausgewählten Abschluss- und Anhangseiten, per HTTPS an `https://chat-ai.academiccloud.de/v1` (Endpunkte `/chat/completions`, für die Diagnose `/models`). Laut GWDG-Modellübersicht werden Eingaben an GWDG-gehostete Open-Weight-Modelle nicht gespeichert; eine eigene Aussage zur Speicherung bei API-Aufrufen enthält die SAIA-API-Dokumentation nicht. Externe Modelle leitet SAIA an deren Anbieter weiter.

**Antwortprüfung:** SAIA dokumentiert keine strukturierte Ausgabe. Das JSON-Format wird über `bilanzanalyse/prompts/saia_json_v1.txt` vorgegeben, und die Antwort wird lokal gegen das Extraktionsschema validiert. Bei Formatfehlern gibt es höchstens einen Reparaturversuch. Abgeschnittene oder ungültige Antworten werden nicht übernommen. Bei HTTP 429/5xx wird höchstens zweimal wiederholt.

Ohne Schlüssel funktionieren Demofall, PDF-Rahmen, Korrekturen, alle Auswertungen, Freigabe und Export; die Oberfläche zeigt, was fehlt. Ein fehlgeschlagener API-Aufruf wird nie durch Beispieldaten ersetzt. API-Aufrufe entstehen nur durch „Analyse starten“ bzw. „KI-Extraktion … starten“ (je Analyse eine Stufe für die Haupttabellen und eine für die Anhangseiten) oder durch „API-Verbindung prüfen“, nie durch Seitenwechsel oder Download. Ergebnisse werden je Sitzung zwischengespeichert; der Cache-Schlüssel enthält Provider, Basis-URL, Modell, Parameter sowie Prompt-, Schema- und Formatversion.

### Bereitstellung in der Streamlit Community Cloud
- Einstiegspunkt: `app.py`; Abhängigkeiten: `requirements.txt` (einzige maßgebliche Datei); Python-Version: 3.11 (unter *Advanced settings* wählen).
- Secrets im TOML-Format unter *App settings → Secrets* eintragen (Inhalt wie `secrets.toml.example`, mindestens `LLM_PROVIDER`, `SAIA_BASE_URL`, `SAIA_MODEL`, `GWDG_API_KEY`).
- `.venv/`, `.streamlit/secrets.toml` und PDFs (außer unter `docs/`) sind per `.gitignore` ausgeschlossen.
- Jede Browser-Sitzung hat ihren eigenen Analysefall; Uploads werden nur im Arbeitsspeicher gehalten.
