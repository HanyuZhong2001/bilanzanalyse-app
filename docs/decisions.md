# Entscheidungen und offene Fachregeln

Stand: 2026-12-02. Emmas Brainstorming ist eine Planungsquelle, keine abgeschlossene fachliche Spezifikation. Keine der nachfolgenden vorgeschlagenen Gruppenentscheidungen als bereits beschlossen darstellen.

## Confirmed durch Hannas Auftrag
- Hanna verantwortet Code und technische Integration.
- Diese Runde dient Einrichtung und Klärung. Die eigentliche App entsteht erst in der nächsten Entwicklungsphase.
- Ein persönliches privates GitHub Repository ist die gewünschte Codeablage. Die Einrichtung erfolgt auf Hannas Mac; dieses Vorbereitungspaket hat noch keinen Remotezugriff eingerichtet.

## Proposed für das Team
- Variante C: Python und Streamlit, unterstützt durch Claude Code; Laufzeit-KI über die Anthropic API.
- IFRS-Konzernabschlüsse als Kern. HGB erkennen und abgrenzen, nicht mit ungeprüften Ergebnissen bedienen.
- Erst adidas als Entwicklungsfall, anschließend Henkel und Beiersdorf; pro Testfall muss der Prüfstatus der Referenz klar sein.
- Rohwerte mit Belegen, menschliche Bestätigung und feste Rechenfunktionen trennen.
- Vor den Feiertagen stabilisieren; Modellvalidierung nicht erst am 28. Dezember beginnen.

## Open vor den jeweiligen Rechenfunktionen
1. Endgültiger Kennzahlenumfang: Der Einzelarbeitsvorlage folgend zunächst alle 18 Zeitvergleichs- und die darin enthaltenen 9 Branchenvergleichskennzahlen erfassen; konkrete Freigabe im Team.
2. Definition jeder Kennzahl: Zähler, Nenner, Vorzeichen, Einheit, Anfang/Ende/Durchschnitt und Bereinigungszustand.
3. A/B/C/D: Definitionen aus der Lehrveranstaltung, Einordnung, Vorzeichen und Überleitungsrechnung ohne Doppelerfassung.
4. Datenbereinigung: Welche Vermögens- und Kapitalpositionen werden paarweise oder gesondert angepasst? Wann soll eine bereinigte Bilanzgleichheit gelten?
5. Branchenstatistik: konkrete Ausgabe, Jahr, Wirtschaftszweig, Größenklasse, Rechtsform und gewogener Durchschnitt versus Quartile.
6. Ampeln: begründete Kriterien; bei fehlender Vergleichbarkeit eine Hinweisanzeige statt eines scheingenauen Gut/Schlecht-Urteils.
7. IFRS-UKV: Umgang mit nicht verfügbaren Materialaufwendungen und mit Personenaufwendungen unterschiedlichen Umfangs.
8. Qualitative Bilanzpolitik, ESG und Gesamturteil: Welche menschlichen Eingaben, Belege und Gewichtungen sollen in der Endfassung unterstützt werden?
9. Welche zusätzliche Eröffnungsbilanz ist für Durchschnittswerte im Vorjahr nötig?
10. API-Zugang, freigegebenes Kostenbudget, Modell und Bereitstellungsziel. Standard-Teamzugang allein ist noch kein eingerichteter API-Zugang.

## Open beim Dozenten
- Reicht eine im Kurs zugängliche funktionsfähige Testanwendung? Öffentlicher Internetzugang ist in den vorliegenden Anforderungen nicht ausdrücklich verlangt.
- Obergrenze des Anhangs und Umfang des abzugebenden Promptprotokolls.
- Hochschulvorlage für KI-Nutzungserklärung, vollständige formale Vorgaben und verbindliche Abgabe-/Präsentationstermine.

## Iteration 1 – Technische Umsetzung (P-0001, 2026-12-02)
- Confirmed durch Hannas Auftrag P-0001: In dieser Iteration werden extrahierte Werte ohne manuelle Einzelbestätigung übernommen und als „automatisch extrahiert, nicht manuell geprüft“ gekennzeichnet. Dies weicht für diese Iteration bewusst von der Regel „Menschen bestätigen Werte“ in CLAUDE.md ab.
- Confirmed durch P-0001: Kennzahlen bleiben Platzhalter ohne Formel; Beispielnamen (Eigenkapitalquote, Liquidität 3. Grades, EBIT-Marge, ROI) sind kein verbindlicher Katalog.
- Proposed (technisch, vom Team zu bestätigen): Standardmodell `claude-opus-5-5`, Effort `medium`; Extraktion über strukturierte Ausgabe statt nativer Citations, daher technische Fundstellenprüfung gegen den PDF-Text.
- Open: Rechenfunktionen und Bereinigungsregeln (siehe oben), Umgang mit angepassten Vorjahreswerten (Restatements) über einen reinen Prüfhinweis hinaus.

