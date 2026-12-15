# Formelblatt Bilanzanalyse-App (IFRS-Konzernabschluss)

Stand: 10.12.2026 · Verantwortlich (fachlich): Emma · Für: Hanyu (Umsetzung), Maik (Kapitel 3/5)

> **Zwei Kopien – immer beide ändern:** (1) Projekt „Bilanzanalyse APP“ → `claude/Formelblatt.md`, (2) Emmas OneDrive → `5. Semester\Bilanzanalyse\App-Erstellung Bilanzanalyse\Formelblatt\Formelblatt.md`. Jede Änderung in beiden Dateien vornehmen und das Stand-Datum anpassen.

**Quelle der Definitionen:** Emmas Excel-Analyse adidas 2024 (`Bilanzanalyse_adidas_2024.xlsx`, bewertet nach der Vorgabe „Aufbau Seminararbeit“), mündliche Hinweise aus den Vorlesungsvideos (`Vorlesung_Hinweise_mündlich.md`), Kennzahlenkatalog Baetge/Kirsch/Thiele (Anhang 3) für die Arbeitshypothesen. Folienangaben (F. …) und Kapitelangaben (Kap. …) beziehen sich auf die Vorlesung.

**Prüfung:** Alle Formeln wurden unabhängig von der Excel-Datei in Python nachgerechnet (`referenzrechnung.py`). 65 von 66 Ergebniswerten stimmen exakt überein; die eine Abweichung (F3 2023, Rundung) ist unter O-1 beschrieben und entschieden.

**Status (wie in `docs/decisions.md`):**
- `proposed`: aus Emmas Analyse übernommen; wird `confirmed`, sobald Emma/Maik es freigeben
- `confirmed`: freigegeben (Abschnitt 8: Entscheidungen vom 10.12.2026)

> Hinweis für die App: Die Referenzwerte in Abschnitt 9 und in `adidas_2024_referenzwerte.csv` dienen nur der **Validierung**. Sie dürfen nie in einen Extraktionsprompt gelangen.

---

## 0. Konventionen

| Regel | Festlegung |
|---|---|
| Einheit | Mio. €, wie im Geschäftsbericht. Jede Eingabe speichert ihre Originaleinheit; Umrechnung in Mio. € vor dem Rechnen. |
| Jahre | t = Geschäftsjahr, t−1 = Vorjahr. Zeitvergleich immer t gegen t−1. |
| Durchschnitt (Ø) | (Wert 31.12. t−1 + Wert 31.12. t) / 2. Nur bei F4, Z4, Z5. Für Ø in t−1 wird der Wert t−2 gebraucht (Vorjahresbericht). |
| Tage | 360 Tage pro Jahr |
| Anzeige | Quoten in %, Veränderung in Prozentpunkten (PP). F10 in Jahren, E1 als Faktor bzw. %-Wachstum, Z2–Z5 in Tagen. |
| Arbeitshypothese | ↑ = hoher Wert gut · ↓ = niedriger Wert gut · ○ = keine eindeutige Hypothese (nur „gestiegen/gesunken“, keine Ampel) |
| Tendenz Zeitvergleich | ↑: t > t−1 → „verbessert“; ↓: t < t−1 → „verbessert“; gleich → „gleich“ |
| Branchenvergleich | ↑: Wert ≥ Branche → „besser“; ↓: Wert ≤ Branche → „besser“; sonst „schlechter“ |
| Fehlende Werte | Fehlend ist nicht 0. Ausnahme: stille Reserven/Lasten (nur Nutzereingabe, O-4) und Minderheitenergebnis = 0, wenn nicht angegeben (dann Hinweis anzeigen). |
| Nenner 0 / Pflichtfeld fehlt | Kennzahl „nicht berechenbar“ mit Grund, keine Schätzung |
| Rundungstoleranz | Summenkontrollen: ±2 Mio. € (Geschäftsberichte runden je Posten) |

---

## 1. Pflichtfelder (Rohwerte aus dem Geschäftsbericht)

Feld-IDs wie in `adidas_2024_rohwerte.csv`. Benötigt für t und t−1 (Bilanz zusätzlich t−2 nur für Ø-Kennzahlen).

### 1.1 Konzernbilanz

