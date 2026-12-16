# Validierung (Stand 2026-12-15, P-0002)

Ausgeführt mit `.venv/bin/python -m unittest discover -s tests -v` (Python 3.11.2): **33 Tests, alle bestanden**.
Die Henkel-PDF-Tests liefen mit den lokalen Dateien unter `../../Henkel/` (nicht im Repository) und wurden nicht übersprungen.
Keine Live-API-Extraktion: Es ist kein API-Schlüssel konfiguriert; alle Extraktionstests verwenden eine simulierte Antwort.

| Testart | Datenbasis | Erwartung | Ergebnis | Differenz | Erklärung |
|---|---|---|---|---|---|
| Referenzvergleich adidas – Strukturbilanz | Demofall `bilanzanalyse/demo/adidas_2024_rohwerte.csv`, Rechenkern wie bei eigenen Berichten | 16 Werte (AV, UV, SBS, EK, lFK, kFK, FK, Passiva; 2023/2024) aus `tests/fixtures/adidas_2024_referenzwerte.csv`, Spalte `app_ohne_stille_reserven` | 16/16 innerhalb ±1 Mio. | ≤ 1 | Passivsumme 18.107 vs. SBS 18.108: Rundung der Originalwerte, als Kontrolle „erfüllt“ (Toleranz ±2) |
| Referenzvergleich adidas – Erfolgsspaltung | wie oben | A/B/C/D, Betriebsleistung, Betriebsaufwand 2023/2024 (12 Werte) | 12/12 innerhalb ±1 Mio. | 0 | Umbuchungen im Demofall als dokumentierte Beispielzuordnung übernommen |
| Referenzvergleich adidas – Kennzahlen | wie oben | F1–F5, E1–E5, ROI für 2023/2024 (22 Werte) | 22/22 mit Abweichung ≤ 0,000005 | ≤ 5e-6 | F4 als Ø-Wert (O-3); 2024: SBS 18.108, EK 2.895, A 1.124, B −216, C −52, D 265, F1 15,99 %, ROI 6,21 % |
| Referenzvergleich adidas – Kontrollen | wie oben | keine Kontrolle „nicht erfüllt“ | erfüllt | – | Rohbilanz, Zwischensummen, SBS-Gleichheit, A+B+C+D = EBT |
| Referenzvergleich Henkel – Struktur | synthetischer Fall aus berichteten Henkel-Werten (GB 2024 S. 209–211 gedruckt, Gruppen-Excel Blätter Bilanz/GuV) | AV 8.128, UV 11.031, SBS 19.159, EK 4.840, lFK 4.356, kFK 9.964, Passiva 19.160 | erfüllt | Excel: AV 8.129, EK 4.954 | Excel ordnet +1 Rundungsausgleich den Sachanlagen zu und setzt stille Reserven der Anleihen (114) an; nach O-4 nicht im App-Profil |
| Referenzvergleich Henkel – Kennzahlen gleicher Definition | wie oben | Excel-Werte E1 1,003347; E2 0,523 %; E4 12,61 %; F4 Stichtag 16,35 % | erfüllt (≤ 1e-6) | 0 | Nur Kennzahlen mit identischer Definition verglichen |
| Henkel E3 | wie oben | Excel 11,195 % | 11,196 % | < 0,01 PP | Nenner 19.159 (App, AV+UV) vs. 19.160 (Excel mit Rundungsausgleich) |
| Henkel – nicht verglichen | – | – | – | – | F1, F2, F3, F5, ROI, A–D: andere Definitionen in der Excel (stille Reserven, F2 ohne Rückstellungen im Nenner, IAS 29 aus B nach D, eigene Umbuchungen). F3 ist im synthetischen Fall „nicht berechenbar“, weil `abschreibungen_netto` nicht erfasst wurde |
| Rechenkern – Randfälle | synthetische Fälle | Nenner 0 → „nicht berechenbar“; negativer Nenner → „nicht interpretierbar“; fehlender Zinsaufwand → „fehlende Eingänge“ (nicht 0); Überlappungsgruppe nur einmal; vorgeschlagene Umbuchung ohne Wirkung und PDF „VORLÄUFIG“; B→D als Methodenabweichung; Dividendenersatz 2,00 × 178,55 = 357,1 → 357; falsche Einheit → kein Ersatzwert; Restatement-Hinweis ohne Überschreiben; Korrektur erhält Original | erfüllt | – | |
| Extraktion – simuliert | Henkel GB 2024 (echtes PDF, 396 Seiten) + simulierte Modellantwort | Rahmen IFRS/Konzern/2024; Seiten 211–213 ausgewählt; Fundstelle „Zeile“ bei korrekter Seite, „nicht gefunden“ und Status „unklar“ bei falscher Seite; „nicht separat“ übernommen; nicht gefundene Felder „fehlt“; zweiter Lauf aus dem Cache ohne API-Aufruf; HGB-Einzelabschluss abgelehnt; ohne Schlüssel kein Aufruf und keine Beispieldaten | erfüllt | – | Prüft die Verarbeitung, **nicht** die Extraktionsqualität eines Modells |
| Bericht und Export | Demofall, Testdatensatz | PDF enthält alle Abschnitte, Umlaute, „15,99 %“, keine nicht darstellbaren Pfeilzeichen; JSON-Roundtrip mit gleichem ROI; Import mit Schlüsselfeld abgelehnt; Extraktionsprompt ohne Referenzzahlen | erfüllt | – | |
| Oberfläche (AppTest + Browser) | Demofall | neue Sitzung zeigt Demofall; alle zehn Seiten ohne Exception; „Eigenen Geschäftsbericht analysieren“ leert den Fall; zweite Sitzung unabhängig | erfüllt | – | Browser: localhost:8501, Seiten manuell durchgeklickt |