## Abgabeversion (P-0002, 2026-12-15)
Fachliche Grundlage: `docs/fachlich/Formelblatt.md` (Stand 10.12.2026), Entscheidungen O-1 bis O-8. Die Abschnitte 2–7 des Formelblatts haben dort den Status „proposed“. Die App führt sie deshalb als gekennzeichnetes Methodenprofil **„Formelblatt 10.12.2026 – Arbeitsstand“** (`bilanzanalyse/methods.py`, Formelversion `FB-2026-12-10/app-1`), nicht als vom Dozenten freigegebene Definitionen.

### Confirmed durch Hannas Auftrag P-0002
- Zielgruppe Bankpraktikanten, Kreditgebersicht; Ergebnis ist ein Analysevorschlag zur fachlichen Prüfung. Kein Kreditscore, kein Kreditvotum.
- Umfang Version 1 nach O-8: F1–F5, E1–E5, ROI-Baum; F6–F10, E6–E8, Z1–Z12 nur im Katalog („nicht umgesetzt“).
- Automatische Übernahme extrahierter Werte mit optionaler Korrektur (Fortführung von P-0001).
- adidas-Demofall beim ersten Öffnen, gekennzeichnet als „Demofall adidas 2024 – hinterlegte Beispieldaten“.

### Konflikte zwischen Quellen (Status open, App verwendet die Arbeitsregel)
| Kennzahl/Thema | Definition A | Definition B | Arbeitsregel der App | Quelle | Status | Auswirkung |
|---|---|---|---|---|---|---|
| F2 Liquiditätsgrad 2 | Formelblatt: monetäres UV / kurzfr. FK (inkl. Rückstellungen) | Bundesbank/Henkel-Excel: Forderungen + flüssige Mittel / kurzfr. Verbindlichkeiten ohne Rückstellungen | Formelblatt; Bundesbank-nahe Variante nur als Zusatz F2-BBk (benötigt `kurzfr_rueckstellungen`) | Formelblatt Abschn. 6 und S. 291; Henkel-Excel Zeitvergleich | open | Branchenvergleich F2 nur eingeschränkt aussagekräftig |
| F4 Kundenziel | O-3: Ø-Bestand, ohne t−2 Stichtag mit Hinweis | Q&A Nr. 12 / Henkel-Excel: keine Durchschnittsbildung | O-3; Stichtagswert immer zusätzlich als F4-S; Veränderung zwischen Ø und Stichtag „nicht vergleichbar“ | Formelblatt O-3; Excel-Methodikhinweis | open | adidas 2024: 9,12 % (Ø) / 10,19 % (Stichtag) |
| IFRS-5-Vermögen | in UV (Q&A Nr. 5, Excel) | nicht monetär | im UV und in der SBS, nicht im monetären UV der F2 | Formelblatt; Henkel-Excel | proposed | F2 leicht niedriger als bei Einbezug |
| C/D bei Wertminderungen AV | Formelblatt: C | Henkel-Excel: D | C (Regel R-C-IMPAIR), Nutzer kann umbuchen | Formelblatt Abschn. 3 | open | A unverändert, nur C/D-Aufteilung |
| IAS 29 (Hyperinflation) | Excel Henkel: aus B nach D | Formelblatt: B bleibt Finanzergebnis | keine Standardregel; manuelle Umbuchung aus B wird als Methodenabweichung gekennzeichnet | Henkel-Excel Erfolgsspaltung | open | Henkel B 2024: −108 (App) vs. −62 (Excel) |
| Stille Reserven | Excel: Anleihen angesetzt | O-4: nur Nutzereingabe | Erfassung möglich, standardmäßig nicht angesetzt | O-4 | confirmed (O-4) | adidas F1 2024 15,99 % statt 16,8 %; Henkel EK 4.840 statt 4.954 |
| Branchenwerte Textil | Bundesbank Mai 2025 (Formelblatt, Bezugsjahr 2022) | Bundesbank Mai 2026 (2022/2023) | beide als Datensätze; Mai 2025 „nicht gegen Original geprüft“; Nutzer wählt | `bilanzanalyse/referenzdaten/branchen_bundesbank_v1.csv` | proposed | Demofall nutzt Mai 2025 wie das Formelblatt |

