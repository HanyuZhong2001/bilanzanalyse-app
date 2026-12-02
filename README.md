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

## Technischer Stand (Iteration 1, 2026-12-02)
Lauffähige erste Version mit Python 3.11 und Streamlit: PDF-Upload → Erkennung des Berichtsrahmens → KI-Extraktion ausgewählter Rohpositionen → automatische Übernahme → optionale Korrektur → PDF-Bericht. Kennzahlen sind nur benannte Platzhalter („Berechnungsregel noch nicht festgelegt“); es werden keine Formeln, Bereinigungen oder Bewertungen angewendet.

### Projektstruktur
- `app.py` – Einstiegspunkt (Navigation, Gestaltung)
- `bilanzanalyse/pdf_reader.py` – PDF vollständig lesen, gedruckte Seitenzahlen, verständliche Ablehnung (kein PDF, passwortgeschützt, Scan ohne Text)
- `bilanzanalyse/report_frame.py` – Berichtsrahmen (IFRS/HGB, Konzern/Einzel, Jahr, Einheit, GuV-Verfahren) und Seitenauswahl per Textsuche über alle Seiten
- `bilanzanalyse/extraction.py` + `bilanzanalyse/prompts/extraction_v1.txt` – KI-Extraktion (Anthropic API, strukturierte Ausgabe) mit technischer Fundstellenprüfung
- `bilanzanalyse/models.py`, `state.py` – Datenmodell (Original und Korrektur getrennt) und Sitzungszustand je Browser-Sitzung
- `bilanzanalyse/metrics.py` – Kennzahlen-Registry; hier werden später beschlossene Definitionen ergänzt
- `bilanzanalyse/pdf_export.py`, `summary.py` – PDF-Bericht (ReportLab) und regelbasierte Zusammenfassung
- `bilanzanalyse/testdata.py` – ausdrücklich gekennzeichneter, simulierter Testdatensatz
- `tests/` – technische Prüfungen (`python -m unittest discover -s tests -t . -v`)

### Lokal starten
Im Projektordner mit der bestehenden `.venv`:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Danach im Browser `http://localhost:8501` öffnen (Port aus `.streamlit/config.toml`). Beenden mit `Ctrl+C` im Terminal. Hinweis: Ein Neuladen der Browserseite startet eine neue Sitzung; der Analysefall geht dabei verloren. Navigation über die Seitenleiste behält ihn.

### Konfiguration (API-Zugang)
Die KI-Extraktion benötigt einen serverseitigen Schlüssel der Anthropic API (nicht die Anmeldung der VS-Code-Erweiterung).
1. `.streamlit/secrets.toml.example` nach `.streamlit/secrets.toml` kopieren (die Datei ist in `.gitignore`).
2. `ANTHROPIC_API_KEY` eintragen; optional `ANTHROPIC_MODEL` (Standard `claude-opus-5-5`) und `ANTHROPIC_EFFORT` (Standard `medium`).
3. Alternativ Umgebungsvariablen gleichen Namens setzen.

Ohne Schlüssel startet die App trotzdem: PDF lesen, Berichtsrahmen, Testdatensatz, Korrekturen und PDF-Export funktionieren; die Oberfläche zeigt, was fehlt. Pro Analyse wird genau ein API-Aufruf ausgelöst – nur durch „Analyse starten“ bzw. „KI-Extraktion … starten“, nie durch Seitenwechsel oder Download. Übertragen wird nur der Text der automatisch ausgewählten Abschlussseiten.

### Bereitstellung in der Streamlit Community Cloud
- Einstiegspunkt: `app.py`; Abhängigkeiten: `requirements.txt` (einzige maßgebliche Datei); Python-Version: 3.11 (unter *Advanced settings* wählen).
- Secrets im TOML-Format unter *App settings → Secrets* eintragen (Inhalt wie `secrets.toml.example`).
- `.venv/`, `.streamlit/secrets.toml` und PDFs sind per `.gitignore` ausgeschlossen. Achtung: Die `.venv` wurde im Commit `setup` bereits versioniert und muss einmalig mit `git rm -r --cached .venv` aus dem Index entfernt werden.
- Jede Browser-Sitzung hat ihren eigenen Analysefall; Uploads werden nur im Arbeitsspeicher gehalten.
