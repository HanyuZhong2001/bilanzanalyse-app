"""Referenzrechnung adidas 2023/2024 nach Formelblatt.

Liest NUR die Rohwerte aus Emmas Excel-Analyse (Blätter 'Rohdaten Bilanz' und
'Rohdaten GuV'), rechnet alle Kennzahlen unabhängig nach dem Formelblatt neu und
vergleicht sie mit den Ergebniszellen der Excel-Anlagen.

Aufruf: python3 referenzrechnung.py <Bilanzanalyse_adidas_2024.xlsx> <ausgabe.csv>
"""
import csv
import sys

import openpyxl

# --- Rohfelder: Feld-ID -> Zeile im Blatt 'Rohdaten Bilanz' (Spalten B=2022, C=2023, D=2024)
BILANZ = {
    "fluessige_mittel": 6, "kurzfr_finanzanlagen": 7, "ford_lul": 8,
    "sonst_kurzfr_fin_vw": 9, "vorraete": 10, "ertragsteuerforderungen": 11,
    "sonst_kurzfr_vw": 12, "kurzfr_aktiva": 13,
    "sachanlagen": 14, "nutzungsrechte": 15, "goodwill": 16, "sonst_immat_vw": 17,
    "langfr_finanzanlagen": 18, "sonst_langfr_fin_vw": 19, "aktive_lat_steuern": 20,
    "sonst_langfr_vw": 21, "langfr_aktiva": 22, "bilanzsumme": 23,
    "kurzfr_passiva": 33, "verb_lul": 26, "langfr_passiva": 42, "eigenkapital": 47,
    "dividende_je_aktie": 52, "aktienanzahl_mio": 53, "ergebnis_minderheiten": 54,
    "eurobond_lang_buchwert": 56, "eurobond_lang_zeitwert": 57,
    "eurobond_kurz_buchwert": 58, "eurobond_kurz_zeitwert": 59,
    "sachanlagen_ak_hk": 62, "sachanlagen_kum_afa": 63, "sachanlagen_zugaenge": 64,
    "sachanlagen_abgaenge_rbw": 65, "sachanlagen_afa_jahr": 66, "operativer_cashflow": 67,
}
# 'Rohdaten GuV' (Spalten B=2023, C=2024)
GUV = {
    "umsatz": 5, "lizenz_provision": 8, "sonst_betr_ertraege": 9,
    "ertrag_aufloesung_rst": 10, "ertrag_uebergangsdienstleistung": 11, "ertrag_anlagenabgang": 12,
    "uebrige_betr_aufwendungen": 17, "wertminderung_ford_netto": 18, "betriebsergebnis": 19,
    "finanzertraege": 20, "finanzaufwendungen": 22, "zinsaufwand": 23,
    "ergebnis_vor_steuern": 25, "ertragsteuern": 26, "ergebnis_aufgegeben": 28,
    "jahresergebnis": 29, "materialaufwand": 31, "personalaufwand": 35,
    "abschreibungen_netto": 36, "wertminderungen_av": 38, "wertaufholungen_av": 39,
    "planmaessige_afa": 40, "wertminderung_vorraete": 41, "umsatz_vorjahr": 42,
}


def lade_rohwerte(pfad):
    wb = openpyxl.load_workbook(pfad, data_only=True)
    b, g = wb["Rohdaten Bilanz"], wb["Rohdaten GuV"]
    roh = {2022: {}, 2023: {}, 2024: {}}
    for feld, zeile in BILANZ.items():
        for jahr, spalte in ((2022, "B"), (2023, "C"), (2024, "D")):
            roh[jahr][feld] = b[f"{spalte}{zeile}"].value
    for feld, zeile in GUV.items():
        for jahr, spalte in ((2023, "B"), (2024, "C")):
            roh[jahr][feld] = g[f"{spalte}{zeile}"].value
    return wb, roh


def nz(x):
    """Fehlend -> 0 nur dort, wo das Formelblatt es ausdrücklich erlaubt (stille Reserven)."""
    return 0 if x in (None, "") else x