### App-Arbeitsregeln (Status proposed, vom Team zu bestätigen)
- Restgrößen: Weichen Einzelposten und Zwischensumme um mehr als ±2 Mio. ab, wird eine gekennzeichnete Restgröße gebildet statt still auszugleichen.
- Minderheitenergebnis fehlt → 0 als sichtbare Annahme (Formelblatt Abschn. 2).
- Dividendenersatz nach O-5 kaufmännisch gerundet (ROUND_HALF_UP); ohne Einheitsangabe „EUR je Aktie“/„Mio. Stück“ kein Ersatzwert.
- Nur Umbuchungen mit Status „übernommen“ wirken; offene Vorschläge machen den Export „vorläufig“. Eine Überlappungsgruppe bzw. ein Rohwert wird nur einmal umgebucht.
- UKV: Betriebsaufwand als Restgröße (Betriebsleistung − Betriebsergebnis); Materialaufwand wird nie aus Umsatzkosten abgeleitet. Fehlt Materialaufwand nach Kostenarten, zeigt der ROI-Baum die Funktionskosten mit Restgröße.
- Branchen-E1 nur aus Aggregaten desselben Berichtskreises; Branchenabstand rein rechnerisch, keine Ampel.
- Vorjahresbericht überschreibt keine Vorjahreswerte des aktuellen Berichts; Abweichungen werden als mögliches Restatement gemeldet.

## SAIA-Anbindung und Nachvollziehbarkeit (P-0003, 2026-12-16)

### Confirmed durch Hannas Auftrag P-0003
- KI-Extraktion über GWDG SAIA / Chat AI (OpenAI-kompatibel) mit den App-Variablen `LLM_PROVIDER`, `SAIA_BASE_URL`, `SAIA_MODEL`, `GWDG_API_KEY`. Anthropic bleibt optional; kein automatischer kostenpflichtiger Wechsel.
- Extrahierte Werte werden weiterhin automatisch übernommen und als „nicht manuell geprüft“ gekennzeichnet.

### Proposed (technisch, vom Team zu bestätigen)
- Vorläufiges Modell `qwen3.6-35b-a3b` (Vorgabe aus P-0003; laut GWDG-Modellübersicht 262K Kontext, Ausgabe nur Text). Alternative `qwen3-30b-a3b-instruct-2507` (256K, „non-thinking“). Ein Qualitätsvergleich wurde nicht durchgeführt (OP-T02).
- `response_format` wird standardmäßig nicht gesendet, weil die SAIA-Dokumentation es nicht beschreibt. JSON-Vorgabe per Prompt (`saia_json_v1`), lokale Schema-Validierung, höchstens ein Formatreparaturversuch. Temperatur 0 (wie im Chat-Beispiel der GWDG-Doku), max. 16000 Antwort-Token, Zeitlimit 300 s, höchstens 2 Wiederholungen bei 429/5xx; Zeitüberschreitungen bei der Generierung werden nicht wiederholt.

### Offene Punkte mit IDs
Die offenen fachlichen Punkte tragen jetzt feste IDs. Sie sind in `bilanzanalyse/definitions.py` (`OPEN_POINTS`) geführt und erscheinen in den Kennzahlen-Expandern, im PDF-Bericht und in der Teamdatei. Die Tabelle „Konflikte zwischen Quellen“ oben entspricht OP-F02 bis OP-F09. Neu bzw. präzisiert:
- OP-F02: F2-Zähler. Q&A Nr. 22c (Wertpapiere des UV nicht im 2. Liquiditätsgrad) widerspricht dem monetären UV des Formelblatts (enthält kurzfristige Finanzanlagen).
- OP-F04: F4. Neben Q&A Nr. 12 regelt auch Q&A Nr. 6 (2016) die Durchschnittsbildung: Ø nur im aktuellen Jahr.
- OP-F05: IFRS 5. Das Formelblatt (Abschn. 2) nennt die Position nicht; die App folgt Q&A Nr. 5 als Arbeitsregel.
- OP-F06: Formelblatt Abschn. 0 („besser/schlechter“) gegenüber neutralem Abstand (P-0002, CLAUDE.md).
- OP-F10: Plausibilitätswarnungen mit Schwellen (Formelblatt Abschn. 7 Nr. 7) sind nicht umgesetzt.
- OP-F01: Freigabe der Formelblatt-Abschnitte 2–7.

## Vorgaben des Dozenten (18.12.2026) und Teamentscheidungen (Stand 2026-12-21)
Die schriftlichen Vorgaben des Dozenten haben Vorrang vor früheren Regeln; danach gilt der Ablauf aus Abbildung 1 der Seminararbeit (Kap. 3.3). Die zusammengefasste Methodik steht in der App an einer Stelle (`bilanzanalyse/definitions.py`, `METHODOLOGY`).

