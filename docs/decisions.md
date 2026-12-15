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