| Feld-ID | Posten (IFRS-Bilanz) | benötigt für |
|---|---|---|
| `fluessige_mittel` | Flüssige Mittel / Zahlungsmittel und Zahlungsmitteläquivalente | UV, F2, F3, F10, Z11 |
| `kurzfr_finanzanlagen` | Kurzfristige Finanzanlagen | UV, F10, Z11 |
| `ford_lul` | Forderungen aus Lieferungen und Leistungen | UV, F4, Z2, Z5, ROI-Baum |
| `sonst_kurzfr_fin_vw` | Sonstige kurzfristige finanzielle Vermögenswerte | UV |
| `vorraete` | Vorräte | UV, F7, Z3, Z5 |
| `ertragsteuerforderungen` | Forderungen aus Ertragsteuern | UV |
| `sonst_kurzfr_vw` | Sonstige kurzfristige Vermögenswerte | UV |
| `kurzfr_aktiva` | Summe kurzfristige Vermögenswerte (Kontrolle) | Kontrolle |
| `sachanlagen` | Sachanlagen | AV |
| `nutzungsrechte` | Nutzungsrechte (IFRS 16) | AV |
| `goodwill` | Geschäfts- oder Firmenwerte | Kürzung EK |
| `sonst_immat_vw` | Sonstige immaterielle Vermögenswerte | AV |
| `langfr_finanzanlagen` | Langfristige Finanzanlagen | AV |
| `sonst_langfr_fin_vw` | Sonstige langfristige finanzielle Vermögenswerte | AV |
| `aktive_lat_steuern` | Latente Steueransprüche | Kürzung EK |
| `sonst_langfr_vw` | Sonstige langfristige Vermögenswerte | AV |
| `langfr_aktiva` | Summe langfristige Vermögenswerte (Kontrolle) | Kontrolle |
| `bilanzsumme` | Bilanzsumme | Kontrolle |
| `kurzfr_passiva` | Summe kurzfristige Schulden (inkl. kurzfr. Rückstellungen) | kurzfr. FK |
| `verb_lul` | Verbindlichkeiten aus Lieferungen und Leistungen | Z4, Z5 |
| `langfr_passiva` | Summe langfristige Schulden (inkl. Pensionen, Leasing) | langfr. FK |
| `eigenkapital` | Gesamtes Eigenkapital **inkl.** nicht beherrschender Anteile | EK |

### 1.2 Konzern-GuV (Umsatzkostenverfahren)

| Feld-ID | Posten | benötigt für |
|---|---|---|
| `umsatz` | Umsatzerlöse | fast alle E-Kennzahlen, F4 |
| `umsatz_vorjahr` | Umsatzerlöse t−1 (für E1 im Vorjahr: t−2) | E1 |
| `lizenz_provision` | Lizenz- und Provisionserträge | Betriebsleistung |
| `sonst_betr_ertraege` | Sonstige betriebliche Erträge | Betriebsleistung |
| `betriebsergebnis` | Betriebsergebnis (EBIT lt. GuV) | Topf A |
| `finanzertraege` | Finanzerträge | Topf B |
| `finanzaufwendungen` | Finanzaufwendungen | Topf B |
| `ergebnis_vor_steuern` | Gewinn vor Steuern (fortgeführte Geschäftsbereiche) | E4, Kontrolle A–D |
| `ertragsteuern` | Ertragsteuern | nur Anzeige |
| `ergebnis_aufgegeben` | Ergebnis aus aufgegebenen Geschäftsbereichen (nach Steuern) | nur Anzeige |
| `jahresergebnis` | Gewinn/Verlust (Konzernergebnis, inkl. Minderheiten und aufgegebener Bereiche) | F3, E3 |
| `wertminderung_ford_netto` | Wertminderungsaufwand (netto) auf Forderungen: + Zuführung / − Auflösung | Bereinigung |

### 1.3 Anhangangaben

