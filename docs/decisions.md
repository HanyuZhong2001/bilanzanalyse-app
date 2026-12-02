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