### Confirmed (Vorgabe Dozent)
- Analysezeitraum = Geschäftsjahr des hochgeladenen Berichts (aktuell Geschäftsberichte 2025) mit Vorjahr aus demselben Bericht; kein fest eingestelltes Jahr. Der Demofall bleibt als adidas 2024 gekennzeichnet.
- Bestandsgrößen mit Jahresendwerten, keine Durchschnittswerte (ersetzt O-3; F4 nur noch Stichtag). Der Upload eines Vorjahresberichts entfällt in der Oberfläche.
- Eine F2-Definition im gesamten Tool; kurzfristige Finanzanlagen dürfen einbezogen werden (F2-BBk entfernt).
- Stille Reserven/Lasten bei Finanzinstrumenten sind Pflicht der Datenaufbereitung (ersetzt O-4). Fehlende Angaben gelten als „nicht ermittelbar“, das Ergebnis wird vorläufig gekennzeichnet und nie mit 0 gleichgesetzt.
- Im Branchenvergleich wird vermerkt, dass Branchenwerte aus anderen Geschäftsjahren stammen.
- Kein Prompt-Protokoll erforderlich (CLAUDE.md angepasst).
- Excel-/CSV-Upload ist eine mögliche Alternative, kein Pflichtumfang dieser Runde.

### Confirmed (Team, 2026-12-21)
- KI-Extraktion über GWDG SAIA mit `gemma-4-31b-it`, `SAIA_TIMEOUT = 1000`, `SAIA_MAX_TOKENS = 32000`.
- F2-Nenner wie Formelblatt (einschließlich kurzfristiger Rückstellungen, Minderheitenergebnis und Dividende).
- Stille Reserven/Lasten für Finanzverbindlichkeiten und für finanzielle Vermögenswerte zu fortgeführten Anschaffungskosten (kein Konflikt: Verbindlichkeiten Buchwert − Zeitwert, Vermögenswerte Zeitwert − Buchwert; ohne latente Steuern).
- Werte werden vom Menschen anhand der Fundstelle bestätigt („geprüft und übernommen“); ersetzt die automatische Übernahme aus P-0001/P-0002.
- Vier-Augen-Prinzip wie Seminararbeit Kap. 3.1/3.3: Namen, Rolle per Schalter, Status Entwurf/in Prüfung/freigegeben/Rückfrage, Prüfliste; gleiche Namen verhindern die Freigabe; PDF-Bericht nach Freigabe.
- Interne Kennungen (O-x, OP-Fxx, Q&A-Nummern) nur unter „Details für Prüfer“.
- Vier-Augen-Prinzip als leichte Umsetzung: Bearbeitung und Prüfung in derselben Sitzung (gemeinsam an einem Gerät) oder Übergabe per JSON-Export/-Import; keine Benutzerkonten, keine serverseitige Speicherung.
- Schaltfläche „Testbetrieb: alle Pflichtwerte auf einmal bestätigen“ nur zum Testen; vorgesehen ist die Einzelbestätigung (Vermerk „Testbetrieb“ im Prüfvermerk).
- Optionaler Excel-/CSV-Import über die eigene Vorlage (Batch 5); Status „aus Tabelle importiert“, ohne PDF-Beleg, Berichtsrahmen vom Menschen.

### Proposed (Arbeitsregeln nach IFRS-Fachwissen, vom Team zu prüfen)
- IAS 29 (Hyperinflation): Standardvorschlag aus B nach D (Bewertungseffekt ohne Zahlungsfluss, wie Henkel-Excel); Einzelbestätigung.
- Wertminderungen auf AV nach C; Vorräte/Forderungen vorzeichenabhängig C/D (Formelblatt); IFRS 5 im UV, nicht im monetären UV; UKV-Restgröße im ROI-Baum; Restgrößen über ±2 Mio.
- „Besser/schlechter als die Branche“ und grün/rot nach Arbeitshypothese, ohne Schwellen.
- Branchenvorschlag per Stichwortregel (Textilien, chemische Erzeugnisse); der Mensch wählt und bestätigt.
- Topf B = ausgewiesenes Finanzergebnis (Saldo) vorrangig vor Finanzerträge − Finanzaufwendungen (Henkel 2024: Zinsergebnis −12 ohne sonstiges Finanzergebnis −96 ergab A+B+C+D ≠ EBT).
- Goodwill nur in „Immaterielle Vermögenswerte“ enthalten (z. B. Beiersdorf): Betrag aus dem Anhang erfassen; solange „nicht separat“, Ergebnis vorläufig. Stille Reserven „kein Ansatz“ (keine Instrumente bzw. Buchwert ≈ Zeitwert laut Anhang) nur mit Begründung/Fundstelle; zählt dann als begründete 0.
- Alltagssätze als feste Textbausteine (`bilanzanalyse/laientexte.py`), Formulierungen vom Team zu überarbeiten.

### Open
- Plausibilitätswarnungen mit Schwellen: nicht Version 1.
- Extraktionsqualität von `gemma-4-31b-it` und die neuen Anhangfelder (stille Reserven, IAS 29) sind noch nicht gegen echte Berichte 2025 getestet.
- Branchendaten für weitere Branchen sind nicht hinterlegt.