| Feld-ID | Angabe | wo typischerweise | benötigt für |
|---|---|---|---|
| `materialaufwand` | Materialaufwand (Aufwand nach Kostenarten) | Anhang „Sonstige Angaben zur GuV“ (adidas Ziff. 31) | E6, ROI-Baum, Z4 |
| `personalaufwand` | Personalaufwand gesamt | ebd. | E7, ROI-Baum |
| `planmaessige_afa` | Planmäßige Abschreibungen (ohne Wertminderungen) | ebd. | ROI-Baum |
| `abschreibungen_netto` | Abschreibungen und Wertminderungen abzüglich Wertaufholungen | EBITDA-Überleitung bzw. Segmentangaben (adidas Ziff. 25) | F3 |
| `wertminderungen_av` | Wertminderungsaufwendungen (außerplanmäßig) auf AV/Nutzungsrechte | Kostenarten / Anlagenspiegel | Bereinigung → C |
| `wertaufholungen_av` | Wertaufholungen | ebd. | Bereinigung → D |
| `wertminderung_vorraete` | Wertminderung auf Vorräte: + Aufwand / − Ertrag aus Reduzierung | Anhang Vorräte (adidas Ziff. 07) | Bereinigung C/D |
| `ertrag_aufloesung_rst` | Erträge aus Auflösung von Rückstellungen / abgegrenzten Schulden | Sonstige betriebliche Erträge (adidas Ziff. 29) | Bereinigung → D |
| `ertrag_anlagenabgang` | Erträge aus Abgang von Anlagevermögen | ebd. | Bereinigung → C |
| `ertrag_uebergangsdienstleistung` | Einmalige Erträge (bei adidas: Übergangsdienstleistungen Reebok) | ebd. | Bereinigung → C |
| `uebrige_betr_aufwendungen` | Übrige betriebliche Aufwendungen, laut Anhang Einmaleffekte/Abgangsverluste | Konzern-GuV + Erläuterung (adidas Ziff. 30) | Bereinigung → C |
| `zinsaufwand` | Zinsaufwendungen **inkl.** Leasingzinsen; nie den gesamten Finanzaufwand (O-6) | Anhang Finanzergebnis bzw. EBITDA-Überleitung | E2, E3 |
| `dividendensumme` | Vorgeschlagene Dividendensumme für das Geschäftsjahr (Mio. €) | Gewinnverwendungsvorschlag / Brief an Aktionäre | Kürzung EK (vorrangig, O-5) |
| `dividende_je_aktie` | Dividende je Aktie für das Geschäftsjahr (Vorschlag an die HV) | ebd. | Kürzung EK (Ersatz, O-5) |
| `aktienanzahl_mio` | Ausstehende Aktien (Mio. Stück) | Aktienkapitel / Mehrjahresübersicht | Kürzung EK (Ersatz, O-5) |
| `ergebnis_minderheiten` | Auf nicht beherrschende Anteile entfallender Gewinn | Konzern-GuV, unterer Teil | Kürzung EK |
| `eurobond_*_buchwert` / `_zeitwert` | Buchwert und beizulegender Zeitwert der Anleihen (lang-/kurzfristig) | Anhang Finanzinstrumente (adidas Ziff. 28) | stille Reserven (**optional, nur Nutzereingabe**) |
| `sachanlagen_ak_hk` | Historische AK/HK Sachanlagen 31.12. | Anlagenspiegel (adidas Ziff. 09) | F8, Z6 |
| `sachanlagen_kum_afa` | Kumulierte Abschreibungen Sachanlagen 31.12. | ebd. | F8 |
| `sachanlagen_zugaenge` | Zugänge Sachanlagen | ebd. | Z6, Z7 |
| `sachanlagen_abgaenge_rbw` | Abgänge zu Restbuchwerten (AK − kum. AfA der Abgänge) | ebd. | Z6, Z7 |
| `sachanlagen_afa_jahr` | Abschreibungen des Jahres auf Sachanlagen | ebd. | Z7 |
| `operativer_cashflow` | Mittelzufluss aus betrieblicher Tätigkeit | Kapitalflussrechnung | F10 |

---

## 2. Datenaufbereitung Bilanz → Strukturbilanz  `proposed`

Grundsätze (Vorlesung, Video 3): Jede Korrektur hat eine Gegenbuchung, die bilanzanalytischen Aktiva sind gleich den Passiva. Die Aufbereitung ist vor allem für den Branchenvergleich nötig.

**Aktiva**

