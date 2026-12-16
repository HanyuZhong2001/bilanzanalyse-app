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
- **Herleitung je Kennzahl** (Kennzahlen-Expander und PDF): Formel, Variante, Methodenprofil, abgeleitete Größen mit Zusammensetzung, Rohwerte mit Originalbezeichnung, Seite und Beleg, Definitionsquelle mit Bestätigungsstatus und offene fachliche Fragen (OP-F01 ff.).
- **ROI-Baum** mit beiden Ästen für t und t−1, gekennzeichneten Restgrößen.
- **Branchenvergleich** mit versionierten Bundesbank-Datensätzen (`bilanzanalyse/referenzdaten/`), neutraler Abstand und Einschränkungen.
- **Würdigung** (Bilanzpolitik, ESG, offene Fragen) als menschliche Eingabe mit optionalem Beleg.
- **Export**: vollständiger PDF-Bericht (dieselben Ergebnisobjekte wie die Oberfläche; „vorläufig“ bei offenen Umbuchungen), JSON-Export/-Import ohne Schlüssel, CSV der Rohdaten.

Fachliche Entscheidungen und Konflikte: `docs/decisions.md`. Validierung: `docs/validierung.md`.

### Projektstruktur
- `app.py` – Einstiegspunkt (Navigation, Gestaltung)
- `bilanzanalyse/pdf_reader.py`, `report_frame.py` – PDF lesen, Berichtsrahmen, Seitenauswahl
- `bilanzanalyse/extraction.py`, `pipeline.py`, `prompts/extraction_v2.txt` – KI-Extraktion und Ablauf; keine Rechenlogik
- `bilanzanalyse/llm_providers.py`, `config.py`, `prompts/saia_json_v1.txt` – Provider-Abstraktion (GWDG SAIA, optional Anthropic), Modellprofile, Fehlerarten, Konfiguration und Verbindungsdiagnose
- `bilanzanalyse/batching.py` – deterministische Planung kleiner Extraktionsbatches (Bestandteil/Anhangthema, Textumfang, Feldgruppen, begrenztes Teilen)
- `bilanzanalyse/definitions.py`, `trace.py` – fachliche Definitionen mit Quelle/Status und Herleitung Kennzahl → Größe → Rohwert → Beleg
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
Standard-Provider der KI-Extraktion ist **GWDG SAIA / Chat AI** (OpenAI-kompatible Schnittstelle). Ein vorhandener Anthropic-Zugang bleibt optional nutzbar (`LLM_PROVIDER = "anthropic"`). Es gibt keinen automatischen Wechsel zwischen den Providern.

1. Lokal die Datei `.streamlit/secrets.toml` öffnen (von Git ignoriert; fehlt sie, `.streamlit/secrets.toml.example` dorthin kopieren).
2. Den GWDG-Schlüssel zwischen die Anführungszeichen bei `GWDG_API_KEY = ""` eintragen. Optional `SAIA_MODEL` ändern (Standard `gemma-4-31b-it`; Extraktionsqualität nur stichprobenhaft geprüft, siehe `docs/validierung.md`).
3. App neu starten. Unter „Start und Bericht“ → „Eigenen Geschäftsbericht analysieren“ → „API-Verbindung prüfen“ die Verbindung testen (vier Schritte mit demselben Modellprofil wie die Extraktion; keine Berichtsinhalte). Eine bestandene Diagnose belegt keine erfolgreiche PDF-Extraktion.

Priorität je Einstellung: Streamlit Secrets → Umgebungsvariable gleichen Namens → Standardwert. Weitere Einstellungen (Lese-Timeout je Batch, Ausgabe-Obergrenze, Thinking-Modus, Batchgröße, Temperatur, JSON-Modus) stehen kommentiert in der Vorlage. Schlüssel werden nie angezeigt oder protokolliert.

**Datenfluss (SAIA):** Übertragen wird nur der Text der automatisch ausgewählten Abschluss- und Anhangseiten, per HTTPS an `https://chat-ai.academiccloud.de/v1` (Endpunkte `/chat/completions`, für die Diagnose `/models`). Laut GWDG-Modellübersicht werden Eingaben an GWDG-gehostete Open-Weight-Modelle nicht gespeichert; eine eigene Aussage zur Speicherung bei API-Aufrufen enthält die SAIA-API-Dokumentation nicht. Externe Modelle leitet SAIA an deren Anbieter weiter.