Nicht durchgeführt: Live-Extraktion mit API-Schlüssel (Henkel oder adidas), Vergleich einer echten Extraktion mit den Referenzwerten, Upload des Henkel-PDFs über die Browseroberfläche (das Browserwerkzeug kann keine lokalen Dateien hochladen; derselbe Pfad ist über `pipeline.new_case_from_pdf` getestet).
Die Aussage „65 von 66 bestanden“ aus dem Formelblatt wurde hier nicht nachvollzogen; `data/referenzrechnung.py` wurde nicht ausgeführt.

## Ergänzung P-0003 (2026-12-16): SAIA-Anbindung und Herleitung

Ausgeführt mit `.venv/bin/python -m unittest discover -s tests` (Python 3.11.2): **63 Tests, alle bestanden** (33 aus P-0002 unverändert grün + 30 neue in `tests/test_saia.py`). Alle SAIA-Antworten sind **simuliert**; es wurde kein echter API-Aufruf ausgeführt, weil kein GWDG-Schlüssel konfiguriert ist.

| Testart | Datenbasis | Erwartung | Ergebnis |
|---|---|---|---|
| Konfiguration | Umgebungsvariablen (lokale Secrets im Test ausgeblendet) | Standardwerte; Platzhalter gilt als fehlend; Secrets vor Umgebung; ungültiger Provider gemeldet; kein Wechsel zu Anthropic trotz vorhandenem Anthropic-Schlüssel; Schlüssel nicht in Status/Datenschutztext | erfüllt |
| Antwortprüfung | simulierte Chat-Completions-Antworten | Denkblöcke und Codezäune entfernt; Schemafehler (unzulässige field_id, fehlende Seite) erkannt; genau ein Reparaturversuch; zweimal ungültig → abgelehnt; `finish_reason = length` → abgelehnt | erfüllt |
| Fehlerbehandlung | simulierte HTTP 400/401/404/429/Timeout | verständliche Meldungen ohne Schlüssel; 429 höchstens 2 Wiederholungen mit Retry-After; lange Retry-After-Zeit nicht abgewartet; Timeout bei Generierung nicht wiederholt | erfüllt |
| Cache | Cache-Schlüssel | abhängig von Provider, Modell, Basis-URL, Parametern und Prompt-/Schema-/Formatversion; zweiter Lauf ohne HTTP-Aufruf | erfüllt |
| Diagnose | simulierte `/models`- und Chat-Antworten | 4 Schritte getrennt; ohne Schlüssel kein Netzwerkaufruf; fehlendes Modell und ungültiges JSON erkannt | erfüllt |
| Ablauf | echtes Henkel-PDF + simulierte SAIA-Antwort | PDF → Extraktion → automatisch übernommene Rohwerte (Quelle „saia“) → Rechenkern → PDF-Bericht; HTTP 401 → keine Werte, keine Beispieldaten | erfüllt |
| Herleitung | adidas-Demofall, Henkel-Testfall | jede Kennzahl hat Formel, Einheit, Profil, Formelversion, Definitionsquelle, Status und Rohwerte; F2-Kette entspricht Formelblatt Abschn. 2 (monetäres UV 2024 = 6.916); Topf A zeigt Umbuchungen; fehlende Abschreibungen (Henkel F3) erscheinen als Einschränkung; PDF enthält Definitionen und offene Punkte | erfüllt |
| Oberfläche | lokaler Prüfserver (Port 8502), Demofall | Diagnosebereich zeigt ohne Schlüssel Schritt 1 „fehler“ und 2–4 „übersprungen“; Kennzahlen-Expander zeigen die Kette; keine Exception | erfüllt |