```
AV  = sonst_immat_vw + sachanlagen + nutzungsrechte + langfr_finanzanlagen
      + sonst_langfr_fin_vw + sonst_langfr_vw
      (+ aufgedeckte stille Reserven AV, nur bei Nutzereingabe; adidas: 0)
      → ohne goodwill, ohne aktive_lat_steuern
monetäres UV = fluessige_mittel + kurzfr_finanzanlagen + ford_lul + sonst_kurzfr_fin_vw
               + ertragsteuerforderungen + sonst_kurzfr_vw
flüssig      = fluessige_mittel + kurzfr_finanzanlagen
UV  = vorraete + monetäres UV
Strukturbilanzsumme (SBS) = AV + UV
```

**Eigenkapital**

```
Dividende   = dividendensumme, falls ausgewiesen; sonst ROUND(dividende_je_aktie × aktienanzahl_mio)   (O-5)
              (angekündigter Vorschlag zählt bereits)
Kürzungen   = goodwill + aktive_lat_steuern + ergebnis_minderheiten + Dividende
Hinzurechn. = stille Reserven Finanzverbindlichkeiten (Buchwert − Zeitwert; negativ = stille Last)
              → nur, wenn die Nutzerin sie eingibt (Abgrenzung lt. Brainstorming)
EK (bilanzanalytisch) = eigenkapital − Kürzungen + Hinzurechnungen
```

**Fremdkapital**

```
langfr. FK = langfr_passiva − stille Reserven langfr. Finanzverbindlichkeiten
kurzfr. FK = kurzfr_passiva + ergebnis_minderheiten + Dividende − stille Reserven kurzfr. Finanzverb.
FK = langfr. FK + kurzfr. FK
Kontrolle: SBS − (EK + FK) innerhalb ±2
```

Was bewusst **nicht** bereinigt wird (fürs Kapitel 7 dokumentieren):
- Nutzungsrechte und Leasingverbindlichkeiten (IFRS 16) bleiben im AV bzw. FK.
- Latente Steuern auf die Korrekturen werden laut Vorlesung aus Vereinfachungsgründen weggelassen.
- Pensionsrückstellungen: keine Anpassung, weil IFRS (IAS 19) mit Marktzins abzinst. Das Thema betrifft nur HGB.
- Selbst geschaffene immaterielle Vermögenswerte bleiben drin (nach IFRS Aktivierungspflicht).
- Stille Reserven im Sachanlagevermögen bzw. bei Immobilien werden nur auf Nutzereingabe berücksichtigt.

---

## 3. Datenaufbereitung GuV → Erfolgsspaltung (Töpfe A–D)  `proposed`

Ausgangspunkt: Betriebsergebnis und Finanzergebnis lt. IFRS-GuV. Steuern werden 1:1 übernommen. Für die Kennzahlen zählen nur A und B („Cut“).

```
Betriebsleistung lt. GuV = umsatz + lizenz_provision + sonst_betr_ertraege
Betriebsaufwand lt. GuV  = Betriebsleistung lt. GuV − betriebsergebnis          (UKV: Restgröße)

Topf A  Betriebsleistung (bereinigt) = Betriebsleistung lt. GuV
                                       − Erträge, die nach C oder D umgebucht werden
        Betriebsaufwand (bereinigt)  = Betriebsaufwand lt. GuV
                                       − Aufwendungen, die nach C umgebucht werden
                                       + Erträge, die im Aufwand saldiert waren und nach D gehen
        A = Betriebsleistung (bereinigt) − Betriebsaufwand (bereinigt)
Topf B  = finanzertraege − finanzaufwendungen                       (ohne Korrekturen)
Topf C  außerordentlicher Erfolg / Liquidationserfolg
Topf D  Bewertungserfolg (kein Zahlungsfluss)
Kontrolle: A + B + C + D = ergebnis_vor_steuern  (Differenz muss 0 sein)
Bereinigtes Ergebnis vor Steuern = A + B
```

**Umbuchungsregeln** (die KI schlägt vor, der Mensch bestätigt jeden Posten):

