"""Offline tests voor funda_beoordeling.py: leentoets 2026, scenario's, poort, score, parsers,
sortering en het datacontract. Geen netwerk, alleen fictieve data.

Draaien: python test_funda_beoordeling.py

De golden file testdata/beoordeling_verwacht.json is de uitvoer van beoordeel() op
testdata/woningen.json met het fictieve profiel uit die fixture (plus de fictieve grens van
€ 1.450 en de fictieve verrijking hieronder). Na een bewuste wijziging van het model:
    python test_funda_beoordeling.py --schrijf-verwacht
en het verschil in de PR uitleggen.
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))

import funda_beoordeling as fb  # noqa: E402

FIXTURE = HIER / "testdata" / "woningen.json"
VERWACHT = HIER / "testdata" / "beoordeling_verwacht.json"
VANDAAG = "2026-11-06"          # de fixture is van 6 november 2026; vaste klok voor de tests
GRENS_FICTIEF = 1450            # fictieve netto grens van de fixture
TWIJFEL_BUURTEN_FIXTURE = ("Mariahoeve", "Houtwijk", "Leyenburg")

# FICTIEF: verzonnen verrijkingswaarden (vorm van funda_verrijking), geen meting van een echte
# buurt of een echt pand. "fout" = de bron gaf geen antwoord; None bij trein = onder de kaartgrens.
VERRIJKING_FICTIEF = {
    "w01": {"bag": {"bouwjaar": 1932, "aantal_vbo_pand": 3}, "fundering": {"verschilzetting": "zeer laag", "paalrot": "zeer laag"},
            "geluid": {"lden_weg": 48, "lnight_weg": 39, "lden_trein": None, "lnight_trein": None},
            "buurt": {"kscore": 9, "onv": 0.10, "tevreden_woonomgeving": 91}},
    "w02": {"bag": {"bouwjaar": 1925, "aantal_vbo_pand": 4}, "fundering": {"verschilzetting": "laag", "paalrot": "zeer laag"},
            "geluid": {"lden_weg": 52, "lnight_weg": 43, "lden_trein": None, "lnight_trein": None},
            "buurt": {"kscore": 8, "onv": 0.05, "tevreden_woonomgeving": 89}},
    "w03": {"bag": {"bouwjaar": 1962, "aantal_vbo_pand": 64}, "fundering": {"verschilzetting": "matig", "paalrot": "zeer laag"},
            "geluid": {"lden_weg": 61, "lnight_weg": 52, "lden_trein": None, "lnight_trein": None},
            "buurt": {"kscore": 5, "onv": -0.05, "tevreden_woonomgeving": 84}},
    "w04": {"bag": {"bouwjaar": 1908, "aantal_vbo_pand": 3}, "fundering": "fout",
            "geluid": {"lden_weg": 50, "lnight_weg": 41, "lden_trein": None, "lnight_trein": None},
            "buurt": {"kscore": 8, "onv": 0.08, "tevreden_woonomgeving": 92}},
    "w05": {"bag": {"bouwjaar": 1929, "aantal_vbo_pand": 6}, "fundering": {"verschilzetting": "laag", "paalrot": "zeer laag"},
            "geluid": {"lden_weg": 57, "lnight_weg": 48, "lden_trein": None, "lnight_trein": None},
            "buurt": {"kscore": 7, "onv": 0.02, "tevreden_woonomgeving": 88}},
    "w06": {"bag": {"bouwjaar": 1958, "aantal_vbo_pand": 48}, "fundering": {"verschilzetting": "hoog", "paalrot": "zeer laag"},
            "geluid": {"lden_weg": 47, "lnight_weg": 38, "lden_trein": None, "lnight_trein": None},
            "buurt": {"kscore": 7, "onv": 0.04, "tevreden_woonomgeving": 92}},
    "w07": {"bag": {"bouwjaar": 1998, "aantal_vbo_pand": 36}, "fundering": "niet_nodig",
            "geluid": {"lden_weg": 49, "lnight_weg": 40, "lden_trein": 58, "lnight_trein": 50},
            "buurt": {"kscore": 6, "onv": -0.02, "tevreden_woonomgeving": 87}},
    "w08": {"bag": {"bouwjaar": 2021, "aantal_vbo_pand": 120}, "fundering": "niet_nodig",
            "geluid": {"lden_weg": 63, "lnight_weg": 54, "lden_trein": None, "lnight_trein": None},
            "buurt": {"kscore": 5, "onv": -0.18, "tevreden_woonomgeving": 78}},
    "w09": {"bag": {"bouwjaar": 1895, "aantal_vbo_pand": 2}, "fundering": {"verschilzetting": "matig", "paalrot": "laag"},
            "geluid": {"lden_weg": 54, "lnight_weg": 45, "lden_trein": None, "lnight_trein": None},
            "buurt": {"kscore": 6, "onv": -0.08, "tevreden_woonomgeving": 85}},
    "w10": {"bag": {"bouwjaar": 1968, "aantal_vbo_pand": 80}, "fundering": {"verschilzetting": "laag", "paalrot": "zeer laag"},
            "geluid": {"lden_weg": 56, "lnight_weg": 47, "lden_trein": None, "lnight_trein": None},
            "buurt": {"kscore": 6, "onv": -0.04, "tevreden_woonomgeving": 86}},
    "w11": {"bag": {"bouwjaar": 1935, "aantal_vbo_pand": 4}, "fundering": {"verschilzetting": "zeer laag", "paalrot": "zeer laag"},
            "geluid": "fout", "buurt": {"kscore": 4, "onv": -0.21, "tevreden_woonomgeving": 79}},
    "w12": {"bag": {"bouwjaar": 1955, "aantal_vbo_pand": 8}, "fundering": {"verschilzetting": "laag", "paalrot": "zeer laag"},
            "geluid": {"lden_weg": 53, "lnight_weg": 44, "lden_trein": None, "lnight_trein": None},
            "buurt": {"kscore": 7, "onv": 0.01, "tevreden_woonomgeving": 90}},
    "w13": {"bag": {"bouwjaar": 1936, "aantal_vbo_pand": 5}, "fundering": {"verschilzetting": "zeer laag", "paalrot": "zeer laag"},
            "geluid": {"lden_weg": 45, "lnight_weg": 36, "lden_trein": None, "lnight_trein": None},
            "buurt": {"kscore": 9, "onv": 0.12, "tevreden_woonomgeving": 93}},
}

# FICTIEF financien-blok voor de scenariotests. Geen echte cijfers.
FINANCIEN_FICTIEF = {
    "alleenstaand": True,
    "starter_tot": "2030-01-01",
    "scenarios": {
        "nu": {"bruto_jaar": 52000, "label": "Nu"},
        "later": {"bruto_jaar": 56000, "datum": "2027-07-01", "label": "Later"},
        "later_extra": {"bruto_jaar": 61000, "datum": "2027-07-01", "label": "Met bonus", "voorwaardelijk": True},
    },
    "studieschuld": {"maandlast": 40},
    "bkr": [{"limiet": 1000, "opgezegd": True}],
    "eigen_geld": {"nu": 10000, "datum": "2026-11-06", "per_maand": 300, "buffer": 1500},
    "kosten_koper": {"vast": 5000, "nhg_pct": 0.4},
    "rente": {"pct": 4.2, "datum": "2026-11-01", "rentevast_jaren": 10},
}


def check(naam: str, voorwaarde: bool, extra: str = "") -> bool:
    print(f"  {'OK  ' if voorwaarde else 'FOUT'} {naam}{(' -> ' + extra) if extra else ''}")
    return bool(voorwaarde)


# ---------------------------------------------------------------------------------------
# Hulp: fixture omzetten naar de invoer van beoordeel(), zoals funda_rapport dat straks doet
# ---------------------------------------------------------------------------------------
def _fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _km(listing: dict, werk: dict, factor: float) -> float:
    dlat = math.radians(werk["lat"] - listing["latitude"])
    dlon = math.radians(werk["lon"] - listing["longitude"])
    a = (math.sin(dlat / 2) ** 2 + math.cos(math.radians(listing["latitude"])) * math.cos(math.radians(werk["lat"]))
         * math.sin(dlon / 2) ** 2)
    return round(2 * 6371 * math.asin(math.sqrt(a)) * factor, 1)


def _verrijking(wid: str) -> dict:
    uit = {}
    for bron, v in VERRIJKING_FICTIEF.get(wid, {}).items():
        if v == "fout":
            uit[bron] = {"status": "onbekend", "data": None, "reden": "bron gaf geen antwoord"}
        elif v == "niet_nodig":
            uit[bron] = {"status": "niet_nodig", "data": None}
        else:
            uit[bron] = {"status": "ok", "data": v}
    return uit


def invoer(w: dict, fx: dict) -> tuple:
    """(d, details, routes, twijfel) voor één fixture-woning."""
    listing = w["listing"]
    d = dict(listing)
    d["_track"] = w["track"]
    markt = fx["markt"].get(w["fixture"].get("markt_sleutel") or "") or {}
    mk = fx["makelaars"].get(str(w["fixture"].get("makelaar") or ""), {})
    rev = mk.get("reviews") if isinstance(mk.get("reviews"), dict) and "_fout" not in mk.get("reviews", {}) else {}
    d["_enrichment"] = {
        "price_history": {"changes": w["price_history"] if isinstance(w["price_history"], list) else []},
        # Zoals funda_rapport.verrijk_woning hem vult: de eigen mediaan uit de sitemapcache, met aantal,
        # niveau en bron. "insights" blijft om te laten zien dat de rest van een bron nooit in de uitvoer komt.
        "market": {"avg_asking_price_per_m2": markt.get("avg_asking_price_per_m2"), "aantal": markt.get("aantal", 12),
                   "niveau": markt.get("niveau", "buurt"), "bron": "eigen berekening uit funda's aanbod",
                   "insights": markt},
        "broker": {"name": (mk.get("info") or {}).get("name"), "review_average": rev.get("average"),
                   "review_count": rev.get("number_of_reviews")},
    }
    osrm = bool(w["fixture"].get("osrm"))
    routes = [{"label": x["label"], "km": _km(listing, x, 1.27 if osrm else 1.3), "soort": "weg" if osrm else "schatting"}
              for x in fx["meta"]["werk"]]
    twijfel = []
    if listing.get("neighbourhood") in TWIJFEL_BUURTEN_FIXTURE:
        twijfel.append(f"Twijfelbuurt {listing['neighbourhood']} (jouw lijst). Onderaan gezet.")
    if "leidschendam-voorburg" in (listing.get("city") or "").lower():
        twijfel.append("Stad onduidelijk: Leidschendam of Voorburg? Funda geeft alleen de gemeente.")
    return d, listing, routes, twijfel


def beoordeel_fixture() -> list[dict]:
    fx = _fixture()
    profiel = fx["meta"]["profiel"]
    cfg = fb.laad_config(dict(profiel, beoordeling={"max_woonlasten_netto": GRENS_FICTIEF}))
    rijen = []
    for w in fx["woningen"]:
        d, details, routes, twijfel = invoer(w, fx)
        b = fb.beoordeel(d, details, routes, twijfel, profiel, cfg, _verrijking(w["fixture"]["id"]), vandaag=VANDAAG)
        rijen.append({"id": w["fixture"]["id"], "beoordeling": b})
    return fb.sorteer(rijen)


def _minimaal(**extra) -> dict:
    """Een fictieve woning zonder kenmerken en zonder tekst."""
    d = {"title": "Teststraat 1", "city": "Den Haag", "neighbourhood": "Testbuurt", "price": None, "living_area": None}
    d.update(extra)
    return d


def _fin_woning(prijs, label="C", canon=0, vve=150, energie=170, woz=None) -> dict:
    return {"prijs": prijs, "label": label, "canon_jaar": canon, "vve": vve, "vve_bron": "kenmerk 'Bijdrage VvE'",
            "energie": energie, "stook_in_vve": False, "woz": woz}


# ---------------------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------------------
def test_leentoets() -> bool:
    print("test: leentoets 2026 (tabel 1, labels, alleenstaand, studieschuld, BKR, canon, toetsrente)")
    ok = True
    t = fb.tabel()
    ok &= check("tabeljaar = lopend jaar (faalt op 1 januari: vervang dan de tabel)", t["jaar"] == date.today().year,
                f"tabel {t['jaar']}, nu {date.today().year}")
    ok &= check("96 rijen, 30.000 tot en met 125.000", len(t["_rijen"]) == 96 and min(t["_rijen"]) == 30000
                and max(t["_rijen"]) == 125000)
    ok &= check("62.000 en 4,11% geeft 23,6%", abs(fb.fl_pct(62000, 0.0411) - 0.236) < 1e-9, str(fb.fl_pct(62000, 0.0411)))
    ok &= check("rente als procent werkt ook (4,11)", fb.fl_pct(62000, fb.toetsrente(4.11, 30)) == fb.fl_pct(62000, 0.0411))
    ok &= check("kolomgrens 4,000% valt in 3,501 tot 4,000", abs(fb.fl_pct(62000, 0.04) - 0.227) < 1e-9)
    ok &= check("kolomgrens 4,001% valt in 4,001 tot 4,500", abs(fb.fl_pct(62000, 0.04001) - 0.236) < 1e-9)
    ok &= check("onder 30.000 geldt de rij van 30.000", fb.fl_pct(25000, 0.0411) == fb.fl_pct(30000, 0.0411) == 0.209)
    ok &= check("boven 125.000 geldt de rij van 125.000", fb.fl_pct(140000, 0.07) == 0.322)
    ok &= check("rij 31.999 = rij 31.000", fb.fl_pct(31999, 0.03) == 0.193)
    mh = fb.max_hypotheek(62000, 0.0411, 30, "C", alleenstaand=True)
    ok &= check("label C alleenstaand bij 4,11% = € 274.043 (audit)", abs(mh - 274043) <= 1, str(mh))
    zonder = fb.max_hypotheek(62000, 0.0411, 30, "C", alleenstaand=False)
    ok &= check("alleenstaand telt 17.000", mh - zonder == 17000, str(mh - zonder))
    ok &= check("alleenstaand alleen boven 30.000",
                fb.max_hypotheek(30000, 0.0411, alleenstaand=True) == fb.max_hypotheek(30000, 0.0411, alleenstaand=False)
                and fb.max_hypotheek(30001, 0.0411, alleenstaand=True) - fb.max_hypotheek(30001, 0.0411) == 17000)
    labels = {lab: fb.label_bedrag(lab) for lab in ("G", "F", "E", "D", "C", "B", "A", "A+", "A++", "A+++", "A++++", "?", None)}
    ok &= check("bedragen per label (art. 4 lid 3)", labels == {"G": 0, "F": 0, "E": 0, "D": 5000, "C": 5000, "B": 10000,
                "A": 10000, "A+": 20000, "A++": 20000, "A+++": 25000, "A++++": 30000, "?": 0, None: 0}, str(labels))
    basis = fb.leentoets(62000, 0.0411)
    ok &= check("toetsrente bij 10 jaar vast = werkelijke rente", fb.toetsrente(0.0411, 10) == 0.0411)
    ok &= check("toetsrente bij 5 jaar vast = 5%", fb.toetsrente(0.0411, 5) == 0.05)
    ok &= check("toetsrente bij 5 jaar vast en 5,6% rente = 5,6%", fb.toetsrente(0.056, 5) == 0.056)
    kort = fb.leentoets(62000, 0.0411, rentevast_jaren=5)
    ok &= check("korte rentevaste periode verlaagt de max. hypotheek", kort["max_hypotheek"] < basis["max_hypotheek"]
                and kort["fl_pct"] == fb.fl_pct(62000, 0.05))
    st = fb.leentoets(62000, 0.0411, studieschuld_maand=100)
    ok &= check("studieschuld: maandlast x weging 1,25 bij 4,001 tot 4,500%",
                st["studieschuld_weging"] == 1.25 and abs(st["aftrek_studieschuld"] - 125.0) < 1e-9)
    ok &= check("studieschuld weging 1,20 bij 3,501 tot 4,000%", fb.studieschuld_weging(0.04) == 1.20)
    ok &= check("wegingstabel heeft 12 kolommen, oplopend",
                len(fb.STUDIESCHULD_WEGING) == 12 and fb.STUDIESCHULD_WEGING == sorted(fb.STUDIESCHULD_WEGING))
    ok &= check("studieschuld verlaagt de max. hypotheek",
                abs((basis["max_hypotheek"] - st["max_hypotheek"]) - 125 / fb.annuiteit(1, 0.0411)) <= 1)
    bkr = fb.leentoets(62000, 0.0411, bkr_maand=fb.BKR_PCT_LIMIET * 5000)
    ok &= check("BKR: 2% van de limiet per maand", abs(bkr["aftrek_bkr"] - 100) < 1e-9
                and bkr["max_hypotheek"] < basis["max_hypotheek"])
    canon = fb.leentoets(62000, 0.0411, canon_jaar=1200)
    ok &= check("erfpachtcanon: canon/12 van de toegestane last", abs(canon["aftrek_canon"] - 100) < 1e-9
                and canon["max_hypotheek"] < basis["max_hypotheek"])
    ok &= check("geen negatieve hypotheek bij hoge lasten", fb.leentoets(30000, 0.0411, studieschuld_maand=5000)["basis"] == 0)
    return ok


def test_kosten_koper_en_koopsom() -> bool:
    print("test: kosten koper en max. koopsom")
    ok = True
    kk, soort = fb.kosten_koper(250000, 250000, True)
    ok &= check("starter: vast + 0,4% NHG, geen overdrachtsbelasting", (kk, soort) == (7000, "startersvrijstelling"), f"{kk} {soort}")
    kk, soort = fb.kosten_koper(250000, 250000, False)
    ok &= check("geen starter: 2% overdrachtsbelasting", (kk, soort) == (12000, "2% overdrachtsbelasting"), f"{kk} {soort}")
    kk, soort = fb.kosten_koper(600000, 450000, True)
    ok &= check("starter boven de grens van 555.000 betaalt 2%", soort == "2% overdrachtsbelasting" and kk == 6000 + 1800 + 12000, str(kk))
    kk, _ = fb.kosten_koper(500000, 480000, True)
    ok &= check("geen NHG-premie boven 470.000", kk == 6000, str(kk))
    kk, _ = fb.kosten_koper(300000, 300000, True, kk_vast=5000, nhg_pct=0.4)
    ok &= check("nhg_pct in procent (0,4) werkt", kk == 6200, str(kk))
    for starter in (True, False):
        mk = fb.max_koopsom(280000, 12000, starter, 5000, 0.004)
        k1, _ = fb.kosten_koper(mk, min(mk, 280000), starter, 5000, 0.004)
        k2, _ = fb.kosten_koper(mk + 50, min(mk + 50, 280000), starter, 5000, 0.004)
        ok &= check(f"max. koopsom ({'starter' if starter else 'geen starter'}) past precies",
                    mk - 280000 + k1 <= 12000 + 0.5 and (mk + 50) - 280000 + k2 > 12000, str(mk))
    ok &= check("te weinig eigen geld voor de vaste kosten: max. koopsom 0", fb.max_koopsom(280000, 1000, True, 5000, 0.004) == 0)
    return ok


def test_scenarios() -> bool:
    print("test: scenario's uit een fictief financien-blok")
    ok = True
    cfg = fb.laad_config({"leeftijd": 30, "beoordeling": {"max_woonlasten_netto": 1600}, "financien": FINANCIEN_FICTIEF})
    rente = {"pct": 4.2, "bron": "handmatig", "datum": "2026-11-01", "oud": False, "melding": None}
    inv = fb.financien_invoer(cfg, {"leeftijd": 30}, VANDAAG)
    ok &= check("planning standaard: het eerste scenario na nu op datum", inv["planning"] == "later")
    ok &= check("scenario's op datum, voorwaardelijk na het gewone", [s["id"] for s in inv["scenarios"]] == ["nu", "later", "later_extra"])
    eg = {s["id"]: fb._eigen_geld_op(inv, s) for s in inv["scenarios"]}
    ok &= check("eigen geld groeit per maand tot de scenariodatum", eg == {"nu": 10000, "later": 12400, "later_extra": 12400}, str(eg))
    ok &= check("opgezegde BKR-limiet telt niet", inv["bkr_maand"] == 0)

    overzicht = fb.scenario_overzicht(cfg, {"leeftijd": 30}, rente, VANDAAG)
    mh = {s["id"]: s["max_hypotheek"] for s in overzicht}
    ok &= check("max. hypotheek stijgt met het inkomen", mh["nu"] < mh["later"] < mh["later_extra"], str(mh))
    verwacht_nu = fb.max_hypotheek(52000, 0.042, 10, None, 0, 40, 0, True)
    ok &= check("scenario nu = leentoets met studieschuld en alleenstaand", mh["nu"] == verwacht_nu, f"{mh['nu']} {verwacht_nu}")
    mk_nu = next(s["max_koopsom"] for s in overzicht if s["id"] == "nu")
    ok &= check("max. koopsom = max. koopsom(max. hyp, eigen geld min buffer)",
                mk_nu == fb.max_koopsom(mh["nu"], 10000 - 1500, True, 5000, 0.004), str(mk_nu))

    def fin_voor(prijs, label="C", cfg_=cfg):
        return fb.financiering(_fin_woning(prijs, label), cfg_, {"leeftijd": 30}, rente, VANDAAG)

    mk = {s["id"]: s["max_koopsom"] for s in overzicht}
    gevallen = [
        (mk["nu"] - 6000, "Past nu"),
        ((mk["nu"] + mk["later"]) // 2 + 4000, "Past later"),
        ((mk["later"] + mk["later_extra"]) // 2 + 6000, "Past alleen met bonus"),
        (mk["later_extra"] + 30000, "Past in geen scenario"),
    ]
    for prijs, tekst in gevallen:
        f = fin_voor(prijs)
        ok &= check(f"scenario-tekst bij {prijs}: {tekst}", f["scenario_tekst"] == tekst, str(f["scenario_tekst"]))
    f = fin_voor(gevallen[1][0])
    ok &= check("scenario's in het contract: id, label, max_hypotheek, max_koopsom, past",
                all(set(s) == {"id", "label", "max_hypotheek", "max_koopsom", "past"} for s in f["scenarios"])
                and [s["id"] for s in f["scenarios"]] == ["nu", "later", "later_extra"]
                and all(isinstance(s["past"], bool) for s in f["scenarios"]))
    ok &= check("planning in de financiering", f["planning"] == "later")
    plan = next(s for s in f["scenarios"] if s["id"] == "later")
    ok &= check("de poort volgt het planningsscenario", f["max_hypotheek"] == plan["max_hypotheek"] and plan["past"]
                and f["poort"] in ("PAST", "KRAP"), f"{f['poort']} {f['max_hypotheek']}")
    cfg_nu = fb.laad_config({"leeftijd": 30, "beoordeling": {"max_woonlasten_netto": 1600},
                             "financien": dict(FINANCIEN_FICTIEF, planning="nu")})
    f_nu = fin_voor(gevallen[1][0], cfg_=cfg_nu)
    ok &= check("planning 'nu': dezelfde woning valt dan op eigen geld", f_nu["poort"] in ("KRAP", "PAST NIET")
                and f_nu["tekort"] > f["tekort"], f"{f_nu['poort']} {f_nu['tekort']}")
    g = fin_voor(gevallen[1][0], "G")
    a = fin_voor(gevallen[1][0], "A")
    ok &= check("label van de woning telt per scenario mee (A 10.000 meer dan G)",
                all(x["max_hypotheek"] - y["max_hypotheek"] == 10000 for x, y in zip(a["scenarios"], g["scenarios"])))
    tekst_alles = json.dumps([fin_voor(p)["scenario_tekst"] for p, _ in gevallen] + [fin_voor(p)["redenen"] for p, _ in gevallen])
    ok &= check("geen inkomensbedragen in scenario-tekst", not any(str(v) in tekst_alles or f"{v:,}".replace(",", ".") in tekst_alles
                                                                  for v in (52000, 56000, 61000)))

    leeg = fb.financiering(_fin_woning(None), cfg, {"leeftijd": 30}, rente, VANDAAG)
    ok &= check("prijs onbekend: geen scenario's, geen tekst", leeg["scenarios"] == [] and leeg["scenario_tekst"] is None
                and leeg["netto"] is None and leeg["poort"] == "PRIJS ONBEKEND")
    zonder = fb.financiering(_fin_woning(250000), fb.laad_config({"bruto_jaar": 52000, "eigen_inleg": 9000, "leeftijd": 30}),
                             {"bruto_jaar": 52000, "eigen_inleg": 9000, "leeftijd": 30}, rente, VANDAAG)
    ok &= check("zonder financien: lege lijst, planning None", zonder["scenarios"] == [] and zonder["planning"] is None
                and zonder["scenario_tekst"] is None and zonder["max_hypotheek"] > 0)

    # Oude aliassen worden niet meer gelezen (besluit nov 2026: de secret gebruikt alleen de gedocumenteerde
    # sleutels). Ze vallen dus terug op de standaard, en oude_sleutels() noemt ze (alleen namen) voor een waarschuwing.
    alias = {
        "alleenstaand": True, "startersvrijstelling_tot": "2030-01-01",
        "toetsinkomen": {"nu": 52000, "later": 56000, "later_extra": 61000},
        "verplichtingen_maand": {"duo": 40}, "bkr_limieten": 0,
        "eigen_geld": {"nu": 10000, "per_maand": 300, "datum": "2026-11-06", "later": 20000}, "buffer": 1500,
        "kosten_koper": {"vast": 5000, "nhg_pct": 0.4},
        "rente": {"handmatig": 4.2, "datum": "2026-11-01", "rentevast_jaar": 10},
    }
    cfg_alias = fb.laad_config({"leeftijd": 30, "bruto_jaar": 1, "financien": alias})
    inv_alias = fb.financien_invoer(cfg_alias, {"leeftijd": 30, "bruto_jaar": 1}, VANDAAG)
    ok &= check("aliassen niet meer gelezen: geen scenario's uit toetsinkomen, geen buffer of duo uit oude plekken",
                [s["id"] for s in inv_alias["scenarios"]] == ["profiel"] and inv_alias["buffer"] == 0
                and inv_alias["studieschuld_maand"] == 0 and inv_alias["starter_tot"] is None, str(inv_alias["scenarios"]))
    ok &= check("rente.handmatig niet meer gelezen: standaardrente", fb.rente_uit_config(cfg_alias, VANDAAG)["bron"] == "standaard")
    oud = fb.oude_sleutels({"financien": dict(alias, scenarios={"nu": {"toetsinkomen": 1}}),
                            "beoordeling": {"financien": {}, "financiering": {"max_woonlasten_netto": 1, "rente": 0.04,
                                                                              "kk_onzekerheid": 1500}}})
    ok &= check("oude_sleutels noemt elke oude sleutel, met naam en zonder waarde",
                sorted(oud) == sorted(["beoordeling.financien", "beoordeling.financiering.max_woonlasten_netto",
                                       "beoordeling.financiering.rente", "financien.toetsinkomen",
                                       "financien.startersvrijstelling_tot", "financien.verplichtingen_maand",
                                       "financien.bkr_limieten", "financien.buffer", "financien.rente.handmatig",
                                       "financien.rente.rentevast_jaar", "financien.eigen_geld.<scenario>",
                                       "financien.scenarios.<scenario>.toetsinkomen"]), str(oud))
    # FICTIEF: zelfgekozen scenario-id's komen nooit in de uitvoer (die staat in de publieke Actions-log),
    # en elk pad staat er hooguit een keer, hoeveel scenario's er ook zijn.
    eigen_ids = ("scenario_testid_a", "scenario_testid_b")
    oud_ids = fb.oude_sleutels({"financien": {"scenarios": {i: {"toetsinkomen": 1} for i in eigen_ids},
                                              "eigen_geld": dict({i: 5 for i in eigen_ids}, nu=1, _uitleg="x")}})
    ok &= check("oude_sleutels: geen zelfgekozen scenario-id, elk pad een keer",
                oud_ids == ["financien.eigen_geld.<scenario>", "financien.scenarios.<scenario>.toetsinkomen"]
                and not any(i in "".join(oud_ids) for i in eigen_ids), str(oud_ids))
    ok &= check("de gedocumenteerde vorm geeft geen waarschuwing",
                fb.oude_sleutels({"leeftijd": 30, "financien": FINANCIEN_FICTIEF,
                                  "beoordeling": {"max_woonlasten_netto": 1450, "krap_marge": 150,
                                                  "financiering": {"alleenstaand": True, "kk_onzekerheid": 1500}}}) == []
                and fb.oude_sleutels(json.loads((HIER / "funda_personal.example.json").read_text(encoding="utf-8"))) == []
                and fb.oude_sleutels(None) == [])
    per_sc = dict(FINANCIEN_FICTIEF, scenarios=dict(FINANCIEN_FICTIEF["scenarios"],
                                                    **{"later": {"bruto_jaar": 56000, "datum": "2027-07-01",
                                                                 "eigen_geld": 20000}}))
    inv2 = fb.financien_invoer(fb.laad_config({"financien": per_sc}), {}, VANDAAG)
    ok &= check("vaste waarde eigen geld per scenario (scenarios.<id>.eigen_geld) gaat voor",
                {s["id"]: fb._eigen_geld_op(inv2, s) for s in inv2["scenarios"]}["later"] == 20000)
    bkr_open = fb.financien_invoer(fb.laad_config({"financien": dict(FINANCIEN_FICTIEF, bkr=[{"limiet": 2500}])}), {}, VANDAAG)
    ok &= check("niet opgezegde limiet: 2% per maand", bkr_open["bkr_maand"] == 50)
    return ok


def test_scenario_regels() -> bool:
    """Geen scenario-id of -naam in de logica: volgorde op datum, de vlag voorwaardelijk, label of id."""
    print("test: scenarioregels (volgorde, standaardplanning, voorwaardelijk, labels)")
    ok = True
    rente = {"pct": 4.2, "bron": "handmatig", "datum": "2026-11-01", "oud": False, "melding": None}

    def inv(scenarios, **extra):
        return fb.financien_invoer(fb.laad_config({"financien": dict(FINANCIEN_FICTIEF, scenarios=scenarios, **extra)}),
                                   {}, VANDAAG)

    sc = FINANCIEN_FICTIEF["scenarios"]
    omgekeerd = inv({"nu": sc["nu"], "later_extra": sc["later_extra"], "later": sc["later"]})
    ok &= check("voorwaardelijk op dezelfde datum na het gewone, ook als het eerst staat",
                [s["id"] for s in omgekeerd["scenarios"]] == ["nu", "later", "later_extra"] and omgekeerd["planning"] == "later",
                str([s["id"] for s in omgekeerd["scenarios"]]))
    vroeg = inv({"nu": sc["nu"], "eerder_extra": dict(sc["later_extra"], datum="2027-03-01"), "later": sc["later"]})
    ok &= check("standaardplanning slaat een eerder voorwaardelijk scenario over", vroeg["planning"] == "later"
                and [s["id"] for s in vroeg["scenarios"]] == ["nu", "eerder_extra", "later"])
    ok &= check("alleen nu en een voorwaardelijk scenario: dat wordt de planning",
                inv({"nu": sc["nu"], "later_extra": sc["later_extra"]})["planning"] == "later_extra")
    ok &= check("alleen nu: nu is de planning (het enige)", inv({"nu": sc["nu"]})["planning"] == "nu")
    ok &= check("zonder nu: het eerste op datum", inv({"b": dict(sc["later"], datum="2027-09-01"),
                                                      "a": sc["later"]})["planning"] == "a")
    ok &= check("een ingestelde planning gaat voor, ook een voorwaardelijke",
                inv(sc, planning="later_extra")["planning"] == "later_extra" and inv(sc, planning="nu")["planning"] == "nu")
    ok &= check("onbekende planning: de standaard", inv(sc, planning="bestaat_niet")["planning"] == "later")
    ok &= check("voorwaardelijk alleen bij true", [s["voorwaardelijk"] for s in inv(
        {"nu": sc["nu"], "x": dict(sc["later"], voorwaardelijk="ja"), "y": dict(sc["later"], voorwaardelijk=True)})["scenarios"]]
        == [False, False, True])

    ok &= check("label zonder config: nu, JJJJ_MM, met rest, ander id",
                [fb._scenario_label(i) for i in ("nu", "2028_03", "2028_03_extra", "later_extra", "2028_13")]
                == ["Nu", "Vanaf mrt 2028", "Vanaf mrt 2028 extra", "Later extra", "2028 13"])
    ok &= check("datum uit een id JJJJ_MM, anders vandaag", fb._scenario_datum("2028_03_extra", date(2026, 11, 6))
                == date(2028, 3, 1) and fb._scenario_datum("later", date(2026, 11, 6)) == date(2026, 11, 6))

    def tekst(scenarios, prijs_factor):
        cfg = fb.laad_config({"beoordeling": {"max_woonlasten_netto": 1600},
                              "financien": dict(FINANCIEN_FICTIEF, scenarios=scenarios)})
        mk = {s["id"]: s["max_koopsom"] for s in fb.scenario_overzicht(cfg, {}, rente, VANDAAG)}
        prijs = prijs_factor(mk)
        return fb.financiering(_fin_woning(prijs), cfg, {}, rente, VANDAAG)["scenario_tekst"]

    tussen = lambda mk: (mk["later"] + mk["later_extra"]) // 2 + 6000   # noqa: E731
    ok &= check("zonder vlag is het een gewoon scenario: Past + label",
                tekst(dict(sc, later_extra={k: v for k, v in sc["later_extra"].items() if k != "voorwaardelijk"}), tussen)
                == "Past met bonus")
    ok &= check("tekst volgt het label, ook bij nu", tekst(dict(sc, nu=dict(sc["nu"], label="Vandaag")),
                                                          lambda mk: mk["nu"] - 6000) == "Past vandaag")
    kaal = {"nu": 52000, "2028_03": {"bruto_jaar": 56000}, "2028_03_extra": {"bruto_jaar": 61000, "voorwaardelijk": True}}
    ok &= check("zonder labels: tekst uit het id",
                tekst(kaal, lambda mk: (mk["nu"] + mk["2028_03"]) // 2 + 4000) == "Past vanaf mrt 2028"
                and tekst(kaal, lambda mk: (mk["2028_03"] + mk["2028_03_extra"]) // 2 + 6000)
                == "Past alleen vanaf mrt 2028 extra")
    return ok


def test_geen_scenarionamen() -> bool:
    """Eigen scenarionamen staan alleen in de secret, niet in de publieke repo (CLAUDE.md, "Config").

    Niet alleen het id, ook dezelfde maand in een andere vorm: als datum (jaar-maand of dag-maand-jaar, met
    streepje, liggend streepje, schuine streep of punt), uitgeschreven (kort, met punt, voluit, Engels) of als
    date(...)-aanroep. De woorden zelf staan hier in stukken of achter regex-tekens, anders weigert de test
    zichzelf. docs/ (alleen de bot schrijft er, versleuteld) en de git-historie vallen erbuiten; niet
    bijgehouden bestanden ook (funda_personal.json)."""
    print("test: geen eigen scenarionamen in code, tests, fixtures en voorbeeldconfig")
    patronen = [re.compile(p, re.IGNORECASE) for p in (
        r"(?<![a-z])ca" + r"o(?![a-z])",
        r"collectieve\s+arbeidsovereenkomst",
        r"(?<!\d)2027[-_/.]0?1(?!\d)",
        r"(?<!\d)0?1[-_/.]2027(?!\d)",
        r"(?<![a-z])jan(?:uari|uary)?\.?\s*2027",
        r"(?<!\d)2027\s*,\s*0?1(?!\d)",
    )]
    raak = lambda s: any(p.search(s) for p in patronen)  # noqa: E731
    # Controle op de patronen zelf: varianten die geweigerd moeten worden, en fictieve waarden die mogen.
    geweigerd = ["Met CA" + "O-verhoging", "x_2027" + "_01_y", "vanaf Jan" + " 2027", "vanaf janu" + "ari 2027",
                 "januar" + "y 2027", "jan." + " 2027", '"datum": "2027' + '-01-01"', "per 01-" + "2027",
                 "1-1-" + "2027", "date(2027" + ", 1, 1)", "2027/" + "1"]
    toegestaan = ["2027-07-01", "2027-03-01", "2027-09-01", "2027-10-01", "2027-11-30", "11-2027", "21-2027",
                  "{2026: 555_000, 2027: 615_000}", "later_extra", "Met bonus", "cacao", "jaarwissel op 1 januari"]
    try:
        uit = subprocess.run(["git", "ls-files", "-z"], cwd=HIER, capture_output=True, check=True)
        bestanden = [HIER / n for n in uit.stdout.decode("utf-8").split("\0") if n]
    except (OSError, subprocess.CalledProcessError):
        # Geen git (bijv. een uitgepakte zip): de vaste plekken van code, tests en fixtures.
        bestanden = [f for patroon in ("*.py", "*.md", "funda_personal.example.json", "requirements.txt", "scripts/*",
                                       "ui/*", "data/*", "testdata/**/*", ".github/workflows/*", ".interface-design/*")
                     for f in HIER.glob(patroon) if f.name not in ("funda_rapport.md",)]
    treffers = []
    for f in bestanden:
        rel = f.relative_to(HIER).as_posix()
        if rel.startswith("docs/") or not f.is_file():
            continue
        tekst = f.read_bytes().decode("utf-8", errors="ignore")
        treffers += [f"{rel}: {p.pattern}" for p in patronen if p.search(tekst)]
    namen = {f.relative_to(HIER).as_posix() for f in bestanden}
    return all([
        check("patronen weigeren de varianten", all(raak(s) for s in geweigerd),
              "; ".join(s for s in geweigerd if not raak(s))),
        check("patronen laten fictieve waarden staan", not any(raak(s) for s in toegestaan),
              "; ".join(s for s in toegestaan if raak(s))),
        check("bestanden gevonden (code, tests, fixtures, voorbeeldconfig)",
              {"funda_beoordeling.py", "test_funda_beoordeling.py", "funda_personal.example.json",
               "testdata/woningen.json"} <= namen, str(len(namen))),
        check("geen eigen scenarionamen", not treffers, "; ".join(treffers[:8])),
    ])


def test_rente() -> bool:
    print("test: rente als parameter, uit de config of standaard")
    ok = True
    cfg = fb.laad_config({"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30})
    r = fb.rente_uit_config(cfg, VANDAAG)
    ok &= check("zonder rente: standaard 4,11% van 6 juli 2026", r["pct"] == 4.11 and r["datum"] == "2026-07-06"
                and r["bron"] == "standaard")
    ok &= check("standaardrente is oud en geeft een melding", r["oud"] is True and "dagen oud" in (r["melding"] or ""))
    p = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    f1 = fb.financiering(_fin_woning(250000), cfg, p, None, VANDAAG)
    f2 = fb.financiering(_fin_woning(250000), cfg, p, {"pct": 4.25, "bron": "ASN", "datum": "2026-11-05", "oud": False,
                                                       "melding": None}, VANDAAG)
    ok &= check("standaardrente in de financiering", f1["rente"] == 0.0411 and f1["rente_bron"] == "standaard"
                and f1["rentevast_jaren"] == 30)
    ok &= check("rente-parameter gaat voor (pct in procenten)", f2["rente"] == 0.0425 and f2["rente_datum"] == "2026-11-05"
                and f2["rente_bron"] == "ASN")
    ok &= check("hogere rente: hogere bruto maandlast", f2["opbouw"]["bruto_hyp"] > f1["opbouw"]["bruto_hyp"])
    cfg_h = fb.laad_config(dict(p, financien={"rente": {"pct": 0.039, "datum": "2026-10-30"}}))
    rh = fb.rente_uit_config(cfg_h, VANDAAG)
    ok &= check("handmatige rente in financien.rente (fractie)", rh["pct"] == 3.9 and rh["bron"] == "handmatig"
                and rh["oud"] is False and rh["melding"] is None)
    cfg_oud = fb.laad_config(dict(p, beoordeling={"financiering": {"rente": 0.039, "rente_datum": "2026-10-30",
                                                                   "rentevast_jaren": 5}}))
    ok &= check("oude plek beoordeling.financiering.rente niet meer gelezen", fb.rente_uit_config(cfg_oud, VANDAAG)["bron"]
                == "standaard" and fb._rentevast(None, cfg_oud) == 30
                and "rente" not in fb.laad_config({})["financiering"])
    ok &= check("rentevast alleen uit financien.rente.rentevast_jaren",
                fb._rentevast(None, fb.laad_config({"financien": {"rente": {"rentevast_jaren": 5}}})) == 5
                and fb._rentevast(None, fb.laad_config({"financien": {"rente": {"rentevast_jaar": 5}}})) == 30)
    return ok


def test_poort() -> bool:
    print("test: poort, grensgevallen en statusregel")
    ok = True
    cfg = fb.laad_config({})
    for tekort, verwacht in ((1500, "PAST"), (1501, "KRAP"), (5000, "KRAP"), (5001, "PAST NIET")):
        ok &= check(f"tekort {tekort} -> {verwacht}", fb.poort_financieel(tekort, 0, cfg) == verwacht)
    for over, verwacht in ((0, "PAST"), (1, "KRAP"), (150, "KRAP"), (151, "PAST NIET")):
        ok &= check(f"over {over} -> {verwacht}", fb.poort_financieel(0, over, cfg) == verwacht)
    cfg_m = fb.laad_config({"beoordeling": {"krap_marge": 50}})
    ok &= check("krap_marge instelbaar", fb.poort_financieel(0, 51, cfg_m) == "PAST NIET" and fb.poort_financieel(0, 50, cfg_m) == "KRAP")
    cfg_oud = fb.laad_config({"beoordeling": {"financiering": {"woonlasten_marge_past_niet": 80, "max_woonlasten_netto": 1300}}})
    ok &= check("oude plekken van grens en marge niet meer gelezen: de standaard",
                cfg_oud["krap_marge"] == 150 and cfg_oud["max_woonlasten_netto"] is None)
    ok &= check("beoordeling.financien niet meer gelezen", fb.laad_config({"beoordeling": {"financien": FINANCIEN_FICTIEF}})
                ["financien"] is None)

    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "duo_maandlast": 0, "leeftijd": 30}
    for prijs in (None, 0):
        b = fb.beoordeel(_minimaal(price=prijs, living_area=70), None, [], [], profiel, fb.laad_config(profiel), vandaag=VANDAAG)
        tekst = json.dumps(b, ensure_ascii=False)
        ok &= check(f"prijs {prijs!r}: Prijs onbekend zonder woonlasten en zonder € 0",
                    b["poort"] == "PRIJS ONBEKEND" and b["financiering"]["netto"] is None and "€ 0" not in tekst
                    and b["status_kort"] == "Prijs onbekend · geen vraagprijs, dus geen leentoets", b["status_kort"])

    grens = {"bruto_jaar": 62000, "eigen_inleg": 10000, "duo_maandlast": 0, "leeftijd": 30,
             "beoordeling": {"max_woonlasten_netto": 1450}}
    cfg_g = fb.laad_config(grens)
    sk = {}
    for naam, fin in {
        "past": {"tekort": -10, "netto": 1254, "bruto": 1500, "grens": 1450, "grens_soort": "netto", "over": -196},
        "krap_eigen": {"tekort": 3000, "netto": 1400, "bruto": 1700, "grens": 1450, "grens_soort": "netto", "over": -50},
        "krap_boven": {"tekort": 0, "netto": 1474, "bruto": 1700, "grens": 1450, "grens_soort": "netto", "over": 24},
        "pn_eigen": {"tekort": 16565, "netto": 1476, "bruto": 1800, "grens": 1450, "grens_soort": "netto", "over": 26},
        "pn_boven": {"tekort": 0, "netto": 1614, "bruto": 1900, "grens": 1450, "grens_soort": "netto", "over": 164},
        "bruto": {"tekort": 0, "netto": 1300, "bruto": 1600, "grens": 1705, "grens_soort": "bruto norm", "over": -105},
        "op_grens": {"tekort": 0, "netto": 1450, "bruto": 1700, "grens": 1450, "grens_soort": "netto", "over": 0},
    }.items():
        fin["poort"] = fb.poort_financieel(fin["tekort"], fin["over"], cfg_g)
        sk[naam] = fb.status_kort(fin["poort"], fin, [], cfg_g)
    ok &= check("statusregel Past", sk["past"] == "Past · € 196 onder je grens", sk["past"])
    ok &= check("statusregel Krap, eigen geld", sk["krap_eigen"] == "Krap · € 3.000 eigen geld te weinig", sk["krap_eigen"])
    ok &= check("statusregel Krap, boven grens", sk["krap_boven"] == "Krap · € 24 boven je grens", sk["krap_boven"])
    ok &= check("statusregel Past niet, eigen geld", sk["pn_eigen"] == "Past niet · € 16.565 eigen geld te weinig", sk["pn_eigen"])
    ok &= check("statusregel Past niet, boven grens", sk["pn_boven"] == "Past niet · € 164 boven je grens", sk["pn_boven"])
    ok &= check("statusregel bruto norm", sk["bruto"] == "Past · € 105 onder de norm (bruto)", sk["bruto"])
    ok &= check("precies op de grens: geen '€ 0'", sk["op_grens"] == "Past · precies op je grens", sk["op_grens"])

    # Zonder eigen grens: bruto tegen 33% van het bruto maandinkomen.
    f = fb.financiering(_fin_woning(250000), fb.laad_config(profiel), profiel, None, VANDAAG)
    ok &= check("zonder grens: bruto norm 33%", f["grens_soort"] == "bruto norm" and f["grens"] == round(62000 / 12 * 0.33))
    return ok


def test_harde_eisen() -> bool:
    print("test: harde eisen")
    ok = True
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 20000, "duo_maandlast": 0, "leeftijd": 30}
    d = _minimaal(price=200000, living_area=70, is_auction=True)
    b = fb.beoordeel(d, None, [], [], profiel, fb.laad_config(profiel), vandaag=VANDAAG)
    ok &= check("veiling = Past niet met reden", b["poort"] == "PAST NIET" and any("Veiling" in r for r in b["poort_redenen"])
                and b["status_kort"].startswith("Past niet · veiling"), b["status_kort"])
    ok &= check("nooit onzichtbaar: er komt gewoon een beoordeling", isinstance(b["score"], float) and b["let_op"] is not None)
    cfg_uit = fb.laad_config(dict(profiel, beoordeling={"harde_eisen": {"veiling": False}}))
    ok &= check("veiling-eis uit te zetten", fb.beoordeel(d, None, [], [], profiel, cfg_uit, vandaag=VANDAAG)["poort"] != "PAST NIET")
    klus = _minimaal(price=200000, living_area=70, description="Opknapper met veel potentie.")
    ok &= check("kluswoning standaard geen harde eis",
                fb.beoordeel(klus, None, [], [], profiel, fb.laad_config(profiel), vandaag=VANDAAG)["poort"] != "PAST NIET")
    cfg_k = fb.laad_config(dict(profiel, beoordeling={"harde_eisen": {"kluswoning": True}}))
    ok &= check("kluswoning als harde eis", fb.beoordeel(klus, None, [], [], profiel, cfg_k, vandaag=VANDAAG)["poort"] == "PAST NIET")
    hoog = _minimaal(price=200000, living_area=70, characteristics={"Gelegen op": "4e woonlaag", "Voorzieningen": "Mechanische ventilatie"})
    cfg_l = fb.laad_config(dict(profiel, beoordeling={"harde_eisen": {"max_woonlaag_zonder_lift": 3}}))
    b = fb.beoordeel(hoog, None, [], [], profiel, cfg_l, vandaag=VANDAAG)
    ok &= check("4e woonlaag zonder lift boven de harde grens", b["poort"] == "PAST NIET"
                and "4e woonlaag zonder lift." in b["poort_redenen"])
    bg = _minimaal(price=200000, living_area=70, characteristics={"Gelegen op": "Begane grond"})
    ok &= check("vangnet begane grond", fb.beoordeel(bg, None, [], [], profiel, fb.laad_config(profiel), vandaag=VANDAAG)["poort"] == "PAST NIET")
    return ok


def test_score() -> bool:
    print("test: score (basis, begrenzing, gewichten, onbekend)")
    ok = True
    profiel = {}
    cfg = fb.laad_config(profiel)
    leeg = fb.beoordeel(_minimaal(), None, [], [], profiel, cfg, vandaag=VANDAAG)
    ok &= check("alles onbekend: score = basis 5,0", leeg["score"] == 5.0 and leeg["onderdelen"] == {}, str(leeg["onderdelen"]))
    ok &= check("onbekend telt niet mee maar staat onder Onbekend", len(leeg["onbekend"]) >= 4
                and all(i["punten"] == 0 for i in leeg["onbekend"]))
    vve_slecht = _minimaal(characteristics={"Inschrijving KvK": "Nee", "Jaarlijkse vergadering": "Nee", "Reservefonds aanwezig": "Nee",
                                            "Onderhoudsplan": "Nee"},
                           description="De VvE is niet actief. Er is een eenmalige heffing aangekondigd. Het pand wordt nog gesplitst.")
    b = fb.beoordeel(vve_slecht, None, [], [], profiel, cfg, vandaag=VANDAAG)
    ruw = sum(i["punten"] for i in b["let_op"] if i["onderdeel"] == "vve")
    ok &= check("onderdeel begrensd (VvE ruw −3,0, begrensd op −1,5)", ruw <= -2.5 and b["onderdelen"]["vve"]["punten"] == -1.5,
                f"ruw {ruw}, onderdeel {b['onderdelen'].get('vve')}")
    fx = _fixture()
    w09 = next(w for w in fx["woningen"] if w["fixture"]["id"] == "w09")
    d, det, routes, tw = invoer(w09, fx)
    cfg_fx = fb.laad_config(dict(fx["meta"]["profiel"], beoordeling={"max_woonlasten_netto": GRENS_FICTIEF}))
    b09 = fb.beoordeel(d, det, routes, tw, fx["meta"]["profiel"], cfg_fx, _verrijking("w09"), vandaag=VANDAAG)
    ok &= check("score begrensd op 0 met '(grens)' in de uitleg", b09["score"] == 0.0 and "(grens)" in b09["uitleg_regel"])
    w13 = next(w for w in fx["woningen"] if w["fixture"]["id"] == "w13")
    d, det, routes, tw = invoer(w13, fx)
    hoog = fb.laad_config(dict(fx["meta"]["profiel"], beoordeling={"max_woonlasten_netto": GRENS_FICTIEF,
                                                                    "gewichten": {k: 5 for k in ("woonlasten", "buitenruimte", "vve", "buurt", "markt")}}))
    b13 = fb.beoordeel(d, det, routes, tw, fx["meta"]["profiel"], hoog, _verrijking("w13"), vandaag=VANDAAG)
    ok &= check("score begrensd op 10", b13["score"] == 10.0 and "(grens)" in b13["uitleg_regel"], str(b13["score"]))
    nul = fb.laad_config(dict(fx["meta"]["profiel"], beoordeling={"max_woonlasten_netto": GRENS_FICTIEF, "gewichten": {"buitenruimte": 0}}))
    b0 = fb.beoordeel(d, det, routes, tw, fx["meta"]["profiel"], nul, _verrijking("w13"), vandaag=VANDAAG)
    b1 = fb.beoordeel(d, det, routes, tw, fx["meta"]["profiel"], cfg_fx, _verrijking("w13"), vandaag=VANDAAG)
    ok &= check("gewicht 0 haalt het onderdeel uit score en redenregel", "buitenruimte" not in b0["onderdelen"]
                and "balkon" not in b0["uitleg_regel"] and abs((b1["score"] - b0["score"]) - 1.0) < 0.051,
                f"{b1['score']} -> {b0['score']}: {b0['uitleg_regel']}")
    ok &= check("gewicht 0: regels blijven zichtbaar in Pluspunten", any(i["onderdeel"] == "buitenruimte" for i in b0["pluspunten"]))
    dubbel = fb.laad_config(dict(fx["meta"]["profiel"], beoordeling={"max_woonlasten_netto": GRENS_FICTIEF, "gewichten": {"oppervlak": 2}}))
    b2 = fb.beoordeel(d, det, routes, tw, fx["meta"]["profiel"], dubbel, _verrijking("w13"), vandaag=VANDAAG)
    ok &= check("gewicht 2 verdubbelt het onderdeel", abs(b2["onderdelen"]["oppervlak"]["punten"] - 2 * b1["onderdelen"]["oppervlak"]["punten"]) < 0.011)
    som = fb._rond1(5 + sum(o["punten"] for o in b1["onderdelen"].values()))
    ok &= check("score = basis + som onderdelen", b1["score"] == som, f"{b1['score']} {som}")
    return ok


ENERGIELABEL_ZINNEN = [
    ("Energielabel C.", "C"), ("Definitief energielabel A++", "A++"), ("Het energielabel is C.", "C"),
    ("De woning heeft energielabel: B", "B"),
    ("Met na-isolatie van de gevel is energielabel B haalbaar; het huidige label is E.", "E"),
    ("Voorlopig energielabel C (geldig tot 2033).", "C"), ("Energieklasse D", "D"),
    ("Energielabel A+ en vloerverwarming.", "A+"), ("Het energielabel wordt aangevraagd.", "?"),
    ("Energie-index 1,12, energielabel B.", "B"),
]
SERVICEKOSTEN_ZINNEN = [
    ("Servicekosten € 165 per maand.", 165), ("De servicekosten bedragen € 95,50 per maand.", 95),
    ("Bijdrage VvE € 140 per maand.", 140), ("De maandelijkse bijdrage aan de VvE bedraagt € 125.", 125),
    ("VvE-bijdrage: € 1.680 per jaar.", 140), ("Servicekosten € 2.100,- per jaar.", 175),
    ("Servicekosten: € 150 per kwartaal.", 50),
    ("De VvE (48 appartementen) is actief. Servicekosten € 190 per maand.", 190),
    ("De VvE (48 appartementen) is actief en ingeschreven bij de KvK.", None),
    ("Actieve VvE met 24 leden; bijdrage VvE € 160 per maand.", 160),
    ("Gezonde VvE sinds 1985. De maandelijkse bijdrage is € 135.", 135),
    ("VvE-bijdrage € 210 per maand, inclusief voorschot stookkosten.", 210),
]
ERFPACHT_ZINNEN = [
    ("Eigen grond.", ("eigen", None, None)),
    ("Let op: geen eigen grond, eeuwigdurende erfpacht met een canon van € 640 per jaar.", ("eeuwig_canon", 640, None)),
    ("Parkeerplaats op eigen grond; het appartement staat op eeuwigdurende erfpacht, canon € 410 per jaar.", ("eeuwig_canon", 410, None)),
    ("Eeuwigdurende erfpacht, niet afgekocht; de jaarlijkse canon bedraagt € 1.250,-.", ("eeuwig_canon", 1250, None)),
    ("Eeuwigdurende erfpacht, canon afgekocht. Bijdrage VvE € 140 per maand.", ("eeuwig_afgekocht", None, None)),
    ("Eeuwigdurende erfpacht, canon afgekocht. Het energielabel C is geldig tot 2034.", ("eeuwig_afgekocht", None, None)),
    ("Erfpacht afgekocht tot 31.12.2056.", ("afgekocht_tot", None, 2056)),
    ("Erfpacht afgekocht tot 31-12-2056.", ("afgekocht_tot", None, 2056)),
    ("Eeuwigdurende erfpacht; de canon is vooruitbetaald tot 2045.", ("afgekocht_tot", None, 2045)),
    ("Erfpachtcanon € 45,- per maand.", ("erfpacht_onduidelijk", 540, None)),
    ("Eeuwigdurende erfpacht, canon afgekocht tot 2056.", ("afgekocht_tot", None, 2056)),
    ("Erfpacht; de canon is afgekocht tot en met 2050.", ("afgekocht_tot", None, 2050)),
    ("Eeuwigdurende erfpacht, canon afgekocht tot 2026.", ("afgekocht_tot", None, 2026)),
    ("Voortdurende erfpacht; het huidige tijdvak loopt tot 2041, canon € 380 per jaar.", ("voortdurend", 380, None)),
    ("Het gebouw wordt voortdurend goed onderhouden. Eeuwigdurende erfpacht, canon afgekocht.", ("eeuwig_afgekocht", None, None)),
    ("De woning staat op grond van de gemeente (erfpacht), de canon wordt jaarlijks geïndexeerd.", ("erfpacht_onduidelijk", None, None)),
]
ZON_ZINNEN = [
    ("Balkon op het zuidwesten.", "Zuidwest"),
    ("De woonkamer ligt op het zuiden, het balkon aan de achterzijde op het noorden.", "Noord"),
    ("Ruim balkon aan de achterzijde, in het populaire Den Haag Zuidwest.", None),
    ("Balkon op het oosten met ochtendzon, gelegen aan de Westduinweg.", "Oost"),
    ("Zonnig balkon met de hele middag zon.", None),
    ("Balkon op zuid-west.", "Zuidwest"),
    ("De woonkamer ligt op het noorden, het balkon aan de achterzijde op het zuiden.", "Zuid"),
]
BUITENRUIMTE_ZINNEN = [   # (zin, (soort, telt als buitenruimte))
    ("Woonkamer met frans balkon.", ("frans balkon", False)),
    ("Geen balkon, wel een gemeenschappelijke binnentuin.", (None, False)),
    ("Balkon op het zuiden en gebruik van de gemeenschappelijke binnentuin.", ("balkon", True)),
    ("Slaapkamer aan de tuinzijde met uitzicht op de tuinen van de buren.", (None, False)),
    ("Op loopafstand van de terrassen op het Plein.", (None, False)),
    ("Een dakterras is niet mogelijk.", (None, False)),
    ("Gelegen in Tuindorp, nabij het park.", (None, False)),
]
ADVERTENTIE_ZINNEN = [
    ("Ouderdomsclausule van toepassing.", {"ouderdomsclausule"}),
    ("Er is geen ouderdomsclausule opgenomen.", set()),
    ("In de koopakte wordt een asbestclausule opgenomen.", {"asbest"}),
    ("Er is geen asbest aanwezig.", set()),
    ("Niet-zelfbewoningsclausule van toepassing.", {"niet_zelfbewoning"}),
    ("Het dakterras is aangelegd zonder vergunning.", {"dakterras_zonder_vergunning"}),
    ("Het dakterras is aangelegd met vergunning. De schuur is gedoogd.", set()),
    ("Het pand wordt nog gesplitst in appartementsrechten.", {"in_splitsing"}),
    ("Er is geen extra bijdrage aangekondigd.", set()),
    ("De VvE heeft een eenmalige heffing van € 2.500 vastgesteld.", {"extra_bijdrage"}),
    ("In 2019 is de fundering hersteld.", {"funderingsherstel"}),
    ("Geen achterstallig onderhoud, alles is op orde.", set()),
    ("Er is sprake van lekkage aan het dak.", {"vocht"}),
    ("Recht van overpad voor de buren.", {"erfdienstbaarheid"}),
]

# Ontkenningen in de advertentielezer: terecht (het signaal staat er als feit), onterecht met de ontkenning
# ervoor en onterecht met de ontkenning erachter. Fictieve zinnen.
ONTKENNING_ZINNEN = [
    # Terecht: het signaal staat er als feit.
    ("Let op: er is asbest verwerkt in de berging.", {"asbest"}),
    ("In de koopakte komen een ouderdomsclausule en een asbestclausule.", {"ouderdomsclausule", "asbest"}),
    ("Niet-zelfbewoningsclausule en asbestclausule van toepassing.", {"niet_zelfbewoning", "asbest"}),
    ("Niet zelfbewoningsclausule, ouderdomsclausule en asbestclausule.", {"niet_zelfbewoning", "ouderdomsclausule", "asbest"}),
    ("Het is verkoper niet bekend of er asbest in de woning aanwezig is.", {"asbest"}),
    ("Verkoper is niet bekend met asbest in de woning.", {"asbest"}),
    ("Funderingsherstel uitgevoerd in 2018, met garantie.", {"funderingsherstel"}),
    ("Het funderingsherstel is uitgevoerd door een erkend bedrijf.", {"funderingsherstel"}),
    ("De fundering is vernieuwd.", {"funderingsherstel"}),
    ("Er is sprake van achterstallig onderhoud aan de kozijnen.", {"opknapper"}),
    ("Geen lift, wel achterstallig onderhoud.", {"opknapper"}),
    ("Niet instapklaar: een echte opknapper.", {"opknapper"}),
    ("De woning heeft geen balkon, maar er is wel lekkage geweest.", {"vocht"}),
    ("In de badkamer zijn vochtplekken zichtbaar.", {"vocht"}),
    ("Scheurvorming in de achtergevel, niet hersteld.", {"vocht"}),
    ("De VvE heeft groot onderhoud gepland voor volgend jaar.", {"extra_bijdrage"}),
    ("Er komt een extra bijdrage voor het dak.", {"extra_bijdrage"}),
    ("Asbest is mogelijk verwerkt, een lift is niet aanwezig.", {"asbest"}),
    ("Geen asbest in de woning. In de schuur is wel asbest verwerkt.", {"asbest"}),
    ("Huisdieren zijn niet toegestaan.", {"huisdieren"}),
    ("Het dakterras is zonder vergunning aangelegd.", {"dakterras_zonder_vergunning"}),
    ("Funderingsherstel uitgevoerd, geen lekkage en geen asbest.", {"funderingsherstel"}),
    # Onterecht: ontkenning vóór het woord.
    ("Geen asbest aangetroffen.", set()),
    ("Er is geen asbest aangetroffen bij de inventarisatie.", set()),
    ("De woning is vrij van asbest.", set()),
    ("De woning is asbestvrij opgeleverd.", set()),
    ("Er is geen sprake van achterstallig onderhoud.", set()),
    ("Zonder achterstallig onderhoud opgeleverd.", set()),
    ("Er is nooit lekkage geweest.", set()),
    ("Geen lekkage, schimmel of scheurvorming.", set()),
    ("Er is geen funderingsherstel uitgevoerd.", set()),
    ("Er is geen sprake van funderingsproblemen.", set()),
    ("Er zijn geen bijzondere heffingen te verwachten.", set()),
    ("Er is geen groot onderhoud gepland.", set()),
    ("In de akte komt geen ouderdomsclausule.", set()),
    ("Beslist geen kluswoning.", set()),
    # Onterecht: ontkenning achter het woord.
    ("Asbest is niet aanwezig.", set()),
    ("Asbest is in de woning niet aangetroffen.", set()),
    ("Asbest en loden leidingen zijn niet aangetroffen.", set()),
    ("Van achterstallig onderhoud is geen sprake.", set()),
    ("Achterstallig onderhoud is er niet.", set()),
    ("Scheurvorming is niet geconstateerd.", set()),
    ("Van lekkage is nooit sprake geweest.", set()),
    ("Een ouderdomsclausule is niet van toepassing.", set()),
    ("Een extra bijdrage is niet aan de orde.", set()),
    ("Funderingsherstel is nog niet uitgevoerd.", set()),
    ("Een complete renovatie is niet nodig.", set()),
    ("Groot onderhoud gepland? Nee, daarvan is geen sprake.", {"extra_bijdrage"}),
]

# Voorbehouden, dubbele ontkenningen en lastige vormen uit de review van 19 nov 2026: per zin de verwachte
# signalen. Een voorbehoud ("niet onderzocht", "niet uit te sluiten", "kan niet garanderen") is geen
# ontkenning. Fictieve zinnen.
VOORBEHOUD_ZINNEN = [
    ("Er is geen asbest aangetroffen in de woning.", set()),
    ("De woning is asbestvrij opgeleverd.", set()),
    ("Asbest is in de woning niet aangetroffen.", set()),
    ("Het is niet bekend of er asbest aanwezig is.", {"asbest"}),
    ("In de berging is asbest verwerkt.", {"asbest"}),
    ("Er is geen lift, wel asbest in het dak van de schuur.", {"asbest"}),
    ("Geen ouderdomsclausule van toepassing.", set()),
    ("Een ouderdomsclausule en asbestclausule worden opgenomen.", {"ouderdomsclausule", "asbest"}),
    ("De ouderdomsclausule wordt niet opgenomen in de koopakte.", set()),
    ("Asbest: niet uitgesloten.", {"asbest"}),
    ("Verkoper kan niet garanderen dat er geen asbest is verwerkt.", {"asbest"}),              # dubbel, ging al fout
    ("Er zijn geen aanwijzingen dat er geen asbest in de woning zit.", {"asbest"}),            # dubbel
    ("Asbest is, voor zover bekend, niet aanwezig; een asbestclausule wordt opgenomen.", {"asbest"}),
    ("Geen garantie op afwezigheid van asbest.", {"asbest"}),
    ("Niet uit te sluiten valt dat asbest aanwezig is.", {"asbest"}),                          # gaf op main een signaal
    ("De asbest in het dak is nog niet gesaneerd.", {"asbest"}),
    ("Asbest aanwezig. Geen lift.", {"asbest"}),
    ("Vrij van asbest volgens rapport.", set()),
    ("Asbestinventarisatie: geen asbest gevonden, maar ouderdomsclausule geldt.", {"ouderdomsclausule", "asbest"}),
    ("Het dak bevat asbest dat niet verwijderd is.", {"asbest"}),
    ("Asbest? Nee, niet aanwezig.", {"asbest"}),                                               # over een vraagteken heen: tonen
    ("De woning is zonder asbest- en ouderdomsclausule.", set()),
    ("Er wordt nooit meer een asbestclausule gebruikt, behalve hier.", {"asbest"}),            # gaf op main een signaal
    ("Asbest is in het verleden gesaneerd en nu niet meer aanwezig.", set()),
    ("Asbesthoudende golfplaten op de schuur zijn niet gesaneerd en niet verwijderd.", {"asbest"}),
    ("Geen ouderdomsclausule, wel een asbestclausule.", {"asbest"}),
    ("niet zeker of asbest ontbreekt", {"asbest"}),
    ("Asbest is niet nodig om te vermelden, maar zit wel in de kelder.", {"asbest"}),          # gaf op main een signaal
    ("In het pand is asbest niet in hechtgebonden vorm aanwezig.", {"asbest"}),
    ("Asbestverdacht materiaal is niet uitgesloten", {"asbest"}),
    ("Verkoper kan niet garanderen dat de woning vrij is van asbest.", {"asbest"}),
    ("Verkoper staat er niet voor in dat er geen asbest aanwezig is.", {"asbest"}),            # dubbel
    ("Het is niet uitgesloten dat asbest is verwerkt.", {"asbest"}),                           # ging al fout
    ("Gezien het bouwjaar kan niet worden uitgesloten dat er asbest is verwerkt.", {"asbest"}),
    ("Koper verklaart ermee bekend te zijn dat er asbest verwerkt kan zijn; verkoper is hier niet aansprakelijk voor.",
     {"asbest"}),
    ("Er is geen onderzoek gedaan naar asbest.", {"asbest"}),                                  # gaf op main een signaal
    ("Zonder nader onderzoek kan asbest aanwezig zijn.", {"asbest"}),                          # gaf op main een signaal
    ("Er is geen achterstallig onderhoud.", set()),
    ("Het achterstallig onderhoud is niet gering.", {"opknapper"}),
    ("Niet onvermeld mag blijven dat er lekkage is geweest.", {"vocht"}),
    ("geen garantie dat er geen lekkage optreedt", {"vocht"}),
    ("Aanwezigheid van asbest is niet onderzocht en dus niet vastgesteld.", {"asbest"}),       # gaf op main een signaal
    ("De woning is niet geinspecteerd op asbest.", {"asbest"}),
    ("Er is asbest aangetroffen in de kelder; in de woning zelf is geen asbest aanwezig.", {"asbest"}),
    ("Uit onderzoek blijkt dat er geen asbest aanwezig is.", set()),                           # onderzoek zonder ontkenning
]

# (kenmerken, tekst, verwacht maandbedrag of None). Buiten 20 tot 600 euro per maand = onbekend.
# Punten bij de 45 zinnen hierboven: alleen een feit houdt zijn punten, de rest van de signalen staat op 0.
VOORBEHOUD_PUNTEN = {"Het achterstallig onderhoud is niet gering.": {"opknapper": -1.5},
                     "Niet onvermeld mag blijven dat er lekkage is geweest.": {"vocht": -0.5}}
# Zin -> {signaal: punten}. Leeg = een echte ontkenning (geen item). 0 punten bij een signaal met punten in
# SIGNALEN = voorbehoud of dubbele ontkenning: "niet uitgesloten", wel de vraag, geen minpunt.
SIGNAAL_PUNTEN_ZINNEN = [
    # Een echte ontkenning die "onderzoek", "garantie" of "inspectie" noemt, blijft een ontkenning.
    ("Er is geen asbest aangetroffen bij het onderzoek.", {}),
    ("Uit onderzoek blijkt dat er geen asbest aanwezig is.", {}),
    ("De verkoper garandeert dat er geen asbest is.", {}),
    ("Geen funderingsproblemen, zo blijkt uit het funderingsonderzoek. Geen lekkage.", {}),
    ("Geen asbest, zo blijkt uit het onderzoek.", {}),
    ("Bij de inspectie is geen asbest aangetroffen.", {}),
    ("Er is geen asbest gevonden tijdens de bouwkundige inspectie.", {}),
    ("Geen asbest aangetroffen, onderzoek uitgevoerd in 2020.", {}),
    ("Asbest is niet aangetroffen bij het onderzoek.", {}),
    ("Voor zover bekend is er geen asbest verwerkt.", {}),
    ("Voor zover verkoper bekend is er geen asbest aanwezig.", {}),
    ("Er is geen sprake van lekkage of schimmel.", {}),
    ("Er is geen achterstallig onderhoud.", {}),
    ("De woning is asbestvrij.", {}),
    ("Lekkage is uitgesloten dankzij het nieuwe dak.", {}),
    ("Er is geen asbest aanwezig, dit is onderzocht en gecontroleerd.", {}),
    ("Geen lekkage, geen schimmel en geen asbest.", {}),
    ("Het dak is in 2022 geinspecteerd: geen lekkage.", {}),
    ("Volgens de garantie van de aannemer is er geen scheurvorming.", {}),
    ("Er is nooit lekkage geweest.", {}),
    ("Er is geen sprake van achterstallig onderhoud (het dak is in 2023 vernieuwd met 10 jaar garantie).", {}),
    ("Er is geen achterstallig onderhoud, niet alle kozijnen zijn echter gecontroleerd.", {}),
    ("Voor zover bekend is er geen asbest in de woning aanwezig.", {}),
    ("Lekkage of schimmel is er niet.", {}),
    # Een voorbehoud in een ander zinsdeel hoort niet bij het signaal (gaf op 480f351 een minpunt).
    ("Er is geen lekkage geconstateerd en de VvE is niet aansprakelijk gesteld.", {}),
    ("Er is geen extra bijdrage gepland; het is nog onbekend wanneer de schilder komt.", {}),
    ("Het appartement kent geen achterstallig onderhoud en de exacte bouwdatum is onbekend.", {}),
    ("Geen achterstallig onderhoud en verkoper is niet aansprakelijk voor maatverschillen.", {}),
    ("De VvE is actief, er is geen achterstallig onderhoud en het is niet bekend wanneer de lift vervangen wordt.", {}),
    ("Geen achterstallig onderhoud: het schilderwerk is in 2024 gedaan zonder garantie op de kleur.", {}),
    ("De woning heeft geen scheurvorming of lekkage en roken is niet toegestaan, behalve op het balkon.", {}),
    # Voorbehoud, dubbele ontkenning of uitzondering bij het signaal zelf: het signaal met 0 punten.
    ("Geen achterstallig onderhoud, behalve het schilderwerk.", {"opknapper": 0.0}),
    ("Er is geen groot onderhoud gepland, behalve het reguliere schilderwerk.", {"extra_bijdrage": 0.0}),
    ("Er is geen onderzoek gedaan naar asbest.", {"asbest": 0.0}),
    ("Niet uit te sluiten valt dat er asbest aanwezig is.", {"asbest": 0.0}),
    ("Verkoper kan niet garanderen dat er geen asbest is.", {"asbest": 0.0}),
    ("Het is niet bekend of er asbest is verwerkt.", {"asbest": 0.0}),
    ("Er zijn geen aanwijzingen dat er geen asbest is.", {"asbest": 0.0}),
    ("Asbest is niet onderzocht.", {"asbest": 0.0}),
    ("De woning is niet op asbest geinspecteerd.", {"asbest": 0.0}),
    ("Verkoper is niet bekend met asbest in de woning.", {"asbest": 0.0}),
    ("Zonder garantie; asbest kan aanwezig zijn.", {"asbest": 0.0}),
    ("Achterstallig onderhoud is niet nodig om te vermelden, maar is er wel.", {"opknapper": 0.0}),
    ("Geen garantie dat er geen schimmel is.", {"vocht": 0.0}),
    ("Het is niet bekend of er achterstallig onderhoud is.", {"opknapper": 0.0}),
    ("Lekkage is niet uit te sluiten.", {"vocht": 0.0}),
    ("Er is niet onderzocht of er scheurvorming is.", {"vocht": 0.0}),
    # Een feit houdt zijn punten.
    ("In de schuur is asbest aanwezig.", {"asbest": 0.0}),
    ("Er is lekkage geweest in 2021.", {"vocht": -0.5}),
    ("Er is achterstallig onderhoud aan de kozijnen.", {"opknapper": -1.5}),
    ("Er is lekkage geweest, de oorzaak is onbekend.", {"vocht": -0.5}),
]
VVE_GRENS_ZINNEN = [
    ({"Bijdrage VvE": "€ 1.800"}, "", None),                                    # jaarbedrag zonder periode
    ({"Bijdrage VvE": "€ 1.800"}, "Servicekosten € 150 per maand.", 150),       # de tekst krijgt dan een kans
    ({"Bijdrage VvE": "€ 1.800 per jaar"}, "", 150),
    ({"Servicekosten": "€ 185 p.m."}, "", 185),
    ({"Periodieke bijdrage": "Ja (€ 0,00 per maand)"}, "", None),
    ({}, "De jaarlijkse bijdrage aan de VvE is € 1.800.", 150),
    ({}, "De bijdrage aan de VvE is per kwartaal € 480.", 160),
    ({}, "Servicekosten € 450 per kwartaal.", 150),
    ({}, "Servicekosten € 900 p/halfjaar.", 150),
    ({}, "VvE-bijdrage € 175,- p/m.", 175),
    ({}, "Servicekosten € 2.400.", None),
    ({}, "Servicekosten € 750 per maand.", 750),                                # periode erbij: geldt, ook boven 600
    ({}, "Bijdrage VvE € 12.000 per jaar.", 1000),
    ({"Bijdrage VvE": "€ 650 per maand"}, "", 650),
    ({"Bijdrage VvE": "€ 725,00 per maand"}, "", 725),
    ({"Bijdrage VvE": "€ 1.950 per kwartaal"}, "", 650),
    ({}, "De servicekosten bedragen € 640,- per maand inclusief voorschot stookkosten.", 640),
    ({}, "Servicekosten € 650.", None),                                         # zonder periode blijft de bovengrens
    ({"Bijdrage VvE": "€ 15 per maand"}, "", None),                             # de ondergrens geldt altijd
    ({}, "Servicekosten: € 5 per maand.", None),
    ({}, "Servicekosten € 20 per maand.", 20),
    ({}, "Servicekosten € 600 per maand.", 600),
    ({}, "Servicekosten € 601 per maand.", 601),
    ({}, "Servicekosten € 601.", None),
    ({}, "Servicekosten € 19 per maand.", None),
    ({}, "Servicekosten € 2.400. De VvE-bijdrage is € 200 per maand.", 200),     # tweede zin telt na een verworpen eerste
    # Plafond van 2.000 per maand, ook met periode; een bedrag of periode van een ander onderwerp telt niet.
    ({}, "De maandelijkse bijdrage aan het reservefonds van € 85.000 is hoog.", None),
    ({}, "VvE-bijdrage: reservefonds € 45.000 per jaar begroot.", None),
    ({}, "Servicekosten per maand: zie de koopsom € 385.000.", None),
    ({}, "Servicekosten € 2.400 per jaar, servicekosten € 50 per maand.", 200),
    ({}, "De VvE-bijdrage is per jaar € 2.400, daarnaast servicekosten € 50 per maand.", 200),
    ({}, "Per maand zijn de servicekosten laag. De koopsom is € 450.000.", None),
    ({}, "De bijdrage VvE bedraagt € 15 per maand.", None),
    ({}, "Bijdrage VvE € 150 per kwartaal.", 50),
    ({}, "Bijdrage VvE € 1.200 per halfjaar.", 200),
    ({}, "Bijdrage VvE € 9.000 per jaar.", 750),
    ({}, "Bijdrage VvE € 2.400.", None),
    ({}, "Jaarlijks groot onderhoud. Bijdrage VvE € 180.", 180),               # de periode van een andere zin telt niet
    ({}, "Erfpacht per jaar € 900. Servicekosten € 210.", 210),
    ({}, "Erfpacht per jaar € 900, servicekosten € 210.", 210),                 # de periode hoort bij het andere bedrag
    ({"Bijdrage VvE": "€ 2.400 per maand"}, "", None),                          # boven het plafond
    ({"Bijdrage VvE": "€ 1.500,00 per maand"}, "", 1500),
    ({"Bijdrage VvE": "€ 2.000 per maand"}, "", 2000),
    ({"Bijdrage VvE": "€ 2.001 per maand"}, "", None),
    ({"Bijdrage VvE": "€ 30.000 per jaar"}, "", None),
    ({"Bijdrage VvE": "€ 0 per maand"}, "servicekosten € 175 p/m", 175),
    ({}, "Servicekosten: koopsom € 395.000 k.k. per maand opleverbaar.", None),
    ({}, "Servicekosten zijn € 250,- p.m. en de reserve van de VvE is € 60.000 per 1 januari.", 250),
    ({}, "VvE bijdrage € 140 per maand en eenmalige bijdrage € 5.000 per appartement.", 140),
    ({}, "De maandelijkse bijdrage wordt verhoogd; de vraagprijs is € 425.000.", None),
    ({}, "VvE-bijdrage € 3.000 per m.", None),
    ({}, "Bijdrage VvE € 150 per jaar.", None),                                 # € 12,50 per maand: onder de ondergrens
    ({}, "Per jaar betaalt u aan de bijdrage VvE € 1.800 en maandelijks € 30 stook.", 150),
    ({}, "Servicekosten per kwartaal € 450.", 150),
    ({}, "De eenmalige bijdrage VvE is € 400.", None),
    ({}, "Maandelijkse bijdrage: het reservefonds bevat € 32.000 per maand.", None),
]


def test_ontkenningen() -> bool:
    print("test: advertentielezer en ontkenningen, ervoor en erachter (%d zinnen)" % len(ONTKENNING_ZINNEN))
    ok = True
    fout = [(z, sorted({s[0] for s in fb.lees_advertentie(z)})) for z, v in ONTKENNING_ZINNEN
            if {s[0] for s in fb.lees_advertentie(z)} != v]
    ok &= check(f"{len(ONTKENNING_ZINNEN) - len(fout)}/{len(ONTKENNING_ZINNEN)} zinnen goed", not fout, str(fout[:4]))
    fout = [(z, sorted({s[0] for s in fb.lees_advertentie(z)})) for z, v in VOORBEHOUD_ZINNEN
            if {s[0] for s in fb.lees_advertentie(z)} != v]
    ok &= check(f"voorbehoud en dubbele ontkenning: {len(VOORBEHOUD_ZINNEN) - len(fout)}/{len(VOORBEHOUD_ZINNEN)} zinnen goed",
                not fout and len(VOORBEHOUD_ZINNEN) == 45, str(fout[:4]))
    # Signaal ja of nee, en de punten: alleen een feit houdt zijn punten; een voorbehoud geeft 0 en de vraag.
    def punten(z):
        return {s[0]: s[7] for s in fb.lees_advertentie(z)}

    fout = [(z, punten(z)) for z, v in SIGNAAL_PUNTEN_ZINNEN if punten(z) != v]
    ok &= check(f"signaal en punten: {len(SIGNAAL_PUNTEN_ZINNEN) - len(fout)}/{len(SIGNAAL_PUNTEN_ZINNEN)} zinnen goed",
                not fout and len(SIGNAAL_PUNTEN_ZINNEN) >= 50, str(fout[:4]))
    fout = [(z, punten(z)) for z, v in VOORBEHOUD_ZINNEN if punten(z) != VOORBEHOUD_PUNTEN.get(z, dict.fromkeys(v, 0.0))]
    ok &= check("de 45 zinnen: alleen de twee feiten met punten houden ze", not fout, str(fout[:4]))
    vb = [s for s in fb.lees_advertentie("Er is geen onderzoek gedaan naar lekkage.")]
    ok &= check("voorbehoud: 0 punten, 'niet uitgesloten' in de waarde, de vraag blijft, niet bij alleen_feiten",
                len(vb) == 1 and vb[0][7] == 0 and "niet uitgesloten" in vb[0][6] and vb[0][9]
                and fb.lees_advertentie("Er is geen onderzoek gedaan naar lekkage.", alleen_feiten=True) == [], str(vb))
    ok &= check("minstens 30 zinnen, terecht en onterecht",
                len(ONTKENNING_ZINNEN) >= 30 and sum(1 for _, v in ONTKENNING_ZINNEN if v) >= 10
                and sum(1 for _, v in ONTKENNING_ZINNEN if not v) >= 20)
    # Elk signaal met ontkenningscontrole heeft een terechte zin, een ontkenning ervoor en een erachter.
    met = {sid: re.compile(pat) for sid, pat, ontk, *_ in fb.SIGNALEN if ontk}
    terecht = {sid for _, v in ONTKENNING_ZINNEN for sid in v}
    voor, na = set(), set()
    for zin, v in ONTKENNING_ZINNEN:
        for sid, pat in met.items():
            m = pat.search(zin.lower())
            if m and sid not in v:
                (voor if re.search(r"\b(?:geen|niet|zonder|nooit|vrij van)\b", zin.lower()[:m.start()]) else na).add(sid)
    ok &= check("elk signaal: terecht", set(met) <= terecht, str(set(met) - terecht))
    ok &= check("elk signaal: ontkenning ervoor", set(met) <= voor, str(set(met) - voor))
    ok &= check("elk signaal: ontkenning erachter (funderingsherstel kan dat niet: het patroon eist 'uitgevoerd')",
                set(met) - {"funderingsherstel"} <= na, str(set(met) - na))
    # Een ontkenning van iets goeds houdt zijn betekenis.
    ok &= check("'geen lift' blijft geen lift", fb.woonlaag({}, "Op de 2e verdieping, geen lift.")[:2] == (3, False))
    ok &= check("'geen balkon' blijft geen buitenruimte", fb.buitenruimte({}, {}, "De woning heeft geen balkon.")["soort"] is None)
    ok &= check("'geen erfpacht' blijft eigen grond", fb.erfpacht({}, "Eigen grond, dus geen erfpacht.")["status"] == "eigen")
    # In de beoordeling: geen item bij een ontkenning, wel bij een feit.
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    cfg = fb.laad_config(profiel)

    def labels(tekst):
        b = fb.beoordeel(_minimaal(price=240000, living_area=70, description=tekst), None, [], [], profiel, cfg, None, vandaag=VANDAAG)
        return {i["label"] for groep in ("let_op", "pluspunten", "info", "onbekend") for i in b.get(groep, [])}, b["score"]

    schoon, score_schoon = labels("Asbest is niet aanwezig. Van achterstallig onderhoud is geen sprake.")
    vuil, score_vuil = labels("Er is asbest verwerkt. Er is achterstallig onderhoud.")
    kaal, score_kaal = labels("Lichte woning.")
    ok &= check("ontkend: geen item en dezelfde score als zonder de zinnen",
                not ({"Asbest", "Staat"} & schoon) and score_schoon == score_kaal, f"{sorted(schoon)} {score_schoon} {score_kaal}")
    ok &= check("feit: wel een item en een lagere score", {"Asbest", "Staat"} <= vuil and score_vuil < score_kaal, f"{score_vuil} {score_kaal}")
    return ok


def test_vve_grens() -> bool:
    print("test: VvE-bijdrage: onder 20 euro of boven 600 zonder periode is onbekend; met periode geldt hij tot 2.000")
    ok = True
    fout = [(ch, t, fb.vve_maand(ch, t)) for ch, t, v in VVE_GRENS_ZINNEN if fb.vve_maand(ch, t)[0] != v]
    ok &= check(f"{len(VVE_GRENS_ZINNEN) - len(fout)}/{len(VVE_GRENS_ZINNEN)} gevallen goed", not fout, str(fout[:3]))
    ok &= check("grenzen 20 en 600, plafond 2.000", (fb.VVE_MIN_MAAND, fb.VVE_MAX_MAAND, fb.VVE_PLAFOND_MAAND) == (20, 600, 2000))
    absurd = fb.beoordeel(_minimaal(price=240000, living_area=70, description="De maandelijkse bijdrage aan het reservefonds van € 85.000."),
                               None, [], [], {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30},
                               fb.laad_config({"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}), None, vandaag=VANDAAG)
    ok &= check("een reservefonds van 85.000 komt nooit in de woonlasten: de aanname",
                absurd["financiering"]["opbouw"]["vve"] == fb.VVE_GESCHAT and absurd["financiering"]["opbouw"]["vve_geschat"] is True)
    ok &= check("verworpen bedrag heeft een eigen bron, niets gevonden ook",
                fb.vve_maand({"Bijdrage VvE": "€ 1.800"}, "") == (None, fb.VVE_ONWAARSCHIJNLIJK)
                and fb.vve_maand({}, "Lichte woning.") == (None, "niet gevonden"))
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    cfg = fb.laad_config(profiel)

    def b(ch, tekst=""):
        return fb.beoordeel(_minimaal(price=240000, living_area=70, characteristics=ch, description=tekst), None, [], [], profiel, cfg,
                            None, vandaag=VANDAAG)

    jaar, geen, goed = b({"Bijdrage VvE": "€ 1.800"}), b({}), b({"Bijdrage VvE": "€ 150 per maand"})
    it = [i for i in jaar["onbekend"] if i["label"] == "VvE-bijdrage"]
    ok &= check("jaarbedrag zonder periode: onbekend, gerekend met de aanname",
                len(it) == 1 and it[0]["waarde"] == f"onbekend, gerekend met {fb.eur(fb.VVE_GESCHAT)}" and it[0]["punten"] == 0
                and it[0]["uitleg"], str(it)[:200])
    ok &= check("woonlasten rekenen met de aanname, niet met 1.800",
                jaar["financiering"]["opbouw"]["vve"] == fb.VVE_GESCHAT and jaar["financiering"]["opbouw"]["vve_geschat"] is True
                and jaar["financiering"]["netto"] == geen["financiering"]["netto"])
    ok &= check("onbekend is geen minpunt: zelfde score als zonder bedrag", jaar["score"] == geen["score"], f"{jaar['score']} {geen['score']}")
    ok &= check("een gewoon maandbedrag blijft een feit", goed["financiering"]["opbouw"]["vve"] == 150
                and goed["financiering"]["opbouw"]["vve_geschat"] is False)
    it = [i for i in jaar["onbekend"] if i["label"] == "VvE-bijdrage"]
    ok &= check("de uitleg bij een verworpen bedrag noemt beide grenzen en de periode",
                fb.eur(fb.VVE_MIN_MAAND) in it[0]["uitleg"] and fb.eur(fb.VVE_MAX_MAAND) in it[0]["uitleg"]
                and "periode" in it[0]["uitleg"], it[0]["uitleg"])
    # Met de periode erbij geldt een hoog bedrag: de woonlasten rekenen ermee en er staat een "let op" zonder punten.
    duur = b({"Bijdrage VvE": "€ 650 per maand"})
    it = [i for i in duur["let_op"] if i["label"] == "VvE-bijdrage"]
    ok &= check("650 per maand: let op 'ongewoon hoog', 0 punten, met de vraag wat erin zit",
                len(it) == 1 and "ongewoon hoog" in it[0]["waarde"] and it[0]["punten"] == 0
                and all(w in (it[0]["vraag"] or "") for w in ("stookkosten", "erfpacht", "servicekosten")), str(it)[:300])
    ok &= check("650 per maand zit in de woonlasten, niet de aanname",
                duur["financiering"]["opbouw"]["vve"] == 650 and duur["financiering"]["opbouw"]["vve_geschat"] is False
                and duur["financiering"]["netto"] - goed["financiering"]["netto"] == 500,
                f"{duur['financiering']['netto']} {goed['financiering']['netto']}")
    ok &= check("geen item 'onbekend' meer bij 650 per maand",
                not [i for i in duur["onbekend"] if i["label"] == "VvE-bijdrage"])
    return ok


def test_leefbaarometer_afronding() -> bool:
    print("test: Leefbaarometer-klasse wordt afgerond, niet afgekapt")
    ok = True
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    cfg = fb.laad_config(profiel)

    def lbm(k):
        b = fb.beoordeel(_minimaal(price=240000, living_area=70), None, [], [], profiel, cfg,
                         {"buurt": {"status": "ok", "data": {"kscore": k}}}, vandaag=VANDAAG)
        it = [i for groep in ("let_op", "pluspunten", "info", "onbekend") for i in b.get(groep, []) if i["label"] == "Leefbaarometer"]
        return (it[0]["waarde"].split(" (")[0] if it else None), bool(b["twijfel"])

    verwacht = [(4, "zwak", True), (4.0, "zwak", True), (4.4, "zwak", True), (4.5, "voldoende", False), (4.6, "voldoende", False),
                (5, "voldoende", False), (6.5, fb.LBM_KLASSE[7], False), (8.6, fb.LBM_KLASSE[9], False), (9.4, fb.LBM_KLASSE[9], False),
                (0.5, fb.LBM_KLASSE[1], True), (0.4, None, False), (9.5, None, False), (True, None, False), ("5", None, False)]
    fout = [(k, lbm(k)) for k, klasse, tw in verwacht if lbm(k) != (klasse, tw)]
    ok &= check(f"{len(verwacht) - len(fout)}/{len(verwacht)} waarden in de juiste klasse (4,6 is voldoende, geen twijfel)", not fout, str(fout))
    ok &= check("de klassen zijn de gehele getallen 1 tot 9", sorted(fb.LBM_KLASSE) == list(range(1, 10)))
    bron = json.loads((HIER / "testdata" / "verrijking" / "leefbaarometer_buurtscore24.json").read_text(encoding="utf-8"))
    scores = [f["properties"]["kscore"] for f in bron.get("features", []) if "kscore" in f.get("properties", {})]
    ok &= check("de bron levert kscore als geheel getal", scores and all(type(k) is int and k in fb.LBM_KLASSE for k in scores), str(scores[:5]))
    return ok


def test_parsers() -> bool:
    print("test: parsers (52 zinnen uit de audit, advertentielezer met ontkenning, kenmerken eerst)")
    ok = True
    fout = []
    for zin, v in ENERGIELABEL_ZINNEN:
        if fb.energielabel({}, {}, zin)[0] != v:
            fout.append(("energielabel", zin, fb.energielabel({}, {}, zin)[0]))
    for zin, v in SERVICEKOSTEN_ZINNEN:
        if fb.vve_maand({}, zin)[0] != v:
            fout.append(("servicekosten", zin, fb.vve_maand({}, zin)[0]))
    for zin, v in ERFPACHT_ZINNEN:
        i = fb.erfpacht({}, zin)
        if (i["status"], i["canon_jaar"], i["eind"]) != v:
            fout.append(("erfpacht", zin, i))
    for zin, v in ZON_ZINNEN:
        if fb.buitenruimte({}, {}, zin)["richting"] != v:
            fout.append(("zonligging", zin, fb.buitenruimte({}, {}, zin)))
    for zin, (soort, telt) in BUITENRUIMTE_ZINNEN:
        b = fb.buitenruimte({}, {}, zin)
        if b["soort"] != soort or (b["soort"] not in (None, "frans balkon")) != telt:
            fout.append(("buitenruimte", zin, b))
    n = len(ENERGIELABEL_ZINNEN) + len(SERVICEKOSTEN_ZINNEN) + len(ERFPACHT_ZINNEN) + len(ZON_ZINNEN) + len(BUITENRUIMTE_ZINNEN)
    ok &= check(f"{n - len(fout)}/{n} zinnen uit beoordeling-audit goed", n == 52 and not fout, str(fout[:3]))
    adv_fout = [(z, v, {s[0] for s in fb.lees_advertentie(z)}) for z, v in ADVERTENTIE_ZINNEN
                if {s[0] for s in fb.lees_advertentie(z)} != v]
    ok &= check(f"advertentielezer {len(ADVERTENTIE_ZINNEN) - len(adv_fout)}/{len(ADVERTENTIE_ZINNEN)}", not adv_fout, str(adv_fout))
    ontkend = {sid for sid, _, ontk, *_ in fb.SIGNALEN if ontk}
    getest = set()
    for zin, v in ADVERTENTIE_ZINNEN:
        if not v:
            getest |= {s[0] for s in fb.SIGNALEN if s[2] and re.search(s[1], zin.lower())}
    extra = {"opknapper": "Dit is geen opknapper.", "vocht": "Er is geen lekkage.", "funderingsherstel": "Fundering is niet hersteld."}
    for sid, zin in extra.items():
        if fb.lees_advertentie(zin):
            fout.append(("ontkenning", zin))
        getest.add(sid)
    ok &= check("elk signaal met ontkenningscontrole heeft een ontkende zin", ontkend <= getest and not fout, str(ontkend - getest))

    # Kenmerken gaan voor tekst.
    ch = {"Bijdrage VvE": "€ 1.800 per jaar"}
    ok &= check("VvE uit kenmerk, per jaar omgerekend", fb.vve_maand(ch, "Servicekosten € 99 per maand.") == (150, "kenmerk 'Bijdrage VvE'"))
    ok &= check("VvE uit 'Periodieke bijdrage'", fb.vve_maand({"Periodieke bijdrage": "Ja (€ 140,00 per maand)"}, "")[0] == 140)
    e = fb.erfpacht({"Eigendomssituatie": "Gemeentelijk eigendom belast met eeuwigdurende erfpacht", "Lasten": "Niet afgekocht, € 900 per jaar"}, "")
    ok &= check("kenmerk Lasten 'niet afgekocht' is geen afkoop", e["status"] == "eeuwig_canon" and e["canon_jaar"] == 900, str(e))
    e = fb.erfpacht({"Eigendomssituatie": "Gemeentelijk eigendom belast met erfpacht", "Lasten": "Afgekocht tot 31-12-2071"}, "")
    ok &= check("kenmerk Lasten 'afgekocht tot 2071'", e["status"] == "afgekocht_tot" and e["eind"] == 2071)
    ok &= check("kenmerk Volle eigendom wint van tekst", fb.erfpacht({"Eigendomssituatie": "Volle eigendom"}, "Erfpacht, canon € 500 per jaar.")["status"] == "eigen")
    ok &= check("'canon afgekocht tot 2056' geeft geen canon", fb.erfpacht({}, "Eeuwigdurende erfpacht, canon afgekocht tot 2056.")["canon_jaar"] is None)
    ok &= check("'De VvE (48 appartementen)' geeft geen € 48", fb.vve_maand({}, "De VvE (48 appartementen) is actief.")[0] is None)
    br = fb.buitenruimte({}, {"Balkon/dakterras": "Balkon aanwezig en frans balkon aanwezig", "Gebouwgebonden buitenruimte": "6 m²"}, "")
    ok &= check("kenmerk balkon plus frans balkon = balkon", br["soort"] == "balkon" and br["m2"] == 6, str(br))
    br = fb.buitenruimte({"has_balcony": False}, {"Balkon/dakterras": "Niet aanwezig"}, "")
    ok &= check("kenmerk 'Niet aanwezig' = zeker geen buitenruimte", br["soort"] is None and br["zeker"] is True)
    br = fb.buitenruimte({}, {}, "Lichte woonkamer en twee slaapkamers.")
    ok &= check("niets gevonden = onbekend, geen minpunt", br["soort"] is None and br["zeker"] is False)
    ok &= check("label uit veld met plussen", fb.energielabel({"energy_label": "A+++"}, {}, "") == ("A+++", "funda"))
    ok &= check("label 'unknown' valt terug op kenmerk", fb.energielabel({"energy_label": "unknown"}, {"Energielabel": "D"}, "")[0] == "D")
    ok &= check("woonlaag uit kenmerk, lift uit voorzieningen", fb.woonlaag({"Gelegen op": "4e woonlaag", "Voorzieningen": "Lift"})[:2] == (4, True))
    ok &= check("voorzieningen zonder lift = geen lift", fb.woonlaag({"Gelegen op": "3e woonlaag", "Voorzieningen": "Mechanische ventilatie"})[:2] == (3, False))
    ok &= check("woonlaag uit tekst, lift onbekend", fb.woonlaag({}, "Appartement op de derde woonlaag.")[:2] == (3, None))
    ok &= check("2e verdieping = 3e woonlaag", fb.woonlaag({}, "Gelegen op de 2e verdieping, zonder lift.")[:2] == (3, False))
    ok &= check("VvE slapend uit tekst", fb.vve_status({}, "Kleine VvE met twee leden, niet actief.") == "slapend")
    ok &= check("VvE actief uit kenmerken", fb.vve_status({"Inschrijving KvK": "Ja", "Jaarlijkse vergadering": "Ja", "Onderhoudsplan": "Ja"}, "") == "actief")
    ok &= check("stookkosten in VvE bij blokverwarming", fb.stookkosten_in_vve({"Verwarming": "Blokverwarming"}, ""))

    # Prijshistorie: alleen vraagprijzen na de laatste verkoop, gesorteerd op tijd.
    hist = fb.prijshistorie([
        {"price": 260000, "status": "asking_price", "timestamp": "2026-10-01T00:00:00"},
        {"price": 330000, "status": "asking_price", "timestamp": "2019-03-01T00:00:00"},
        {"price": 300000, "status": "sold", "timestamp": "2019-06-01T00:00:00"},
        {"price": 275000, "status": "asking_price", "date": "12 aug, 2026"},
        {"price": 240000, "status": "woz", "timestamp": "2026-01-01T00:00:00"},
        {"price": 230000, "status": "woz", "timestamp": "2025-01-01T00:00:00"},
    ])
    ok &= check("piek uit een eerdere verkoopperiode telt niet", hist["hoogste"] == 275000, str(hist["hoogste"]))
    ok &= check("vraagprijzen op tijd gesorteerd", [v["prijs"] for v in hist["vraagprijzen"]] == [275000, 260000])
    ok &= check("nieuwste WOZ met jaar en datum", hist["woz"] == {"bedrag": 240000, "jaar": 2026, "datum": "2026-01-01"},
                str(hist["woz"]))
    regels = [{"price": 1, "status": "woz"}]
    ok &= check("prijswijzigingen: changes, kale lijst, foutobject en niets",
                fb.prijswijzigingen({"_enrichment": {"price_history": {"changes": regels}}}) == regels
                and fb.prijswijzigingen({"_enrichment": {"price_history": regels}}) == regels
                and fb.prijswijzigingen({"_enrichment": {"price_history": {"_error": "x"}}}) == []
                and fb.prijswijzigingen({}) == [] and fb.prijswijzigingen(None) == [])
    return ok


# Fixronde: een mogelijkheid tot afkoop is geen afkoop, een einddatum met maandnaam telt, 'geen erfpacht' is eigen grond.
ERFPACHT_FIXRONDE = [   # (kenmerken, zin, (status, canon_jaar, eind))
    ({"Eigendomssituatie": "Gemeentelijk eigendom belast met erfpacht"},
     "Erfpacht met een canon van € 1.250 per jaar. De canon kan worden afgekocht.", ("erfpacht_onduidelijk", 1250, None)),
    ({}, "Erfpacht, canon € 980 per jaar. Afkopen is mogelijk, dan wordt het eeuwigdurend afgekocht.",
     ("erfpacht_onduidelijk", 980, None)),
    ({}, "Erfpacht, canon € 980 per jaar. Omzetten naar eeuwigdurend afgekocht is mogelijk.", ("erfpacht_onduidelijk", 980, None)),
    ({}, "Eeuwigdurende erfpacht, canon kan worden afgekocht; canon € 500 per jaar.", ("eeuwig_canon", 500, None)),
    ({}, "Eeuwigdurende erfpacht, canon afgekocht tot 1 januari 2035.", ("afgekocht_tot", None, 2035)),
    ({}, "Eeuwigdurende erfpacht, canon afgekocht tot 01-01-2035.", ("afgekocht_tot", None, 2035)),
    ({}, "Erfpacht, de canon is afgekocht tot 31 dec. 2061.", ("afgekocht_tot", None, 2061)),
    ({}, "Eeuwigdurende erfpacht, canon afgekocht tot het einde van het tijdvak.", ("afgekocht_looptijd_onbekend", None, None)),
    ({}, "Het appartement staat op eigen grond, geen erfpacht.", ("eigen", None, None)),
    ({}, "Het appartement is niet belast met erfpacht.", ("eigen", None, None)),
    ({}, "Let op: geen eigen grond, eeuwigdurende erfpacht met een canon van € 640 per jaar.", ("eeuwig_canon", 640, None)),
]


def test_erfpacht_fixronde() -> bool:
    print("test: erfpacht (afkoop alleen als feit, einddatum met maandnaam, 'geen erfpacht')")
    ok = True
    fout = []
    for ch, zin, v in ERFPACHT_FIXRONDE:
        i = fb.erfpacht(ch, zin)
        if (i["status"], i["canon_jaar"], i["eind"]) != v:
            fout.append((zin, i))
    ok &= check(f"{len(ERFPACHT_FIXRONDE) - len(fout)}/{len(ERFPACHT_FIXRONDE)} zinnen goed", not fout, str(fout[:3]))

    # Door het hele model: 'kan worden afgekocht' laat de canon in de woonlasten en de leentoets staan.
    fx = _fixture()
    profiel = fx["meta"]["profiel"]
    cfg = fb.laad_config(dict(profiel, beoordeling={"max_woonlasten_netto": GRENS_FICTIEF}))
    w = next(x for x in fx["woningen"] if x["fixture"]["id"] == "w02")

    def met(tekst, eig):
        d, details, routes, twijfel = invoer(w, fx)
        d = dict(d, description=tekst, characteristics=dict(d.get("characteristics") or {}, Eigendomssituatie=eig))
        return fb.beoordeel(d, d, routes, twijfel, profiel, cfg, _verrijking("w02"), vandaag=VANDAAG)

    eig = "Gemeentelijk eigendom belast met erfpacht"
    kan = met("Erfpacht met een canon van € 1.250 per jaar. De canon kan worden afgekocht.", eig)
    is_ = met("Erfpacht, de canon is afgekocht tot 2070.", eig)
    c_kan = kan["financiering"]["opbouw"].get("canon_maand") or 0
    c_is = is_["financiering"]["opbouw"].get("canon_maand") or 0
    ok &= check("'kan worden afgekocht': canon € 104 per maand in de woonlasten", round(c_kan) == 104, str(c_kan))
    ok &= check("'is afgekocht tot 2070': geen canon", c_is == 0, str(c_is))
    ok &= check("canon verlaagt de max. hypotheek", kan["financiering"]["max_hypotheek"] < is_["financiering"]["max_hypotheek"],
                f'{kan["financiering"]["max_hypotheek"]} / {is_["financiering"]["max_hypotheek"]}')
    eeuwig = met("Eeuwigdurende erfpacht, canon afgekocht tot 1 januari 2035.", eig)
    ok &= check("'afgekocht tot 1 januari 2035' is geen pluspunt 'eeuwigdurend afgekocht'",
                not any(i["onderdeel"] == "erfpacht" for i in eeuwig["pluspunten"])
                and eeuwig["onderdelen"]["erfpacht"]["punten"] < 0, str(eeuwig["onderdelen"].get("erfpacht")))
    return ok


# Eindreview: een ontkenning telt alleen als hij direct vóór 'erfpacht' staat. 'Niet in eigendom
# maar in erfpacht' is erfpacht; het 'niet' hoort bij 'eigendom'. FICTIEVE advertentiezinnen.
ERFPACHT_ONTKENNING = [   # (zin, (status, canon_jaar, eind))
    ("De grond is niet in eigendom maar in erfpacht bij de gemeente Den Haag, canon € 1.200 per jaar.",
     ("erfpacht_onduidelijk", 1200, None)),
    ("Geen VvE-bijdrage, wel erfpacht.", ("erfpacht_onduidelijk", None, None)),
    # 'zonder erfpacht' als 'exclusief', met elders een canon: erfpacht, geen eigen grond.
    ("Servicekosten € 120 per maand (zonder erfpacht). Canon € 350 per jaar.",
     ("erfpacht_onduidelijk", 350, None)),
    ("Zonder de erfpacht van € 600 per jaar zijn de maandlasten laag. Canon € 600 per jaar.",
     ("erfpacht_onduidelijk", 600, None)),
    ("Niet afgekocht: erfpacht loopt tot 2045.", ("erfpacht_onduidelijk", None, None)),
    ("Geen lift aanwezig en erfpacht canon € 412 per jaar.", ("erfpacht_onduidelijk", 412, None)),
    ("De VvE is niet groot en erfpacht canon bedraagt € 1.250 per jaar.", ("erfpacht_onduidelijk", 1250, None)),
    ("Geen eigen grond maar erfpacht, canon € 500 per jaar.", ("erfpacht_onduidelijk", 500, None)),
    ("Niet op eigen grond maar erfpacht van de gemeente, canon € 500 per jaar.", ("erfpacht_onduidelijk", 500, None)),
    # Echte ontkenningen blijven eigen grond.
    ("Het appartement staat op eigen grond, geen erfpacht.", ("eigen", None, None)),
    ("Het appartement is niet belast met erfpacht.", ("eigen", None, None)),
    ("Het appartement is niet belast met de erfpacht van de gemeente.", ("eigen", None, None)),
    ("Appartement zonder erfpacht.", ("eigen", None, None)),
    ("De grond is niet in erfpacht uitgegeven.", ("eigen", None, None)),
    ("Er is geen sprake van erfpacht.", ("eigen", None, None)),
    ("Geen erfpachtcanon, de grond is van de VvE.", ("eigen", None, None)),
]


def test_erfpacht_ontkenning() -> bool:
    print("test: erfpacht (ontkenning alleen direct ervoor: 'niet in eigendom maar in erfpacht' is erfpacht)")
    ok = True
    fout = []
    for zin, v in ERFPACHT_ONTKENNING:
        i = fb.erfpacht({}, zin)
        if (i["status"], i["canon_jaar"], i["eind"]) != v:
            fout.append((zin, i))
    ok &= check(f"{len(ERFPACHT_ONTKENNING) - len(fout)}/{len(ERFPACHT_ONTKENNING)} zinnen goed", not fout, str(fout[:3]))

    # Door het hele model, zonder kenmerk 'Eigendomssituatie': de canon blijft in de woonlasten.
    fx = _fixture()
    profiel = fx["meta"]["profiel"]
    cfg = fb.laad_config(dict(profiel, beoordeling={"max_woonlasten_netto": GRENS_FICTIEF}))
    w = next(x for x in fx["woningen"] if x["fixture"]["id"] == "w02")
    d, details, routes, twijfel = invoer(w, fx)
    ch = {k: v for k, v in (d.get("characteristics") or {}).items() if k != "Eigendomssituatie"}
    d = dict(d, characteristics=ch,
             description="De grond is niet in eigendom maar in erfpacht bij de gemeente Den Haag, canon € 1.200 per jaar.")
    b = fb.beoordeel(d, d, routes, twijfel, profiel, cfg, _verrijking("w02"), vandaag=VANDAAG)
    canon = b["financiering"]["opbouw"].get("canon_maand") or 0
    ok &= check("canon € 100 per maand in de woonlasten", round(canon) == 100, str(canon))
    ok &= check("geen pluspunt 'eigen grond'",
                not any(i["onderdeel"] == "erfpacht" for i in b["pluspunten"]), str(b["pluspunten"]))
    return ok


# Herkenning van erfpacht (dec 2026): kenmerken zoals funda ze geeft en FICTIEVE advertentiezinnen in de vormen
# die in Den Haag voorkomen. Een canon alleen met bedrag en periode bij 'erfpacht' of 'canon'; bij twijfel geen canon.
_E_ERF = {"Eigendomssituatie": "Gemeentelijk eigendom belast met erfpacht"}
_E_EEUW = {"Eigendomssituatie": "Gemeentelijk eigendom belast met eeuwigdurende erfpacht"}
_E_VOL = {"Eigendomssituatie": "Volle eigendom"}
ERFPACHT_HERKENNING = [   # (kenmerken, tekst, (status, canon_jaar, eind))
    # Kenmerken zoals funda ze geeft.
    (_E_VOL, "", ("eigen", None, None)),
    (_E_EEUW, "", ("eeuwig_canon", None, None)),
    (dict(_E_EEUW, Lasten="Afgekocht"), "", ("eeuwig_afgekocht", None, None)),
    (dict(_E_EEUW, Lasten="€ 642 per jaar"), "", ("eeuwig_canon", 642, None)),
    (dict(_E_EEUW, Lasten="€ 642,00 per jaar"), "", ("eeuwig_canon", 642, None)),
    (dict(_E_ERF, Lasten="€ 54 per maand"), "", ("erfpacht_onduidelijk", 648, None)),
    (dict(_E_ERF, Lasten="Afgekocht tot 31-12-2071"), "", ("afgekocht_tot", None, 2071)),
    (dict(_E_ERF, Lasten="Eeuwigdurend afgekocht"), "", ("eeuwig_afgekocht", None, None)),
    ({"Eigendomssituatie": "Eigendom belast met erfpacht"}, "", ("erfpacht_onduidelijk", None, None)),
    ({"Eigendomssituatie": "Gemeentelijk eigendom belast met voortdurende erfpacht", "Lasten": "€ 380 per jaar"}, "",
     ("voortdurend", 380, None)),
    ({"Eigendomssituatie": "Eigen grond"}, "", ("eigen", None, None)),
    ({"Eigendomssituatie": "Onbekend"}, "", ("onbekend", None, None)),
    ({"Eigendomssituatie": "Zie akte"}, "", ("onbekend", None, None)),
    ({"Eigendomssituatie": "Zie akte"}, "Eeuwigdurende erfpacht, canon € 512 per jaar.", ("eeuwig_canon", 512, None)),
    (_E_VOL, "Erfpacht, canon € 500 per jaar.", ("eigen", None, None)),
    ({"Lasten": "Afgekocht tot 31-12-2045"}, "", ("afgekocht_tot", None, 2045)),
    (dict(_E_EEUW, Lasten="Niet afgekocht, € 900 per jaar"), "", ("eeuwig_canon", 900, None)),
    # Jaarlijkse canon in de tekst, in de vormen die makelaars gebruiken.
    ({}, "Eeuwigdurende erfpacht, canon € 1.234 per jaar.", ("eeuwig_canon", 1234, None)),
    ({}, "Erfpacht gemeente Den Haag, jaarlijkse canon € 845,-.", ("erfpacht_onduidelijk", 845, None)),
    ({}, "Eeuwigdurende erfpacht met een canon van 431,- p.j.", ("eeuwig_canon", 431, None)),
    ({}, "Erfpacht: € 642 per jaar.", ("erfpacht_onduidelijk", 642, None)),
    ({}, "Erfpachtcanon bedraagt EUR 1.020 per jaar.", ("erfpacht_onduidelijk", 1020, None)),
    ({}, "De erfpachtcanon bedraagt 760 euro per jaar.", ("erfpacht_onduidelijk", 760, None)),
    ({}, "Eeuwigdurende erfpacht; € 1.234,56 per jaar aan canon.", ("eeuwig_canon", 1234, None)),
    ({}, "Erfpacht (eeuwigdurend), canon € 398 per jaar, jaarlijks geïndexeerd.", ("eeuwig_canon", 398, None)),
    ({}, "Erfpacht, maandelijkse canon € 45.", ("erfpacht_onduidelijk", 540, None)),
    ({}, "Erfpacht, canon € 45 p.m.", ("erfpacht_onduidelijk", 540, None)),
    ({}, "Erfpacht met een canon van € 120 per kwartaal.", ("erfpacht_onduidelijk", 480, None)),
    ({}, "Appartementsrecht op erfpachtgrond van de gemeente, canon € 300 per jaar.", ("erfpacht_onduidelijk", 300, None)),
    ({}, "Voortdurende erfpacht (AB 1986), canon € 612 per jaar, canonherziening per 2033.", ("voortdurend", 612, None)),
    # Een bedrag zonder periode, of een eenmalige afkoopsom, is geen canon.
    ({}, "Erfpacht, de canon bedraagt € 700.", ("erfpacht_onduidelijk", None, None)),
    ({}, "Eeuwigdurende erfpacht. De canon kan worden afgekocht voor € 28.500.", ("eeuwig_canon", None, None)),
    ({}, "Erfpacht; afkoopsom canon € 32.000 eenmalig.", ("erfpacht_onduidelijk", None, None)),
    ({}, "Eeuwigdurende erfpacht, canon € 38.000 per jaar.", ("eeuwig_canon", None, None)),   # onwaarschijnlijk
    # Canon in de VvE-bijdrage: niet nog een keer rekenen.
    ({}, "Erfpacht; de canon van € 300 per jaar zit in de servicekosten.", ("erfpacht_onduidelijk", None, None)),
    ({}, "Eeuwigdurende erfpacht. Servicekosten € 180 per maand inclusief erfpachtcanon.", ("eeuwig_canon", None, None)),
    ({}, "Eeuwigdurende erfpacht, VvE-bijdrage € 150 per maand.", ("eeuwig_canon", None, None)),
    # Een canon die pas later ingaat.
    ({}, "Erfpacht afgekocht tot 2045, daarna canon van circa € 1.100 per jaar.", ("afgekocht_tot", None, 2045)),
    ({}, "Erfpacht; vanaf 1 januari 2030 bedraagt de canon € 950 per jaar.", ("erfpacht_onduidelijk", None, None)),
    # Afkoop.
    ({}, "De erfpacht is eeuwigdurend afgekocht.", ("eeuwig_afgekocht", None, None)),
    ({}, "Erfpacht (eeuwigdurend afgekocht).", ("eeuwig_afgekocht", None, None)),
    ({}, "De erfpachtcanon is afgekocht.", ("afgekocht_looptijd_onbekend", None, None)),
    ({}, "Erfpacht, canon afgekocht tot 2045.", ("afgekocht_tot", None, 2045)),
    ({}, "Eeuwigdurende erfpacht, canon afgekocht t/m 2058.", ("afgekocht_tot", None, 2058)),
    ({}, "Eeuwigdurende erfpacht, de canon is tot 2050 afgekocht.", ("afgekocht_tot", None, 2050)),
    ({}, "Eeuwigdurende erfpacht, canon tot 1 januari 2061 vooruit betaald.", ("afgekocht_tot", None, 2061)),
    ({}, "De canon is afgekocht tot 31-12-2045.", ("afgekocht_tot", None, 2045)),
    ({}, "Eeuwigdurende erfpacht, niet eeuwigdurend afgekocht; canon € 520 per jaar.", ("eeuwig_canon", 520, None)),
    ({}, "Erfpacht nog niet afgekocht, canon € 410 per jaar.", ("erfpacht_onduidelijk", 410, None)),
    ({}, "Eeuwigdurende erfpacht, canon € 500 per jaar. Het onderhoudscontract van de lift is afgekocht.",
     ("eeuwig_canon", 500, None)),
    ({}, "Erfpacht, canon € 980 per jaar. Afkopen is mogelijk.", ("erfpacht_onduidelijk", 980, None)),
    # Eigen grond en ontkenningen.
    ({}, "Het appartement is in volle eigendom.", ("eigen", None, None)),
    ({}, "Eigen grond, geen erfpacht.", ("eigen", None, None)),
    ({}, "Erfpacht: n.v.t.", ("eigen", None, None)),
    ({}, "Geen erfpachtcanon, de grond is eigendom van de VvE.", ("eigen", None, None)),
    ({}, "Dit appartement staat niet op erfpachtgrond.", ("eigen", None, None)),
    ({}, "Geen volle eigendom: eeuwigdurende erfpacht, canon € 700 per jaar.", ("eeuwig_canon", 700, None)),
    # Tekst over de buren of het complex ernaast.
    ({}, "Het naastgelegen kantoorpand staat op erfpacht; dit appartement op eigen grond.", ("eigen", None, None)),
    ({}, "Het buurpand staat op erfpacht.", ("onbekend", None, None)),
    # Overig.
    ({}, "Tijdelijke erfpacht, het recht eindigt in 2068; canon € 600 per jaar.", ("erfpacht_onduidelijk", 600, None)),
    ({}, "Eigendom belast met recht van opstal.", ("onbekend", None, None)),
    ({}, "Lichte woonkamer met open keuken.", ("onbekend", None, None)),
    ({}, "Erfpacht. Afgekocht tot 2049.", ("afgekocht_tot", None, 2049)),
    ({}, "Eeuwigdurende erfpacht, canon bedraagt ca. € 480 per jaar.", ("eeuwig_canon", 480, None)),
]


# Review van 11 dec 2026: 62 lastige FICTIEVE gevallen, vergeleken met de parser van vóór de herschrijving. Twee
# canons voor verschillende dingen tellen op (canon_delen); 'met ingang van' een voorbij jaar is de canon van nu;
# 'prijspeil' en 'grondprijs' horen bij de canon; 'niet inbegrepen' houdt de canon; een bedrag zonder periode
# onder 100 euro in 'Lasten' is onbekend; een afkoop die vóór dit jaar afliep laat de canon van nu staan.
ERFPACHT_REVIEW = [   # (kenmerken, tekst, (status, canon_jaar, eind), canon_delen); vaste klok VANDAAG
    (_E_ERF, 'De erfpacht is eeuwigdurend afgekocht.',
     ('eeuwig_afgekocht', None, None), None),   # kenmerk belast + eeuwig afgekocht
    (dict(_E_ERF, Lasten='Afgekocht tot 31-12-2045'), '',
     ('afgekocht_tot', None, 2045), None),   # lasten afgekocht tot 31-12-2045
    ({}, 'Erfpacht: canon € 1.234,56 per jaar, herziening in 2030.',
     ('erfpacht_onduidelijk', 1234, None), None),   # canon 1.234,56 pj herziening
    ({}, 'De erfpachtcanon bedraagt € 45,50 per maand.',
     ('erfpacht_onduidelijk', 540, None), None),   # canon per maand
    ({}, 'Jaarlijkse canon EUR 1.020,- (erfpacht gemeente Den Haag).',
     ('erfpacht_onduidelijk', 1020, None), None),   # EUR notatie
    ({'Eigendomssituatie': 'Zie akte'}, 'Erfpacht: zie akte.',
     ('erfpacht_onduidelijk', None, None), None),   # erfpacht zie akte
    ({}, 'Eigen grond, geen erfpacht.',
     ('eigen', None, None), None),   # geen erfpacht
    ({}, 'Het naastgelegen kantoorpand staat op erfpacht. Dit appartement ligt op eigen grond.',
     ('eigen', None, None), None),   # buurpand
    ({}, 'Erfpacht canon appartement € 300 per jaar en canon parkeerplaats € 150 per jaar.',
     ('erfpacht_onduidelijk', 450, None), [300, 150]),   # twee canons app+pp
    ({}, 'De canon voor het appartement is € 412 per jaar. De canon voor de parkeerplaats bedraagt € 98 per jaar.',
     ('erfpacht_onduidelijk', 510, None), [412, 98]),   # canon twee canons zinnen
    ({}, 'Servicekosten € 180 per maand, inclusief erfpachtcanon.',
     ('erfpacht_onduidelijk', None, None), None),   # vve incl canon
    ({}, 'De VvE-bijdrage van € 210 per maand is inclusief de canon van € 35 per maand.',
     ('erfpacht_onduidelijk', None, None), None),   # canon in vve met bedrag
    (dict(_E_ERF, Lasten='Canon € 756 per jaar'), '',
     ('erfpacht_onduidelijk', 756, None), None),   # lasten kenmerk canon
    (dict(_E_ERF, Lasten='€ 63'), '',
     ('erfpacht_onduidelijk', None, None), None),   # lasten kenmerk zonder periode
    (_E_ERF, 'Voortdurende erfpacht, canon € 980 per jaar, volgende herziening 2031.',
     ('voortdurend', 980, None), None),   # voortdurend canon
    ({}, 'De erfpacht is tot 2050 afgekocht.',
     ('afgekocht_tot', None, 2050), None),   # afgekocht tot 2050 voorwoord
    ({}, 'Erfpacht, de canon is niet afgekocht en bedraagt € 640,- per jaar.',
     ('erfpacht_onduidelijk', 640, None), None),   # canon niet afgekocht
    ({}, 'Erfpacht: canon € 520 per jaar. Afkopen is mogelijk voor circa € 25.000.',
     ('erfpacht_onduidelijk', 520, None), None),   # kan afgekocht
    ({}, 'Erfpacht kan eeuwigdurend worden afgekocht voor € 18.500, de huidige canon is € 410 per jaar.',
     ('erfpacht_onduidelijk', 410, None), None),   # afkoopsom ervoor
    ({}, 'Erfpacht is afgekocht tot 2030; vanaf 2030 bedraagt de canon € 1.100 per jaar.',
     ('afgekocht_tot', None, 2030), None),   # canon later
    ({}, 'Erfpacht: eeuwigdurend afgekocht, canon € 0,- per jaar.',
     ('eeuwig_afgekocht', None, None), None),   # canon € 0
    ({}, 'U betaalt € 1.250 per jaar aan canon.',
     ('erfpacht_onduidelijk', 1250, None), None),   # canon na bedrag
    ({}, 'Erfpachtcanon € 210,- per kwartaal.',
     ('erfpacht_onduidelijk', 840, None), None),   # per kwartaal
    ({}, 'Canon erfpacht € 300 per halfjaar.',
     ('erfpacht_onduidelijk', 600, None), None),   # halfjaar
    ({}, 'Het appartement staat op erfpacht. De hoogte van de canon is bij de gemeente op te vragen.',
     ('erfpacht_onduidelijk', None, None), None),   # alleen canon onbekend
    ({}, 'Erfpacht: canon ca. € 450 per jaar.',
     ('erfpacht_onduidelijk', 450, None), None),   # 'ca.' afkorting
    ({}, 'Erfpacht canon 431,- per jaar.',
     ('erfpacht_onduidelijk', 431, None), None),   # bedrag zonder valuta
    ({}, 'De jaarlijks te betalen erfpachtcanon bedraagt € 512.',
     ('erfpacht_onduidelijk', 512, None), None),   # jaarlijks voor
    ({}, 'Erfpacht. Canon: € 875 per jaar, jaarlijks geïndexeerd.',
     ('erfpacht_onduidelijk', 875, None), None),   # erfpacht geindexeerd
    (_E_VOL, 'Canon € 300 per jaar voor de erfpacht van de berging.',
     ('eigen', None, None), None),   # volle eigendom kenmerk + erfpacht tekst
    (dict(_E_ERF, Lasten='Canon € 412 per jaar, parkeerplaats € 98 per jaar'), '',
     ('erfpacht_onduidelijk', 510, None), [412, 98]),   # lasten twee bedragen
    ({}, 'Erfpachtcanon bedraagt 760 euro per jaar.',
     ('erfpacht_onduidelijk', 760, None), None),   # euro tekst getal achter
    ({}, 'Erfpacht: nee. Servicekosten € 150 per maand.',
     ('eigen', None, None), None),   # erfpacht: nee
    ({}, 'Servicekosten € 120 per maand (zonder erfpacht). Canon € 350 per jaar.',
     ('erfpacht_onduidelijk', 350, None), None),   # servicekosten zonder erfpacht + canon
    (dict(_E_ERF, Lasten='Eeuwigdurend afgekocht'), '',
     ('eeuwig_afgekocht', None, None), None),   # hoofdletters eeuwigdurend afgekocht in lasten
    ({}, 'Erfpachtcanon € 1.234 per maand.',
     ('erfpacht_onduidelijk', None, None), None),   # canon 1.234 pm maand groot
    (dict(_E_ERF, Lasten='€ 52,50 per maand'), '',
     ('erfpacht_onduidelijk', 624, None), None),   # canon in kenmerk lasten pm
    ({}, 'Canon € 640 per jaar tot 2031, daarna herziening.',
     ('erfpacht_onduidelijk', 640, None), None),   # canon herzien ultimo
    ({}, 'Gemeentelijke erfpacht. Afgekocht tot 15 april 2056.',
     ('afgekocht_tot', None, 2056), None),   # erfpacht met afgekocht volgende zin
    ({}, 'Erfpacht: algemene bepalingen 1986, canon € 1.010 per jaar (tijdvak loopt tot 2042).',
     ('erfpacht_onduidelijk', 1010, None), None),   # canon tijdvak
    (_E_ERF, 'Erfpacht: met ingang van 1 januari 2024 bedraagt de canon € 712 per jaar.',
     ('erfpacht_onduidelijk', 712, None), None),   # met ingang van (verleden)
    ({}, 'Ingaande 1 juli 2023 is de erfpachtcanon € 640,- per jaar.',
     ('erfpacht_onduidelijk', 640, None), None),   # ingaande 2023
    ({}, 'Erfpachtcanon (prijspeil 2024) € 500 per jaar.',
     ('erfpacht_onduidelijk', 500, None), None),   # prijspeil
    ({}, 'VvE-bijdrage € 150 per maand (incl. opstalverzekering), erfpachtcanon € 400 per jaar.',
     ('erfpacht_onduidelijk', 400, None), None),   # vve incl opstal + canon
    ({}, 'De erfpachtcanon van € 400 per jaar is niet inbegrepen in de VvE-bijdrage.',
     ('erfpacht_onduidelijk', 400, None), None),   # niet inbegrepen
    ({}, 'Erfpacht\nCanon:\n€ 640 per jaar',
     ('erfpacht_onduidelijk', 640, None), None),   # lijst met newline
    ({}, '- Erfpachtcanon: € 640,- per jaar\n- Servicekosten: € 120,- per maand',
     ('erfpacht_onduidelijk', 640, None), None),   # kenmerkachtige regel
    ({}, 'Erfpacht: canon € 600 per jaar, na herziening in 2029 naar verwachting hoger.',
     ('erfpacht_onduidelijk', 600, None), None),   # na herziening
    ({}, 'Na de herziening van 2021 is de canon € 830 per jaar.',
     ('erfpacht_onduidelijk', 830, None), None),   # canon geindexeerd sinds
    ({}, 'Erfpacht was tot 2019 afgekocht, daarna canon € 700 per jaar.',
     ('afgekocht_tot', 700, 2019), None),   # daarna in zin ervoor
    ({}, 'Erfpacht, canon gebaseerd op de grondwaarde: € 950 per jaar.',
     ('erfpacht_onduidelijk', 950, None), None),   # woz-prijs woord
    ({}, 'Erfpacht (exclusief belasting) canon € 400 per jaar.',
     ('erfpacht_onduidelijk', 400, None), None),   # belasting
    ({}, 'Erfpacht canon 55 euro per maand.',
     ('erfpacht_onduidelijk', 660, None), None),   # euro na getal pm
    ({}, 'De erfpacht is niet eeuwigdurend afgekocht; canon € 420 per jaar.',
     ('erfpacht_onduidelijk', 420, None), None),   # toekomstige afgekocht tekst
    (_E_ERF, 'Canon afgekocht t/m 2058.',
     ('afgekocht_tot', None, 2058), None),   # eind via t/m
    (_E_ERF, 'Canon vooruitbetaald tot en met 31 december 2047.',
     ('afgekocht_tot', None, 2047), None),   # vooruitbetaald
    ({}, 'Bijdrage erfpacht € 35 per maand.',
     ('erfpacht_onduidelijk', 420, None), None),   # Bijdrage erfpacht
    ({}, 'Servicekosten € 175 per maand; daarin zit niet de erfpachtcanon van € 300 per jaar.',
     ('erfpacht_onduidelijk', 300, None), None),   # servicekosten zin erfpachtcanon zonder vve-incl
    ({}, 'De erfpacht van het naastgelegen pand is afgekocht. Deze woning heeft een canon van € 500 per jaar.',
     ('erfpacht_onduidelijk', 500, None), None),   # afgekocht alleen via buurpand
    (dict(_E_ERF, Lasten='Canon 45,- per maand'), '',
     ('erfpacht_onduidelijk', 540, None), None),   # Lasten met maand zonder valuta
    ({}, 'Erfpacht: canon op basis van de grondprijs € 950 per jaar.',
     ('erfpacht_onduidelijk', 950, None), None),   # grondprijs
    ({}, 'Canon per 1-1-2025 herzien: met ingang van 2025 bedraagt de erfpachtcanon € 690 per jaar.',
     ('erfpacht_onduidelijk', 690, None), None),   # met ingang van dit jaar
]


def test_erfpacht_herkenning() -> bool:
    print(f"test: erfpacht herkennen ({len(ERFPACHT_HERKENNING)} gevallen: kenmerken, canonvormen, afkoop, ontkenning, buren)")
    ok = True
    fout = []
    for ch, zin, v in ERFPACHT_HERKENNING:
        i = fb.erfpacht(ch, zin, VANDAAG)
        if (i["status"], i["canon_jaar"], i["eind"]) != v:
            fout.append((ch, zin, i))
    ok &= check(f"{len(ERFPACHT_HERKENNING) - len(fout)}/{len(ERFPACHT_HERKENNING)} gevallen goed",
                len(ERFPACHT_HERKENNING) >= 50 and not fout, str(fout[:3]))
    fout = []
    for ch, zin, v, delen in ERFPACHT_REVIEW:
        i = fb.erfpacht(ch, zin, VANDAAG)
        if (i["status"], i["canon_jaar"], i["eind"]) != v or i["canon_delen"] != delen:
            fout.append((ch, zin, i))
    ok &= check(f"review: {len(ERFPACHT_REVIEW) - len(fout)}/{len(ERFPACHT_REVIEW)} gevallen goed",
                len(ERFPACHT_REVIEW) == 62 and not fout, str(fout[:3]))
    ok &= check("'vanaf' of 'met ingang van' hangt af van vandaag",
                fb.erfpacht({}, "Met ingang van 2027 bedraagt de erfpachtcanon € 690 per jaar.", "2026-11-06")["canon_jaar"] is None
                and fb.erfpacht({}, "Met ingang van 2027 bedraagt de erfpachtcanon € 690 per jaar.", "2027-02-01")["canon_jaar"] == 690)
    ok &= check("hetzelfde bedrag twee keer telt één keer",
                fb.erfpacht({}, "Erfpacht, canon € 600 per jaar. De canon van € 600 per jaar wordt geïndexeerd.", VANDAAG)
                ["canon_jaar"] == 600)
    ok &= check("twee verschillende bedragen zonder genoemd ding: twijfel, geen canon",
                fb.erfpacht({}, "Erfpacht, canon € 600 per jaar. De canon bedraagt straks € 750 per jaar.", VANDAAG)
                ["canon_jaar"] is None)

    # Door het hele model: een canon in de servicekosten telt niet dubbel, een gelezen canon staat in het item.
    fx = _fixture()
    profiel = fx["meta"]["profiel"]
    cfg = fb.laad_config(dict(profiel, beoordeling={"max_woonlasten_netto": GRENS_FICTIEF}))
    w = next(x for x in fx["woningen"] if x["fixture"]["id"] == "w02")
    d, details, routes, twijfel = invoer(w, fx)
    ch = {k: v for k, v in (d.get("characteristics") or {}).items() if k not in ("Eigendomssituatie", "Lasten")}

    def met(tekst: str) -> dict:
        dd = dict(d, characteristics=ch, description=tekst)
        return fb.beoordeel(dd, dd, routes, twijfel, profiel, cfg, _verrijking("w02"), vandaag=VANDAAG)

    def erf_item(b: dict) -> dict:
        return next((i for k in ("let_op", "pluspunten", "onbekend", "info") for i in b.get(k) or []
                     if i.get("onderdeel") == "erfpacht"), {})
    b = met("Erfpacht; de canon van € 300 per jaar zit in de servicekosten.")
    ok &= check("canon in de servicekosten: geen canon in de woonlasten",
                not b["financiering"]["opbouw"].get("canon_maand"), str(b["financiering"]["opbouw"].get("canon_maand")))
    b = met("Erfpacht gemeente Den Haag, jaarlijkse canon € 840,-.")
    item = erf_item(b)
    ok &= check("canon zonder verdere voorwaarden: € 70 per maand, bedrag in het item",
                round(b["financiering"]["opbouw"].get("canon_maand") or 0) == 70 and "€ 840" in str(item.get("waarde")),
                str(item))
    b = met("Erfpacht canon appartement € 300 per jaar en canon parkeerplaats € 150 per jaar.")
    item = erf_item(b)
    ok &= check("twee canons: opgeteld in de woonlasten, de optelling in de uitleg",
                abs((b["financiering"]["opbouw"].get("canon_maand") or 0) - 37.5) < 1 and "€ 450" in str(item.get("waarde"))
                and "€ 300 + € 150" in str(item.get("uitleg")), str(item))
    b = met("Erfpacht was tot 2019 afgekocht, daarna canon € 700 per jaar.")
    item = erf_item(b)
    ok &= check("afkoop voorbij, canon van nu: in de woonlasten en in het item",
                round(b["financiering"]["opbouw"].get("canon_maand") or 0) == 58 and "€ 700" in str(item.get("waarde"))
                and item.get("punten") == -0.5, str(item))
    b = met("De erfpachtcanon is afgekocht.")
    item = erf_item(b)
    ok &= check("afgekocht zonder einddatum: benoemd, met een vraag", "einddatum onbekend" in str(item.get("waarde"))
                and item.get("vraag"), str(item))
    b = met("Lichte woonkamer met open keuken.")
    item = erf_item(b)
    ok &= check("niets vermeld: onbekend, geen minpunt", item.get("punten") == 0, str(item))
    return ok


def test_sortering() -> bool:
    print("test: sortering (geen vraagprijs, poort, twijfel, -score)")
    ok = True
    rijen = [
        {"id": "a", "beoordeling": {"poort": "KRAP", "twijfel": [], "score": 9.0}},
        {"id": "b", "beoordeling": {"poort": "PAST", "twijfel": ["Twijfelbuurt X (jouw lijst)."], "score": 9.5}},
        {"id": "c", "beoordeling": {"poort": "PAST", "twijfel": [], "score": 6.0}},
        {"id": "d", "beoordeling": {"poort": "PRIJS ONBEKEND", "twijfel": [], "score": 9.9}},
        {"id": "e", "beoordeling": {"poort": "PAST NIET", "twijfel": [], "score": 8.0}},
        {"id": "f", "beoordeling": {"poort": "PAST", "twijfel": [], "score": 7.0}},
    ]
    volg = [r["id"] for r in fb.sorteer(rijen)]
    ok &= check("twijfel met hogere score staat onder een zonder twijfel", volg == ["f", "c", "b", "a", "e", "d"], str(volg))
    ok &= check("POORT_RANG", fb.POORT_RANG == {"PAST": 0, "KRAP": 1, "PAST NIET": 2, "PRIJS ONBEKEND": 3})
    kaal = [r["beoordeling"] for r in rijen]
    ok &= check("werkt ook op de beoordeling zelf", [fb.sorteer_sleutel(b) for b in kaal] == [fb.sorteer_sleutel(r) for r in rijen])
    # Eindreview: zonder vraagprijs altijd achteraan, ook als een harde eis (veiling) hem op PAST NIET zet.
    zonder = {"koopsom": None, "netto": None}
    met = {"koopsom": 250000, "netto": 1300}
    rijen2 = [
        {"id": "veiling", "beoordeling": {"poort": "PAST NIET", "twijfel": [], "score": 5.0, "financiering": zonder}},
        {"id": "gewoon", "beoordeling": {"poort": "PAST NIET", "twijfel": [], "score": 3.5, "financiering": met}},
        {"id": "onbekend", "beoordeling": {"poort": "PRIJS ONBEKEND", "twijfel": [], "score": 9.9, "financiering": zonder}},
        {"id": "past", "beoordeling": {"poort": "PAST", "twijfel": ["Twijfelbuurt X (jouw lijst)."], "score": 1.0,
                                       "financiering": met}},
        # Rapportrij (funda_rapport.bouw_rij): prijs_onbekend gaat voor.
        {"id": "rij", "prijs_onbekend": True, "beoordeling": {"poort": "PAST NIET", "twijfel": [], "score": 9.0}},
    ]
    volg2 = [r["id"] for r in fb.sorteer(rijen2)]
    ok &= check("zonder vraagprijs achteraan, ook op PAST NIET door een harde eis",
                volg2 == ["past", "gewoon", "rij", "veiling", "onbekend"], str(volg2))
    return ok


VERBODEN = ("herkomst", "nationaliteit", "migratie", "migrant", "allochto", "autochto", "etnisch", "bevolking",
            "p_nw_mig", "p_west", "uitkering", "opleiding", "families_with_children", "inhabitants", "inkomen_",
            "huishoud", "leeftijdsopbouw")


def _alle_teksten(x) -> list[str]:
    if isinstance(x, dict):
        return [t for k, v in x.items() for t in [str(k)] + _alle_teksten(v)]
    if isinstance(x, list):
        return [t for v in x for t in _alle_teksten(v)]
    return [x] if isinstance(x, str) else []


def test_contract() -> bool:
    print("test: datacontract (\"Uitvoer\" in de docstring van funda_beoordeling.py)")
    ok = True
    rijen = beoordeel_fixture()
    sleutels = {"poort", "poort_redenen", "status_kort", "twijfel", "score", "onderdelen", "uitleg_regel", "let_op",
                "pluspunten", "onbekend", "info", "kansen", "zelf_nagaan", "financiering", "verrijking"}
    item_velden = {"onderdeel", "groep", "oordeel", "label", "waarde", "bron", "punten", "kort", "vraag", "uitleg"}
    fin_velden = {"max_hypotheek", "marge_lenen", "kosten_koper", "kk_soort", "tekort", "netto", "bruto", "grens", "grens_soort",
                  "opbouw", "rente", "rente_datum", "rentevast_jaren", "scenarios", "planning", "scenario_tekst"}
    opbouw_velden = {"bruto_hyp", "belastingvoordeel", "vve", "vve_bron", "vve_geschat", "energie", "stook_in_vve", "overig", "canon_maand"}
    fouten = []
    for r in rijen:
        b, wid = r["beoordeling"], r["id"]
        if set(b) != sleutels:
            fouten.append((wid, "sleutels", set(b) ^ sleutels))
        if not fin_velden <= set(b["financiering"]):
            fouten.append((wid, "financiering", fin_velden - set(b["financiering"])))
        if b["financiering"]["opbouw"] is not None and not opbouw_velden <= set(b["financiering"]["opbouw"]):
            fouten.append((wid, "opbouw"))
        if b["poort"] not in fb.POORT_RANG or not (0 <= b["score"] <= 10) or round(b["score"], 1) != b["score"]:
            fouten.append((wid, "poort/score"))
        if len(b["uitleg_regel"]) > 96:
            fouten.append((wid, "uitleg_regel te lang", len(b["uitleg_regel"])))
        if len(b["zelf_nagaan"]) > 6:
            fouten.append((wid, "zelf_nagaan"))
        for naam, o in b["onderdelen"].items():
            if o["kort"].strip().lower() in (naam, naam.replace("_", " ")):
                fouten.append((wid, "onderdeel kort", naam))
        for groep, verwacht in (("let_op", "let_op"), ("pluspunten", "plus"), ("onbekend", "onbekend"), ("info", "info"), ("kansen", "kans")):
            for i in b[groep]:
                if set(i) != item_velden:
                    fouten.append((wid, "item velden", i))
                if i["groep"] != verwacht or fb.OORDEEL_GROEP[i["oordeel"]] != i["groep"]:
                    fouten.append((wid, "groep", i["label"]))
                if len(i["label"]) > 24 or len(i["waarde"]) > 32:
                    fouten.append((wid, "lengte", i["label"], i["waarde"]))
                if not i["kort"] or i["kort"].strip().lower() in (i["onderdeel"], i["onderdeel"].replace("_", " ")):
                    fouten.append((wid, "kort = onderdeel", i))
                if groep in ("onbekend", "kansen", "info") and i["onderdeel"] in ("info", "kans", "financiering") and i["punten"] != 0:
                    fouten.append((wid, "punten bij info/kans", i["label"]))
        teksten = _alle_teksten(b)
        if any("\u2014" in t or "\u2013" in t for t in teksten):
            fouten.append((wid, "em dash of gedachtestreepje"))
        if any(v in t.lower() for t in teksten for v in VERBODEN):
            fouten.append((wid, "bevolkingskenmerk", [t for t in teksten if any(v in t.lower() for v in VERBODEN)][:2]))
        if b["poort"] == "PRIJS ONBEKEND" and "€ 0" in json.dumps(b, ensure_ascii=False):
            fouten.append((wid, "€ 0"))
    ok &= check(f"{len(rijen)} beoordelingen volgen het contract", not fouten, str(fouten[:4]))
    ok &= check("prijs onbekend staat achteraan", rijen[-1]["beoordeling"]["poort"] == "PRIJS ONBEKEND")
    tw = [r for r in rijen if r["beoordeling"]["twijfel"]]
    ok &= check("twijfel zichtbaar als zin, zonder 'Onderaan gezet.'",
                tw and all(z.endswith(".") and "Onderaan gezet" not in z for r in tw for z in r["beoordeling"]["twijfel"]),
                str([r["beoordeling"]["twijfel"] for r in tw]))
    ok &= check("Leefbaarometer zwak buiten je lijst wordt twijfel",
                any(z.startswith("Leefbaarometer zwak (2024)") for r in rijen if r["id"] == "w11" for z in r["beoordeling"]["twijfel"]))
    return ok


def test_geen_bevolkingskenmerken() -> bool:
    print("test: geen bevolkingskenmerken in de uitvoer, ook niet als de bron ze levert")
    ok = True
    d = _minimaal(price=240000, living_area=70)
    d["_enrichment"] = {"market": {"avg_asking_price_per_m2": 4000,
                                   "insights": {"inhabitants": 9870, "families_with_children_pct": 21.4}}}
    verrijking = {"buurt": {"status": "ok", "data": {"kscore": 7, "onv": 0.1, "herkomst_pct": 33.3, "p_nw_mig_a": 12,
                                                     "nationaliteit": "x", "inkomen_gem": 31000, "opleiding_laag": 20}},
                  "bag": {"status": "ok", "data": {"bouwjaar": 1930, "aantal_vbo_pand": 6, "bevolking": 1}}}
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    b = fb.beoordeel(d, None, [], [], profiel, fb.laad_config(profiel), verrijking, vandaag=VANDAAG)
    tekst = json.dumps(b, ensure_ascii=False).lower()
    gevonden = [v for v in VERBODEN + ("33,3", "33.3", "31.000", "9870", "21,4") if v in tekst]
    ok &= check("geen herkomst, inkomen of samenstelling van de buurt", not gevonden, str(gevonden))
    ok &= check("verrijking in de uitvoer alleen als status", all(isinstance(v, str) for v in b["verrijking"].values()), str(b["verrijking"]))
    return ok


def test_verrijking_vormen() -> bool:
    print("test: verrijking als status-dict of als kale data, en fail-soft")
    ok = True
    fx = _fixture()
    w = next(x for x in fx["woningen"] if x["fixture"]["id"] == "w03")
    d, det, routes, tw = invoer(w, fx)
    profiel = fx["meta"]["profiel"]
    cfg = fb.laad_config(dict(profiel, beoordeling={"max_woonlasten_netto": GRENS_FICTIEF}))
    a = fb.beoordeel(d, det, routes, tw, profiel, cfg, _verrijking("w03"), vandaag=VANDAAG)
    b = fb.beoordeel(d, det, routes, tw, profiel, cfg, VERRIJKING_FICTIEF["w03"], vandaag=VANDAAG)
    ok &= check("kale data (zonder status) = status-dict", a == b)
    zonder = fb.beoordeel(d, det, routes, tw, profiel, cfg, None, vandaag=VANDAAG)
    ok &= check("zonder verrijking: alles 'uit', geen onbekend-regels voor bronnen",
                set(zonder["verrijking"].values()) == {"uit"} and not any(i["onderdeel"] in ("geluid", "fundering") for i in zonder["onbekend"]))
    budget = {k: {"status": "budget", "data": None} for k in ("bag", "fundering", "geluid", "buurt")}
    bb = fb.beoordeel(d, det, routes, tw, profiel, cfg, budget, vandaag=VANDAAG)
    ok &= check("budget op: onbekend, telt niet mee, woning blijft", bb["verrijking"]["geluid"] == "budget"
                and any(i["onderdeel"] == "geluid" for i in bb["onbekend"]) and bb["poort"] == zonder["poort"])
    raar = {"bag": "iets onverwachts", "geluid": {"status": "ok", "data": None}, "buurt": {"status": "ok", "data": {"kscore": 42}}}
    br = fb.beoordeel(d, det, routes, tw, profiel, cfg, raar, vandaag=VANDAAG)
    ok &= check("onverwachte vormen laten beoordeel() niet vallen", br["verrijking"]["bag"] == "onbekend" and isinstance(br["score"], float))
    trein = {"geluid": {"status": "ok", "data": {"lden_weg": -9999, "lnight_weg": -9999, "lden_trein": None, "lnight_trein": None}}}
    bt = fb.beoordeel(d, det, routes, tw, profiel, cfg, trein, vandaag=VANDAAG)
    ok &= check("GRAY_INDEX -9999 = onder de kaartgrens, rustig",
                any(i["label"] == "Geluid aan de gevel" and "rustig" in i["waarde"] for i in bt["pluspunten"]))
    return ok


def test_rommelige_invoer() -> bool:
    print("test: rommelige invoer laat beoordeel() niet vallen")
    ok = True
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": "onbekend", "werk_postcodes": [["0000XX", "werk"]]}
    gevallen = {
        "alles None": ({"price": None, "living_area": None, "characteristics": None, "description": None}, None, None, None, None),
        "tekst als getal": ({"price": 250000, "living_area": "70 m²", "construction_year": "1932", "energy_label": "c+",
                             "characteristics": {"Gelegen op": "Begane grond", "Inhoud": "veel"}}, None, [], ["", None], None),
        "vreemde verrijking": ({"price": 250000, "living_area": 70},
                               {"characteristics": {"Balkon/dakterras": "Dakterras aanwezig"}, "description": "Dakterras op het zuiden."},
                               [{"label": "werk", "km": None}, {"label": "werk", "km": 3.0}], None,
                               {"bag": {"status": "ok", "data": {"bouwjaar": "1930", "aantal_vbo_pand": "4"}},
                                "fundering": {"status": "ok", "data": {"verschilzetting": "onbekende klasse"}},
                                "geluid": {"status": "ok", "data": {"lden_weg": "luid"}}, "buurt": ["geen dict"]}),
        "track en enrichment raar": ({"price": 250000, "living_area": 70, "_track": {"gedaald": True, "drop_bedrag": None, "dagen": "veel"},
                                      "_enrichment": {"price_history": {"_error": "x"}, "market": None, "broker": "x"}},
                                     None, None, None, None),
    }
    for naam, (d, det, routes, tw, verr) in gevallen.items():
        try:
            b = fb.beoordeel(d, det, routes, tw, profiel, fb.laad_config(profiel), verr, vandaag=VANDAAG)
            ok &= check(naam, b["poort"] in fb.POORT_RANG and 0 <= b["score"] <= 10, f"{b['poort']} {b['score']}")
        except Exception as exc:  # noqa: BLE001
            ok &= check(naam, False, f"{type(exc).__name__}: {exc}")
    ok &= check("laad_config zonder invoer", fb.laad_config(None)["financien"] is None and fb.laad_config("x")["score_basis"] == 5)
    return ok


def test_fixture_verwachting() -> bool:
    print("test: fixture tegen testdata/beoordeling_verwacht.json")
    ok = True
    if not VERWACHT.exists():
        return check("golden file aanwezig", False, "draai python test_funda_beoordeling.py --schrijf-verwacht")
    verwacht = json.loads(VERWACHT.read_text(encoding="utf-8"))
    kreeg = json.loads(json.dumps(beoordeel_fixture(), ensure_ascii=False))
    ok &= check("zelfde volgorde", [r["id"] for r in kreeg] == [r["id"] for r in verwacht["rijen"]],
                f"{[r['id'] for r in kreeg]}")
    v = {r["id"]: r["beoordeling"] for r in verwacht["rijen"]}
    verschil = []
    for r in kreeg:
        oud = v.get(r["id"])
        if oud != r["beoordeling"]:
            sleutels = [k for k in r["beoordeling"] if (oud or {}).get(k) != r["beoordeling"][k]]
            verschil.append((r["id"], sleutels))
    ok &= check("elke beoordeling gelijk aan de golden file", not verschil, str(verschil[:3]))
    poorten = {r["id"]: r["beoordeling"]["poort"] for r in kreeg}
    ok &= check("poort per woning (model v3)", poorten == {
        "w13": "PAST", "w01": "PAST", "w07": "PAST", "w12": "KRAP", "w06": "KRAP", "w10": "KRAP", "w11": "KRAP",
        "w03": "KRAP", "w02": "PAST NIET", "w05": "PAST NIET", "w08": "PAST NIET", "w09": "PAST NIET", "w04": "PRIJS ONBEKEND"},
        str(poorten))
    b = {r["id"]: r["beoordeling"] for r in kreeg}
    ok &= check("'niet afgekocht' geeft geen pluspunt (w05)", not any(i["onderdeel"] == "erfpacht" for i in b["w05"]["pluspunten"])
                and b["w05"]["onderdelen"]["erfpacht"]["punten"] < 0)
    ok &= check("'De VvE (48 appartementen)' geeft geen € 48 (w06)", "€ 48" not in json.dumps(b["w06"], ensure_ascii=False)
                and b["w06"]["financiering"]["opbouw"]["vve"] == 190)
    ok &= check("w13: Past · € 196 onder je grens", b["w13"]["status_kort"] == "Past · € 196 onder je grens", b["w13"]["status_kort"])
    return ok


def test_log_kenmerk_labels() -> bool:
    print("test: log_kenmerk_labels (alleen namen en aantallen)")
    ok = True
    fx = _fixture()
    tel = fb.log_kenmerk_labels([w["listing"] for w in fx["woningen"]] + [None, {"characteristics": None}])
    ok &= check("telt labels over de woningen", tel.get("Bouwjaar") == 13 and tel.get("Bijdrage VvE", 0) >= 1, str(list(tel.items())[:4]))
    waarden = {str(v) for w in fx["woningen"] for v in (w["listing"].get("characteristics") or {}).values()}
    ok &= check("geen waarden in de uitvoer", all(isinstance(k, str) and isinstance(n, int) for k, n in tel.items())
                and not (set(tel) & waarden - {"Ja", "Nee"}))
    ok &= check("leeg is leeg", fb.log_kenmerk_labels([]) == {} and fb.log_kenmerk_labels(None) == {})
    return ok


def test_log_kenmerk_waarden() -> bool:
    print("test: log_kenmerk_waarden (vaste lijst, genormaliseerd, hooguit 12, vanaf 5 woningen, hooguit 3 of 2 woorden)")
    ok = True
    fx = _fixture()
    details = [w["listing"] for w in fx["woningen"]]
    tel = fb.log_kenmerk_waarden(details + [None, {"characteristics": None}, {"characteristics": {"Isolatie": None, "Ligging": ["x"]}}])
    ok &= check("alleen kenmerken uit de vaste lijst", tel and set(tel) <= set(fb.LOG_WAARDEN_KENMERKEN), str(list(tel)))
    in_fixture = {k for d in details for k in (d.get("characteristics") or {})}
    ok &= check("de labelnamen van de lijst komen in de fixture voor",
                {"Isolatie", "Verwarming", "Ligging", "Aantal woonlagen", "Gelegen op", "Voorzieningen", "Balkon/dakterras"} <= in_fixture,
                str(set(fb.LOG_WAARDEN_KENMERKEN) - in_fixture))
    ok &= check("getallen zijn een #", "#e woonlaag" in tel["Gelegen op"]["waarden"] and "# woonlaag" in tel["Aantal woonlagen"]["waarden"],
                str(tel.get("Gelegen op")))
    ok &= check("samengestelde waarde gesplitst op komma", "mechanische ventilatie" in tel["Voorzieningen"]["waarden"]
                and not any("," in w for k in tel.values() for w in k["waarden"]))
    alles = [w for k in tel.values() for w in k["waarden"]]
    ok &= check("geen cijfer, geen €, kleine letters, hooguit 40 tekens",
                all(not re.search(r"\d|€", w) and w == w.lower() and len(w) <= 40 for w in alles), str(alles[:5]))
    ok &= check("aantallen zijn gehele getallen vanaf 5", all(isinstance(n, int) and n >= fb.LOG_WAARDE_MIN_AANTAL == 5
                                                               for k in tel.values() for n in k["waarden"].values()))
    ok &= check("hooguit drie woorden per waarde", fb.LOG_WAARDE_MAX_WOORDEN == 3 and all(len(w.split()) <= 3 for w in alles))
    ok &= check("Voorzieningen en Ligging hooguit twee woorden",
                fb.LOG_WAARDE_MAX_WOORDEN_KORT == 2 and fb.LOG_WAARDEN_KORT == ("Voorzieningen", "Ligging")
                and all(len(w.split()) <= 2 for k in fb.LOG_WAARDEN_KORT for w in tel.get(k, {"waarden": {}})["waarden"]))
    # Gemaakte gevallen: splitsen op 'en', vrije tekst, bedragen, de grens van 12.
    ch = [{"characteristics": {"Isolatie": "Dakisolatie, dubbel glas en HR++ glas", "Bijdrage VvE": "€ 95 per maand",
                               "Ligging": "Aan rustige weg en in woonwijk", "Soort dak": "Plat dak bedekt met bitumineuze dakbedekking"}}] * 5
    ch.append({"characteristics": {"Ligging": "Lindelaan 11, 1234 AB, € 250.000 k.k.", "Soort dak": "Zadeldak"}})
    t = fb.log_kenmerk_waarden(ch)
    ok &= check("splitst op komma en 'en'", t["Isolatie"] == {"waarden": {"dakisolatie": 5, "dubbel glas": 5, "hr++ glas": 5}, "meer": 0}, str(t["Isolatie"]))
    ok &= check("kenmerk buiten de lijst komt er niet in", "Bijdrage VvE" not in t and "€" not in json.dumps(t, ensure_ascii=False))
    ok &= check("een waarde bij één woning (mogelijk vrije tekst) alleen als aantal",
                t["Ligging"] == {"waarden": {"in woonwijk": 5}, "meer": 4}
                and "lindelaan" not in json.dumps(t), str(t["Ligging"]))
    ok &= check("een waarde van meer dan drie woorden alleen als aantal, ook bij vijf woningen",
                t["Soort dak"] == {"waarden": {}, "meer": 2}, str(t["Soort dak"]))
    # Vrije tekst die bij meerdere woningen gelijk is (hetzelfde complex): een straat of een bedrijfsnaam.
    vrij = ([{"characteristics": {"Ligging": "Aan de Lindelaan in het centrum", "Isolatie": "Dubbel glas"}}] * 6
            + [{"characteristics": {"Ligging": "Aan de Lindelaan", "Balkon/dakterras": "Dakterras aanwezig aan Lindelaan 12"}}] * 4)
    t = fb.log_kenmerk_waarden(vrij)
    ok &= check("gedeelde vrije tekst komt niet in de log: te lang, of bij minder dan vijf woningen",
                "lindelaan" not in json.dumps(t) and t["Ligging"] == {"waarden": {}, "meer": 2}
                and t["Balkon/dakterras"] == {"waarden": {}, "meer": 1} and t["Isolatie"]["waarden"] == {"dubbel glas": 6}, str(t))
    # Drie woorden zijn genoeg voor een straat of een bedrijf: bij Voorzieningen en Ligging hooguit twee.
    naam = [{"characteristics": {"Ligging": "Aan de Lindelaan van Voorbeeld, in centrum", "Voorzieningen": "Lift en Jansen Voorbeeld Beheer",
                                 "Isolatie": "Volledig geisoleerd glas"}}] * 5
    t = fb.log_kenmerk_waarden(naam)
    ok &= check("drie woorden bij Voorzieningen of Ligging alleen als aantal, ook bij vijf woningen; elders mag het",
                t["Voorzieningen"] == {"waarden": {"lift": 5}, "meer": 1} and t["Ligging"] == {"waarden": {"in centrum": 5}, "meer": 1}
                and t["Isolatie"]["waarden"] == {"volledig geisoleerd glas": 5}, str(t))
    vier = fb.log_kenmerk_waarden([{"characteristics": {"Isolatie": "Dubbel glas"}}] * 4)
    ok &= check("vier woningen is te weinig", vier["Isolatie"] == {"waarden": {}, "meer": 1}, str(vier))
    veel = [{"characteristics": {"Voorzieningen": ", ".join(f"voorziening {chr(97 + i)}" for i in range(15))}}] * 5
    t = fb.log_kenmerk_waarden(veel)["Voorzieningen"]
    ok &= check("hooguit 12 waarden, de rest als aantal", len(t["waarden"]) == fb.LOG_WAARDEN_MAX == 12 and t["meer"] == 3, str(t))
    ok &= check("leeg is leeg", fb.log_kenmerk_waarden([]) == {} and fb.log_kenmerk_waarden(None) == {})
    return ok


def test_kansen_en_info() -> bool:
    print("test: kansen en informatieve punten tellen niet mee")
    ok = True
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    d = _minimaal(price=240000, living_area=70)
    basis = fb.beoordeel(d, None, [], [], profiel, fb.laad_config(profiel), vandaag=VANDAAG)
    d2 = dict(d, _track={"gedaald": True, "drop_bedrag": 15000, "eerdere_prijs": 255000, "dagen": 120}, open_house=True)
    kans = fb.beoordeel(d2, None, [], [], profiel, fb.laad_config(profiel), vandaag=VANDAAG)
    ok &= check("prijsdaling en lang te koop als kans, 0 punten", {i["label"] for i in kans["kansen"]} == {"Prijs verlaagd", "Lang te koop"}
                and kans["score"] == basis["score"])
    cfg = fb.laad_config(dict(profiel, beoordeling={"lang_op_funda_dagen": 150}))
    ok &= check("lang_op_funda_dagen uit de config", {i["label"] for i in fb.beoordeel(d2, None, [], [], profiel, cfg, vandaag=VANDAAG)["kansen"]} == {"Prijs verlaagd"})
    ok &= check("lang_op_funda_dagen op het hoogste niveau (bestaande sleutel)", fb.laad_config({"lang_op_funda_dagen": 30})["lang_op_funda_dagen"] == 30)
    ok &= check("open huis is info", any(i["label"] == "Open huis" for i in kans["info"]))
    return ok


OMGEVING_OK = {
    "kerncijfers": {"status": "ok", "data": {"woz": 523, "koop_pct": 27, "huur_pct": 72, "corporatie_pct": 8,
                                             "meergezins_pct": 87, "stadsverwarming_pct": 10, "aardgasvrij_pct": 11,
                                             "supermarkt_km": 0.6, "treinstation_km": 1.3, "huisarts_km": 1, "jaar": 2024}},
    "veiligheid": {"status": "ok", "data": {"jaar": 2025, "misdrijven_per_1000": 498.2, "gem_misdrijven_per_1000": 146.5,
                                            "woninginbraak_per_1000": 1.0, "gem_woninginbraak_per_1000": 2.3,
                                            "vernieling_per_1000": 41.3, "gem_vernieling_per_1000": 13.3,
                                            "overlast_per_1000": 232.3, "gem_overlast_per_1000": 83.9}},
    "lucht": {"status": "ok", "data": {"no2": 18.3, "pm25": 8.7, "groen_pct": 16}},
    "klimaat": {"status": "ok", "data": {"wateroverlast": "zeer hoog", "waterdiepte": "meer dan 30 cm",
                                         "overstromingskans": 2, "grondwater": 5}},
    "erfgoed": {"status": "ok", "data": {"gezicht": "'s-Gravenhage - Binnenhof e.o.", "gezicht_sinds": 1971,
                                         "monumenten_dichtbij": 2}},
}


def test_omgeving_items() -> bool:
    print("test: open bronnen van 18 nov 2026 geven items zonder punten")
    ok = True
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    cfg = fb.laad_config(profiel)
    d = _minimaal(price=240000, living_area=70)
    basis = fb.beoordeel(d, None, [], [], profiel, cfg, vandaag=VANDAAG)
    b = fb.beoordeel(d, None, [], [], profiel, cfg, OMGEVING_OK, vandaag=VANDAAG)
    items = [i for g in ("let_op", "pluspunten", "info", "onbekend") for i in b[g] if i["onderdeel"] == fb.OMGEVING]
    per = {i["label"]: i for i in items}
    ok &= check("score, poort en onderdelen gelijk aan de beoordeling zonder deze bronnen",
                b["score"] == basis["score"] and b["poort"] == basis["poort"] and b["onderdelen"] == basis["onderdelen"]
                and b["uitleg_regel"] == basis["uitleg_regel"])
    ok &= check("alle items 0 punten, geen pluspunten en geen 'onbekend'",
                items and all(i["punten"] == 0 for i in items) and {i["groep"] for i in items} <= {"info", "let_op"})
    ok &= check("label hooguit 24 en waarde hooguit 32 tekens, niets afgekapt",
                all(len(i["label"]) <= 24 and len(i["waarde"]) <= 32 and "…" not in i["label"] + i["waarde"] for i in items),
                str([(i["label"], i["waarde"]) for i in items if len(i["label"]) > 24 or len(i["waarde"]) > 32 or "…" in i["label"] + i["waarde"]]))
    ok &= check("elk item heeft een uitleg met het jaar of de bron", all(i["uitleg"] for i in items))
    verwacht = {
        "WOZ buurt gemiddeld": "€ 523.000", "Koop en huur buurt": "27% koop, 72% huur",
        "Voorzieningen": "trein 1,3 km, huisarts 1,0 km", "Verwarming buurt": "11% aardgasvrij, 10% warmtenet",
        "Misdrijven buurt": "498 per 1.000 (gemeente 146)", "Woninginbraak buurt": "1,0 per 1.000 (gemeente 2,3)",
        "Vernieling buurt": "41 per 1.000 (gemeente 13,3)", "Overlast buurt": "232 per 1.000 (gemeente 84)",
        "Stikstofdioxide (NO2)": "18,3 µg/m³, boven WHO-advies", "Fijnstof (PM2,5)": "8,7 µg/m³, boven WHO-advies",
        "Groen binnen 500 m": "16%", "Wateroverlast bij bui": "zeer hoog, meer dan 30 cm",
        "Overstromingskans": "zeer klein", "Grondwateroverlast 2050": "kleine kans",
        "Beschermd gezicht": "'s-Gravenhage - Binnenhof e.o.", "Rijksmonument dichtbij": "2 binnen 25 m",
    }
    ok &= check("labels en waarden", {k: v["waarde"] for k, v in per.items()} == verwacht,
                str({k: v["waarde"] for k, v in per.items()}))
    ok &= check("jaar in de bron of de uitleg: CBS 2024, politie 2025, RIVM 2024 en 2022",
                per["WOZ buurt gemiddeld"]["bron"] == "CBS 2024" and per["Misdrijven buurt"]["bron"] == "politie via CBS, 2025"
                and "2025" in per["Overlast buurt"]["uitleg"] and per["Fijnstof (PM2,5)"]["bron"] == "RIVM 2024"
                and per["Groen binnen 500 m"]["bron"] == "RIVM 2022")
    ok &= check("criminaliteit: per 1.000 woningen, met het gemeentecijfer en de kanttekening over de noemer",
                "per 1.000 woningen" in per["Misdrijven buurt"]["uitleg"] and "gemeente 146" in per["Misdrijven buurt"]["uitleg"]
                and "noemer" in per["Misdrijven buurt"]["uitleg"])
    ok &= check("criminaliteit en overlast altijd informatief (geen let op, geen oordeel over de buurt)",
                all(per[k]["oordeel"] == "neutraal" for k in ("Misdrijven buurt", "Woninginbraak buurt", "Vernieling buurt",
                                                              "Overlast buurt")))
    ok &= check("lucht: WHO-advies en EU-grenswaarden in de uitleg",
                all(t in per["Stikstofdioxide (NO2)"]["uitleg"] for t in ("WHO-advies 10", "EU-grenswaarde 40", "2030 20"))
                and all(t in per["Fijnstof (PM2,5)"]["uitleg"] for t in ("WHO-advies 5", "EU-grenswaarde 25", "2030 10")))
    ok &= check("wateroverlast zeer hoog: let op zonder punten, met een vraag",
                per["Wateroverlast bij bui"]["groep"] == "let_op" and per["Wateroverlast bij bui"]["punten"] == 0
                and per["Wateroverlast bij bui"]["vraag"])
    ok &= check("status per bron in de beoordeling", all(b["verrijking"].get(n) == "ok" for n in OMGEVING_OK))

    def met(bron, **data):
        v = {bron: {"status": "ok", "data": dict(OMGEVING_OK[bron]["data"], **data)}}
        uit = fb.beoordeel(d, None, [], [], profiel, cfg, v, vandaag=VANDAAG)
        return {i["label"]: i for g in ("let_op", "info") for i in uit[g] if i["onderdeel"] == fb.OMGEVING}
    duiding = [met("lucht", no2=x)["Stikstofdioxide (NO2)"] for x in (9.0, 10.0, 15.0, 20.5, 41.0)]
    ok &= check("NO2-duiding: binnen WHO, boven WHO, boven EU-norm 2030, boven EU-grenswaarde",
                [i["waarde"].split(", ")[1] for i in duiding] == ["binnen WHO-advies", "binnen WHO-advies", "boven WHO-advies",
                                                                  "boven EU-norm 2030", "boven EU-grenswaarde"]
                and [i["groep"] for i in duiding] == ["info", "info", "info", "let_op", "let_op"])
    ok &= check("missende waarden geven geen item",
                "Stikstofdioxide (NO2)" not in met("lucht", no2=None) and "Groen binnen 500 m" not in met("lucht", groen_pct=None)
                and "WOZ buurt gemiddeld" not in met("kerncijfers", woz=None)
                and "Overstromingskans" not in met("klimaat", overstromingskans=None)
                and "Beschermd gezicht" not in met("erfgoed", gezicht=None)
                and "Rijksmonument dichtbij" not in met("erfgoed", monumenten_dichtbij=0)
                and "Woninginbraak buurt" not in met("veiligheid", woninginbraak_per_1000=None))
    ok &= check("zonder gemeentecijfer alleen het getal",
                met("veiligheid", gem_misdrijven_per_1000=None)["Misdrijven buurt"]["waarde"] == "498 per 1.000 woningen")
    ok &= check("overstromingskans middelgroot en grote toename grondwater: let op, 0 punten",
                met("klimaat", overstromingskans=4)["Overstromingskans"]["groep"] == "let_op"
                and met("klimaat", grondwater=3)["Grondwateroverlast 2050"]["groep"] == "let_op"
                and met("klimaat", wateroverlast="geen", waterdiepte="0 tot 2 cm")["Wateroverlast bij bui"]["waarde"]
                == "geen hinderlijke waterdiepte")
    onbekend = {n: {"status": "onbekend", "data": None, "reden": "bron gestopt"} for n in OMGEVING_OK}
    bo = fb.beoordeel(d, None, [], [], profiel, cfg, onbekend, vandaag=VANDAAG)
    ok &= check("bron onbekend of budget: geen item en geen extra 'onbekend' in de scoreregel",
                bo["uitleg_regel"] == basis["uitleg_regel"] and len(bo["onbekend"]) == len(basis["onbekend"])
                and bo["verrijking"]["veiligheid"] == "onbekend")
    mon = fb.beoordeel(dict(d, is_monument=True), None, [], [], profiel, cfg, OMGEVING_OK, vandaag=VANDAAG)
    ok &= check("funda zegt al monument: geen tweede item over een rijksmonument dichtbij",
                not any(i["label"] == "Rijksmonument dichtbij" for i in mon["info"]))
    ok &= check("INFO_TONEN noemt de onderdelen die de UI als blok toont", fb.OMGEVING in fb.INFO_TONEN)
    return ok


def test_eerder_zonder_prijs() -> bool:
    print("test: eerder zonder vraagprijs aangeboden (eigen waarneming en prijshistorie)")
    ok = True
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    cfg = fb.laad_config(profiel)

    def item(d):
        b = fb.beoordeel(d, None, [], [], profiel, cfg, vandaag=VANDAAG)
        return next((i for i in b["info"] if i["label"] == "Eerder zonder prijs"), None), b
    basis = fb.beoordeel(_minimaal(price=240000, living_area=70), None, [], [], profiel, cfg, vandaag=VANDAAG)
    it, b = item(_minimaal(price=240000, living_area=70, _zonder_prijs_gezien="2026-10-12"))
    ok &= check("eigen waarneming: informatief item met de datum, 0 punten",
                it is not None and it["waarde"] == "gezien op 12 okt 2026" and it["bron"] == "eigen waarneming"
                and it["punten"] == 0 and it["onderdeel"] in fb.INFO_WONING and it["onderdeel"] not in fb.INFO_TONEN, str(it))
    ok &= check("score en poort ongewijzigd", b["score"] == basis["score"] and b["poort"] == basis["poort"])
    hist = [{"status": "sold", "price": "€ 180.000", "timestamp": "2019-03-01T00:00:00"},
            {"status": "asking_price", "price": None, "timestamp": "2026-09-01T00:00:00"},
            {"status": "asking_price", "price": "€ 240.000", "timestamp": "2026-10-20T00:00:00"}]
    h = fb.prijshistorie(hist)
    ok &= check("prijshistorie(): datum van de vraagprijsregel zonder bedrag, vraagprijzen ongewijzigd",
                h["zonder_prijs"] == "2026-09-01" and h["vraagprijzen"] == [{"prijs": 240000, "datum": "2026-10-20"}]
                and h["hoogste"] == 240000)
    it, _ = item(_minimaal(price=240000, living_area=70, _enrichment={"price_history": {"changes": hist}}))
    ok &= check("uit de prijshistorie: zelfde item met die datum",
                it is not None and it["waarde"] == "gezien op 1 sep 2026" and it["bron"] == "funda prijshistorie", str(it))
    voor = [{"status": "asking_price", "price": "", "timestamp": "2018-01-01T00:00:00"},
            {"status": "sold", "price": "€ 180.000", "timestamp": "2019-03-01T00:00:00"},
            {"status": "asking_price", "price": "€ 240.000", "timestamp": "2026-10-20T00:00:00"}]
    ok &= check("een regel zonder bedrag van voor de laatste verkoop telt niet",
                fb.prijshistorie(voor)["zonder_prijs"] is None
                and item(_minimaal(price=240000, living_area=70, _enrichment={"price_history": voor}))[0] is None)
    ok &= check("geen signaal: geen item", item(_minimaal(price=240000, living_area=70))[0] is None)
    it, b = item(_minimaal(price=None, living_area=70, _zonder_prijs_gezien="2026-10-12"))
    ok &= check("nog steeds zonder vraagprijs: geen item, poort Prijs onbekend, nooit rekenen met 0",
                it is None and b["poort"] == "PRIJS ONBEKEND" and b["financiering"]["netto"] is None)
    ok &= check("rommel als datum: geen item, geen fout",
                item(_minimaal(price=240000, living_area=70, _zonder_prijs_gezien="gisteren"))[0] is None)
    it, _ = item(_minimaal(price=240000, living_area=70, _zonder_prijs_gezien=fb.ZONDER_PRIJS_ONBEKEND))
    ok &= check("dag niet bijgehouden (oud cache-element): item zonder datum, geen verzonnen datum",
                it is not None and it["waarde"] == "gezien, datum onbekend" and it["bron"] == "eigen waarneming"
                and not re.search(r"\d", it["waarde"]) and it["punten"] == 0, str(it))
    it, b = item(_minimaal(price=None, living_area=70, _zonder_prijs_gezien=fb.ZONDER_PRIJS_ONBEKEND))
    ok &= check("zonder datum en nu ook zonder prijs: geen item", it is None and b["poort"] == "PRIJS ONBEKEND")
    kapot = {"klimaat": {"status": "ok", "data": {"wateroverlast": ["hoog"], "overstromingskans": [4], "grondwater": {"a": 1}}},
             "erfgoed": {"status": "ok", "data": {"gezicht": None, "monumenten_dichtbij": [2]}}}
    ok &= check("beschadigd cache-element (lijst of dict als klasse): item overgeslagen, geen fout", fb.omgeving_items(kapot) == [])
    tel = fb.log_prijshistorie([{"_enrichment": {"price_history": {"changes": hist}}},
                                {"_enrichment": {"price_history": voor + [{"status": "WOZ", "price": 1}, {"status": "Kantstraat 5"}, "x"]}},
                                {"_enrichment": {}}, None])
    ok &= check("log_prijshistorie: statuswaarden en regels zonder bedrag, alleen aantallen",
                tel == {"woningen": 2, "regels": 8, "status": {"anders": 1, "asking_price": 4, "sold": 2, "woz": 1},
                        "zonder_bedrag": {"anders": 1, "asking_price": 2}}, str(tel))
    return ok


def test_schuin_dak() -> bool:
    print("test: bovenste etage onder een schuin dak is een klein minpunt")
    ok = True
    sd = fb.schuin_dak
    ok &= check("tekst: schuine wanden = zeker", sd({}, "Slaapkamer met schuine wanden en een dakraam.")["status"] == "zeker")
    for zin in ("De slaapkamer ligt onder de kap.", "Op de kapverdieping twee slaapkamers.", "Zolderverdieping met badkamer.",
                "Bergruimte achter de knieschotten in de slaapkamer.", "Slaapkamer met dakkapel.",
                "Woonkamer met vide tot in de nok.", "Werkplek onder het schuine dak."):
        ok &= check(f"tekst zeker: {zin}", sd({}, zin)["status"] == "zeker")
    for zin in ("Rechte wanden, geen schuine wanden.", "Volledig recht, zonder schuine wanden of balken.",
                "De woning ligt niet onder de kap.", "Eigen berging op de zolderverdieping.",
                "Op zolder is een gemeenschappelijke zolderverdieping met wasruimte.",
                "De buren hebben een dakkapel geplaatst.", "Licht appartement met balkon."):
        ok &= check(f"geen signaal: {zin}", sd({}, zin)["status"] is None, str(sd({}, zin)))
    ok &= check("ontkenning in de ene zin, feit in de andere: zeker",
                sd({}, "Geen schuine wanden in de woonkamer. De slaapkamer ligt onder de kap.")["status"] == "zeker")
    ok &= check("kenmerk zadeldak zonder woonlaag = mogelijk", sd({"Soort dak": "Zadeldak bedekt met pannen"}, "")["status"] == "mogelijk")
    ok &= check("kenmerk zadeldak en tekst 'bovenste verdieping' = zeker",
                sd({"Soort dak": "Zadeldak"}, "Gelegen op de bovenste verdieping.") ["status"] == "zeker"
                and sd({"Soort dak": "Zadeldak"}, "Gelegen op de bovenste verdieping.")["bron"] == "kenmerk 'Soort dak'")
    ok &= check("kenmerk mansardedak, 3e woonlaag van 3 bouwlagen = zeker",
                sd({"Soort dak": "Mansardedak", "Aantal bouwlagen": "3"}, "", 3)["status"] == "zeker")
    ok &= check("kenmerk schilddak, 1e woonlaag van 3 bouwlagen = mogelijk",
                sd({"Soort dak": "Schilddak", "Aantal bouwlagen": "3"}, "", 1)["status"] == "mogelijk")
    ok &= check("niet op de bovenste verdieping telt niet als bovenste",
                sd({"Soort dak": "Zadeldak"}, "De woning ligt niet op de bovenste verdieping.")["status"] == "mogelijk")
    for dak in ("Plat dak", "Plat dak bedekt met bitumineuze dakbedekking", ""):
        ok &= check(f"plat dak of geen kenmerk ('{dak}') = geen item", sd({"Soort dak": dak} if dak else {}, "Gelegen op de bovenste verdieping.")["status"] is None)
    ok &= check("samengesteld dak (deels plat, deels zadeldak) = mogelijk, ook op de bovenste verdieping",
                sd({"Soort dak": "Samengesteld dak, plat dak en zadeldak"}, "Gelegen op de bovenste verdieping.")["status"] == "mogelijk")
    ok &= check("maisonnette: 2e woonlaag plus 2 woonlagen = 3 bouwlagen, zeker",
                sd({"Soort dak": "Zadeldak", "Aantal bouwlagen": "3", "Aantal woonlagen": "2 woonlagen"}, "", 2)
                == {"status": "zeker", "bron": "kenmerk 'Soort dak'", "maisonnette": True, "bovenste": True})

    # Dertig zinnen uit de review van 19 nov 2026: (tekst, kenmerken, woonlaag, verwachte status).
    review = [
        ("Het complex heeft een schuin dak dat in 2020 is vernieuwd. Dit appartement ligt op de eerste verdieping.", {}, 1, None),
        ("De VvE heeft de schuine daken in 2019 laten isoleren.", {}, 2, None),
        ("Geen schuine wanden, dus overal volle stahoogte.", {}, 4, None),
        ("Nergens last van schuine wanden.", {}, 4, None),
        ("Eigen berging op de zolderverdieping.", {}, 2, None),
        ("In de kelder is een berging. Op de zolderverdieping bevindt zich de gezamenlijke waszolder.", {}, 2, None),
        ("De buren hebben een dakkapel geplaatst.", {}, 2, None),
        ("Heerlijk dakterras op het zuiden.", {}, 3, None),
        ("Wonen op de kop van de Laan van Meerdervoort.", {}, 2, None),
        ("Gelegen aan de Kapelaan Meereboerweg.", {}, 2, None),
        ("De slaapkamer heeft schuine wanden en een dakkapel.", {}, 3, "zeker"),
        ("De cv-ketel hangt op de zolderverdieping van het pand, bereikbaar via het trappenhuis.", {}, 1, None),
        ("Er is een vergunning voor het plaatsen van een dakkapel aan de achterzijde.", {}, 3, "zeker"),
        ("Fietsen stalt u onder de kap van de overdekte stalling.", {}, 1, None),
        ("De woonkamer heeft een vide; de nok is van het naastgelegen pand zichtbaar.", {}, 1, None),
        ("Het appartement heeft geen balkon. Schuine wanden geven de slaapkamer sfeer.", {}, 3, "zeker"),
        ("Via de vlizotrap bereikt u de bergzolder met knieschotten.", {}, 3, "zeker"),
        ("Dit appartement op de tweede verdieping. Op de derde (zolder)verdieping wonen de bovenburen.", {}, 2, None),
        ("De zolderetage is niet bij de woning inbegrepen.", {}, 2, None),
        ("Het appartement is niet gelegen op de bovenste verdieping.", {"Soort dak": "Zadeldak bedekt met pannen"}, 2, "mogelijk"),
        ("Op de bovenste verdieping van het complex is een gezamenlijk dakterras.", {"Soort dak": "Zadeldak"}, 1, "mogelijk"),
        ("Mooi appartement.", {"Soort dak": "Plat dak bedekt met bitumineuze dakbedekking"}, 3, None),
        ("Mooi appartement.", {"Soort dak": "Samengesteld dak bedekt met bitumineuze dakbedekking en pannen"}, 3, None),
        ("De schuine zijde van de kavel grenst aan het water.", {}, 1, None),
        ("Het pand heeft een fraaie mansardekap. Het appartement ligt op de eerste etage.", {}, 1, None),
        ("Onder de kap van het complex bevinden zich de installaties.", {}, 1, None),
        ("Appartement op de 1e verdieping; de tweede en zolderverdieping zijn van de bovenburen.", {}, 1, None),
        ("De woning heeft een dakraam in de badkamer.", {}, 3, None),
        ("Slaapkamer met inbouwkasten achter de knieschotten.", {}, 3, "zeker"),
        ("Er zijn geen dakkapellen of schuine wanden.", {}, 3, None),
    ]
    for zin, ch, laag, verwacht in review:
        ok &= check(f"review ({verwacht}): {zin[:60]}", sd(ch, zin, laag)["status"] == verwacht, str(sd(ch, zin, laag)))
    ok &= check("de bovenste verdieping in een zin over iets gezamenlijks telt niet als bovenste",
                not sd({}, "Op de bovenste verdieping van het complex is een gezamenlijk dakterras.")["bovenste"]
                and sd({}, "Hoekappartement op de bovenste verdieping van het complex.")["bovenste"])
    ok &= check("woonlaag aantoonbaar niet bovenin: 'onder de kap' in de tekst telt niet, schuine wanden wel",
                sd({"Aantal bouwlagen": "4"}, "De slaapkamer ligt onder de kap.", 2)["status"] is None
                and sd({"Aantal bouwlagen": "4"}, "De slaapkamer ligt onder de kap.", 4)["status"] == "zeker"
                and sd({"Aantal bouwlagen": "4"}, "Slaapkamer met schuine wanden.", 2)["status"] == "zeker")
    ok &= check("ontkenning achter het woord alleen in vaste vormen",
                sd({}, "De dakkapel is niet aanwezig maar wel vergund.")["status"] is None
                and sd({}, "Slaapkamer met schuine wanden, maar niet storend.")["status"] == "zeker")

    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    cfg = fb.laad_config(profiel)

    def b(tekst="", ch=None, config=cfg):
        return fb.beoordeel(_minimaal(price=240000, living_area=70, description=tekst, characteristics=ch or {}), None, [], [],
                            profiel, config, vandaag=VANDAAG)

    def item(x):
        return next((i for g in ("let_op", "info", "pluspunten", "onbekend") for i in x[g] if i["onderdeel"] == "schuin_dak"), None)
    basis = b()
    zeker = b("Slaapkamer met schuine wanden.")
    it = item(zeker)
    ok &= check("zeker: let op, -0,5, met de vraag en een uitleg",
                it is not None and it["groep"] == "let_op" and it["punten"] == -0.5 and it["waarde"] == "woonruimte onder schuin dak"
                and it["vraag"] == "Vraag de bruikbare oppervlakte boven 1,50 m hoogte op." and it["uitleg"], str(it))
    ok &= check("zeker: score een half punt lager, de vraag staat in Zelf nagaan",
                round(basis["score"] - zeker["score"], 1) == 0.5 and zeker["onderdelen"]["schuin_dak"]["punten"] == -0.5
                and it["vraag"] in zeker["zelf_nagaan"])
    mogelijk = b(ch={"Soort dak": "Zadeldak bedekt met pannen", "Gelegen op": "2e woonlaag"})
    it = item(mogelijk)
    ok &= check("mogelijk: informatief, 0 punten, score gelijk",
                it is not None and it["groep"] == "info" and it["punten"] == 0 and it["waarde"] == "mogelijk onder schuin dak"
                and mogelijk["score"] == basis["score"] and "schuin_dak" in fb.INFO_WONING, str(it))
    ok &= check("ontkenning: geen item", item(b("Rechte wanden, geen schuine wanden.")) is None)
    ok &= check("plat dak: geen item", item(b("Gelegen op de bovenste verdieping.", {"Soort dak": "Plat dak"})) is None)
    ok &= check("geen aanwijzing: geen item, ook geen 'onbekend'", item(basis) is None)
    mais = item(b("Maisonnette. De bovenste woonlaag heeft schuine wanden.", {"Aantal woonlagen": "2 woonlagen"}))
    ok &= check("maisonnette: de waarde zegt dat alleen de bovenste woonlaag onder de kap ligt",
                mais is not None and mais["waarde"] == "bovenste woonlaag onder de kap" and mais["punten"] == -0.5, str(mais))
    top = item(b("Gelegen op de bovenste verdieping.", {"Soort dak": "Zadeldak"}))
    ok &= check("schuin daktype en bovenste verdieping: 'bovenste etage onder de kap'",
                top is not None and top["waarde"] == "bovenste etage onder de kap" and top["groep"] == "let_op")
    zwaar = fb.laad_config(dict(profiel, beoordeling={"drempels": {"schuin_dak_punten": -1.0}}))
    uit_ = fb.laad_config(dict(profiel, beoordeling={"gewichten": {"schuin_dak": 0}}))
    ok &= check("instelbaar: drempel schuin_dak_punten en gewicht schuin_dak",
                item(b("Slaapkamer met schuine wanden.", config=zwaar))["punten"] == -1.0
                and b("Slaapkamer met schuine wanden.", config=uit_)["score"] == basis["score"])
    ok &= check("standaard: gewicht 1, bereik tot 0, -0,5 punt",
                fb.STANDAARD["gewichten"]["schuin_dak"] == 1 and fb.STANDAARD["gewichten"]["_bereik"]["schuin_dak"][1] == 0.0
                and fb.STANDAARD["drempels"]["schuin_dak_punten"] == -0.5)
    return ok


def test_label_aanname() -> bool:
    print("test: zonder energielabel rekent het model met het slechtste, tenzij het bouwjaar beter aannemelijk maakt")
    ok = True
    ok &= check("bekend label blijft", fb.label_aanname("C", 1930) == ("C", None))
    ok &= check("onbekend zonder bouwjaar = G", fb.label_aanname("?") == ("G", None))
    ok &= check("onbekend, oud = G", fb.label_aanname("?", 1935) == ("G", None))
    ok &= check("bouwjaar als ondergrens", [fb.label_aanname("?", j)[0] for j in (1974, 1975, 1991, 1992, 2000, 2006, 2020)]
                == ["G", "E", "E", "C", "B", "A", "A"])
    ok &= check("onzinnig bouwjaar telt niet", fb.label_aanname("?", 20250)[0] == "G" and fb.label_aanname("?", True)[0] == "G")
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    cfg = fb.laad_config(profiel)

    def energie(**kw):
        b = fb.beoordeel(_minimaal(price=240000, living_area=75, **kw), None, [], [], profiel, cfg, vandaag=VANDAAG)
        def zoek(x):
            if isinstance(x, dict):
                if isinstance(x.get("opbouw"), dict) and "energie" in x["opbouw"]:
                    return x["opbouw"]["energie"]
                for v in x.values():
                    r = zoek(v)
                    if r is not None:
                        return r
            return None
        return zoek(b["financiering"]), [i for i in b["onbekend"] if i["onderdeel"] == "energielabel"]

    e_g, _ = energie(energy_label="G", construction_year=1930)
    e_onb, items = energie(energy_label=None, construction_year=1930)
    e_nieuw, items_nieuw = energie(energy_label=None, construction_year=2010)
    e_a, _ = energie(energy_label="A", construction_year=2010)
    ok &= check("onbekend + oud kost evenveel als G", e_onb == e_g, f"{e_onb} {e_g}")
    ok &= check("onbekend + nieuw kost evenveel als A", e_nieuw == e_a, f"{e_nieuw} {e_a}")
    ok &= check("blijft 'onbekend', zonder minpunt, met de aanname erbij",
                len(items) == 1 and items[0]["punten"] == 0 and items[0]["waarde"] == "onbekend, gerekend als G"
                and "bouwjaar 2010" in (items_nieuw[0]["uitleg"] or ""))
    return ok


def test_binnenklimaat() -> bool:
    print("test: binnenklimaat is een indicatie uit aanwijzingen, zomer en winter, zonder punten")
    ok = True

    def bk(tekst="", ch=None, label="?", reken=None, bouwjaar=None, verrijking=None, **w):
        items = fb.binnenklimaat(w, ch or {}, tekst, None, verrijking, label, reken or fb.label_aanname(label, bouwjaar)[0], bouwjaar)
        return {i["label"]: i for i in items}

    warm = bk("Gelegen op de bovenste verdieping. Slaapkamer met schuine wanden. Grote raampartijen. Balkon op het zuidwesten.",
              {"Isolatie": "Dubbel glas", "Balkon/dakterras": "Balkon aanwezig"}, bouwjaar=1930,
              verrijking={"lucht": {"status": "ok", "data": {"groen_pct": 8}}})
    z = warm.get("Zomer")
    ok &= check("warm: kans op warmte met vijf aanwijzingen in gewone taal",
                z is not None and z["waarde"] == "kans op warmte: 5 aanwijzingen"
                and all(s in z["uitleg"] for s in ("onder een schuin dak", "geen dakisolatie genoemd", "op het zuidwesten",
                                                   "veel glas", "weinig groen in de buurt (8% binnen 500 m)")), str(z))
    ok &= check("informatief: 0 punten, groep info, een vraag voor de bezichtiging en 'niet gemeten' in de uitleg",
                z["punten"] == 0 and z["groep"] == "info" and z["onderdeel"] == fb.BINNENKLIMAAT
                and "bezichtiging" in z["vraag"] and "niet gemeten" in z["uitleg"] and z["bron"] == "aanwijzingen, niet gemeten")
    koel = bk("Doorzonwoonkamer. Elektrische screens aan de achterzijde. Balkon op het oosten.",
              {"Soort appartement": "Tussenverdieping (appartement)", "Balkon/dakterras": "Balkon aanwezig"},
              verrijking={"lucht": {"status": "ok", "data": {"groen_pct": 55}}}).get("Zomer")
    ok &= check("koel: doorzon, zonwering, tussenverdieping, oosten en veel groen",
                koel is not None and koel["waarde"] == "eerder koel: 5 aanwijzingen"
                and "'s avonds goed door te luchten" in koel["uitleg"] and "Warmer:" not in koel["uitleg"], str(koel))
    ok &= check("ontkenning telt niet: 'geen airco' en 'geen zonwering'",
                "Zomer" not in bk("Er is geen airco en geen zonwering aanwezig."))
    koud = bk("Hoekappartement op de bovenste verdieping.", {"Isolatie": "Geen isolatie", "Verwarming": "Gaskachels"},
              label="G", bouwjaar=1930).get("Winter")
    ok &= check("koud: hoek bovenin, geen isolatie, gaskachels en label G",
                koud is not None and koud["waarde"] == "kans op kou: 4 aanwijzingen"
                and all(s in koud["uitleg"] for s in ("bovenste woonlaag op een hoek", "geen isolatie", "losse kachels", "energielabel G")),
                str(koud))
    ok &= check("gedeeltelijk dubbel glas telt als deels enkel glas, niet als goed glas",
                "deels enkel glas" in bk(ch={"Isolatie": "Gedeeltelijk dubbel glas"})["Winter"]["uitleg"]
                and "HR-glas" not in bk(ch={"Isolatie": "Gedeeltelijk dubbel glas"})["Winter"]["uitleg"])
    winterwarm = bk(ch={"Soort appartement": "Tussenverdieping (appartement)", "Isolatie": "Dakisolatie, dubbel glas",
                        "Verwarming": "Blokverwarming"}, label="A").get("Winter")
    ok &= check("warm in de winter: tussenverdieping, glas, isolatie en label A; blokverwarming alleen als opmerking over kosten",
                winterwarm is not None and winterwarm["waarde"] == "eerder warm: 4 aanwijzingen"
                and "Niet meegeteld: stads- of blokverwarming" in winterwarm["uitleg"] and "servicekosten" in winterwarm["uitleg"]
                and "Kouder:" not in winterwarm["uitleg"], str(winterwarm))
    ok &= check("geen aanwijzing: geen item, ook niet bij een onbekend label of een oud bouwjaar alleen",
                bk() == {} and bk("Licht appartement met balkon.", bouwjaar=1930) == {} and bk(label="C") == {})
    aanname = bk(ch={"Isolatie": "Geen isolatie"}, bouwjaar=1930).get("Winter")
    ok &= check("onbekend label naast een andere aanwijzing: het rekenlabel in de uitleg als aanname, niet in de telling",
                aanname is not None and aanname["waarde"] == "kans op kou: 1 aanwijzing"
                and "Niet meegeteld: energielabel onbekend, gerekend als G: een aanname, geen gegeven" in aanname["uitleg"], str(aanname))
    nieuw = bk(ch={"Isolatie": "Volledig geïsoleerd"}, bouwjaar=2010).get("Winter")
    ok &= check("onbekend label, nieuw pand: gerekend als A op grond van het bouwjaar, ook een aanname",
                nieuw is not None and "gerekend als A op grond van het bouwjaar: een aanname" in nieuw["uitleg"], str(nieuw))
    ok &= check("waarde en label binnen de grenzen van _item", all(
        len(i["waarde"]) <= 32 and len(i["label"]) <= 24 for x in (warm, {"k": koel, "w": koud, "ww": winterwarm}) for i in x.values()))
    ok &= check("'1e woonlaag' is geen begane grond (niet gemeten); een uitdrukkelijke begane grond wel",
                "Winter" not in bk(ch={"Gelegen op": "1e woonlaag"})
                and "begane grond" in bk(ch={"Gelegen op": "Begane grond"})["Winter"]["uitleg"])

    # Zinnen uit de review van 19 nov 2026: ontkenning achter het woord, de buren, een onbekend label.
    for zin in ("Het plaatsen van zonwering is door de VvE niet toegestaan.", "Airco is niet aanwezig, wel mogelijk.",
                "Geen airco.", "Het zonnescherm van de buren.", "Serre-achtige uitbouw bij de buren.",
                "Met de luiken van het buurpand in zicht. Screens zijn niet toegestaan.",
                "Gelegen in het Noordeinde, om de hoek van het Noorderstrand.", "Appartement aan de Noordwal met balkon.",
                "Om de hoek vindt u de winkels van de Fred.", "De woning is voorzien van enkele glas-in-loodramen.",
                "Niet enkel glas maar overal HR++ glas."):
        ok &= check(f"geen zomeritem: {zin[:50]}", "Zomer" not in bk(zin), str(bk(zin).get("Zomer")))
    ok &= check("het hoekappartement van de buren is geen hoekligging", bk("Naast het hoekappartement van de buren.", bouwjaar=1930) == {})
    ok &= check("een eigen hoekappartement, zonwering en serre tellen nog wel",
                "hoekligging" in bk("Dit hoekappartement is licht.")["Winter"]["uitleg"]
                and "zonwering" in bk("Elektrische zonwering aan de voorzijde.")["Zomer"]["uitleg"]
                and "veel glas" in bk("Woonkamer met serre.")["Zomer"]["uitleg"])
    alleen_iso = bk("Volledig geisoleerd in 2021.", bouwjaar=1930).get("Winter")
    ok &= check("onbekend label maakt van 'eerder warm' geen 'warm en koud'",
                alleen_iso is not None and alleen_iso["waarde"] == "eerder warm: 1 aanwijzing" and "Kouder:" not in alleen_iso["uitleg"]
                and "Niet meegeteld: energielabel onbekend, gerekend als G" in alleen_iso["uitleg"], str(alleen_iso))
    ok &= check("stadsverwarming alleen: geen item (het gaat over kosten, niet over warm of koud)",
                bk("Vloerverwarming via stadsverwarming.", {"Verwarming": "Stadsverwarming"}) == {})
    ok &= check("doorwerking schuin dak: een gezamenlijk dakterras op de bovenste verdieping is geen bovenste woonlaag",
                bk("Op de bovenste verdieping van het complex is een gezamenlijk dakterras.", bouwjaar=1930) == {}
                and bk("Het complex heeft een schuin dak dat in 2020 is vernieuwd.", bouwjaar=1930) == {})

    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    cfg = fb.laad_config(profiel)
    kaal = fb.beoordeel(_minimaal(price=240000, living_area=70), None, [], [], profiel, cfg, vandaag=VANDAAG)
    met = fb.beoordeel(_minimaal(price=240000, living_area=70, description="Slaapkamer met dakkapel onder de kap.",
                                 characteristics={"Isolatie": "Geen isolatie"}), None, [], [], profiel, cfg, vandaag=VANDAAG)
    items = [i for i in met["info"] if i["onderdeel"] == fb.BINNENKLIMAAT]
    ok &= check("in beoordeel(): twee items in info, niet in Let op, en de score verandert er niet door",
                [i["label"] for i in items] == ["Zomer", "Winter"]
                and not any(i["onderdeel"] == fb.BINNENKLIMAAT for g in ("let_op", "pluspunten", "onbekend") for i in met[g])
                and fb.BINNENKLIMAAT not in met["onderdelen"], str(items))
    ok &= check("zonder aanwijzing geen item in beoordeel()", not any(i["onderdeel"] == fb.BINNENKLIMAAT for i in kaal["info"]))
    ok &= check("de vraag staat bij het item en verdringt de vaste vragen in Zelf nagaan niet",
                not any("bezichtiging" in v for v in met["zelf_nagaan"]) and fb.VRAGEN_ALTIJD[0] in met["zelf_nagaan"])
    return ok


def test_buurtnaam() -> bool:
    print("test: de buurtscore noemt de buurt waarvoor hij geldt (CBS-indeling)")
    ok = True
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    cfg = fb.laad_config(profiel)

    def b(buurt):
        return fb.beoordeel(_minimaal(price=240000, living_area=70), None, [], [], profiel, cfg, {"buurt": {"status": "ok", "data": buurt}},
                            vandaag=VANDAAG)

    met = b({"buurtnaam": "Voorbeeldbuurt", "kscore": 7})
    alle = [i for groep in ("let_op", "pluspunten", "info", "onbekend", "kansen") for i in met.get(groep, [])]
    naam = [i for i in alle if i["label"] == fb.BUURT_LABEL]
    lbm = [i for i in alle if i["label"] == "Leefbaarometer"]
    ok &= check("item met de buurtnaam, 0 punten", len(naam) == 1 and naam[0]["waarde"] == "Voorbeeldbuurt" and naam[0]["punten"] == 0,
                str(naam)[:120])
    ok &= check("de Leefbaarometer zegt voor welke buurt hij geldt, zichtbaar in de waarde",
                len(lbm) == 1 and lbm[0]["waarde"] == "goed (2024) in Voorbeeldbuurt" and "Voorbeeldbuurt" in (lbm[0]["uitleg"] or ""), str(lbm)[:160])
    lang = b({"buurtnaam": "Voorbeeldbuurt-Noord en  omgeving\nvan het park", "kscore": 7})
    naam_lang = [i for i in lang["info"] if i["label"] == fb.BUURT_LABEL]
    ok &= check("lange naam: waarde afgekapt, volledige naam bewaard, witruimte genormaliseerd",
                len(naam_lang) == 1 and len(naam_lang[0]["waarde"]) <= 32
                and naam_lang[0]["volledig"] == "Voorbeeldbuurt-Noord en omgeving van het park", str(naam_lang)[:160])
    zwak = b({"buurtnaam": "Voorbeeldbuurt", "kscore": 2})
    lbm = [i for i in zwak["let_op"] if i["label"] == "Leefbaarometer"]
    ok &= check("ook bij een zwakke score, met de bestaande uitleg erachter",
                len(lbm) == 1 and lbm[0]["uitleg"].startswith("Geldt voor de buurt Voorbeeldbuurt") and "uitsluitlijst" in lbm[0]["uitleg"])
    zonder = b({"kscore": 7})
    alle = [i for groep in ("let_op", "pluspunten", "info", "onbekend", "kansen") for i in zonder.get(groep, [])]
    ok &= check("zonder naam geen item en geen lege zin", not [i for i in alle if i["label"] == fb.BUURT_LABEL]
                and all("Geldt voor de buurt" not in (i.get("uitleg") or "") for i in alle))
    ok &= check("de score verandert niet door de naam", met["score"] == zonder["score"], f"{met['score']} {zonder['score']}")
    ok &= check("rommel als naam telt niet", fb.cbs_buurt({"buurt": {"status": "ok", "data": {"buurtnaam": 12}}}) == ""
                and fb.cbs_buurt({"buurt": "fout"}) == "" and fb.cbs_buurt(None) == "")
    return ok


def test_import_zonder_personal() -> bool:
    print("test: importeert zonder funda_personal.json en zonder andere projectmodules")
    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        # funda_verrijking importeert LBM_KLASSE en FUND_KLASSE hier vandaan, dus andersom mag niet.
        code = ("import sys; sys.path.insert(0, %r); import funda_beoordeling as fb; "
                "print(fb.laad_config(None)['score_basis'], "
                "sorted(m for m in sys.modules if m.startswith('funda') and m != 'funda_beoordeling'))") % str(HIER)
        uit = subprocess.run([sys.executable, "-c", code], cwd=tmp, capture_output=True, text=True, timeout=60,
                             env={k: v for k, v in os.environ.items() if not k.startswith("FUNDA_")})
    ok &= check("import in een lege map, zonder andere projectmodules", uit.returncode == 0 and uit.stdout.strip() == "5 []",
                uit.stdout + uit.stderr)
    bron = (HIER / "funda_beoordeling.py").read_text(encoding="utf-8")
    ok &= check("geen projectimports in de bron", not re.search(r"^\s*(import|from)\s+funda_", bron, re.M))
    ok &= check("geen netwerk-imports", not any(m in bron for m in ("import requests", "urllib", "http.client", "socket", "curl_cffi")))
    ok &= check("geen em dash of gedachtestreepje in de module", "\u2014" not in bron and "\u2013" not in bron)
    return ok


def schrijf_verwacht() -> None:
    rijen = beoordeel_fixture()
    doc = {
        "_doc": ("Uitvoer van funda_beoordeling.beoordeel() op testdata/woningen.json, in rapportvolgorde (sorteer()). "
                 "FICTIEF: woningen, profiel en verrijking zijn verzonnen. Invoer: meta.profiel uit de fixture, "
                 "beoordeling.max_woonlasten_netto = 1450 (fictief), rente = standaard (geen parameter), vandaag = "
                 "2026-11-06, verrijking = VERRIJKING_FICTIEF uit test_funda_beoordeling.py. Bijwerken: "
                 "python test_funda_beoordeling.py --schrijf-verwacht"),
        "invoer": {"vandaag": VANDAAG, "beoordeling": {"max_woonlasten_netto": GRENS_FICTIEF}, "rente": "standaard"},
        "rijen": rijen,
    }
    VERWACHT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Geschreven: {VERWACHT.relative_to(HIER)} ({len(rijen)} woningen)")


def test_school_dichtbij() -> bool:
    print("test: een onderwijsgebouw heel dichtbij is een klein minpunt, verder weg alleen informatie")
    ok = True
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    cfg = fb.laad_config(profiel)

    def b(afstand="geen", pand_doel=None, config=cfg, status="ok"):
        verr = {}
        if afstand != "geen":
            verr["school"] = {"status": status, "data": None if status != "ok" else
                              {"afstand_m": afstand, "aantal": 0 if afstand is None else 1, "straal_m": 200}}
        if pand_doel is not None:
            verr["bag"] = {"status": "ok", "data": {"bouwjaar": 1960, "aantal_vbo_pand": 20, "gebruiksdoel": "woonfunctie",
                                                     "gebruiksdoel_pand": pand_doel}}
        return fb.beoordeel(_minimaal(price=240000, living_area=70), None, [], [], profiel, config, verr, vandaag=VANDAAG)

    def item(x):
        its = [i for g in ("let_op", "info", "pluspunten", "onbekend") for i in x[g] if i["onderdeel"] == fb.DICHTBIJ]
        return its[0] if len(its) == 1 else (None if not its else its)
    basis = b()
    ok &= check("standaard: drempels 75 en 150 m, -0,5 punt, gewicht 1, bereik tot 0",
                fb.STANDAARD["drempels"]["school_let_op_m"] == 75 and fb.STANDAARD["drempels"]["school_info_m"] == 150
                and fb.STANDAARD["drempels"]["school_punten"] == -0.5 and fb.STANDAARD["gewichten"][fb.DICHTBIJ] == 1
                and fb.STANDAARD["gewichten"]["_bereik"][fb.DICHTBIJ] == [-1.0, 0.0])
    for m in (0, 40, 74, 75):
        x = b(m)
        it = item(x)
        ok &= check(f"{m} m: let op, -0,5, met de afstand, de bron en de vraag",
                    isinstance(it, dict) and it["groep"] == "let_op" and it["punten"] == -0.5
                    and it["waarde"] == f"onderwijsgebouw op {m} m" and it["bron"].startswith("BAG") and it["vraag"]
                    and it["vraag"] in x["zelf_nagaan"] and round(basis["score"] - x["score"], 1) == 0.5
                    and x["onderdelen"][fb.DICHTBIJ]["kort"] == f"school op {m} m", str(it))
    ok &= check("74,6 m wordt 75 m: nog let op", item(b(74.6))["groep"] == "let_op")
    for m in (76, 120, 150):
        x = b(m)
        it = item(x)
        ok &= check(f"{m} m: informatief, 0 punten, score gelijk, in het blok van de omgeving",
                    isinstance(it, dict) and it["groep"] == "info" and it["punten"] == 0 and x["score"] == basis["score"]
                    and it["waarde"] == f"onderwijsgebouw op {m} m" and fb.DICHTBIJ in fb.INFO_TONEN
                    and fb.DICHTBIJ not in x["onderdelen"], str(it))
    for m in (151, 199):
        ok &= check(f"{m} m: geen item", item(b(m)) is None and b(m)["score"] == basis["score"])
    ok &= check("niets binnen de straal: geen item", item(b(None)) is None)
    for st in ("onbekend", "budget", "uit"):
        x = b(None, status=st)
        ok &= check(f"bron {st}: geen item, geen minpunt, niet in 'onbekend'",
                    item(x) is None and x["score"] == basis["score"]
                    and not any(i["onderdeel"] == fb.DICHTBIJ for i in x["onbekend"]))
    ok &= check("geen bron: geen item", item(basis) is None)
    for doel in ("onderwijsfunctie,woonfunctie", ["woonfunctie", "onderwijsfunctie"]):
        x = b(None, pand_doel=doel)
        it = item(x)
        ok &= check(f"onderwijs in hetzelfde pand ({doel!r}): let op, ook zonder treffer in de straal",
                    isinstance(it, dict) and it["groep"] == "let_op" and it["punten"] == -0.5
                    and it["waarde"] == "onderwijs in hetzelfde pand", str(it))
    x = b(40, pand_doel="woonfunctie,onderwijsfunctie")
    ok &= check("in hetzelfde pand en dichtbij: één item", isinstance(item(x), dict) and x["onderdelen"][fb.DICHTBIJ]["punten"] == -0.5)

    def b_eigen(afstand, eigen_doel):
        verr = {"school": {"status": "ok", "data": {"afstand_m": afstand, "aantal": 0 if afstand is None else 1,
                                                    "straal_m": 200}},
                "bag": {"status": "ok", "data": {"bouwjaar": 1960, "aantal_vbo_pand": 20, "gebruiksdoel": eigen_doel,
                                                 "gebruiksdoel_pand": "woonfunctie,onderwijsfunctie"}}}
        return fb.beoordeel(_minimaal(price=240000, living_area=70), None, [], [], profiel, cfg, verr, vandaag=VANDAAG)
    ok &= check("de woning zelf heeft een onderwijsfunctie: niet 'in hetzelfde pand', alleen de afstand",
                item(b_eigen(None, "woonfunctie,onderwijsfunctie")) is None
                and item(b_eigen(120, ["woonfunctie", "onderwijsfunctie"]))["groep"] == "info")
    ok &= check("uitleg: van funda's punt tot het BAG-punt", "op funda" in item(b(40))["uitleg"]
                and "in de BAG" in item(b(40))["uitleg"])
    ok &= check("pand zonder onderwijs: alleen de afstand telt", item(b(120, pand_doel="woonfunctie,winkelfunctie"))["groep"] == "info")
    ok &= check("school uit in de verrijking: ook geen item voor hetzelfde pand",
                item(b(None, pand_doel="onderwijsfunctie", status="uit")) is None)
    ok &= check("vreemde waarden: geen item", all(item(b(m)) is None for m in (-5, "40", True, [40])))
    zwaar = fb.laad_config(dict(profiel, beoordeling={"drempels": {"school_let_op_m": 100, "school_punten": -1.0}}))
    uit_ = fb.laad_config(dict(profiel, beoordeling={"gewichten": {fb.DICHTBIJ: 0}}))
    ok &= check("instelbaar: drempel en punten",
                item(b(90, config=zwaar))["punten"] == -1.0 and item(b(90))["punten"] == 0)
    ok &= check("instelbaar: gewicht 0 = alleen melden", b(40, config=uit_)["score"] == basis["score"]
                and item(b(40, config=uit_))["groep"] == "let_op")
    ok &= check("geen namen van scholen in de waarde", all(item(b(m))["waarde"].startswith("onderwijsgebouw op ") for m in (10, 100)))
    ok &= check("status per bron in de beoordeling", b(40)["verrijking"].get("school") == "ok")
    return ok


# Supermarkt in de advertentietekst: (zin, verwachte stand, meter, minuten). FICTIEF: verzonnen zinnen in de
# vorm van echte advertenties, zonder straat- of winkelnamen.
SUPERMARKT_ZINNEN = [
    ("Het appartement is gelegen boven een supermarkt.", "pand", None, None),
    ("Boven een grote supermarkt gelegen, met eigen entree.", "pand", None, None),
    ("In de plint van het gebouw zit een supermarkt.", "pand", None, None),
    ("De supermarkt bevindt zich op de begane grond van het complex.", "pand", None, None),
    ("In hetzelfde gebouw zit een supermarkt, handig voor de boodschappen.", "pand", None, None),
    ("Dit appartement ligt boven het winkelcentrum.", "pand", None, None),
    ("Onder het gebouw is een supermarkt gevestigd.", "pand", None, None),
    ("De supermarkt ligt om de hoek.", "hoek", None, None),
    ("Om de hoek vind je een supermarkt en een bakker.", "hoek", None, None),
    ("Supermarkt op de hoek, tramhalte voor de deur.", "hoek", None, None),
    ("Het winkelcentrum ligt letterlijk om de hoek.", "hoek", None, None),
    ("De woning ligt pal naast een supermarkt.", "hoek", None, None),
    ("Tegenover het complex ligt een supermarkt.", "hoek", None, None),
    ("Naast de deur zit een supermarkt.", "hoek", None, None),
    ("De super om de hoek is tot 22 uur open.", "hoek", None, None),
    ("Een supermarkt om de hoek, maar geen lift.", "hoek", None, None),
    ("Een supermarkt op 30 meter.", "hoek", 30, None),
    ("Op 50 meter een supermarkt.", "hoek", 50, None),
    ("Op 51 meter een supermarkt.", "loop", 51, None),
    ("Op ongeveer 300 meter ligt een supermarkt.", "loop", 300, None),
    ("Op nog geen 200 meter vind je een supermarkt.", "loop", 200, None),
    ("Supermarkt op 0,5 km.", "loop", 500, None),
    ("Een supermarkt op loopafstand.", "loop", None, None),
    ("Op loopafstand vindt u diverse winkels, scholen, sportverenigingen en een grote supermarkt.", "loop", None, None),
    ("Supermarkten liggen op 3 minuten lopen.", "loop", None, 3),
    ("Op 6 minuten lopen een supermarkt.", "loop", None, 6),
    ("De dagelijkse boodschappen doe je op loopafstand.", "loop", None, None),
    ("Op een paar minuten lopen zit een winkelcentrum.", "loop", None, None),
    ("Niet alleen de supermarkt ligt op loopafstand, ook het park.", "loop", None, None),
    ("De supermarkt is lopend bereikbaar.", "loop", None, None),
    # Telt niet: ontkend, te ver, niet lopen, iemand anders, plannen, vaag of niet over een supermarkt.
    ("Er is geen supermarkt om de hoek.", None, None, None),
    ("De supermarkt ligt niet op loopafstand.", None, None, None),
    ("De supermarkt ligt op 2 km.", None, None, None),
    ("Supermarkt op 0,6 km.", None, None, None),
    ("De supermarkt is op 10 minuten lopen.", None, None, None),
    ("Op 7 minuten lopen een supermarkt.", None, None, None),
    ("Op 5 minuten fietsen vind je een supermarkt.", None, None, None),
    ("Op loopafstand van het park; de supermarkt ligt op 2 km.", None, None, None),
    ("Op loopafstand van het strand, en de supermarkt bereik je in 5 minuten met de fiets.", None, None, None),
    ("Bij mijn vorige woning zat de supermarkt om de hoek.", None, None, None),
    ("De bovenburen hebben een winkel boven de supermarkt.", None, None, None),
    ("Er komt mogelijk een supermarkt in de plint.", None, None, None),
    ("De bakker naast de supermarkt bakt elke dag vers.", None, None, None),
    ("De supermarkt tegenover het station is groot.", None, None, None),
    ("Een super lichte woning met een super ligging.", None, None, None),
    ("Leuke winkels, cafés en restaurants op loopafstand.", None, None, None),
    ("De winkelstraat ligt om de hoek, met speciaalzaken, koffietentjes en restaurants.", None, None, None),
    ("Voor de dagelijkse boodschappen hoef je dus niet ver te reizen.", None, None, None),
    ("Het complex heeft een eigen parkeergarage en ligt nabij het winkelcentrum.", None, None, None),
    ("Op loopafstand van de gezellige markt en het centrum.", None, None, None),
    ("Een woning van 500 m2 op een kavel.", None, None, None),
    # Review 11 dec 2026: het minpunt alleen als de zin aantoonbaar over deze woning en een supermarkt gaat.
    # Een maat bij iets anders (tramhalte, park, parkeren), duizendtallen (1.200 m), verleden tijd en plannen:
    # geen minpunt. Bewust gemist (liever niets dan fout): Engels, "honderd meter", minuten zonder "lopen",
    # een ontkende en een bevestigde vondst in één zin, en de supermarkt in de plint van het naastgelegen complex.
    ('De supermarkt ligt op 5 minuten fietsen.', None, None, None),
    ('De supermarkt ligt op 10 minuten lopen.', None, None, None),
    ('De supermarkt ligt op 1,2 km.', None, None, None),
    ('Binnen 500 meter vindt u diverse winkels.', None, None, None),
    ('Op loopafstand van het station, de supermarkt en het park.', 'loop', None, None),
    ('De supermarkt bevindt zich op de hoek van de straat.', 'hoek', None, None),
    ('Boven de supermarkt woont de buurman.', None, None, None),
    ('Voorheen zat er een supermarkt in het pand.', None, None, None),
    ('Vrij uitzicht, geen bedrijvigheid.', None, None, None),
    ('Winkelcentrum op 800 meter.', None, None, None),
    ('Naast de supermarkt ligt het park, op 300 m.', None, None, None),
    ('Supermarkten: diverse op loopafstand.', 'loop', None, None),
    ('De dichtstbijzijnde supermarkt ligt op 3 minuten.', None, None, None),
    ('Supermarkt in de plint van het naastgelegen complex.', None, None, None),
    ('Laden en lossen vindt aan de achterzijde plaats.', None, None, None),
    ('De supermarkt ligt op 3 min.', None, None, None),
    ('De supermarkt ligt op 300m.', 'loop', 300, None),
    ('De supermarkt ligt op 0,3 km.', 'loop', 300, None),
    ('De supermarkt ligt op honderd meter.', None, None, None),
    ('De supermarkt is op loopafstand, de tramhalte op 50 m.', 'loop', None, None),
    ('Parkeren op 50 m van de supermarkt.', None, None, None),
    ('Op 50 meter de bushalte; de supermarkt op loopafstand.', 'loop', None, None),
    ('Supermarket around the corner.', None, None, None),
    ('Groceries within walking distance.', None, None, None),
    ('Op 2 minuten fietsen van de supermarkt.', None, None, None),
    ('De supermarkt is met de fiets op 5 minuten te bereiken.', None, None, None),
    ('Het appartement ligt naast een supermarkt.', 'hoek', None, None),
    ('De woning is gelegen boven een supermarkt.', 'pand', None, None),
    ('Om de hoek vindt u de supermarkt.', 'hoek', None, None),
    ('Tegenover het complex zit een grote supermarkt.', 'hoek', None, None),
    ('Het winkelcentrum ligt op 40 meter.', 'hoek', 40, None),
    ('Op 1.200 meter ligt de supermarkt.', None, None, None),
    ('De supermarkt ligt op 45 meter afstand van de tramhalte, en de woning op 2 km.', None, None, None),
    ('De tram stopt om de hoek en verder zijn er supermarkten in de buurt.', None, None, None),
    ('Het park ligt om de hoek, de supermarkt op 10 minuten fietsen.', None, None, None),
    ("In de straat is een supermarkt die 's ochtends bevoorraad wordt.", None, None, None),
    ('De supermarkt is binnen een paar minuten lopen bereikbaar.', 'loop', None, None),
    ('Er zit geen supermarkt om de hoek, maar wel op loopafstand.', None, None, None),
    ('De supermarkt op de hoek is onlangs gesloten.', None, None, None),
    ('Op 50 m afstand van het winkelcentrum ligt het station; het complex zelf ligt op 1 km.', None, None, None),
    ('Een super lichte woning op loopafstand van het centrum.', None, None, None),
    ('Supermarkt: 400 m.', 'loop', 400, None),
    ('De supermarkt ligt op 5 minuten.', None, None, None),
    ('De supermarkt ligt op 30 minuten lopen.', None, None, None),
    ('De supermarkt ligt op 15 minuten lopen.', None, None, None),
    ('De supermarkt ligt binnen enkele minuten lopen.', 'loop', None, None),
    ('Op 6 min. lopen van de supermarkt.', 'loop', None, 6),
    ("Op zo'n 5 minuten loopafstand ligt de supermarkt.", 'loop', None, 5),
    ('Er wordt een supermarkt gebouwd op 100 meter.', None, None, None),
    ('Op loopafstand van het strand; de supermarkt ligt op 2 km.', None, None, None),
    ('De supermarkt is niet op loopafstand.', None, None, None),
    ('Het voormalige supermarktpand is omgebouwd tot appartementen.', None, None, None),
    ('U woont op 20 meter van de supermarkt en op 200 meter van het park.', 'hoek', 20, None),
    ('Op 200 meter van het park en op 20 meter van de supermarkt.', 'hoek', 20, None),
    ('Op een steenworp afstand van de supermarkt.', 'loop', None, None),
    ('Supermarkt op de begane grond.', 'pand', None, None),
    ('De supermarkt aan de overkant.', 'hoek', None, None),
    ('De supermarkt aan de overkant van het kanaal.', None, None, None),
    ('De supermarkt ligt naast de deur van de buren.', None, None, None),
    ('De supermarkt ligt op 2.500 m.', None, None, None),
    ('Op ca. 1.100 meter ligt een supermarkt.', None, None, None),
    ('Een supermarkt op 1,2 km.', None, None, None),
    ('Het appartement ligt op 30 meter van de supermarkt.', 'hoek', 30, None),
    ('Het park ligt naast een supermarkt.', None, None, None),
    ('Naast een supermarkt vindt u ook een bakker op 1 km.', None, None, None),
    ('De supermarkt op de hoek van het winkelcentrum, op 2 km.', None, None, None),
    ('Vroeger zat de supermarkt om de hoek.', None, None, None),
    ('Er is een supermarkt gepland om de hoek.', None, None, None),
    ('De supermarkt is verdwenen, maar ligt nog op de hoek.', None, None, None),
    ('De supermarkt naast de deur was jarenlang een begrip.', None, None, None),
    ('Fietsenstalling naast de supermarkt.', None, None, None),
    ('Op 1.000 meter ligt een winkelcentrum.', None, None, None),
    ('Gelegen op 300 m van de supermarkt.', 'loop', 300, None),
    ('De tramhalte ligt op 50 m van de supermarkt.', None, None, None),
    ('Op 4 minuten lopen van het station ligt de supermarkt.', None, None, None),
]


def test_supermarkt() -> bool:
    print(f"test: supermarkt dichtbij uit de advertentietekst ({len(SUPERMARKT_ZINNEN)} zinnen) en het model")
    ok = True
    for zin, stand, meter, minuten in SUPERMARKT_ZINNEN:
        r = fb.supermarkt_tekst(zin)
        uit = (r["stand"], r["meter"], r["minuten"]) if r else (None, None, None)
        ok &= check(f"{zin!r}: {stand}", uit == (stand, meter, minuten), str(r))
    ok &= check("de sterkste vondst wint: pand boven loopafstand",
                fb.supermarkt_tekst("Supermarkt op loopafstand. Het appartement ligt boven een supermarkt.")["stand"] == "pand")
    ok &= check("maten: duizendtal voor decimaal",
                [fb._super_meter(g, e) for g, e in (("1.200", "m"), ("2.500", "meter"), ("1,2", "km"), ("0.5", "km"), ("300", "m"))]
                == [1200, 2500, 1200, 500, 300])
    ok &= check("lege of rare tekst: None", fb.supermarkt_tekst("") is None and fb.supermarkt_tekst(None) is None)
    meting = json.loads((Path(__file__).parent / "testdata" / "funda_detail" / "meting.json").read_text(encoding="utf-8"))
    ok &= check("meting 11 dec 2026: funda's detail-antwoord en market insights noemen geen supermarkt of afstand",
                not [k for k in meting["detail_sleutels"] + meting["market_insights_sleutels"]
                     if re.search(r"(?i)supermark|nearby|surround|distance|afstand|amenit|facilit", k)]
                and "ListingDescription.Description: str" in meting["detail_sleutels"])

    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    cfg = fb.laad_config(profiel)

    def b(tekst="", km="geen", status="ok", config=cfg):
        verr = {}
        if km != "geen":
            verr["kerncijfers"] = {"status": status, "data": None if status != "ok" else {"supermarkt_km": km, "jaar": 2024}}
        return fb.beoordeel(_minimaal(price=240000, living_area=70, description=tekst), None, [], [], profiel, config,
                            verr, vandaag=VANDAAG)

    def items(x):
        return [i for g in ("let_op", "info", "pluspunten", "onbekend") for i in x[g] if i["onderdeel"] == fb.SUPERMARKT]

    basis = b()
    dr = fb.STANDAARD["drempels"]
    ok &= check("standaard: 50 m, 500 m, 6 minuten, -0,5 en +0,25, gewicht 1, bereik -1 tot 0,5",
                (dr["supermarkt_let_op_m"], dr["supermarkt_loop_m"], dr["supermarkt_loop_min"], dr["supermarkt_punten"],
                 dr["supermarkt_loop_punten"]) == (50, 500, 6, -0.5, 0.25)
                and fb.STANDAARD["gewichten"][fb.SUPERMARKT] == 1
                and fb.STANDAARD["gewichten"]["_bereik"][fb.SUPERMARKT] == [-1.0, 0.5])
    for tekst, waarde in (("Gelegen boven een supermarkt.", "in hetzelfde pand"), ("De supermarkt ligt om de hoek.", "om de hoek"),
                          ("Een supermarkt op 50 meter.", "op 50 m")):
        x = b(tekst, km=0.4)
        its = items(x)
        ok &= check(f"{waarde}: één item, let op, -0,5, vraag naar laden en lossen, CBS alleen in de uitleg",
                    len(its) == 1 and its[0]["groep"] == "let_op" and its[0]["punten"] == -0.5 and its[0]["waarde"] == waarde
                    and its[0]["bron"] == "advertentie" and "laad- en lostijden" in its[0]["vraag"]
                    and "laadplek" in its[0]["vraag"] and its[0]["vraag"] in x["zelf_nagaan"]
                    and "0,4 km" in its[0]["uitleg"] and round(basis["score"] - x["score"], 2) == 0.5, str(its))
    for tekst, waarde in (("Een supermarkt op 51 meter.", "op 51 m"), ("Supermarkt op 500 meter.", "op 500 m"),
                          ("Supermarkt op loopafstand.", "op loopafstand"), ("Op 4 minuten lopen een supermarkt.", "op 4 min lopen")):
        x = b(tekst, km=1.2)
        its = items(x)
        ok &= check(f"{waarde}: één pluspunt +0,25",
                    len(its) == 1 and its[0]["groep"] == "plus" and its[0]["punten"] == 0.25 and its[0]["waarde"] == waarde
                    and its[0]["label"] == "Supermarkt in de buurt" and x["onderdelen"][fb.SUPERMARKT]["punten"] == 0.25
                    and x["score"] > basis["score"], str(its))
    x = b("Het winkelcentrum ligt om de hoek.")
    ok &= check("winkelcentrum om de hoek: let op met het woord winkelcentrum",
                items(x)[0]["label"] == "Winkelcentrum dichtbij" and items(x)[0]["waarde"] == "om de hoek"
                and "winkelcentrum" in items(x)[0]["vraag"])
    x = b("De dagelijkse boodschappen doe je op loopafstand.")
    ok &= check("boodschappen op loopafstand: pluspunt 'Winkels in de buurt', nooit een minpunt",
                items(x)[0]["label"] == "Winkels in de buurt" and items(x)[0]["punten"] == 0.25)
    for km in (0.0, 0.1, 0.4, 2.5):
        x = b(km=km)
        its = items(x)
        ok &= check(f"alleen CBS {km} km: informatief, 0 punten, score gelijk, in het blok van de omgeving",
                    len(its) == 1 and its[0]["groep"] == "info" and its[0]["punten"] == 0 and x["score"] == basis["score"]
                    and its[0]["waarde"] == f"gemiddeld {fb.nl(km)} km in de buurt" and its[0]["bron"] == "CBS 2024"
                    and "niets over deze woning" in its[0]["uitleg"] and fb.SUPERMARKT in fb.INFO_TONEN
                    and fb.SUPERMARKT not in x["onderdelen"], str(its))
    ok &= check("geen tekst en geen CBS: geen item, geen minpunt", items(basis) == [])
    for st in ("onbekend", "budget", "uit"):
        x = b(km=None, status=st)
        ok &= check(f"CBS {st}: geen item, niet in 'onbekend'", items(x) == [] and x["score"] == basis["score"])
    ok &= check("vreemde CBS-waarden: geen item", all(items(b(km=v)) == [] for v in (None, -99997, "0,4", True, [0.4])))
    ok &= check("vage zin: geen item, geen minpunt", items(b("Vlakbij diverse winkels en een supermarkt.", km=0.1))[0]["groep"] == "info")
    zwaar = fb.laad_config(dict(profiel, beoordeling={"drempels": {"supermarkt_let_op_m": 100, "supermarkt_punten": -1.0}}))
    uit_ = fb.laad_config(dict(profiel, beoordeling={"gewichten": {fb.SUPERMARKT: 0}}))
    ok &= check("instelbaar: drempel en punten",
                items(b("Een supermarkt op 80 meter.", config=zwaar))[0]["punten"] == -1.0
                and items(b("Een supermarkt op 80 meter."))[0]["punten"] == 0.25)
    ok &= check("instelbaar: gewicht 0 = alleen melden", b("De supermarkt ligt om de hoek.", config=uit_)["score"] == basis["score"]
                and items(b("De supermarkt ligt om de hoek.", config=uit_))[0]["groep"] == "let_op")
    ok &= check("label hooguit 24 en waarde hooguit 32 tekens, niets afgekapt",
                all(len(i["label"]) <= 24 and len(i["waarde"]) <= 32 and "…" not in i["label"] + i["waarde"]
                    for z, *_ in SUPERMARKT_ZINNEN for i in items(b(z, km=0.4))))
    return ok


def test_markt_eigen() -> bool:
    """Prijs per m² tegenover de buurt, uit de eigen mediaan (funda_sitemap_zoek.BuurtM2Prijzen): boven, onder,
    de stad als terugval, onbekend. De punten zijn die van voor 11 dec 2026: +0,5 en -0,5 vanaf 10%."""
    print("test: prijs per m² tegenover de eigen mediaan van de buurt")
    ok = True
    profiel = {"bruto_jaar": 62000, "eigen_inleg": 10000, "leeftijd": 30}
    cfg = fb.laad_config(profiel)
    bron = "eigen berekening uit funda's aanbod"

    def markt(markt_blok, prijs=240000, m2=60, **extra) -> list[dict]:
        d = _minimaal(price=prijs, living_area=m2, **extra)   # 4000 per m²
        d["_enrichment"] = {"market": markt_blok}
        b = fb.beoordeel(d, None, [], [], profiel, cfg, None, vandaag=VANDAAG)
        return [i for i in b["pluspunten"] + b["let_op"] + b["onbekend"] if i["onderdeel"] == "markt"]

    def blok(gem, niveau="buurt", aantal=9):
        return {"avg_asking_price_per_m2": gem, "aantal": aantal, "niveau": niveau, "bron": bron}

    onder = markt(blok(5000))
    ok &= check("20% onder de buurt: goed, +0,5, met bron en aantal in de uitleg",
                len(onder) == 1 and onder[0]["oordeel"] == "goed" and onder[0]["punten"] == 0.5
                and onder[0]["waarde"] == "20% onder de buurt" and onder[0]["bron"] == bron
                and "mediaan" in onder[0]["uitleg"] and "(9 woningen)" in onder[0]["uitleg"]
                and "geen transactieprijs en geen WOZ" in onder[0]["uitleg"], str(onder))
    boven = markt(blok(3500))
    ok &= check("14% boven de buurt: let op, -0,5",
                len(boven) == 1 and boven[0]["oordeel"] == "let_op" and boven[0]["punten"] == -0.5
                and boven[0]["waarde"] == "14% boven de buurt" and boven[0]["kort"] == "m²-prijs 14% boven buurt",
                str(boven))
    ok &= check("binnen 10%: geen item", markt(blok(4200)) == [] and markt(blok(3700)) == [])
    stad = markt(blok(5000, niveau="stad", aantal=140))
    ok &= check("terugval op de stad: dat staat in waarde, kort en uitleg",
                len(stad) == 1 and stad[0]["waarde"] == "20% onder de stad" and stad[0]["kort"] == "m²-prijs 20% onder stad"
                and "hele stad" in stad[0]["uitleg"] and "(140 woningen)" in stad[0]["uitleg"], str(stad))
    ok &= check("onbekend (geen waarde, geen blok, kapot): geen item en geen minpunt",
                markt({"avg_asking_price_per_m2": None}) == [] and markt(None) == [] and markt("x") == []
                and markt(blok(float("nan"))) == [] and markt(blok(True)) == [] and markt(blok(0)) == [])
    ok &= check("zonder vraagprijs: geen item (nooit rekenen met prijs 0)", markt(blok(5000), prijs=None) == [])
    ok &= check("kluswoning: lage m²-prijs is geen pluspunt", markt(blok(5000), is_fixer_upper=True) == [])
    return ok


def main() -> int:
    if "--schrijf-verwacht" in sys.argv:
        schrijf_verwacht()
        return 0
    resultaten = [test_leentoets(), test_kosten_koper_en_koopsom(), test_scenarios(), test_scenario_regels(),
                  test_geen_scenarionamen(), test_rente(), test_poort(),
                  test_harde_eisen(), test_score(), test_parsers(), test_ontkenningen(), test_vve_grens(), test_leefbaarometer_afronding(), test_erfpacht_fixronde(), test_erfpacht_ontkenning(), test_erfpacht_herkenning(), test_sortering(), test_contract(),
                  test_geen_bevolkingskenmerken(), test_verrijking_vormen(), test_rommelige_invoer(), test_fixture_verwachting(),
                  test_log_kenmerk_labels(), test_log_kenmerk_waarden(), test_kansen_en_info(), test_omgeving_items(), test_eerder_zonder_prijs(),
                  test_schuin_dak(), test_label_aanname(), test_binnenklimaat(), test_buurtnaam(), test_import_zonder_personal(),
                  test_school_dichtbij(), test_supermarkt(), test_markt_eigen()]
    print()
    if all(resultaten):
        print("Alle tests geslaagd.")
        return 0
    print("ER ZIJN TESTS GEFAALD.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