def strukturbilanz(r):
    s = {}
    s["av"] = (r["sonst_immat_vw"] + r["sachanlagen"] + r["nutzungsrechte"] + r["langfr_finanzanlagen"]
               + r["sonst_langfr_fin_vw"] + r["sonst_langfr_vw"])  # ohne Goodwill, ohne aktive lat. Steuern
    s["vorraete"] = r["vorraete"]
    s["monetaeres_uv"] = (r["fluessige_mittel"] + r["kurzfr_finanzanlagen"] + r["ford_lul"]
                          + r["sonst_kurzfr_fin_vw"] + r["ertragsteuerforderungen"] + r["sonst_kurzfr_vw"])
    s["fluessig"] = r["fluessige_mittel"] + r["kurzfr_finanzanlagen"]
    s["uv"] = s["vorraete"] + s["monetaeres_uv"]
    s["summe_aktiva"] = s["av"] + s["uv"]
    dividende = round(r["dividende_je_aktie"] * r["aktienanzahl_mio"])
    minderheiten = nz(r["ergebnis_minderheiten"])
    sr_lang = nz(r["eurobond_lang_buchwert"]) - nz(r["eurobond_lang_zeitwert"])
    sr_kurz = nz(r["eurobond_kurz_buchwert"]) - nz(r["eurobond_kurz_zeitwert"])
    kuerzungen = r["goodwill"] + r["aktive_lat_steuern"] + minderheiten + dividende
    s["ek"] = r["eigenkapital"] - kuerzungen + sr_lang + sr_kurz
    s["langfr_fk"] = r["langfr_passiva"] - sr_lang
    s["kurzfr_fk"] = r["kurzfr_passiva"] + minderheiten + dividende - sr_kurz
    s["fk"] = s["langfr_fk"] + s["kurzfr_fk"]
    s["summe_passiva"] = s["ek"] + s["fk"]
    return s


def erfolgsspaltung(r):
    t = {}
    betriebsleistung_guv = r["umsatz"] + r["lizenz_provision"] + r["sonst_betr_ertraege"]
    betriebsaufwand_guv = betriebsleistung_guv - r["betriebsergebnis"]
    vorr = r["wertminderung_vorraete"]  # Aufwand (+) / Ertrag (-)
    ford = r["wertminderung_ford_netto"]  # Zuführung (+) / Auflösung (-)
    t["C"] = (r["ertrag_uebergangsdienstleistung"] + r["ertrag_anlagenabgang"]
              - r["wertminderungen_av"] - r["uebrige_betr_aufwendungen"]
              - max(0, ford) - max(0, vorr))
    t["D"] = (r["ertrag_aufloesung_rst"] + r["wertaufholungen_av"]
              + max(0, -ford) + max(0, -vorr))
    t["betriebsleistung"] = (betriebsleistung_guv - r["ertrag_uebergangsdienstleistung"]
                             - r["ertrag_anlagenabgang"] - r["ertrag_aufloesung_rst"])
    t["betriebsaufwand"] = (betriebsaufwand_guv - r["wertminderungen_av"] + r["wertaufholungen_av"]
                            - r["uebrige_betr_aufwendungen"] - vorr - ford)
    t["A"] = t["betriebsleistung"] - t["betriebsaufwand"]
    t["B"] = r["finanzertraege"] - r["finanzaufwendungen"]
    t["kontrolle"] = t["A"] + t["B"] + t["C"] + t["D"] - r["ergebnis_vor_steuern"]
    t["bereinigt_vor_steuern"] = t["A"] + t["B"]
    return t


def kennzahlen(roh, j):
    r, v = roh[j], roh[j - 1]
    s, sv = strukturbilanz(r), strukturbilanz(v)
    t = erfolgsspaltung(r)
    k = {}
    k["F1"] = s["ek"] / s["summe_aktiva"]
    k["F2"] = s["monetaeres_uv"] / s["kurzfr_fk"]
    k["F3"] = (r["jahresergebnis"] + r["abschreibungen_netto"]) / (s["fk"] - r["fluessige_mittel"])
    k["F4"] = (v["ford_lul"] + r["ford_lul"]) / 2 / r["umsatz"]
    k["F5"] = (s["ek"] + s["langfr_fk"]) / s["av"]
    k["F6"] = s["av"] / s["summe_aktiva"]
    k["F7"] = s["vorraete"] / s["summe_aktiva"]
    k["F8"] = r["sachanlagen_kum_afa"] / r["sachanlagen_ak_hk"]
    k["F9"] = s["kurzfr_fk"] / s["summe_aktiva"]
    k["F10"] = (s["fk"] - s["fluessig"]) / r["operativer_cashflow"]
    k["E1"] = r["umsatz"] / r["umsatz_vorjahr"]
    k["E2"] = r["zinsaufwand"] / r["umsatz"]
    k["E3"] = (r["jahresergebnis"] + r["zinsaufwand"]) / s["summe_aktiva"]
    k["E4"] = r["ergebnis_vor_steuern"] / r["umsatz"]
    k["E5"] = t["A"] / r["umsatz"]
    k["E6"] = r["materialaufwand"] / r["umsatz"]
    k["E7"] = r["personalaufwand"] / r["umsatz"]
    k["E8"] = t["bereinigt_vor_steuern"] / s["ek"]
    k["ROI"] = t["A"] / s["summe_aktiva"]
    k["Kapitalumschlag"] = r["umsatz"] / s["summe_aktiva"]
    k["EKR_Betriebserfolg"] = t["A"] / s["ek"]
    return k, s, t