| Sachverhalt (Signalwörter im Anhang) | Topf | Vorzeichenregel |
|---|---|---|
| Einmalige Erträge, z. B. Übergangsdienstleistungen, Versicherungserstattungen, periodenfremde Erträge | C | Ertrag aus A heraus, in C hinein |
| Erträge aus Abgang von Anlagevermögen | C | wie oben |
| Auflösung von Rückstellungen / abgegrenzten Schulden | D | wie oben |
| Außerplanmäßige Abschreibungen, Impairment auf AV/Nutzungsrechte | C | Aufwand aus A heraus, in C als negativer Wert |
| Wertaufholungen auf AV (im Aufwand saldiert) | D | erhöht den Betriebsaufwand in A, positiv in D |
| Übrige betriebliche Aufwendungen, wenn der Anhang sie als Einmaleffekte/Abgangsverluste beschreibt | C | Aufwand aus A heraus |
| Wertminderung Vorräte | Aufwand → C, Ertrag aus Reduzierung → D | C = −max(0, Wert), D = max(0, −Wert) |
| Wertminderung Forderungen (netto) | Zuführung → C, Auflösung → D | wie bei Vorräten |
| Ergebnis aus aufgegebenen Geschäftsbereichen | nur nachrichtlich | steht nach Steuern, deshalb nicht in A–D |

Der Dozent lässt bei der Wahl zwischen C und D ausdrücklich Spielraum („kein Punktabzug“), weil für die Kennzahlen nur A und B zählen. Die App muss also nur sicherstellen, dass nichts doppelt umgebucht wird und die Kontrolle A+B+C+D aufgeht.

Ein Hinweis aus der Vorlesung für den Erklärtext: Durch die Erfolgsspaltung **sinken** Umsatzerlöse bzw. sonstige betriebliche Erträge (Korrektur des Dozenten zu Folie 117).

---

## 4. Kennzahlen

### 4.1 Pflichtkennzahlen (Zeit- **und** Branchenvergleich)  `proposed`

Laut Vorgabe „Aufbau Seminararbeit“, Anlage 4. Sie bilden zusammen mit E5 und dem ROI-Baum den Umfang der Version 1 (O-8).

| Nr. | Kennzahl | Formel (Feld-IDs bzw. Strukturbilanz) | Folie | Hyp. | Basis |
|---|---|---|---|---|---|
| F1 | Eigenkapitalquote (bereinigt) | EK / SBS | F. 90 | ↑ | bereinigt |
| F2 | Liquiditätsgrad 2 | monetäres UV / kurzfr. FK | F. 102 | ↑ | bereinigt |
| F3 | Schuldentilgungsfähigkeit | (jahresergebnis + abschreibungen_netto) / (FK − fluessige_mittel) | F. 96 | ↑ | gemischt, siehe O-2 |
| F4 | Kundenziel in % | Ø ford_lul / umsatz; ohne Wert t−2: ford_lul / umsatz (Stichtag) mit Hinweis | F. 82 | ↓ | Ø bzw. Stichtag (O-3) |
| F5 | Anlagedeckung | (EK + langfr. FK) / AV | F. 73 | ↑ | bereinigt |
| E1 | Umsatzveränderung | umsatz / umsatz_vorjahr | F. 117 | ↑ | unbereinigt |
| E2 | Zinsaufwandsquote | zinsaufwand / umsatz (UKV: Gesamtleistung = Umsatz) | F. 158 | ↓ | unbereinigt |
| E3 | Gesamtkapitalrentabilität | (jahresergebnis + zinsaufwand) / SBS | F. 152 | ↑ | gemischt |
| E4 | Vereinfachte Umsatzrentabilität | ergebnis_vor_steuern / umsatz | F. 156 | ↑ | unbereinigt |

E1–E4 werden bewusst mit **unbereinigten** GuV-Werten gerechnet, weil die Bundesbank so rechnet.

### 4.2 Weitere Kennzahlen Zeitvergleich (F6–F10, E5–E8)  `proposed`

Vorgabe: 10 F- und 8 E-Kennzahlen im Zeitvergleich. Die Auswahl F6–F10 und E5–E8 ist Emmas Wahl und kann im Team geändert werden. **Version 1: nur E5; die übrigen ab Version 2 (O-8).**