**Modellprofile (`llm_providers.MODEL_PROFILES`):** Zusatzparameter werden nur gesendet, wenn sie dokumentiert und über SAIA geprüft sind. Derzeit gilt das nur für `qwen3.6-35b-a3b`: `chat_template_kwargs = {"enable_thinking": false}` (Modellkarte; Wirkung über SAIA am 2026-12-16 geprüft). `gemma-4-31b-it` denkt nur mit einem Steuer-Token im Systemprompt, das die App nicht sendet. Die DeepSeek-Modelle denken; einen bei SAIA dokumentierten Schalter gibt es nicht, deshalb rechnet die App eine Denkreserve in das Ausgabebudget ein. Unbekannte Modelle erhalten keine Zusatzparameter.

**Batches:** Die Extraktion läuft in kleinen Batches je Bilanz, GuV, Kapitalflussrechnung und Anhangthema (höchstens `SAIA_BATCH_FIELDS` Felder, Seitentext nach `SAIA_BATCH_CHARS` gebündelt). Tabellen mit Folgeseiten bleiben zusammen, und keine ausgewählte Seite wird weggelassen. Jeder Batch hat ein kleines Ausgabebudget. Eine abgeschnittene Antwort (`finish_reason=length`) wird nicht übernommen; der Batch wird stattdessen höchstens zweimal halbiert. Die Ergebnisse werden je Batch validiert und über Feld-ID, Geschäftsjahr und Dokument zusammengeführt. Widersprüche werden als „unklar“ markiert. Fehlgeschlagene Batches löschen keine erfolgreichen Werte: Die Extraktion wird dann als **unvollständig** markiert, und „Extraktion fortsetzen“ sendet nur die nicht erfolgreichen Batches erneut. Ein Timeout wird im laufenden Lauf nicht wiederholt; beim Fortsetzen wird der Batch verkleinert gesendet. Der Fortschritt zeigt den aktuellen Batch, Laufzeit und die bereits gefundenen Werte. Das Extraktionsprotokoll enthält je Batch Seiten, Textumfang, Felder, Budget, HTTP-Status, Laufzeit, `finish_reason`, Tokens (davon Denk-Tokens) und die Fehlerart (Parameter, Kontext, abgeschnitten, leer, ungültiges JSON, Timeout …). Streaming ist nicht eingebaut: Bei kleinen Batches bringt der Fortschritt je Batch denselben Bediennutzen.

**Antwortprüfung:** SAIA dokumentiert keine strukturierte Ausgabe. Das JSON-Format wird über `bilanzanalyse/prompts/saia_json_v1.txt` vorgegeben, und die Antwort wird lokal gegen das Extraktionsschema validiert. Bei Formatfehlern gibt es höchstens einen Reparaturversuch. Abgeschnittene oder ungültige Antworten werden nicht übernommen. Bei HTTP 429/5xx wird höchstens zweimal wiederholt.

Ohne Schlüssel funktionieren Demofall, PDF-Rahmen, Korrekturen, alle Auswertungen und der Export; die Oberfläche zeigt, was fehlt. Ein fehlgeschlagener API-Aufruf wird nie durch Beispieldaten ersetzt. API-Aufrufe entstehen nur durch „Analyse starten“, „KI-Extraktion … starten“ und „Extraktion fortsetzen“ (je Batch ein Aufruf, bei Formatfehlern höchstens einer mehr) oder durch „API-Verbindung prüfen“. Seitenwechsel, Download oder Rerun lösen keine Aufrufe aus, und während eines Laufs startet kein zweiter. Ergebnisse werden je Sitzung zwischengespeichert; der Cache-Schlüssel je Batch enthält Provider, Basis-URL, Modell, Modellprofil-Parameter, Prompt-, Schema- und Formatversion sowie Seiten und Felder.

### Bereitstellung in der Streamlit Community Cloud
- Einstiegspunkt: `app.py`; Abhängigkeiten: `requirements.txt` (einzige maßgebliche Datei); Python-Version: 3.11 (unter *Advanced settings* wählen).
- Secrets im TOML-Format unter *App settings → Secrets* eintragen (Inhalt wie `secrets.toml.example`, mindestens `LLM_PROVIDER`, `SAIA_BASE_URL`, `SAIA_MODEL`, `GWDG_API_KEY`).
- `.venv/`, `.streamlit/secrets.toml` und PDFs (außer unter `docs/`) sind per `.gitignore` ausgeschlossen.
- Jede Browser-Sitzung hat ihren eigenen Analysefall; Uploads werden nur im Arbeitsspeicher gehalten.