# Excel-Zellen der Ergebnisse: (Blatt, Zelle 2023, Zelle 2024)
EXCEL = {
    "F1": ("Anlage 3a Zeitvergleich F", "F7", "G7"), "F2": ("Anlage 3a Zeitvergleich F", "F8", "G8"),
    "F3": ("Anlage 3a Zeitvergleich F", "F9", "G9"), "F4": ("Anlage 3a Zeitvergleich F", "F10", "G10"),
    "F5": ("Anlage 3a Zeitvergleich F", "F11", "G11"), "F6": ("Anlage 3a Zeitvergleich F", "F15", "G15"),
    "F7": ("Anlage 3a Zeitvergleich F", "F16", "G16"), "F8": ("Anlage 3a Zeitvergleich F", "F17", "G17"),
    "F9": ("Anlage 3a Zeitvergleich F", "F18", "G18"), "F10": ("Anlage 3a Zeitvergleich F", "F19", "G19"),
    "E1": ("Anlage 3b Zeitvergleich E", "F7", "G7"), "E2": ("Anlage 3b Zeitvergleich E", "F8", "G8"),
    "E3": ("Anlage 3b Zeitvergleich E", "F9", "G9"), "E4": ("Anlage 3b Zeitvergleich E", "F10", "G10"),
    "E5": ("Anlage 3b Zeitvergleich E", "F14", "G14"), "E6": ("Anlage 3b Zeitvergleich E", "F15", "G15"),
    "E7": ("Anlage 3b Zeitvergleich E", "F16", "G16"), "E8": ("Anlage 3b Zeitvergleich E", "F17", "G17"),
    "ROI": ("Anlage 5 ROI-Kennzahlensystem", "D7", "E7"),
    "Kapitalumschlag": ("Anlage 5 ROI-Kennzahlensystem", "D18", "E18"),
    "EKR_Betriebserfolg": ("Anlage 5 ROI-Kennzahlensystem", "D5", "E5"),
}
ZWISCHEN = {  # Strukturbilanz / Töpfe: (Blatt, Zelle 2023, Zelle 2024)
    "Strukturbilanz AV": ("s", "av", "Anlage 1 Datenaufb. Bilanz", "C12", "D12"),
    "Strukturbilanz UV": ("s", "uv", "Anlage 1 Datenaufb. Bilanz", "C19", "D19"),
    "Strukturbilanzsumme Aktiva": ("s", "summe_aktiva", "Anlage 1 Datenaufb. Bilanz", "C25", "D25"),
    "EK bilanzanalytisch": ("s", "ek", "Anlage 1 Datenaufb. Bilanz", "C47", "D47"),
    "Langfr. FK": ("s", "langfr_fk", "Anlage 1 Datenaufb. Bilanz", "C53", "D53"),
    "Kurzfr. FK": ("s", "kurzfr_fk", "Anlage 1 Datenaufb. Bilanz", "C58", "D58"),
    "Strukturbilanzsumme Passiva": ("s", "summe_passiva", "Anlage 1 Datenaufb. Bilanz", "C65", "D65"),
    "Topf A": ("t", "A", "Anlage 2 Datenaufb. GuV", "C25", "D25"),
    "Topf B": ("t", "B", "Anlage 2 Datenaufb. GuV", "C32", "D32"),
    "Topf C": ("t", "C", "Anlage 2 Datenaufb. GuV", "C42", "D42"),
    "Topf D": ("t", "D", "Anlage 2 Datenaufb. GuV", "C50", "D50"),
    "Kontrolle A+B+C+D - EvSt": ("t", "kontrolle", "Anlage 2 Datenaufb. GuV", "C56", "D56"),
}


def main(pfad, ausgabe):
    wb, roh = lade_rohwerte(pfad)
    erg = {j: kennzahlen(roh, j) for j in (2023, 2024)}
    zeilen, abweichungen = [], 0
    for name, (art, key, blatt, z23, z24) in ZWISCHEN.items():
        for j, zelle in ((2023, z23), (2024, z24)):
            k, s, t = erg[j]
            wert = (s if art == "s" else t)[key]
            soll = wb[blatt][zelle].value
            diff = wert - soll
            abweichungen += abs(diff) > 0.5
            zeilen.append([name, j, wert, soll, round(diff, 6), f"{blatt}!{zelle}"])
    for name, (blatt, z23, z24) in EXCEL.items():
        for j, zelle in ((2023, z23), (2024, z24)):
            wert = erg[j][0][name]
            soll = wb[blatt][zelle].value
            diff = wert - soll
            abweichungen += abs(diff) > 1e-9
            zeilen.append([name, j, round(wert, 6), round(soll, 6), round(diff, 9), f"{blatt}!{zelle}"])
    with open(ausgabe, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Kennzahl/Groesse", "Jahr", "Referenzrechnung", "Excel", "Differenz", "Excel-Zelle"])
        w.writerows(zeilen)
    for z in zeilen:
        if z[4] != 0:
            print("ABWEICHUNG", z)
    print("Zeilen:", len(zeilen), "Abweichungen über Toleranz:", abweichungen)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