| Nr. | Kennzahl | Formel | Vorlesung | Hyp. |
|---|---|---|---|---|
| F6 | Anlagenintensität | AV / SBS | Kap. 221 | ○ |
| F7 | Vorratsintensität | vorraete / SBS | Kap. 223 | ↓ |
| F8 | Anlagenabnutzungsgrad | sachanlagen_kum_afa / sachanlagen_ak_hk (nur Sachanlagen, ohne Nutzungsrechte) | Kap. 222 | ○ |
| F9 | Kurzfristige FK-Quote | kurzfr. FK / SBS | Kap. 23 | ↓ |
| F10 | Dynamischer Verschuldungsgrad | (FK − flüssig) / operativer_cashflow → in Jahren | Kap. 23 | ↓ |
| E5 | Bereinigte Umsatzrentabilität | Topf A / umsatz | Kap. 31/35 | ↑ |
| E6 | Materialaufwandsquote | materialaufwand / umsatz | Kap. 36 | ↓ |
| E7 | Personalaufwandsquote | personalaufwand / umsatz | Kap. 36 | ↓ |
| E8 | EK-Rentabilität (bereinigt, vor Steuern) | (A + B) / EK | Kap. 35 | ↑ |

### 4.3 Optionale Kennzahlen (Austausch möglich, nicht Version 1)

| Nr. | Kennzahl | Formel | Hyp. |
|---|---|---|---|
| Z1 | Sachanlagenintensität | (sachanlagen + nutzungsrechte) / SBS | ○ |
| Z2 | Kundenziel (DSO, Stichtag) | ford_lul / umsatz × 360 | ↓ |
| Z3 | Lagerdauer (DIH) | vorraete / umsatz × 360 | ↓ |
| Z4 | Lieferantenziel (DPO) | Ø verb_lul / materialaufwand × 360 | ↑ |
| Z5 | Nettokapitalbindungsdauer (CCC) | Ø ford_lul/umsatz×360 + Ø vorraete/umsatz×360 − Z4 | ↓ |
| Z6 | Investitionsquote | (sachanlagen_zugaenge − sachanlagen_abgaenge_rbw) / sachanlagen_ak_hk (t−1) | ↑ |
| Z7 | Wachstumsquote | (sachanlagen_zugaenge − sachanlagen_abgaenge_rbw) / sachanlagen_afa_jahr | ↑ |
| Z8 | Kapitalumschlagshäufigkeit | umsatz / SBS | ↑ |
| Z9 | Statischer Verschuldungsgrad | FK / EK | ↓ |
| Z10 | Deckungsgrad I | EK / AV | ↑ |
| Z11 | Liquidität 1. Grades | flüssig / kurzfr. FK | ↑ |
| Z12 | Liquidität 3. Grades | UV / kurzfr. FK | ↑ |

---

## 5. ROI-Kennzahlensystem (Folie 180)  `proposed`

Bereinigte Daten, **ohne Durchschnittsbildung** (Jahresendwerte), t und t−1 nebeneinander, Pfeile für den Zeitvergleich.

```
ROI = Umsatzrentabilität × Kapitalumschlag      (rechter Ast)
    = EK-Rentabilität × EK-Quote                 (linker Ast)

Umsatzrentabilität = Topf A / umsatz                         (= E5)
  Topf A = Betriebsleistung (bereinigt) − Betriebsaufwand (bereinigt)
    Betriebsleistung = umsatz + sonstige betr. Erträge inkl. Lizenzen (bereinigt, als Restgröße)
    Betriebsaufwand  = materialaufwand + personalaufwand + planmaessige_afa
                       + sonstige betr. Aufwendungen (Restgröße)
Kapitalumschlag = umsatz / SBS
  SBS = AV + UV  (UV: flüssig, ford_lul, vorraete, sonstiges UV als Restgröße)
      = EK + FK  (langfr. FK, kurzfr. FK)
EK-Rentabilität = Topf A / EK     (vor Zinsen, nicht gleich E8)
EK-Quote = EK / SBS               (= F1)
```

Kontrollen: ROI − EKR × EKQ = 0 · ROI − A/SBS = 0 · AV + UV − (EK + FK) innerhalb ±2.

Absolute Größen (Aufwand, Kapital) bekommen keine Ampel (○), nur „gestiegen/gesunken“. Die Bewertung ist laut Vorlesung „subjektiv-objektiv“: Die Rechnung ist objektiv, die Wertung trifft der Mensch.