**Ausstehend:** Live-Diagnose und Live-Extraktion über SAIA (Henkel GB 2024, adidas GB 2024), Modellvergleich `qwen3.6-35b-a3b` gegenüber `qwen3-30b-a3b-instruct-2507`, Test von `SAIA_RESPONSE_FORMAT = "json_object"`, Cloud-Bereitstellung. Siehe Teamdatei, OP-T01 bis OP-P05.

## Ergänzung P-0004 (2026-12-16): SAIA-Fehlerursachen, Batches, Live-Prüfung

Alle Live-Aufrufe liefen mit dem lokal hinterlegten GWDG-Schlüssel (Wert nicht protokolliert) gegen `https://chat-ai.academiccloud.de/v1`. Testdokument war Henkel Geschäftsbericht 2024 (396 PDF-Seiten). Werte sind mit dem PDF-Text abgeglichen, nicht mit Referenzlösungen.

### Belegte Fehlerursachen
| Beobachtung | Ursache (gemessen) |
|---|---|
| qwen3.6-35b-a3b scheitert in Diagnose-Schritt 3 | Thinking ist standardmäßig an. Bei `max_tokens=64` gingen alle 64 Tokens in die Denkphase (`reasoning_tokens=64`), `content` blieb leer, `finish_reason=length`. Mit `chat_template_kwargs={"enable_thinking": false}` antwortet das Modell in 0,1 s mit 2 Tokens. Kein Verbindungsfehler. |
| DeepSeek: Fehler mit `max_tokens=16000` | Der alte Einzelauftrag (14 Seiten, 25.693 Zeichen, 44 Felder, 13.489 Eingabetokens) lief 110 s und endete mit `finish_reason=length`. Alle 16.000 Ausgabetokens waren Denk-Tokens, `content` blieb leer. Kein HTTP- oder Kontextfehler. Ein kleiner Test mit `max_tokens=16000` war erfolgreich. |
| gemma-4-31b-it: Timeout nach 300 s | Nicht erneut als Einzelauftrag gemessen. Erklärung aus den Batch-Messungen: Gemma erzeugt bei rund 0 Denk-Tokens etwa 35–50 Tokens/s. 88 Feld-Jahr-Einträge mit Belegen (geschätzt mehr als 10.000 Ausgabetokens) brauchen in einem Auftrag deutlich über 300 s. Diese Ursache ist abgeleitet, nicht direkt belegt. |

### Live-Ergebnisse
1. **Kleiner Ausschnitt** (PDF-S. 211–212, 4 Bilanzfelder × 2 Jahre):

| Modell | Ergebnis | Laufzeit |
|---|---|---|
| gemma-4-31b-it | 8/8 korrekt | 36 s |
| deepseek-v4.1-flash-1017 | 8/8 korrekt, 1.549 Denk-Tokens | 22 s |
| qwen3-30b-a3b-instruct-2507 | nur 4/8, Vorjahr fehlt | 4 s |
| qwen3.6-35b-a3b (Non-Thinking) | zweimal ungültige `field_id`, verworfen | – |

2. **Vollständige Haupttabellen** (8 Batches, 14 Seiten, 44 Felder):