---

## 6. Branchenwerte  `proposed`

**Quelle:** Deutsche Bundesbank, Statistische Fachreihe *Jahresabschlussstatistik (Verhältniszahlen)*, Mai 2025, S. 42 f. · Branche 4c „Herstellung von Textilien“ · Größenklasse Umsatz ≥ 50 Mio. € · Bezugsjahr 2022 (neuester Stand) · Datenbasis: **HGB-Einzelabschlüsse** (adidas: IFRS-Konzern, siehe Kapitel 7)

| Nr. | Definition Bundesbank | Branche ≥ 50 Mio. € | alle Größenklassen (Info) |
|---|---|---|---|
| F1 | Eigenkapital in % der Bilanzsumme (Wortlaut in der Bundesbank-PDF prüfen) | 42,1 % | 43,1 % |
| F2 | kurzfr. Forderungen + flüssige Mittel in % der kurzfr. Verbindlichkeiten (Rückstellungen **nicht** im Nenner) | 91,6 % | 90,8 % |
| F3 | Cashflow (Jahresergebnis + Abschreibungen) in % der Fremdmittel abzgl. Kasse/Bank | 15,4 % | 17,4 % |
| F4 | Forderungen LuL in % des Umsatzes (**Stichtag**) | 8,4 % | 7,8 % |
| F5 | langfristig verfügbares Kapital in % des Anlagevermögens | 158,7 % | 166,1 % |
| E1 | Umsatz 2022 / Umsatz 2021 (4,24 / 3,89 Mrd. €) | 1,0900 | 1,0846 |
| E2 | Zinsaufwendungen in % der Gesamtleistung | 0,6 % | 0,6 % |
| E3 | Jahresergebnis + Zinsaufwendungen in % der Bilanzsumme | 3,9 % | 4,8 % |
| E4 | Jahresergebnis vor Gewinnsteuern in % des Umsatzes | 3,0 % | 3,7 % |

Branchenwerte für Henkel und Beiersdorf: Maik ergänzt sie mit denselben Metadaten (Ausgabe, Seite, Branche, Größenklasse, Jahr).

---

## 7. Plausibilitätsprüfungen (automatisch)

1. Rohbilanz: Summe der Einzelposten = ausgewiesene Zwischensummen (kurz-/langfristige Aktiva und Passiva, EK) ±2
2. Rohbilanz: Aktiva = Passiva
3. Strukturbilanz: SBS = EK + FK ±2
4. Erfolgsspaltung: A + B + C + D = ergebnis_vor_steuern (exakt bzw. ±1)
5. GuV (UKV): Betriebsleistung − Betriebsaufwand = betriebsergebnis
6. Vorjahreswerte aus dem aktuellen Bericht ≠ Werte aus dem Vorjahresbericht → Hinweis „mögliches Restatement“ (bei adidas: Umgliederung 2023 zwischen sonst. kurzfr. finanziellen und sonst. kurzfr. Vermögenswerten)
7. Warnungen: EK-Quote > 100 % oder < 0, Umsatz ≤ 0, Materialaufwand > Umsatz, Personalaufwand > Umsatz, eine Quote springt um mehr als 50 PP gegenüber dem Vorjahr (Grenze ist ein Vorschlag)
8. Materialaufwand stammt aus dem Anhang (Kostenarten), nicht aus Umsatz- oder Vertriebskosten → Beleg muss „Materialaufwand“ enthalten

---

## 8. Entscheidungen (ehemals offene Punkte)  `confirmed`

Entschieden von Emma am 10.12.2026. Die Regeln oben sind entsprechend angepasst.