| Modell | Ergebnis | Laufzeit gesamt | je Einzelaufruf |
|---|---|---|---|
| gemma | 8/8 Batches ok | 413 s | 13–132 s; der Batch mit 132 s enthielt einen Format-Reparaturversuch, jeder Aufruf blieb unter 120 s |
| deepseek | 8/8 Batches ok | 254 s | 6–57 s; bis zu 5.832 Denk-Tokens je Batch |

3. **Vollständiger Bericht mit Anhang** (Haupttabellen aus dem Cache):
   - **gemma:**
     - 19/20 Batches im ersten Lauf, 162 s. A-12 wurde verworfen, weil das Modell „ [Anhang]“ an die Feld-IDs angehängt hatte.
     - Die Extraktion wurde korrekt als „unvollständig“ markiert; die betroffenen Felder standen als fehlend mit Hinweis, nicht als 0.
     - **Fortsetzen:** 19 Batches aus dem Cache, nur A-12 neu gesendet, 14,7 s, Status „vollständig“.
     - Ergebnis: 89 von 124 Feld-Jahr-Kombinationen belegt, 35 fehlend (u. a. Material- und Personalaufwand, die bei Henkel im UKV nicht separat stehen), 1 unklar (Strich „–“ bei Schulden zur Veräußerung 2023).
   - **deepseek:**
     - 20/22 Batches, 363 s. A-11 wurde zweimal halbiert und dann erfolgreich extrahiert.
     - A-01 und A-10 (je 1 Feld) waren nicht weiter teilbar, weil die Denkphase das ganze Budget von 6.840 Tokens verbrauchte. Sie wurden als abgeschnitten erkannt, nicht übernommen und als „unvollständig“ markiert.

### Fachliche Auffälligkeiten (menschlich zu prüfen)
- Gemma übernahm als `zinsaufwand` den Zinsaufwand aus der Pensionstabelle (PDF-S. 272: 158 bzw. 167 Mio. €). DeepSeek lehnte dieselbe Stelle als nicht passend ab. Der Wert ist als „automatisch, nicht manuell geprüft“ gekennzeichnet; fachlich ist das vermutlich nicht der gesuchte Zinsaufwand (O-6).
- `finanzaufwendungen` wurde positiv (113) ausgegeben, in der GuV steht ein negatives Vorzeichen. Das Modell hat das in `note` vermerkt.

### Folgerungen
- `gemma-4-31b-it` hat auf diesem einen Testdokument die Haupttabellen vollständig und korrekt extrahiert; nach einmaligem Fortsetzen war auch der Anhang vollständig. Das ist ein Einzelfall, keine Validierung über mehrere Unternehmen.
- Die DeepSeek-Modelle liefern gute Werte, aber ihre Denkphase lässt sich über SAIA nicht dokumentiert abschalten und ist unberechenbar lang. Für den Standardbetrieb sind sie daher ungeeignet, solange es keinen dokumentierten Schalter gibt.
- `qwen3-30b-a3b-instruct-2507` liefert im Test keine Vorjahreswerte. `qwen3.6-35b-a3b` im Non-Thinking-Modus lieferte zweimal ungültige Feld-IDs. Mit dem neuen Vorfilter (Zusatz „[…]“ wird bereinigt, unbekannte IDs werden verworfen) ist das nicht erneut live geprüft.
- Offen: Vergleich auf einem festen Testbestand mit weiteren Unternehmen (OP-T02).

### Automatisierte Tests
`.venv/bin/python -m unittest discover -s tests`: 89 Tests, OK, 1 übersprungen (Test „ohne Schlüssel“, weil lokal ein Schlüssel vorhanden ist), Laufzeit ca. 108 s. Neu in `tests/test_batching.py` (26 Tests, simulierte HTTP-Antworten):
- Modellprofile und Diagnose mit demselben Profil
- Fehlerarten: Parameter, Kontext, abgeschnitten mit leerer bzw. teilweiser Antwort, leer, Timeout
- Planung: keine Seite weggelassen, Feldgruppen, begrenztes Teilen
- abgeschnittene Antworten werden nicht übernommen
- Zusammenführung bewahrt Jahre, Einheiten und Quellen; Konflikte werden markiert
- Teilfehler löschen keine Werte; fehlend bleibt `None`
- Fortsetzen sendet erfolgreiche Batches nicht erneut
- Oberfläche: kein Start durch Rerun
- Vorfilter für Feld-IDs