| ID | Frage | Entscheidung | Auswirkung adidas |
|---|---|---|---|
| O-1 | F3: Welches Jahresergebnis? Excel nimmt 2023 −15 (Rundung im ausgeblendeten Blatt), die GuV zeigt −14. | **Konzernergebnis lt. GuV** (`jahresergebnis`) mit Beleg | F3 2023: 9,89 % statt 9,88 % (Excel) |
| O-2 | F3 subtrahiert nur `fluessige_mittel`, F10 zusätzlich kurzfr. Finanzanlagen. | **So lassen.** F3 wie Bundesbank („Kasse und Bankguthaben“), F10 wie bisher; Unterschied im Erklärtext nennen | 2023: 34 Mio. € Unterschied |
| O-3 | F4 mit Ø-Bestand (Vorlesung) oder Stichtag (Bundesbank)? | **Ø mit Ersatz:** Ø, wenn der Wert t−2 vorliegt (Vorjahresbericht hochgeladen); sonst Stichtagswert mit Hinweis „Stichtag statt Ø, da Vorjahresbericht fehlt“. Im Branchenvergleich zusätzlich den Stichtagswert anzeigen. Gilt ebenso für Z4/Z5. | 2024: 9,1 % (Ø) / 10,2 % (Stichtag) |
| O-4 | Stille Reserven der Anleihen | **Nur Nutzereingabe** (optionales Feld, Version 1 ohne). Validierung gegen Spalte `app_ohne_stille_reserven`; Abweichung zur Excel in Kapitel 6 erklären | F1 2024: 16,0 % statt 16,8 % |
| O-5 | Dividende: Summe oder je Aktie × Anzahl? | **Ausgewiesene Dividendensumme**, wenn im GB genannt; sonst `dividende_je_aktie × aktienanzahl_mio`. Beleg anzeigen | adidas: 357 (identisch) |
| O-6 | Zinsaufwand für E2/E3 | **Nur Zinsaufwand inkl. Leasingzinsen lt. Anhang.** Finanzaufwand insgesamt nie als Ersatz; fehlt der Wert, sind E2/E3 „nicht berechenbar“ | E2 2024: 0,93 % (Finanzaufwand wäre 1,34 %) |
| O-7 | Branchenzuordnung | **Nutzerin wählt** aus der Liste der Bundesbank-Branchen; die App zeigt nur Hinweise (z. B. Segmentanteile), die erfahrene Person prüft die Wahl | adidas: Textilien (Schuhe nicht gesondert ausgewiesen) |
| O-8 | Umfang Version 1 | **F1–F5, E1–E4 (Zeit- und Branchenvergleich), E5 und ROI-Baum.** F6–F10, E6–E8 und Z1–Z12 ab Version 2 | – |

---

## 9. Referenzwerte adidas (Validierung)

Vollständig in `adidas_2024_referenzwerte.csv`, Rohwerte in `adidas_2024_rohwerte.csv`. Spalte „App“ = ohne stille Reserven und mit Jahresergebnis lt. GuV (Entscheidungen O-4, O-1) – das ist der Sollwert für die App; Spalte „Excel“ = Emmas Analyse.

| | 2023 App | 2023 Excel | 2024 App | 2024 Excel |
|---|---|---|---|---|
| Strukturbilanzsumme | 15.423 | 15.423 | 18.108 | 18.108 |
| EK bilanzanalytisch | 2.143 | 2.307 | 2.895 | 3.039 |
| Topf A / B / C / D | 579 / −203 / −352 / 41 | gleich | 1.124 / −216 / −52 / 265 | gleich |
| F1 EK-Quote | 13,9 % | 15,0 % | 16,0 % | 16,8 % |
| F2 Liquiditätsgrad 2 | 64,2 % | 64,3 % | 69,0 % | 69,0 % |
| F3 Schuldentilgung | 9,8 % | 9,9 % | 15,8 % | 16,0 % |
| F4 Kundenziel (Ø) | 10,3 % | 10,3 % | 9,1 % | 9,1 % |
| F5 Anlagedeckung | 128,2 % | 128,4 % | 130,4 % | 130,4 % |
| E1 Umsatzveränderung | −4,8 % | −4,8 % | +10,5 % | +10,5 % |
| E2 Zinsaufwandsquote | 0,76 % | 0,76 % | 0,93 % | 0,93 % |
| E3 Gesamtkapitalrent. | 1,0 % | 1,0 % | 5,8 % | 5,8 % |
| E4 Vereinf. Umsatzrent. | 0,3 % | 0,3 % | 4,7 % | 4,7 % |
| E5 Bereinigte Umsatzrent. | 2,7 % | 2,7 % | 4,7 % | 4,7 % |
| ROI | 3,75 % | 3,75 % | 6,21 % | 6,21 % |
