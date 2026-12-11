"""Offline tests voor funda_verrijking. Geen netwerk nodig.

De parsers draaien op de ingekorte antwoorden die op 7 nov 2026 zijn gemeten
(testdata/verrijking/, op openbare plekken: het Plein en het stadhuis in Den Haag).
De runs door verrijk() gebruiken een nep-HTTP-functie die per host antwoordt met
die vormen, ingevuld voor de 13 fictieve woningen uit testdata/woningen.json.

Draaien: python test_funda_verrijking.py
"""

from __future__ import annotations

import copy
import json
import re
import sys
import urllib.parse
from datetime import date, timedelta
from pathlib import Path

import funda_verrijking as v

HIER = Path(__file__).resolve().parent
TD = HIER / "testdata" / "verrijking"
UA = "funda-dagelijkse-check/1.0 (+https://github.com/rpvos-dhg/Funda)"
VANDAAG = "2026-11-07"
STIL = lambda *_: None  # noqa: E731


def check(naam: str, ok: bool, extra: str = "") -> bool:
    print(f"  {'OK  ' if ok else 'FOUT'} {naam}{(' -> ' + extra) if extra and not ok else ''}")
    return ok


def fixture(naam: str):
    return json.loads((TD / naam).read_text(encoding="utf-8"))


def woningen() -> list[dict]:
    doc = json.loads((HIER / "testdata" / "woningen.json").read_text(encoding="utf-8"))
    return [copy.deepcopy(w["listing"]) for w in doc["woningen"]]


def dag(n: int) -> str:
    return (date.fromisoformat(VANDAAG) + timedelta(days=n)).isoformat()


def cfg(**verrijking) -> dict:
    basis = {"pauze_s": 0, "max_calls_per_run": 200}   # ruim, behalve in test_budget
    basis.update(verrijking)
    return {"verrijking": basis}


# ---------------------------------------------------------------- nep-web

class NepWeb:
    """Antwoordt per host in de gemeten vorm. Houdt elk verzoek bij."""

    def __init__(self, ws: list[dict]):
        self.ws = ws
        self.calls: list[str] = []
        self.headers: list[dict] = []
        self.status: dict[str, int] = {}          # host -> vaste status
        self.time_out: set[str] = set()           # hosts die nooit antwoorden
        self.robots: dict[str, tuple[int, bytes]] = {}
        self.kea: dict[str, tuple[float, float]] = {}      # global_id -> (verschilzetting, paalrot)
        self.geluid: dict[str, list] = {}                  # global_id -> 4 waarden
        self.pand: dict[str, int] = {}                     # global_id -> aantal_verblijfsobjecten
        self.lbm_extra = None
        self.gezicht: set[str] = set()                     # global_id's in een beschermd gezicht
        self.monument: dict[str, int] = {}                 # global_id -> rijksmonumenten op het punt
        self.klimaat: dict[str, tuple] = {}                # global_id -> (waterdiepte_klasse, kans, gridcode)
        self.lucht: dict[str, list] = {}                   # global_id -> [no2, pm25, groen]
        self.politie_leeg = False                          # buurt zonder rij in de politietabellen
        # Fundering en klimaat in één verzoek: wat de dienst met het gecombineerde verzoek doet.
        # None = gewoon; "400" en "xml" = de combinatie als geheel geweigerd; "zonder_fundering" en
        # "zonder_klimaat" = die lagen ontbreken in het antwoord; "klimaat_kapot" = onverwachte vorm.
        self.kea_combi: str | None = None
        self.kea_fund_leeg: set[str] = set()               # global_id's zonder kaartwaarde voor de fundering
        # Onderwijsgebouwen rond een woning: global_id -> [(meter ten noorden, gebruiksdoel, status)].
        self.school: dict[str, list] = {}
        buurten = sorted({w.get("neighbourhood") or "" for w in ws})
        self.code = {b: f"BU9{i:07d}" for i, b in enumerate(buurten)}

    def aantal(self, host: str | None = None, pad: str | None = None, bevat: str | None = None) -> int:
        n = 0
        for u in self.calls:
            d = urllib.parse.urlparse(u)
            if (host is None or d.hostname == host) and (pad is None or pad in d.path) and (bevat is None or bevat in u):
                n += 1
        return n

    def _bij(self, bbox: str) -> list[dict]:
        x1, y1, x2, y2 = (float(x) for x in bbox.split(","))
        return [w for w in self.ws if x1 <= w["longitude"] <= x2 and y1 <= w["latitude"] <= y2]

    def _midden(self, q: dict) -> dict | None:
        x1, y1, x2, y2 = (float(x) for x in q["bbox"][0].split(","))
        lon, lat = (x1 + x2) / 2, (y1 + y2) / 2
        for w in self.ws:
            if abs(w["latitude"] - lat) < 1e-5 and abs(w["longitude"] - lon) < 1e-5:
                return w
        return None

    @staticmethod
    def _gemeente(w: dict) -> str:
        return "Leidschendam-Voorburg" if "voorburg" in (w.get("city") or "").lower() else "'s-Gravenhage"

    def __call__(self, url: str, timeout=None, headers=None):
        self.calls.append(url)
        self.headers.append(dict(headers or {}))
        d = urllib.parse.urlparse(url)
        host, pad = d.hostname, d.path
        q = urllib.parse.parse_qs(d.query)
        if host in self.time_out:
            raise TimeoutError("nep")
        if pad == "/robots.txt":
            return self.robots.get(host, (404, b"niet gevonden"))
        if host in self.status:
            return self.status[host], b"{}"
        if host == "api.pdok.nl" and pad.endswith("/verblijfsobject/items") and "gebruiksdoel" in q:
            # Onderwijsgebouwen: de vorm van bag_onderwijs_stadhuis.json, op de gevraagde afstanden.
            basis = fixture("bag_onderwijs_stadhuis.json")
            sjabloon = basis["features"][0]
            w = self._midden(q)
            fs = []
            for i, (m, doel, status) in enumerate(self.school.get(str(w["global_id"]), []) if w else []):
                f = copy.deepcopy(sjabloon)
                f["properties"].update({"gebruiksdoel": doel, "status": status,
                                        "pand.href": [v.BAG_PAND_PREFIX + f"school-{i}"]})
                f["geometry"]["coordinates"] = [w["longitude"], w["latitude"] + m / 111_320]
                fs.append(f)
            basis["features"], basis["numberReturned"] = fs, len(fs)
            return 200, json.dumps(basis).encode()
        if host == "api.pdok.nl" and pad.endswith("/verblijfsobject/items"):
            basis = fixture("bag_verblijfsobject_bbox.json")
            sjabloon = basis["features"][0]
            fs = []
            for w in self._bij(q["bbox"][0]):
                f = copy.deepcopy(sjabloon)
                p = f["properties"]
                p.update({"postcode": w["postcode"].replace(" ", ""), "huisnummer": int(w["house_number"]),
                          "huisletter": None, "toevoeging": w.get("house_number_ext") or None,
                          "gebruiksdoel": "woonfunctie",
                          "pand.href": [v.BAG_PAND_PREFIX + f"pand-{w['global_id']}"]})
                fs.append(f)
            basis["features"], basis["numberReturned"] = fs, len(fs)
            return 200, json.dumps(basis).encode()
        if host == "api.pdok.nl" and "/pand/items/pand-" in pad:
            gid = pad.rsplit("pand-", 1)[1]
            w = next(x for x in self.ws if str(x["global_id"]) == gid)
            p = fixture("bag_pand.json")
            p["properties"]["bouwjaar"] = w.get("construction_year")
            p["properties"]["aantal_verblijfsobjecten"] = self.pand.get(gid, 12)
            p["properties"]["gebruiksdoel"] = "woonfunctie"
            return 200, json.dumps(p).encode()
        if host == "api.pdok.nl" and "/wijken-en-buurten-2024/" in pad and pad.endswith("/buurten/items"):
            b = fixture("pdok_buurt.json")
            w = self._midden(q)
            if w is None:
                b["features"] = []
            else:
                pr = b["features"][0]["properties"]
                pr["buurtcode"] = self.code[w.get("neighbourhood") or ""]
                pr["buurtnaam"] = w.get("neighbourhood")
                pr["gemeentenaam"] = self._gemeente(w)
            return 200, json.dumps(b).encode()
        if host == "api.pdok.nl" and pad.endswith("/gemeenten/items"):
            g = fixture("pdok_gemeente.json")
            for f in g["features"]:
                f["properties"]["gemeentecode"] = q["gemeentecode"][0]
            return 200, json.dumps(g).encode()
        if host == "api.pdok.nl" and pad.endswith("/rce_inspire_polygons/items"):
            r = fixture("rce_polygons.json")
            w = self._midden(q)
            if not (w and str(w["global_id"]) in self.gezicht):
                r["features"] = []
            return 200, json.dumps(r).encode()
        if host == "api.pdok.nl" and pad.endswith("/rce_inspire_points/items"):
            r = fixture("rce_points.json")
            w = self._midden(q)
            n = self.monument.get(str(w["global_id"]), 0) if w else 0
            r["features"] = r["features"][:n]
            for f in r["features"]:
                f["geometry"]["coordinates"] = [w["longitude"] + 0.0001, w["latitude"]]     # ~7 m verderop
            return 200, json.dumps(r).encode()
        if host == "cas.cloud.sogelink.com":
            # De features per gevraagde laag achter elkaar, in de volgorde van het verzoek: de vorm van
            # de gemeten antwoorden met meerdere lagen (en van kea_gecombineerd_getfeatureinfo.json).
            lagen = q["layers"][0].split(",")
            fund, klim = list(v.KEA_LAGEN.values()), list(v.KEA_KLIMAAT_LAGEN.values())
            combi = any(x in fund for x in lagen) and any(x in klim for x in lagen)
            if combi and self.kea_combi == "400":
                return 400, b"{}"
            if combi and self.kea_combi == "xml":
                return 200, b"<ServiceExceptionReport/>"
            f, k = fixture("kea_getfeatureinfo.json"), fixture("kea_klimaat_getfeatureinfo.json")
            w = self._midden(q)
            gid = str(w["global_id"]) if w else ""
            vz, pr = self.kea.get(gid, (1.2, 0.1))
            diepte, kans, grond = self.klimaat.get(gid, ("0 tot 2 cm", 0, 5))
            f["features"][0]["properties"]["sterke_c_1"] = vz
            f["features"][1]["properties"]["sterke_c_2"] = pr
            k["features"][0]["properties"]["waterdiepte_klasse"] = diepte
            k["features"][1]["properties"]["GRAY_INDEX"] = kans
            k["features"][2]["properties"]["gridcode"] = grond
            if combi and self.kea_combi == "klimaat_kapot":
                for x in k["features"]:
                    x["properties"] = ["kapot"]
            per_laag = dict(zip(fund, f["features"]))
            per_laag.update(zip(klim, k["features"]))
            if gid in self.kea_fund_leeg or (combi and self.kea_combi == "zonder_fundering"):
                per_laag = {n: x for n, x in per_laag.items() if n not in fund}
            if combi and self.kea_combi == "zonder_klimaat":
                per_laag = {n: x for n, x in per_laag.items() if n not in klim}
            k["features"] = [per_laag[n] for n in lagen if n in per_laag]
            k["numberReturned"] = len(k["features"])
            return 200, json.dumps(k).encode()
        if host == "data.rivm.nl" and "rivm_nsl_" in q["layers"][0]:
            r = fixture("rivm_lucht_getfeatureinfo.json")
            w = self._midden(q)
            waarden = self.lucht.get(str(w["global_id"]), [14.2, 7.9, 31]) if w else [14.2, 7.9, 31]
            for f, x in zip(r["features"], waarden):
                f["properties"]["GRAY_INDEX"] = x
            return 200, json.dumps(r).encode()
        if host == "dataderden.cbs.nl" and ("/47018NED/" in pad or "/47024NED/" in pad):
            c = fixture("cbs_47018ned_buurt.json" if "/47018NED/" in pad else "cbs_47024ned_buurt.json")
            code = re.search(r"WijkenEnBuurten eq '([^']+)'", q["$filter"][0]).group(1)
            for r in c["value"]:
                if r["WijkenEnBuurten"].startswith("BU"):
                    r["WijkenEnBuurten"] = code
            if self.politie_leeg:
                c["value"] = [r for r in c["value"] if not r["WijkenEnBuurten"].startswith("BU")]
            return 200, json.dumps(c).encode()
        if host == "data.rivm.nl":
            r = fixture("rivm_getfeatureinfo.json")
            w = self._midden(q)
            waarden = self.geluid.get(str(w["global_id"]), [48, 39, -9999, -9999]) if w else [44, 36, 34, 22]
            for f, x in zip(r["features"], waarden):
                f["properties"]["GRAY_INDEX"] = x
            return 200, json.dumps(r).encode()
        if host == "geo.leefbaarometer.nl":
            gem = re.search(r"gemeente='(.*)'$", q["cql_filter"][0]).group(1).replace("''", "'")
            sjabloon = fixture("leefbaarometer_buurtscore24.json")
            f0 = sjabloon["features"][0]
            fs = []
            for buurt, code in self.code.items():
                ws = [w for w in self.ws if (w.get("neighbourhood") or "") == buurt]
                if not ws or self._gemeente(ws[0]) != gem:
                    continue
                f = copy.deepcopy(f0)
                f["properties"].update({"id": code, "gemeente": gem, "kscore": 7})
                if self.lbm_extra:
                    f["properties"].update(self.lbm_extra)
                fs.append(f)
            sjabloon["features"] = fs
            return 200, json.dumps(sjabloon).encode()
        if host == "dataderden.cbs.nl":
            c = fixture("cbs_50150ned_buurt.json")
            code = re.search(r"WijkenEnBuurten eq '([^']+)'", q["$filter"][0]).group(1)
            for r in c["value"]:
                r["WijkenEnBuurten"] = code
            return 200, json.dumps(c).encode()
        return 404, b"{}"


# ---------------------------------------------------------------- tests

def test_parsers() -> bool:
    print("Parsers op de gemeten antwoorden")
    ok = True
    vbo, panden = v.bag_kies(fixture("bag_verblijfsobject_bbox.json"), "2511BT", "70", "")
    ok &= check("BAG: verblijfsobject gekozen op postcode en huisnummer",
                vbo is not None and vbo["gebruiksdoel"] == "kantoorfunctie" and len(panden) == 1)
    pand = v.bag_pand_velden(fixture("bag_pand.json"), vbo)
    ok &= check("BAG: bouwjaar en aantal verblijfsobjecten uit het pand",
                pand == {"bouwjaar": 1995, "aantal_vbo_pand": 16, "gebruiksdoel": "kantoorfunctie",
                         "gebruiksdoel_pand": "bijeenkomstfunctie,industriefunctie,kantoorfunctie,winkelfunctie"},
                str(pand))
    ok &= check("BAG: huisletter F telt niet als hetzelfde adres zonder toevoeging",
                v.bag_kies(fixture("bag_verblijfsobject_bbox.json"), "2511BT", "70", "F")[0] is None)
    ok &= check("Klimaateffectatlas: 1,18 = laag, 0,09 = zeer laag",
                v.kea_parse(fixture("kea_getfeatureinfo.json")) == {"verschilzetting": "laag", "paalrot": "zeer laag"})
    ok &= check("RIVM: vier lagen in vaste volgorde",
                v.rivm_parse(fixture("rivm_getfeatureinfo.json"))
                == {"lden_weg": 44, "lnight_weg": 36, "lden_trein": 34, "lnight_trein": 22})
    ok &= check("PDOK-buurt: alleen buurtcode, buurtnaam, gemeentenaam",
                v.pdok_buurt_parse(fixture("pdok_buurt.json"))
                == {"buurtcode": "BU05182812", "buurtnaam": "Voorhout", "gemeentenaam": "'s-Gravenhage"})
    lbm = v.lbm_parse(fixture("leefbaarometer_buurtscore24.json"))
    ok &= check("Leefbaarometer: per buurtcode, alleen de acht velden",
                set(lbm["BU05182812"]) == set(v.VELDEN["leefbaarometer"]) and lbm["BU05182812"]["kscore"] == 9)
    tv = v.cbs_tevreden_parse(fixture("cbs_50150ned_buurt.json"))
    ok &= check("CBS 50150NED: waarde en 95%-marge",
                tv == {"tevreden_woonomgeving": 87.1, "tevreden_woonomgeving_min": 83.8,
                       "tevreden_woonomgeving_max": 91.6, "tevreden_woning": 86.0}, str(tv))
    leeftijd = {r["Key"]: r["Title"] for r in fixture("cbs_50150ned_leeftijd.json")["value"]}
    ok &= check("CBS-code 18 jaar of ouder klopt met de meting",
                leeftijd.get(v.CBS_LEEFTIJD_18PLUS) == "18 jaar of ouder")
    # De klassegrenzen in de code moeten gelijk zijn aan de legenda van de WMS.
    for soort in ("verschilzetting", "paalrot"):
        regels = fixture(f"kea_legenda_{soort}.json")["Legend"][0]["rules"]
        grenzen = [float(re.findall(r"<= '([0-9.]+)'", r["filter"])[0]) for r in regels]
        namen = [r["name"].lower() for r in regels]
        code = v.KEA_KLASSEN[soort]
        ok &= check(f"legenda {soort}: grenzen en namen gelijk aan de code",
                    namen == [n for _, n in code] and all(abs(a - b) < 1e-6 for a, b in zip(grenzen[:-1], [g for g, _ in code][:-1])),
                    f"{grenzen} {namen}")
        ok &= check(f"legenda {soort}: grenswaarde valt in de lagere klasse",
                    v.kea_klasse(soort, grenzen[0]) == namen[0] and v.kea_klasse(soort, grenzen[0] + 0.01) == namen[1])
    ok &= check("Laagnamen KEA en RIVM zoals gemeten",
                v.KEA_LAGEN["verschilzetting"] == "risicoverschilzetting_2050hoog"
                and dict(v.RIVM_LAGEN)["lnight_trein"] == "rivm_20250101_Geluid_lnight_treinverkeer_2023")
    return ok


def test_nieuwe_parsers() -> bool:
    print("Parsers van de bronnen van 18 nov 2026 op de gemeten antwoorden")
    ok = True
    kern = v.pdok_kern_parse(fixture("pdok_buurt.json"), "BU05182812")
    ok &= check("kerncijfers: WOZ, koop en huur, afstanden, aantal woningen, gemeentecode",
                kern["woz"] == 523 and kern["koop_pct"] == 27 and kern["huur_pct"] == 72 and kern["corporatie_pct"] == 8
                and kern["meergezins_pct"] == 87 and kern["stadsverwarming_pct"] == 10 and kern["aardgasvrij_pct"] == 11
                and kern["supermarkt_km"] == 0.6 and kern["treinstation_km"] == 1.3 and kern["huisarts_km"] == 1
                and kern["woningen"] == 1911 and kern["gemeentecode"] == "GM0518", str(kern))
    ok &= check("kerncijfers: alleen de allowlist", set(kern) == set(v.VELDEN["kerncijfers"]))
    mist = fixture("pdok_buurt.json")
    mist["features"][0]["properties"].update({"gemiddelde_woningwaarde": -99997, "percentage_koopwoningen": -99995})
    k2 = v.pdok_kern_parse(mist)
    ok &= check("missende waarde (-99997 en verwante codes) = None", k2["woz"] is None and k2["koop_pct"] is None
                and k2["huur_pct"] == 72)
    for veld in v.KERN_PDOK.values():
        mist["features"][0]["properties"][veld] = -99997
    ok &= check("alles missend = fout (onbekend)", _gooit(lambda: v.pdok_kern_parse(mist), v.BronFout))
    ok &= check("andere buurt dan gevraagd = fout", _gooit(lambda: v.pdok_kern_parse(fixture("pdok_buurt.json"), "BU00000000"), v.BronFout))
    ok &= check("gemeente: grootste geldige woningvoorraad (het watervlak telt niet)",
                v.pdok_gemeente_parse(fixture("pdok_gemeente.json"), "GM0518") == {"woningen": 272242})
    md = v.politie_parse(fixture("cbs_47018ned_buurt.json"), "SoortMisdrijf", "GeregistreerdeMisdrijven_1",
                         v.MISDRIJF_CODES, "BU05182812")
    ok &= check("47018NED: buurt en gemeente uit één antwoord",
                md == {"jaar": 2025, "misdrijven": 952, "gem_misdrijven": 39880, "woninginbraak": 2,
                       "gem_woninginbraak": 617, "vernieling": 79, "gem_vernieling": 3617}, str(md))
    ov = v.politie_parse(fixture("cbs_47024ned_buurt.json"), "Overlast", "GeregistreerdeOverlast_1",
                         v.OVERLAST_CODES, "BU05182812")
    ok &= check("47024NED: totaal overlast, de andere soorten worden niet gelezen",
                ov == {"jaar": 2025, "overlast": 444, "gem_overlast": 22833}, str(ov))
    soorten = {r["Key"].strip(): r["Title"] for r in fixture("cbs_47018ned_soortmisdrijf.json")["value"]}
    ok &= check("codes van de misdrijven kloppen met de metadata",
                soorten["0.0.0"] == "Totaal misdrijven" and "inbraak woning" in soorten["1.1.1"]
                and "Vernieling" in soorten["2.2.1"] and set(v.MISDRIJF_CODES) <= set(soorten))
    overlast = {r["Key"].strip(): r["Title"] for r in fixture("cbs_47024ned_overlast.json")["value"]}
    ok &= check("code van de overlast klopt met de metadata", overlast["0.0.0"] == "Totaal registraties overlast")
    url = v._politie_url(v.CBS_MISDRIJVEN, "SoortMisdrijf", "GeregistreerdeMisdrijven_1", v.MISDRIJF_CODES,
                         "BU05182812", "GM0518")
    ok &= check("politie-URL: buurt, gemeente, jaar 2025 en sleutels van zes tekens",
                all(t in urllib.parse.unquote(url) for t in ("WijkenEnBuurten eq 'BU05182812'", "startswith(WijkenEnBuurten,'GM0518')",
                                                             "Perioden eq '2025JJ00'", "SoortMisdrijf eq '1.1.1 '")), url)
    lu = v.lucht_parse(fixture("rivm_lucht_getfeatureinfo.json"))
    ok &= check("RIVM lucht en groen: NO2 18,3, PM2,5 8,7, groen 16%", lu == {"no2": 18.3, "pm25": 8.7, "groen_pct": 16}, str(lu))
    r = fixture("rivm_lucht_getfeatureinfo.json")
    r["features"][0]["properties"]["GRAY_INDEX"] = -9999
    ok &= check("lucht: buiten de kaart = None voor die laag", v.lucht_parse(r)["no2"] is None and v.lucht_parse(r)["pm25"] == 8.7)
    ok &= check("lucht: te weinig lagen = fout", _gooit(lambda: v.lucht_parse({"features": r["features"][:2]}), v.BronFout))
    groen = [e["label"] for e in fixture("rivm_legenda_groen.json")["Legend"][0]["rules"][0]["symbolizers"][0]["Raster"]["colormap"]["entries"]]
    ok &= check("legenda groen: percentage binnen 500 meter", groen[:2] == ["Gemiddeld oppervlak groen (%)", "binnen 500 meter"])
    kl = v.klimaat_parse(fixture("kea_klimaat_getfeatureinfo.json"))
    ok &= check("klimaat: wateroverlast zeer hoog, overstromingskans 0 = geen klasse, grondwater 5",
                kl == {"wateroverlast": "zeer hoog", "waterdiepte": "meer dan 30 cm", "overstromingskans": None,
                       "grondwater": 5}, str(kl))
    ok &= check("klimaat: geen pand op het punt = None, geen fout",
                v.klimaat_parse({"features": []}) == {k: None for k in v.VELDEN["klimaat"]})
    ok &= check("klimaat: antwoord zonder features = fout", _gooit(lambda: v.klimaat_parse({"fout": 1}), v.BronFout))
    regels = fixture("kea_legenda_wateroverlast.json")["Legend"][0]["rules"]
    legenda = {re.search(r"= '([^']+)'", x["filter"]).group(1): x["name"].lower() for x in regels}
    legenda.pop("Onbekend")
    legenda["0 tot 2 cm"] = "geen"                      # legenda: "Geen hinderlijke waterdiepte"
    ok &= check("legenda wateroverlast: klassen gelijk aan de code", legenda == v.KEA_WATERDIEPTE, str(legenda))
    kansen = fixture("kea_legenda_overstromingskans.json")["Legend"][0]["rules"][0]["symbolizers"][0]["Raster"]["colormap"]["entries"]
    ok &= check("legenda overstromingskans: klassen 1 tot 5, van extreem klein naar groot",
                [e["quantity"] for e in kansen] == ["1", "2", "3", "4", "5"] and kansen[0]["label"].startswith("Extreem kleine kans")
                and kansen[4]["label"].startswith("Grote kans"))
    gw = {re.search(r"'(\d)'", x["filter"]).group(1): x["name"] for x in fixture("kea_legenda_grondwater.json")["Legend"][0]["rules"]}
    ok &= check("legenda grondwater: gridcode 1 tot 5", gw["1"] == "Kleine toename kans" and gw["4"] == "Zeer grote toename kans"
                and gw["5"].startswith("Kleine kans"))
    ok &= check("beschermd gezicht: naam en jaar van aanwijzing",
                v.gezicht_parse(fixture("rce_polygons.json")) == {"gezicht": "'s-Gravenhage - Binnenhof e.o.", "gezicht_sinds": 1971})
    ok &= check("geen gezicht op het punt", v.gezicht_parse({"features": []}) == {"gezicht": None, "gezicht_sinds": None})
    pts = fixture("rce_points.json")
    ok &= check("rijksmonumenten: alleen punten binnen 25 m tellen",
                v.monument_parse(pts, 52.08043555, 4.31445058) == 1 and v.monument_parse(pts, 52.0804, 4.3142) == 3
                and v.monument_parse(pts, 52.09, 4.31) == 0)
    return ok


def test_nieuwe_bronnen_run() -> bool:
    print("Nieuwe bronnen door verrijk(): goed antwoord, missende waarde, weigering, time-out")
    ws = woningen()[:3]
    gid = [str(w["global_id"]) for w in ws]
    web = NepWeb(ws)
    web.gezicht.add(gid[0])
    web.monument[gid[0]] = 2
    web.klimaat[gid[1]] = ("20 tot 30 cm", 4, 3)
    web.lucht[gid[2]] = [-9999, -9999, -9999]
    cache: dict = {}
    uit = v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=STIL)
    a, b, c = (uit[g] for g in gid)
    vh = a["veiligheid"]["data"]
    ok = check("veiligheid: per 1.000 woningen, buurt en gemeente",
               vh == {"jaar": 2025, "misdrijven_per_1000": 498.2, "woninginbraak_per_1000": 1.0, "vernieling_per_1000": 41.3,
                      "overlast_per_1000": 232.3, "gem_misdrijven_per_1000": 146.5, "gem_woninginbraak_per_1000": 2.3,
                      "gem_vernieling_per_1000": 13.3, "gem_overlast_per_1000": 83.9}, str(vh))
    ok &= check("kerncijfers: met jaar, zonder aantal woningen en gemeentecode",
                a["kerncijfers"]["data"]["woz"] == 523 and a["kerncijfers"]["data"]["jaar"] == 2024
                and "woningen" not in a["kerncijfers"]["data"] and "gemeentecode" not in a["kerncijfers"]["data"])
    ok &= check("lucht ok met drie waarden", a["lucht"]["data"] == {"no2": 14.2, "pm25": 7.9, "groen_pct": 31})
    ok &= check("lucht: alles buiten de kaart = onbekend met reden",
                c["lucht"]["status"] == "onbekend" and "kaartwaarde" in (c["lucht"]["reden"] or ""))
    ok &= check("klimaat: klassen uit het antwoord",
                b["klimaat"]["data"] == {"wateroverlast": "hoog", "waterdiepte": "20 tot 30 cm", "overstromingskans": 4,
                                         "grondwater": 3}, str(b["klimaat"]["data"]))
    ok &= check("erfgoed: gezicht en monumenten, of geen van beide",
                a["erfgoed"]["data"] == {"gezicht": "'s-Gravenhage - Binnenhof e.o.", "gezicht_sinds": 1971, "monumenten_dichtbij": 2}
                and b["erfgoed"]["data"] == {"gezicht": None, "gezicht_sinds": None, "monumenten_dichtbij": 0})
    ok &= check("cachesleutels: buurtgegevens per buurtcode, puntgegevens per gehasht punt",
                all(re.fullmatch(r"BU\d{8}", k) for s_ in ("kerncijfers", "misdrijven", "overlast") for k in cache[s_])
                and all(re.fullmatch(r"pt:[0-9a-f]{20}", k) for s_ in ("lucht", "klimaat", "erfgoed") for k in cache[s_])
                and list(cache["gemeente"]) == ["GM0518"])
    # Oude cache: buurtcode van voor 18 nov 2026, zonder kerncijfers. Eén PDOK-verzoek per buurt haalt ze op.
    oud = {"buurtcode": copy.deepcopy(cache["buurtcode"]), "robots": copy.deepcopy(cache["robots"])}
    web_oud = NepWeb(ws)
    uit_oud = v.verrijk(ws, oud, cfg(bronnen={"lucht": False, "klimaat": False, "erfgoed": False, "bag": False,
                                              "geluid": False, "fundering": False}), VANDAAG, http=web_oud, ua=UA, log=STIL)
    ok &= check("oude buurtcode in de cache: kerncijfers alsnog opgehaald, één verzoek per buurt",
                {x["kerncijfers"]["status"] for x in uit_oud.values()} == {"ok"}
                and web_oud.aantal("api.pdok.nl", "/buurten/items") == len(oud["kerncijfers"]))
    # Buurt zonder rij in de politietabellen
    web2 = NepWeb(ws)
    web2.politie_leeg = True
    uit2 = v.verrijk(ws, {}, cfg(), VANDAAG, http=web2, ua=UA, log=STIL)
    ok &= check("geen politiecijfers voor de buurt = onbekend, de rest ok",
                {x["veiligheid"]["status"] for x in uit2.values()} == {"onbekend"}
                and {x["kerncijfers"]["status"] for x in uit2.values()} == {"ok"})
    # Te weinig woningen: geen cijfer per 1.000
    klein = fixture("pdok_buurt.json")
    web3 = NepWeb(ws)
    orig3 = web3.__call__

    def kleine_buurt(url, timeout=None, headers=None):
        st, body = orig3(url, timeout=timeout, headers=headers)
        if "/buurten/items" in url:
            d = json.loads(body)
            for f in d["features"]:
                f["properties"]["woningvoorraad"] = 40
            body = json.dumps(d).encode()
        return st, body
    uit3 = v.verrijk(ws, {}, cfg(), VANDAAG, http=kleine_buurt, ua=UA, log=STIL)
    ok &= check("minder dan 100 woningen: veiligheid onbekend, geen verzoek naar de politietabellen",
                {x["veiligheid"]["status"] for x in uit3.values()} == {"onbekend"} and web3.aantal(bevat="47018NED") == 0
                and klein is not None)
    # Weigering: 403 van dataderden stopt de host; kerncijfers (PDOK) blijven.
    web4 = NepWeb(ws)
    web4.status["dataderden.cbs.nl"] = 403
    c4: dict = {}
    uit4 = v.verrijk(ws, c4, cfg(), VANDAAG, http=web4, ua=UA, log=STIL)
    ok &= check("403: veiligheid onbekend, één verzoek, weigering een dag bewaard",
                {x["veiligheid"]["status"] for x in uit4.values()} == {"onbekend"}
                and web4.aantal("dataderden.cbs.nl") - web4.aantal("dataderden.cbs.nl", "/robots.txt") == 1
                and c4["verrijking_weigering"]["dataderden.cbs.nl"]["status"] == 403)
    ok &= check("403: geen woning minder, kerncijfers ok", len(uit4) == len(ws)
                and {x["kerncijfers"]["status"] for x in uit4.values()} == {"ok"})
    for code in (401, 429, 500):
        webx = NepWeb(ws)
        webx.status["cas.cloud.sogelink.com"] = code
        uitx = v.verrijk(ws, {}, cfg(), VANDAAG, http=webx, ua=UA, log=STIL)
        ok &= check(f"{code} van de Klimaateffectatlas: klimaat onbekend na één verzoek",
                    {x["klimaat"]["status"] for x in uitx.values()} == {"onbekend"}
                    and webx.aantal("cas.cloud.sogelink.com", "/public/") == 1)
    # Time-out: onbekend, fout in de cache, de run gaat door.
    web5 = NepWeb(ws)
    web5.time_out.add("data.rivm.nl")
    c5: dict = {"robots": {"data.rivm.nl": {"fetched": VANDAAG, "data": {"regels": []}}}}
    uit5 = v.verrijk(ws, c5, cfg(bronnen={"geluid": False}), VANDAAG, http=web5, ua=UA, log=STIL)
    ok &= check("time-out: lucht onbekend, fout in de cache, erfgoed en klimaat ok",
                {x["lucht"]["status"] for x in uit5.values()} == {"onbekend"} and any(e.get("fout") for e in c5["lucht"].values())
                and {x["erfgoed"]["status"] for x in uit5.values()} == {"ok"} == {x["klimaat"]["status"] for x in uit5.values()})
    # robots.txt die de politietabellen verbiedt: geen verzoek, nooit omzeilen.
    web6 = NepWeb(ws)
    web6.robots["dataderden.cbs.nl"] = (200, b"User-agent: *\nDisallow: /ODataApi/\n")
    uit6 = v.verrijk(ws, {}, cfg(bronnen={"tevredenheid": False}), VANDAAG, http=web6, ua=UA, log=STIL)
    ok &= check("robots.txt verbiedt het pad: geen verzoek, veiligheid onbekend",
                web6.aantal("dataderden.cbs.nl") == 1 and {x["veiligheid"]["status"] for x in uit6.values()} == {"onbekend"})
    # Laagnaam verdwenen: de WMS geeft XML in plaats van JSON.
    web7 = NepWeb(ws)
    orig7 = web7.__call__

    def laag_weg(url, timeout=None, headers=None):
        if "rivm_nsl_" in url:
            web7.calls.append(url)
            return 200, b"<ServiceExceptionReport>LayerNotDefined</ServiceExceptionReport>"
        return orig7(url, timeout=timeout, headers=headers)
    uit7 = v.verrijk(ws, {}, cfg(), VANDAAG, http=laag_weg, ua=UA, log=STIL)
    ok &= check("verdwenen jaargang van een RIVM-laag: lucht onbekend, geluid gewoon ok",
                {x["lucht"]["status"] for x in uit7.values()} == {"onbekend"} and {x["geluid"]["status"] for x in uit7.values()} == {"ok"})
    return ok


def test_geen_bevolkingsveld() -> bool:
    print("Geen bevolkingskenmerk in cache, uitvoer of beoordeling; het aantal woningen alleen als noemer")
    import funda_beoordeling as fb
    ws = woningen()
    web = NepWeb(ws)
    cache: dict = {}
    logs: list[str] = []
    uit = v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=logs.append)
    buurt = fixture("pdok_buurt.json")["features"][0]["properties"]
    gem = fixture("pdok_gemeente.json")["features"][0]["properties"]
    verboden = [k for k in list(buurt) + list(gem) if re.search(
        r"herkomst|inkomen|inwoner|opleiding|huishoud|uitkering|personen|geb_buiten|kinderen", k)]
    ok = check("de fixtures bevatten bevolkingsvelden (anders test dit niets)", len(verboden) >= 9, str(verboden))
    ok &= check("geen van die velden staat in KERN_PDOK", not set(verboden) & set(v.KERN_PDOK.values()))
    beoordelingen = [fb.beoordeel({"title": "Teststraat 1", "city": "Den Haag", "price": 250000, "living_area": 70},
                                  None, [], [], {"bruto_jaar": 62000, "eigen_inleg": 20000, "leeftijd": 30}, None, x,
                                  vandaag=VANDAAG) for x in uit.values()]
    # Van de beoordeling de items die uit de verrijking komen (de woonlasten noemen het eigen inkomen als norm).
    items = [i for b in beoordelingen for groep in ("let_op", "pluspunten", "info", "onbekend") for i in b[groep]
             if i["onderdeel"] in (fb.OMGEVING, "buurt", "geluid", "vve", "fundering")]
    ok &= check("de beoordelingen bevatten items uit de nieuwe bronnen",
                sum(1 for i in items if i["onderdeel"] == fb.OMGEVING) >= 10 * len(ws))
    tekst = json.dumps(cache) + json.dumps(uit) + json.dumps(items, default=str) + "\n".join(logs)
    for woord in ("herkomst", "inkomen", "inwoner", "opleiding", "huishoud", "uitkering", "personen_", "geb_buiten",
                  "kinderen", "identificatie_bag", "leeftijd", "nationaliteit"):
        ok &= check(f"'{woord}' nergens", woord not in tekst)
    ok &= check("het aantal woningen staat alleen in de cache (kerncijfers en gemeente), niet in de uitvoer",
                all("woningen" not in (x["kerncijfers"]["data"] or {}) and "woningen" not in (x["veiligheid"]["data"] or {})
                    for x in uit.values())
                and all("woningen" in e["data"] for e in cache["kerncijfers"].values()))
    rapport = json.dumps(beoordelingen, default=str) + "\n".join(logs)
    ok &= check("het aantal woningen (1911, 272242) staat niet in de beoordeling of de log",
                "1911" not in rapport and "1.911" not in rapport and "272242" not in rapport and "272.242" not in rapport)
    for sectie in ("kerncijfers", "gemeente", "misdrijven", "overlast", "lucht", "klimaat", "erfgoed"):
        ok &= check(f"cache {sectie} binnen de allowlist",
                    all(set(e["data"]) <= set(v.VELDEN[sectie]) for e in cache[sectie].values() if isinstance(e.get("data"), dict)))
    ok &= check("cache_schrijf weigert een bevolkingsveld in de kerncijfers",
                _gooit(lambda: v.cache_schrijf({}, "kerncijfers", "BU1", VANDAAG, data={"woz": 1, "aantal_inwoners": 2}), ValueError))
    return ok


def test_gray_index() -> bool:
    print("GRAY_INDEX -9999 is onder de kaartgrens, geen fout")
    r = fixture("rivm_getfeatureinfo.json")
    r["features"][2]["properties"]["GRAY_INDEX"] = -9999
    r["features"][3]["properties"]["GRAY_INDEX"] = -9999.0
    data = v.rivm_parse(r)
    ok = check("trein = None, weg blijft", data == {"lden_weg": 44, "lnight_weg": 36, "lden_trein": None,
                                                    "lnight_trein": None}, str(data))
    ws = woningen()[:1]
    web = NepWeb(ws)
    web.geluid[str(ws[0]["global_id"])] = [48, 39, -9999, -9999]
    uit = v.verrijk(ws, {}, cfg(), VANDAAG, http=web, ua=UA, log=STIL)
    g = uit[str(ws[0]["global_id"])]["geluid"]
    ok &= check("status ok, geen fout in de cache", g["status"] == "ok" and g["data"]["lden_trein"] is None)
    ok &= check("signaal noemt de kaartgrens", "onder de kaartgrens" in g["signalen"][0]["tekst"])
    ok &= check("te weinig lagen in het antwoord = fout",
                _gooit(lambda: v.rivm_parse({"features": r["features"][:3]}), v.BronFout))
    return ok


def _gooit(f, soort) -> bool:
    try:
        f()
    except soort:
        return True
    return False


def test_volledige_run() -> bool:
    print("Volledige run op de 13 fictieve woningen")
    ws = woningen()
    web = NepWeb(ws)
    cache: dict = {"price_history": {"x": {"fetched": "2026-11-01", "data": {}}}}
    logs: list[str] = []
    uit = v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=logs.append)
    ok = check("elke woning in de uitvoer", len(uit) == len(ws) and all(str(w["global_id"]) in uit for w in ws))
    ok &= check("alle bronnen per woning", all(set(x) == set(v.BRONNEN) for x in uit.values()))
    st = {b: {x[b]["status"] for x in uit.values()} for b in v.BRONNEN}
    ok &= check("bag, geluid en buurt ok", st["bag"] == {"ok"} and st["geluid"] == {"ok"} and st["buurt"] == {"ok"},
                str(st))
    ok &= check("fundering ok of niet nodig", st["fundering"] <= {"ok", "niet_nodig"}, str(st))
    nieuw = [w for w in ws if (w.get("construction_year") or 0) >= 1970]
    ok &= check("geen KEA-verzoek voor panden van na 1970",
                web.aantal("cas.cloud.sogelink.com", "/wms", "risicopaalrot") == len(ws) - len(nieuw))
    ok &= check("fundering en klimaat samen: één KEA-verzoek per woning",
                web.aantal("cas.cloud.sogelink.com", "/wms") == len(ws), str(web.aantal("cas.cloud.sogelink.com", "/wms")))
    ok &= check("13 nieuwe woningen: tussen 130 en 165 verzoeken", 130 <= len(web.calls) <= 165, str(len(web.calls)))
    ok &= check("nieuwe bronnen ok", all(st[b] == {"ok"} for b in ("kerncijfers", "veiligheid", "lucht", "klimaat", "erfgoed")),
                str(st))
    buurten = len({w.get("neighbourhood") or "" for w in ws})
    ok &= check("politiecijfers: twee verzoeken per buurt, niet per woning",
                web.aantal("dataderden.cbs.nl", "/47018NED/") == buurten == web.aantal("dataderden.cbs.nl", "/47024NED/"))
    ok &= check("kerncijfers: geen eigen verzoek (zelfde antwoord als de buurtcode)",
                web.aantal("api.pdok.nl", "/buurten/items") == len(ws))
    ok &= check("aantal woningen van de gemeente: één verzoek per gemeentecode",
                web.aantal("api.pdok.nl", "/gemeenten/items") == 1)
    ok &= check("Leefbaarometer: één verzoek per gemeente",
                web.aantal("geo.leefbaarometer.nl", "/lbm3/") == len({NepWeb._gemeente(w) for w in ws}))
    ok &= check("robots.txt één keer per host", all(web.aantal(h, "/robots.txt") == 1 for h in
                                                     ("api.pdok.nl", "data.rivm.nl", "geo.leefbaarometer.nl")))
    ok &= check("eerlijke user-agent bij elk verzoek", all(h.get("User-Agent") == UA for h in web.headers))
    ok &= check("bestaande cachesecties blijven staan", "price_history" in cache)
    ok &= check("eigen secties in de cache",
                all(s in cache for s in ("bag", "fundering", "geluid", "buurtcode", "leefbaarometer", "tevredenheid",
                                         "robots")))
    w0 = uit[str(ws[0]["global_id"])]
    ok &= check("BAG-bouwjaar komt uit het pand", w0["bag"]["data"]["bouwjaar"] == ws[0]["construction_year"])
    # tweede run, zelfde dag: alles uit de cache
    web2 = NepWeb(ws)
    uit2 = v.verrijk(ws, cache, cfg(), VANDAAG, http=web2, ua=UA, log=STIL)
    ok &= check("tweede run: nul verzoeken", len(web2.calls) == 0, str(web2.calls[:3]))
    ok &= check("tweede run: zelfde statussen",
                all(uit2[k][b]["status"] == uit[k][b]["status"] for k in uit for b in v.BRONNEN))
    ok &= check("tweede run: uit_cache", all(uit2[k]["geluid"]["uit_cache"] for k in uit2))
    ok &= check("cachesleutels zonder leesbaar adres of coördinaat",
                not any(re.search(r"\d{4}[A-Z]{2}|52\.\d|4\.\d{3}", k) for s in ("bag", "fundering", "geluid", "buurtcode")
                        for k in cache[s]))
    return ok


def test_bron_faalt() -> bool:
    print("Een kapotte bron geeft onbekend, de run gaat door")
    ws = woningen()
    web = NepWeb(ws)
    web.status["data.rivm.nl"] = 500
    uit = v.verrijk(ws, {}, cfg(), VANDAAG, http=web, ua=UA, log=STIL)
    ok = check("geen woning minder", len(uit) == len(ws))
    ok &= check("geluid onbekend voor iedereen", {x["geluid"]["status"] for x in uit.values()} == {"onbekend"})
    ok &= check("andere bronnen gewoon ok", {x["bag"]["status"] for x in uit.values()} == {"ok"}
                and {x["buurt"]["status"] for x in uit.values()} == {"ok"})
    ok &= check("5xx stopt de host na één verzoek", web.aantal("data.rivm.nl", "/geo/") == 1,
                str(web.aantal("data.rivm.nl", "/geo/")))
    # Een onverwacht antwoord (geen JSON) is ook gewoon onbekend.
    web2 = NepWeb(ws[:2])
    orig = web2.__call__

    def kapot(url, timeout=None, headers=None):
        if "cas.cloud.sogelink.com" in url and "robots" not in url:
            web2.calls.append(url)
            return 200, b"<html>geen json</html>"
        return orig(url, timeout=timeout, headers=headers)
    oud = [w for w in ws[:2] if (w.get("construction_year") or 0) < 1970]
    uit2 = v.verrijk(ws[:2], {}, cfg(), VANDAAG, http=kapot, ua=UA, log=STIL)
    ok &= check("geen JSON = fundering onbekend",
                all(uit2[str(w["global_id"])]["fundering"]["status"] == "onbekend" for w in oud) and len(oud) > 0)
    return ok


def test_weigering() -> bool:
    print("401/403/429 stopt de host, een dag lang, zonder omweg")
    ws = woningen()
    oud = [w for w in ws if (w.get("construction_year") or 0) < 1970]
    web = NepWeb(ws)
    web.status["cas.cloud.sogelink.com"] = 403
    cache: dict = {}
    uit = v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=STIL)
    ok = check("één verzoek naar de weigerende host (plus robots)", web.aantal("cas.cloud.sogelink.com", "/public/") == 1)
    ok &= check("fundering onbekend, reden noemt de weigering",
                all(uit[str(w["global_id"])]["fundering"]["status"] == "onbekend" for w in oud)
                and "403" in (uit[str(oud[-1]["global_id"])]["fundering"]["reden"] or ""))
    ok &= check("weigering bewaard", cache.get("verrijking_weigering", {}).get("cas.cloud.sogelink.com", {}).get("status") == 403)
    ok &= check("altijd dezelfde user-agent", {h.get("User-Agent") for h in web.headers} == {UA})
    web2 = NepWeb(ws)
    v.verrijk(ws, cache, cfg(), VANDAAG, http=web2, ua=UA, log=STIL)
    ok &= check("zelfde dag: geen nieuw verzoek naar die host", web2.aantal("cas.cloud.sogelink.com") == 0)
    web3 = NepWeb(ws)
    uit3 = v.verrijk(ws, cache, cfg(), dag(1), http=web3, ua=UA, log=STIL)
    ok &= check("dag erna: opnieuw geprobeerd", web3.aantal("cas.cloud.sogelink.com", "/public/") >= 1)
    ok &= check("en dan ok", all(uit3[str(w["global_id"])]["fundering"]["status"] == "ok" for w in oud))
    for code in (401, 429):
        webx = NepWeb(ws[:3])
        webx.status["api.pdok.nl"] = code
        v.verrijk(ws[:3], {}, cfg(), VANDAAG, http=webx, ua=UA, log=STIL)
        ok &= check(f"{code} stopt api.pdok.nl na één verzoek",
                    webx.aantal("api.pdok.nl") - webx.aantal("api.pdok.nl", "/robots.txt") == 1)
    return ok


def test_fout_opnieuw() -> bool:
    print("Fout na een dag opnieuw, data na bewaar_dagen")
    ws = woningen()[:2]
    web = NepWeb(ws)
    web.time_out.add("data.rivm.nl")
    web.robots["data.rivm.nl"] = (404, b"")
    cache: dict = {"robots": {"data.rivm.nl": {"fetched": VANDAAG, "data": {"regels": []}}}}
    uit = v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=STIL)
    gid = str(ws[0]["global_id"])
    ok = check("time-out = onbekend", uit[gid]["geluid"]["status"] == "onbekend")
    ok &= check("fout in de cache", any(e.get("fout") for e in cache["geluid"].values()))
    web2 = NepWeb(ws)
    uit2 = v.verrijk(ws, cache, cfg(), VANDAAG, http=web2, ua=UA, log=STIL)
    ok &= check("zelfde dag: niet opnieuw", web2.aantal("data.rivm.nl", "/geo/", "Geluid_lden") == 0
                and "vorige poging" in (uit2[gid]["geluid"]["reden"] or ""))
    web3 = NepWeb(ws)
    uit3 = v.verrijk(ws, cache, cfg(), dag(1), http=web3, ua=UA, log=STIL)
    ok &= check("na een dag: opnieuw en ok", web3.aantal("data.rivm.nl", "/geo/", "Geluid_lden") == len(ws)
                and uit3[gid]["geluid"]["status"] == "ok")
    web4 = NepWeb(ws)
    v.verrijk(ws, cache, cfg(), dag(1 + 365), http=web4, ua=UA, log=STIL)
    ok &= check("binnen 365 dagen: geluid uit de cache", web4.aantal("data.rivm.nl", "/geo/", "Geluid_lden") == 0)
    ok &= check("BAG (180 dagen) wel opnieuw", web4.aantal("api.pdok.nl", "/verblijfsobject/") >= 1)
    web5 = NepWeb(ws)
    v.verrijk(ws, cache, cfg(), dag(1 + 366), http=web5, ua=UA, log=STIL)
    ok &= check("na 365 dagen: geluid opnieuw", web5.aantal("data.rivm.nl", "/geo/", "Geluid_lden") == len(ws))
    # Time-outs op rij: na drie stopt de host deze run.
    ws13 = woningen()
    web6 = NepWeb(ws13)
    web6.time_out.add("data.rivm.nl")
    c6: dict = {"robots": {"data.rivm.nl": {"fetched": VANDAAG, "data": {"regels": []}}}}
    v.verrijk(ws13, c6, cfg(), VANDAAG, http=web6, ua=UA, log=STIL)
    ok &= check("drie time-outs op rij stoppen de host", web6.aantal("data.rivm.nl") == 3, str(web6.aantal("data.rivm.nl")))
    return ok


def test_allowlist() -> bool:
    print("Allowlist: geen herkomst, inkomen of ander bevolkingskenmerk in cache of uitvoer")
    pdok = fixture("pdok_buurt.json")["features"][0]["properties"]
    verboden_velden = [k for k in pdok if k not in v.VELDEN["buurtcode"]]
    ok = check("de PDOK-fixture bevat verboden velden (anders test dit niets)",
               any("herkomst" in k for k in verboden_velden) and any("inkomen" in k for k in verboden_velden))
    ws = woningen()
    web = NepWeb(ws)
    web.lbm_extra = {"migratieachtergrond": 12.3, "gemiddeld_inkomen": 1}
    cache: dict = {}
    uit = v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=STIL)
    tekst = json.dumps(cache) + json.dumps(uit)
    for woord in ("herkomst", "migratie", "inkomen", "opleiding", "huishoudens", "aantal_inwoners",
                  "woningwaarde", "koopwoningen"):
        ok &= check(f"'{woord}' nergens", woord not in tekst)
    for sectie, velden in v.VELDEN.items():
        for k, e in (cache.get(sectie) or {}).items():
            data = e.get("data")
            if isinstance(data, dict) and not k.startswith("gemeente|"):
                if not set(data) <= set(velden):
                    ok &= check(f"cache {sectie} binnen de allowlist", False, str(sorted(data)))
    for x in uit.values():
        for b in v.BRONNEN:
            data = x[b].get("data")
            if isinstance(data, dict) and not set(data) <= set(v.UITVOER_VELDEN[b]):
                ok &= check(f"uitvoer {b} binnen de allowlist", False, str(sorted(data)))
    ok &= check("cache_schrijf weigert een veld buiten de allowlist",
                _gooit(lambda: v.cache_schrijf({}, "buurtcode", "pt:x", VANDAAG,
                                               data={"buurtcode": "BU1", "percentage_met_herkomstland_nederland": 1}),
                       ValueError))
    ok &= check("ook in de gemeentemarkering",
                _gooit(lambda: v.cache_schrijf({}, "leefbaarometer", "gemeente|x", VANDAAG, data={"inwoners": 1}),
                       ValueError))
    return ok


def test_budget() -> bool:
    print("Budget van 120 verzoeken, Past en Krap eerst")
    basis = woningen()
    ws = []
    for i in range(30):                        # 30 fictieve woningen, elk op een eigen punt
        w = copy.deepcopy(basis[i % len(basis)])
        w["global_id"] = 8_000_000 + i
        w["latitude"] = round(52.03 + i * 0.002, 6)
        w["longitude"] = round(4.25 + i * 0.002, 6)
        w["construction_year"] = 1930
        w["_beoordeling"] = {"poort": "PAST NIET" if i < 15 else ("KRAP" if i % 2 else "PAST"), "score": i / 10}
        ws.append(w)
    web = NepWeb(ws)
    cache: dict = {}
    uit = v.verrijk(ws, cache, cfg(max_calls_per_run=120), VANDAAG, http=web, ua=UA, log=STIL)
    ok = check("hooguit 120 verzoeken", len(web.calls) <= 120, str(len(web.calls)))
    # Het budget gaat per woning: wat overblijft is minder dan één nieuwe woning in een nieuwe buurt (13).
    ok &= check("budget benut tot er geen hele woning meer past", 107 < len(web.calls) <= 120, str(len(web.calls)))
    ok &= check("geen halve woning", all(_heel(x) for x in uit.values()),
                str([sorted({x[b]["status"] for b in v.BRONNEN}) for x in uit.values() if not _heel(x)][:3]))
    statussen = [x["geluid"]["status"] for x in uit.values()]
    ok &= check("een deel krijgt 'budget'", "budget" in statussen and "ok" in statussen)
    past_ok = [uit[str(w["global_id"])]["geluid"]["status"] == "ok" for w in ws if w["_beoordeling"]["poort"] == "PAST"]
    nee_budget = [uit[str(w["global_id"])]["geluid"]["status"] for w in ws if w["_beoordeling"]["poort"] == "PAST NIET"]
    ok &= check("Past eerst: alle Past-woningen verrijkt", all(past_ok), str(past_ok))
    ok &= check("Past niet als laatste: daar raakt het budget op", "budget" in nee_budget)
    ok &= check("budget wordt niet als fout bewaard",
                not any(e.get("fout") for s in ("bag", "geluid", "fundering") for e in (cache.get(s) or {}).values()))
    volgorde = [str(w["global_id"]) for w in ws]
    ok &= check("uitvoer in de volgorde van de invoer", list(uit) == volgorde)
    web2 = NepWeb(ws)
    uit2 = v.verrijk(ws, cache, cfg(max_calls_per_run=120), VANDAAG, http=web2, ua=UA, log=STIL)
    ok &= check("volgende run gaat verder", sum(x["geluid"]["status"] == "ok" for x in uit2.values())
                > sum(x["geluid"]["status"] == "ok" for x in uit.values()))
    web3 = NepWeb(ws)
    v.verrijk(ws, {}, cfg(max_calls_per_run=7), VANDAAG, http=web3, ua=UA, log=STIL)
    ok &= check("ander budget uit de config", len(web3.calls) <= 7, str(len(web3.calls)))
    return ok


def _heel(x: dict) -> bool:
    """Een woning is heel als hij geen enkele bron op "budget" heeft, of alles wat hij nog moest vragen
    (wat al in de cache stond, telt niet mee)."""
    st = {x[b]["status"] for b in v.BRONNEN if not (x[b]["status"] == "ok" and x[b]["uit_cache"])} - {"uit", "niet_nodig"}
    return "budget" not in st or st == {"budget"}


def _eigen_punt(n: int, **kw) -> list[dict]:
    """n fictieve woningen in dezelfde buurt, elk op een eigen punt, pand van voor de funderingsdrempel."""
    basis = woningen()[0]
    ws = []
    for i in range(n):
        w = copy.deepcopy(basis)
        w.update({"global_id": 8_100_000 + i, "latitude": round(52.03 + i * 0.002, 6),
                  "longitude": round(4.25 + i * 0.002, 6), "construction_year": 1930,
                  "house_number": str(10 + i)})
        w.update(kw)
        ws.append(w)
    return ws


def _kea(web: NepWeb) -> list[str]:
    return [u for u in web.calls if "cas.cloud.sogelink.com" in u and "robots.txt" not in u]


def _lagen(url: str) -> list[str]:
    return urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["layers"][0].split(",")


FUND_LAGEN, KLIM_LAGEN = list(v.KEA_LAGEN.values()), list(v.KEA_KLIMAAT_LAGEN.values())


def test_kea_gecombineerd() -> bool:
    print("Fundering en klimaat in één verzoek, met terugval")
    fx = fixture("kea_gecombineerd_getfeatureinfo.json")
    ok = check("gemeten gecombineerd antwoord: beide parsers lezen hetzelfde als uit de losse antwoorden",
               v.kea_parse(fx) == v.kea_parse(fixture("kea_getfeatureinfo.json"))
               and v.klimaat_parse(fx) == v.klimaat_parse(fixture("kea_klimaat_getfeatureinfo.json")))
    ok &= check("de fixture is een ingekort echt antwoord (meting van 19 nov 2026), niet meer samengesteld",
                "Gemeten op 19 nov 2026" in fx.get("_ingekort", "") and "_samengesteld" not in fx and len(fx["features"]) == 5)
    meting = fixture("meting.json")["meting_2026_11_19"]
    ok &= check("meting.json: vijf punten, beide bronnen gelijk aan los",
                meting["punten"] == 5 and meting["fundering_gelijk"] == 5 and meting["klimaat_gelijk"] == 5)
    url = v._wms_url(v.KEA_WMS, FUND_LAGEN + KLIM_LAGEN, 52.0, 4.3)
    ok &= check("feature_count groeit mee bij de Klimaateffectatlas (10 per laag), bij het RIVM blijft het 10",
                "feature_count=50" in url and "feature_count=30" in v._wms_url(v.KEA_WMS, KLIM_LAGEN, 52.0, 4.3)
                and "feature_count=10&" in v._wms_url(v.RIVM_WMS, v.WMS_BRONNEN["geluid"][1], 52.0, 4.3) + "&")

    def run(ws, cache=None, web=None, logs=None, **bronnen):
        web = web or NepWeb(ws)
        cache = {} if cache is None else cache
        uit = v.verrijk(ws, cache, cfg(bronnen=bronnen) if bronnen else cfg(), VANDAAG, http=web, ua=UA,
                        log=(logs.append if logs is not None else STIL))
        return uit, cache, web

    ws = _eigen_punt(1)
    gid = str(ws[0]["global_id"])
    uit, cache, web = run(ws)
    ok &= check("nieuwe woning: één verzoek met de vijf lagen",
                len(_kea(web)) == 1 and _lagen(_kea(web)[0]) == FUND_LAGEN + KLIM_LAGEN, str(_kea(web)))
    ok &= check("beide bronnen ok", uit[gid]["fundering"]["status"] == "ok" == uit[gid]["klimaat"]["status"])
    ok &= check("nep-web geeft de vorm van de gemeten fixture",
                [str(f.get("id")).split(".")[0] for f in fx["features"]]
                == [str(f.get("id")).split(".")[0] for f in json.loads(web(_kea(web)[0])[1])["features"]])
    # De cache is dezelfde als met twee losse verzoeken (bestaande caches blijven warm).
    _, c_f, w_f = run(ws, klimaat=False)
    _, c_k, w_k = run(ws, fundering=False)
    ok &= check("één bron uit: alleen de lagen van de andere",
                [_lagen(u) for u in _kea(w_f)] == [FUND_LAGEN] and [_lagen(u) for u in _kea(w_k)] == [KLIM_LAGEN],
                str(_kea(w_f) + _kea(w_k)))
    ok &= check("cachesecties en elementen gelijk aan die van de losse verzoeken",
                cache["fundering"] == c_f["fundering"] and cache["klimaat"] == c_k["klimaat"]
                and "klimaat" not in c_f and "fundering" not in c_k)
    ok &= check("elementen in de bestaande vorm",
                all(set(e) == {"fetched", "data"} and set(e["data"]) == set(v.VELDEN[s])
                    for s in ("fundering", "klimaat") for e in cache[s].values()))
    # Eén van de twee al in de cache: alleen de andere lagen.
    uit2, _, w2 = run(ws, cache=c_f)
    ok &= check("fundering in de cache: alleen de klimaatlagen", [_lagen(u) for u in _kea(w2)] == [KLIM_LAGEN]
                and uit2[gid]["fundering"]["uit_cache"] and uit2[gid]["klimaat"]["status"] == "ok")
    uit3, _, w3 = run(ws, cache=c_k)
    ok &= check("klimaat in de cache: alleen de funderingslagen", [_lagen(u) for u in _kea(w3)] == [FUND_LAGEN]
                and uit3[gid]["klimaat"]["uit_cache"] and uit3[gid]["fundering"]["status"] == "ok")
    _, _, w4 = run(ws, cache=cache)
    ok &= check("beide in de cache: geen verzoek", len(_kea(w4)) == 0)
    # Fundering niet nodig (pand van na de drempel): alleen klimaat.
    nieuw = _eigen_punt(1, construction_year=1995)
    uit5, _, w5 = run(nieuw)
    ok &= check("nieuw pand: fundering niet nodig, alleen de klimaatlagen",
                [_lagen(u) for u in _kea(w5)] == [KLIM_LAGEN] and uit5[gid]["fundering"]["status"] == "niet_nodig"
                and uit5[gid]["klimaat"]["status"] == "ok")
    _, _, w6 = run(ws, fundering=False, klimaat=False)
    ok &= check("beide uit: geen verzoek", len(_kea(w6)) == 0)

    # Een fout in de ene bron neemt de andere niet mee; de kapotte gaat één keer los.
    for soort, kapot, heel in (("klimaat_kapot", "klimaat", "fundering"), ("zonder_klimaat", "klimaat", "fundering"),
                               ("zonder_fundering", "fundering", "klimaat")):
        web = NepWeb(ws)
        web.kea_combi = soort
        logs: list[str] = []
        uit, cache, _ = run(ws, web=web, logs=logs)
        los = FUND_LAGEN if kapot == "fundering" else KLIM_LAGEN
        ok &= check(f"{soort}: {heel} uit het gecombineerde antwoord, {kapot} één keer los",
                    [_lagen(u) for u in _kea(web)] == [FUND_LAGEN + KLIM_LAGEN, los]
                    and uit[gid][heel]["status"] == "ok" == uit[gid][kapot]["status"], str(uit[gid][kapot]))
        ok &= check(f"{soort}: de terugval staat als aantal in de log",
                    any(f"los opgehaald: {kapot} 1" in r for r in logs), str(logs))
        ok &= check(f"{soort}: geen interne fout", not any("interne fout" in str(x.get("reden")) for x in uit[gid].values()))
    # Geen kaartwaarde voor de fundering op dit punt: ook los niet. Klimaat blijft ok, de fout is een dag geldig.
    web = NepWeb(ws)
    web.kea_fund_leeg.add(gid)
    uit, cache, _ = run(ws, web=web)
    ok &= check("fundering zonder kaartwaarde: onbekend, klimaat ok, twee verzoeken",
                uit[gid]["fundering"]["status"] == "onbekend" and uit[gid]["klimaat"]["status"] == "ok"
                and len(_kea(web)) == 2
                and bool(cache["fundering"][v.punt_sleutel(ws[0]["latitude"], ws[0]["longitude"])].get("fout")))
    web = NepWeb(ws)
    web.kea_fund_leeg.add(gid)
    run(ws, cache=cache, web=web)
    ok &= check("zelfde dag opnieuw: geen verzoek (één terugval, niet meer)", len(_kea(web)) == 0)

    # Geeft los telkens wel iets waar de combinatie niets gaf, dan klopt de combinatie niet: na twee keer
    # de rest van de run los. Een punt zonder kaartwaarde (los ook niets) telt daarvoor niet.
    drie = _eigen_punt(3)
    web = NepWeb(drie)
    web.kea_combi = "zonder_klimaat"
    logs = []
    uit, cache, _ = run(drie, web=web, logs=logs)
    ok &= check("combinatie mist twee keer wat los wel geeft: de derde woning vraagt los",
                [len(_lagen(u)) for u in _kea(web)] == [5, 3, 5, 3, 2, 3] and v.KEA_LOS_NA == 2,
                str([len(_lagen(u)) for u in _kea(web)]))
    ok &= check("alles toch ok, en gemeld in de log",
                all(x[b]["status"] == "ok" for x in uit.values() for b in ("fundering", "klimaat"))
                and any("klimaat 2" in r and "de rest van de run los" in r for r in logs), str(logs))
    web = NepWeb(drie)
    web.kea_fund_leeg.update(str(w["global_id"]) for w in drie)
    logs = []
    run(drie, web=web, logs=logs)
    ok &= check("punten zonder kaartwaarde zetten de combinatie niet uit",
                [len(_lagen(u)) for u in _kea(web)] == [5, 2, 5, 2, 5, 2] and not any("de rest van de run los" in r for r in logs),
                str([len(_lagen(u)) for u in _kea(web)]))

    # De dienst weigert de combinatie als geheel: beide los, en de rest van de run niet meer gecombineerd.
    twee = _eigen_punt(2)
    for soort in ("400", "xml"):
        web = NepWeb(twee)
        web.kea_combi = soort
        logs = []
        uit, cache, _ = run(twee, web=web, logs=logs)
        ok &= check(f"combinatie geweigerd ({soort}): drie verzoeken voor de eerste woning, twee voor de tweede",
                    [len(_lagen(u)) for u in _kea(web)] == [5, 2, 3, 2, 3], str([len(_lagen(u)) for u in _kea(web)]))
        ok &= check(f"combinatie geweigerd ({soort}): alles toch ok",
                    all(x[b]["status"] == "ok" for x in uit.values() for b in ("fundering", "klimaat")))
        ok &= check(f"combinatie geweigerd ({soort}): gemeld in de log", any("de rest van de run los" in r for r in logs), str(logs))
        ok &= check(f"combinatie geweigerd ({soort}): geen fout in de cache",
                    not any(e.get("fout") for s in ("fundering", "klimaat") for e in cache[s].values()))
    # Geen antwoord, een serverfout of een weigering: geen terugval, de host stopt zoals altijd.
    for status in (500, 403):
        web = NepWeb(twee)
        web.status["cas.cloud.sogelink.com"] = status
        uit, cache, _ = run(twee, web=web)
        ok &= check(f"status {status}: één verzoek, geen terugval, beide onbekend, niets als fout bewaard",
                    len(_kea(web)) == 1 and all(x[b]["status"] == "onbekend" for x in uit.values() for b in ("fundering", "klimaat"))
                    and not cache.get("fundering") and not cache.get("klimaat"), str(len(_kea(web))))
    web = NepWeb(ws)
    orig = web.__call__

    def traag(url, timeout=None, headers=None):
        if "cas.cloud.sogelink.com" in url and "robots.txt" not in url:
            web.calls.append(url)
            raise TimeoutError("nep")
        return orig(url, timeout=timeout, headers=headers)
    uit = v.verrijk(ws, {}, cfg(), VANDAAG, http=traag, ua=UA, log=STIL)
    ok &= check("time-out: één verzoek, geen terugval, de rest van de woning ok",
                len(_kea(web)) == 1 and uit[gid]["fundering"]["status"] == "onbekend" == uit[gid]["klimaat"]["status"]
                and uit[gid]["geluid"]["status"] == "ok" and uit[gid]["erfgoed"]["status"] == "ok", str(len(_kea(web))))
    return ok


def test_budget_per_woning() -> bool:
    print("Budget per woning: alleen beginnen als de hele woning past")
    ok = check("kosten in SECTIES: fundering en klimaat elk 1, samen één verzoek",
               v.SECTIES["fundering"][1] == 1 == v.SECTIES["klimaat"][1] and v.KEA_BRONNEN == ("fundering", "klimaat"))

    def run(ws, budget, cache=None):
        web = NepWeb(ws)
        cache = {} if cache is None else cache
        logs: list[str] = []
        uit = v.verrijk(ws, cache, cfg(max_calls_per_run=budget), VANDAAG, http=web, ua=UA, log=logs.append)
        return uit, cache, web, logs

    def st(x):
        return {x[b]["status"] for b in v.BRONNEN}

    # Eén nieuwe woning in een nieuwe buurt en gemeente: 9 + 3 + 2, plus robots.txt van vijf hosts.
    een = _eigen_punt(1)
    uit, cache, web, _ = run(een, 200)
    echt = len(web.calls)
    ok &= check("nieuwe woning: 14 verzoeken plus 5 keer robots.txt", echt == 19 and web.aantal(pad="/robots.txt") == 5, str(echt))
    ok &= check("de telling vooraf is gelijk aan wat de woning echt kostte",
                v.kosten(een[0], v.Sessie({}, VANDAAG), {}, *v.instellingen(cfg())) == 19)
    ok &= check("de telling is nul als alles in de cache staat",
                v.kosten(een[0], v.Sessie(cache, VANDAAG), cache, *v.instellingen(cfg())) == 0)
    uit, _, web, _ = run(een, 19)
    ok &= check("budget precies genoeg: de woning is heel", st(uit[str(een[0]["global_id"])]) == {"ok"} and len(web.calls) == 19)

    # Twee woningen op een eigen punt. Na de eerste (19) telt de tweede als 14 (buurt nog onbekend).
    twee = _eigen_punt(2)
    a, b = (str(w["global_id"]) for w in twee)
    uit, _, web, _ = run(twee, 33)
    ok &= check("net wel: 19 + 14 past, beide heel", st(uit[a]) == {"ok"} == st(uit[b]), str(st(uit[b])))
    uit, cache, web, logs = run(twee, 32)
    ok &= check("net niet: de tweede krijgt overal 'budget', geen enkel verzoek voor hem",
                st(uit[a]) == {"ok"} and st(uit[b]) == {"budget"} and len(web.calls) == 19, f"{st(uit[b])} {len(web.calls)}")
    ok &= check("net niet: niets van de tweede woning als fout in de cache",
                not any(e.get("fout") for s in v.SECTIES if s != "robots" for e in (cache.get(s) or {}).values()))
    ok &= check("net niet: als aantal in de log", any("1 woningen pasten niet in het budget" in r for r in logs), str(logs))
    uit, _, web, _ = run(twee, 32, cache)
    ok &= check("volgende run: de tweede is aan de beurt en wordt heel", st(uit[b]) == {"ok"} and 0 < len(web.calls) <= 14)

    # Het budget gaat naar de volgende woning die wel past: de derde staat op het punt van de eerste en
    # vraagt alleen nog de BAG (2 verzoeken).
    drie = _eigen_punt(2) + _eigen_punt(1, global_id=8_100_009, house_number="99")
    c = str(drie[2]["global_id"])
    uit, _, web, _ = run(drie, 32)
    ok &= check("de tweede past niet, de derde wel: 19 + 2 verzoeken",
                st(uit[a]) == {"ok"} and st(uit[b]) == {"budget"} and st(uit[c]) == {"ok"} and len(web.calls) == 21,
                f"{st(uit[b])} {st(uit[c])} {len(web.calls)}")
    ok &= check("uitvoer in de volgorde van de invoer", list(uit) == [a, b, c])

    # Past en Krap eerst: het budget voor één woning gaat naar de Past-woning, ook als die achteraan staat.
    twee[0]["_beoordeling"] = {"poort": "PAST NIET", "score": 9.0}
    twee[1]["_beoordeling"] = {"poort": "PAST", "score": 5.0}
    uit, _, _, _ = run(twee, 20)
    ok &= check("Past eerst", st(uit[b]) == {"ok"} and st(uit[a]) == {"budget"}, f"{st(uit[a])} {st(uit[b])}")
    twee[0]["_beoordeling"] = {"poort": "KRAP", "score": 1.0}
    twee[1]["_beoordeling"] = {"poort": "PAST NIET", "score": 9.0}
    uit, _, _, _ = run(twee, 20)
    ok &= check("Krap voor Past niet", st(uit[a]) == {"ok"} and st(uit[b]) == {"budget"})

    # Een woning die meer kost dan het hele budget, wacht niet eeuwig: hij begint met een vol budget
    # en gaat de volgende run verder met wat er al staat.
    cache: dict = {}
    per_run = []
    for _ in range(4):
        uit, cache, web, _ = run(een, 10, cache)
        per_run.append(len(web.calls))
    ok &= check("te duur voor het budget (19 > 10): toch begonnen, na twee runs heel",
                per_run[0] == 10 and per_run[1] == 9 and per_run[2:] == [0, 0]
                and st(uit[str(een[0]["global_id"])]) == {"ok"}, str(per_run))
    # Maar alleen met een onaangeroerd budget: achter een andere woning wacht hij op de volgende run.
    uit, _, web, _ = run(twee, 20)
    ok &= check("een te dure woning begint niet met een aangebroken budget", len(web.calls) == 19)

    # Ook niet achter een woning die elke run een paar verzoeken vraagt en daarmee het budget aanbreekt:
    # de te dure woning gaat voorop. Hier: een bekend punt met een nieuw huisnummer (alleen de BAG, 2
    # verzoeken, Past) en daarachter een nieuwe woning die 14 kost bij een budget van 10 (Past niet).
    _, cache, _, _ = run(een, 200)
    goedkoop = _eigen_punt(1, global_id=8_100_050, house_number="77")
    goedkoop[0]["_beoordeling"] = {"poort": "PAST", "score": 9.0}
    duur = _eigen_punt(2)[1:]
    duur[0]["_beoordeling"] = {"poort": "PAST NIET", "score": 1.0}
    paar = goedkoop + duur
    g, d = (str(w["global_id"]) for w in paar)
    sessie = v.Sessie(cache, VANDAAG, max_verzoeken=10)
    ok &= check("opzet: de goedkope kost 2, de dure meer dan het budget van 10",
                v.kosten(goedkoop[0], sessie, cache, *v.instellingen(cfg())) == 2
                and v.kosten(duur[0], sessie, cache, *v.instellingen(cfg())) > 10)
    uit, cache, web, _ = run(paar, 10, cache)
    ok &= check("lage max_calls_per_run: de te dure woning gaat voorop en begint meteen (de telling is een bovengrens)",
                0 < len(web.calls) <= 10 and "ok" in st(uit[d]) and "budget" not in st(uit[d]) and list(uit) == [g, d],
                f"{len(web.calls)} {st(uit[d])} {st(uit[g])}")
    n = 1
    while (st(uit[d]) != {"ok"} or st(uit[g]) != {"ok"}) and n < 5:
        uit, cache, web, _ = run(paar, 10, cache)
        n += 1
    ok &= check("na hooguit drie runs zijn beide heel (voorheen wachtte de dure eeuwig)",
                st(uit[d]) == {"ok"} == st(uit[g]) and n <= 3, f"{n} {st(uit[d])} {st(uit[g])}")

    # Veel woningen: nooit een halve.
    veel = _eigen_punt(12)
    uit, cache, web, _ = run(veel, 60)
    ok &= check("12 woningen, budget 60: geen halve woning, een deel wacht",
                all(_heel(x) for x in uit.values()) and any(st(x) == {"budget"} for x in uit.values())
                and len(web.calls) <= 60, str(len(web.calls)))
    n = 0
    while any(st(x) != {"ok"} for x in uit.values()) and n < 6:
        uit, cache, web, _ = run(veel, 60, cache)
        ok &= all(_heel(x) for x in uit.values()) and len(web.calls) <= 60
        n += 1
    ok &= check("na een paar runs is alles heel", all(st(x) == {"ok"} for x in uit.values()) and n <= 3, str(n))
    # Een gestopte host telt niet mee in de kosten: zijn bronnen houden de woning niet tegen.
    web = NepWeb(een)
    web.status["api.pdok.nl"] = 403
    cache = {}
    v.verrijk(een, cache, cfg(), VANDAAG, http=web, ua=UA, log=STIL)
    ok &= check("gestopte host kost niets", v.kosten(een[0], v.Sessie(cache, VANDAAG), cache, *v.instellingen(cfg())) == 0)
    return ok


def _vervang(web: NepWeb, doel, body: bytes):
    """Een nep-web dat op de verzoeken waar doel(url) waar is dit antwoord geeft (status 200)."""
    def http(url, timeout=None, headers=None):
        if "robots.txt" not in url and doel(url):
            web.calls.append(url)
            return 200, body
        return web(url, timeout=timeout, headers=headers)
    return http


KAPOT = (b"[]", b"[1, 2]", b"null", b'"tekst"', b"7", b"{}", b'{"features": "x"}', b'{"features": [1, "a", null]}',
         b'{"features": [[]]}', b'{"features": [{"properties": []}]}', b'{"features": [{"properties": "x", "id": 5}]}',
         b'{"features": [{"properties": {"id": 5, "kscore": "7"}, "geometry": []}]}',
         b'{"features": {"a": 1}}', b'{"value": [1]}', b'{"value": "x"}', b'{"value": [{"Marges": []}]}', b"geen json")


def test_leefbaarometer_kapot() -> bool:
    print("Leefbaarometer met een onverwacht antwoord: alleen die bron onbekend")
    ws = woningen()[:2]
    ok = True
    for body in KAPOT:
        web = NepWeb(ws)
        cache: dict = {}
        uit = v.verrijk(ws, cache, cfg(), VANDAAG, http=_vervang(web, lambda u: "geo.leefbaarometer.nl" in u, body),
                        ua=UA, log=STIL)
        naam = body.decode()[:40]
        goed = all(x["buurt"]["delen"]["leefbaarometer"] == "onbekend" and x["buurt"]["status"] == "ok"
                   and x["buurt"]["data"]["kscore"] is None and x["buurt"]["data"]["tevreden_woonomgeving"] is not None
                   and not any("interne fout" in str(x[b].get("reden")) for b in v.BRONNEN)
                   and all(x[b]["status"] == "ok" for b in ("bag", "geluid", "kerncijfers", "veiligheid", "lucht", "klimaat", "erfgoed"))
                   for x in uit.values())
        ok &= check(f"{naam}: Leefbaarometer onbekend, de rest van de woning ok", goed,
                    str([(x["buurt"]["status"], x["buurt"].get("reden"), x["bag"].get("reden")) for x in uit.values()]))
        merk = [e for k, e in (cache.get("leefbaarometer") or {}).items() if k.startswith("gemeente|")]
        ok &= check(f"{naam}: als fout bewaard (morgen opnieuw), niet als gemeente zonder buurten",
                    len(merk) == 1 and bool(merk[0].get("fout")) and web.aantal("geo.leefbaarometer.nl", "/lbm3/") == 1,
                    str(merk))
    # Tekst waar een getal hoort: de waarde wordt None, de andere velden van de buurt blijven.
    web = NepWeb(ws)
    web.lbm_extra = {"kscore": "7", "lbm": "hoog", "onv": None, "fys": True, "soc": [1], "won": float("nan")}
    uit = v.verrijk(ws, {}, cfg(), VANDAAG, http=web, ua=UA, log=STIL)
    d = [x["buurt"]["data"] for x in uit.values()]
    ok &= check("tekst waar een getal hoort: None, de andere velden blijven",
                all(x["kscore"] is None and x["lbm"] is None and x["fys"] is None and x["soc"] is None
                    and x["won"] is None and isinstance(x["afw"], float) for x in d), str(d[0]))
    ok &= check("geen interne fout", not any("interne fout" in str(x[b].get("reden")) for x in uit.values() for b in v.BRONNEN))
    ok &= check("lege gemeente blijft 'buurt niet in de Leefbaarometer'",
                v.lbm_parse({"features": []}) == {} and _gooit(lambda: v.lbm_parse({"type": "x"}), v.BronFout))
    ok &= check("gemeten antwoord: zelfde waarden als voorheen",
                v.lbm_parse(fixture("leefbaarometer_buurtscore24.json"))["BU05182812"]["kscore"] == 9)
    return ok


def test_onverwachte_vormen() -> bool:
    print("Onverwachte vorm bij elke bron: alleen die bron onbekend, nooit de hele woning")
    ws = woningen()[:1]
    gid = str(ws[0]["global_id"])
    # doel in de URL -> bronnen die er niet van afhangen en dus ok moeten blijven
    doelen = {
        "/verblijfsobject/items": ("geluid", "buurt", "kerncijfers", "veiligheid", "lucht", "klimaat", "erfgoed"),
        "/pand/items/": ("geluid", "buurt", "kerncijfers", "veiligheid", "lucht", "klimaat", "erfgoed"),
        "/buurten/items": ("bag", "geluid", "lucht", "klimaat", "erfgoed"),
        "/gemeenten/items": ("bag", "geluid", "buurt", "kerncijfers", "veiligheid", "lucht", "klimaat", "erfgoed"),
        "rce_inspire_polygons": ("bag", "geluid", "buurt", "kerncijfers", "veiligheid", "lucht", "klimaat"),
        "rce_inspire_points": ("bag", "geluid", "buurt", "kerncijfers", "veiligheid", "lucht", "klimaat"),
        "cas.cloud.sogelink.com": ("bag", "geluid", "buurt", "kerncijfers", "veiligheid", "lucht", "erfgoed"),
        "Geluid_lden": ("bag", "buurt", "kerncijfers", "veiligheid", "lucht", "klimaat", "erfgoed"),
        "rivm_nsl_": ("bag", "geluid", "buurt", "kerncijfers", "veiligheid", "klimaat", "erfgoed"),
        "/47018NED/": ("bag", "geluid", "buurt", "kerncijfers", "veiligheid", "lucht", "klimaat", "erfgoed"),
        "/47024NED/": ("bag", "geluid", "buurt", "kerncijfers", "veiligheid", "lucht", "klimaat", "erfgoed"),
        "/50150NED/": ("bag", "geluid", "buurt", "kerncijfers", "veiligheid", "lucht", "klimaat", "erfgoed"),
    }
    ok = True
    for doel, blijft in doelen.items():
        fout = []
        for body in KAPOT:
            web = NepWeb(ws)
            try:
                uit = v.verrijk(ws, {}, cfg(), VANDAAG, http=_vervang(web, lambda u, d=doel: d in u, body), ua=UA, log=STIL)
            except Exception as exc:  # noqa: BLE001
                fout.append(f"{body!r}: gooit {type(exc).__name__}")
                continue
            x = uit[gid]
            if any("interne fout" in str(x[b].get("reden")) for b in v.BRONNEN):
                fout.append(f"{body!r}: interne fout")
            elif any(x[b]["status"] != "ok" for b in blijft):
                fout.append(f"{body!r}: " + ", ".join(f"{b} {x[b]['status']}" for b in blijft if x[b]["status"] != "ok"))
        ok &= check(f"{doel}: geen interne fout, de andere bronnen ok", not fout, "; ".join(fout[:4]))

    # Tekst waar een getal of een naam hoort, binnen een verder goed antwoord.
    def run(pas_aan):
        web = NepWeb(ws)

        def http(url, timeout=None, headers=None):
            status, body = web(url, timeout=timeout, headers=headers)
            if status == 200 and "robots.txt" not in url:
                doc = json.loads(body)
                pas_aan(url, doc)
                body = json.dumps(doc).encode()
            return status, body
        return v.verrijk(ws, {}, cfg(), VANDAAG, http=http, ua=UA, log=STIL)[gid]

    def geen_fout(x) -> bool:
        return not any("interne fout" in str(x[b].get("reden")) for b in v.BRONNEN)

    def pand(url, doc):
        if "/pand/items/" in url:
            doc["properties"].update({"gebruiksdoel": 7, "bouwjaar": "oud", "aantal_verblijfsobjecten": "veel"})
    x = run(pand)
    ok &= check("BAG-pand met tekst en getal door elkaar: velden None, geen interne fout",
                geen_fout(x) and x["bag"]["status"] == "ok" and x["bag"]["data"]["gebruiksdoel_pand"] is None
                and x["bag"]["data"]["aantal_vbo_pand"] is None and x["geluid"]["status"] == "ok", str(x["bag"]))

    def vbo(url, doc):
        if "/verblijfsobject/items" in url:
            for f in doc["features"]:
                f["properties"]["gebruiksdoel"] = 12
    x = run(vbo)
    ok &= check("gebruiksdoel van het verblijfsobject is een getal: None, geen interne fout",
                geen_fout(x) and x["bag"]["status"] == "ok" and x["bag"]["data"]["gebruiksdoel"] is None, str(x["bag"]))

    def buurt(url, doc):
        if "/buurten/items" in url:
            doc["features"][0]["properties"].update({"gemeentenaam": ["x"], "buurtnaam": 5})
    x = run(buurt)
    ok &= check("gemeentenaam en buurtnaam geen tekst: buurt zonder Leefbaarometer, geen interne fout",
                geen_fout(x) and x["buurt"]["status"] == "ok" and x["buurt"]["data"]["buurtnaam"] is None
                and x["buurt"]["delen"]["leefbaarometer"] == "onbekend" and x["veiligheid"]["status"] == "ok", str(x["buurt"]))

    def code(url, doc):
        if "/buurten/items" in url:
            doc["features"][0]["properties"]["buurtcode"] = 518
    x = run(code)
    ok &= check("buurtcode geen tekst: buurt, kerncijfers en veiligheid onbekend, de rest ok",
                geen_fout(x) and all(x[b]["status"] == "onbekend" for b in ("buurt", "kerncijfers", "veiligheid"))
                and all(x[b]["status"] == "ok" for b in ("bag", "geluid", "lucht", "klimaat", "erfgoed")))

    def tevreden(url, doc):
        if "/50150NED/" in url:
            for r in doc["value"]:
                r["TevredenMetDeWoonomgeving_57"] = "veel"
    x = run(tevreden)
    ok &= check("tevredenheid als tekst: geen cijfer, geen interne fout",
                geen_fout(x) and x["buurt"]["data"]["tevreden_woonomgeving"] is None
                and x["buurt"]["data"]["tevreden_woonomgeving_min"] is None, str(x["buurt"]["data"]))
    # Een element in de cache in een onverwachte vorm telt als afwezig.
    web = NepWeb(ws)
    cache: dict = {}
    v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=STIL)
    for sectie in ("bag", "buurtcode", "kerncijfers", "geluid"):
        for e in cache[sectie].values():
            e["data"] = ["kapot"]
    cache["lucht"] = ["kapot"]
    web2 = NepWeb(ws)
    x = v.verrijk(ws, cache, cfg(), VANDAAG, http=web2, ua=UA, log=STIL)[gid]
    ok &= check("kapotte cache-elementen: opnieuw opgehaald, alles ok",
                geen_fout(x) and all(x[b]["status"] in ("ok", "niet_nodig") for b in v.BRONNEN) and len(web2.calls) > 0,
                str({b: x[b]["status"] for b in v.BRONNEN}))
    return ok


def test_uit() -> bool:
    print("Uit in de config = geen enkel verzoek")
    ws = woningen()
    web = NepWeb(ws)
    uit = v.verrijk(ws, {}, {"beoordeling": {"verrijking": {"aan": False}}}, VANDAAG, http=web, ua=UA, log=STIL)
    ok = check("nul verzoeken", len(web.calls) == 0)
    ok &= check("alles 'uit'", {x[b]["status"] for x in uit.values() for b in v.BRONNEN} == {"uit"})
    web2 = NepWeb(ws)
    uit2 = v.verrijk(ws, {}, cfg(bronnen={"geluid": False, "tevredenheid": False}), VANDAAG, http=web2, ua=UA, log=STIL)
    ok &= check("geluid uit: geen verzoek naar de geluidkaart", web2.aantal("data.rivm.nl", bevat="Geluid_lden") == 0
                and {x["geluid"]["status"] for x in uit2.values()} == {"uit"})
    ok &= check("tevredenheid uit: geen verzoek naar 50150NED, buurt wel ok", web2.aantal("dataderden.cbs.nl", "/50150NED/") == 0
                and {x["buurt"]["status"] for x in uit2.values()} == {"ok"})
    ok &= check("standaard staat de verrijking aan", v.instellingen({})[0]["aan"] is True
                and v.instellingen({})[0]["max_calls_per_run"] == 90)
    nieuw = {"kerncijfers": False, "veiligheid": False, "lucht": False, "klimaat": False, "erfgoed": False}
    web3 = NepWeb(ws)
    uit3 = v.verrijk(ws, {}, cfg(bronnen=nieuw), VANDAAG, http=web3, ua=UA, log=STIL)
    ok &= check("nieuwe bronnen elk apart uit: status 'uit' en geen verzoek",
                {x[b]["status"] for x in uit3.values() for b in nieuw} == {"uit"}
                and not any(web3.aantal(bevat=t) for t in ("47018NED", "47024NED", "rivm_nsl_", "fcab", "/rce/", "/gemeenten/")))
    web4 = NepWeb(ws)
    uit4 = v.verrijk(ws, {}, cfg(bronnen={"groen": False, "buurt": False}), VANDAAG, http=web4, ua=UA, log=STIL)
    ok &= check("groen uit: geen percentage groen in de uitvoer, lucht wel",
                all(x["lucht"]["data"]["groen_pct"] is None and x["lucht"]["data"]["no2"] is not None for x in uit4.values()))
    ok &= check("buurt uit: kerncijfers en veiligheid blijven werken",
                {x["buurt"]["status"] for x in uit4.values()} == {"uit"}
                and {x["veiligheid"]["status"] for x in uit4.values()} == {"ok"} and web4.aantal("geo.leefbaarometer.nl") == 0)
    return ok


def test_signalen() -> bool:
    print("Signaalregels")
    dr = v.DREMPELS
    ok = check("VvE van 3 = kleine VvE (let op)", v.signalen_bag({"aantal_vbo_pand": 3, "bouwjaar": 1932}, dr)[0]["niveau"] == "let_op")
    ok &= check("VvE van 16 = info", v.signalen_bag({"aantal_vbo_pand": 16, "bouwjaar": 1995}, dr)[0]["niveau"] == "info")
    ok &= check("gebruiksdoel kantoor = let op",
                any(s["niveau"] == "let_op" and "kantoorfunctie" in s["tekst"]
                    for s in v.signalen_bag({"aantal_vbo_pand": 16, "gebruiksdoel": "kantoorfunctie"}, dr)))
    f = lambda d, bj: v.signalen_fundering("ok", d, bj, 3, dr)[0]["niveau"]  # noqa: E731
    ok &= check("1932 en matig = let op", f({"verschilzetting": "matig", "paalrot": "zeer laag"}, 1932) == "let_op")
    ok &= check("1932 en hoog = sterk", f({"verschilzetting": "hoog", "paalrot": "laag"}, 1932) == "sterk")
    ok &= check("1932 en paalrot zeer hoog = sterk", f({"verschilzetting": "laag", "paalrot": "zeer hoog"}, 1932) == "sterk")
    ok &= check("1932 en laag = goed", f({"verschilzetting": "laag", "paalrot": "zeer laag"}, 1932) == "goed")
    ok &= check("onbekend bouwjaar en hoog = alleen info", f({"verschilzetting": "hoog", "paalrot": "laag"}, None) == "info")
    tekst = v.signalen_fundering("ok", {"verschilzetting": "hoog", "paalrot": "laag"}, 1932, 3, dr)[0]["tekst"]
    ok &= check("funderingstekst noemt bouwjaar, VvE en 'geen oordeel'",
                "1932" in tekst and "3 adressen" in tekst and "Geen oordeel over dit pand" in tekst)
    ok &= check("niet nodig na 1970", v.signalen_fundering("niet_nodig", None, 1998, None, dr)[0]["niveau"] == "info")
    g = lambda *x: v.signalen_geluid(dict(zip(("lden_weg", "lnight_weg", "lden_trein", "lnight_trein"), x)), dr)[0]["niveau"]  # noqa: E731
    ok &= check("48/39 dB = rustig (goed)", g(48, 39, None, None) == "goed")
    ok &= check("52/43 dB = info", g(52, 43, None, None) == "info")
    ok &= check("57 dB = let op", g(57, 46, None, None) == "let_op")
    ok &= check("61/52 dB = sterk", g(61, 52, None, None) == "sterk")
    ok &= check("trein 58 dB = let op", g(49, 40, 58, 45) == "let_op")
    ok &= check("nacht weg 48 dB = let op", g(54, 48, None, None) == "let_op")
    sig, tw = v.signalen_buurt({"buurtnaam": "Testbuurt", "kscore": 4, "onv": -0.21, "tevreden_woonomgeving": 78,
                                "tevreden_woonomgeving_min": 74, "tevreden_woonomgeving_max": 82}, dr)
    ok &= check("Leefbaarometer zwak = twijfel en sterk", tw and sig[0]["niveau"] == "sterk")
    ok &= check("overlast -0,21 = let op", any(s["niveau"] == "let_op" and "−0,21" in s["tekst"] for s in sig))
    ok &= check("tevreden 78% = let op met marge", any(s["niveau"] == "let_op" and "78%" in s["tekst"] and "74 tot 82" in s["tekst"] for s in sig))
    sig2, tw2 = v.signalen_buurt({"buurtnaam": "Testbuurt", "kscore": 8, "onv": 0.1, "tevreden_woonomgeving": 92}, dr)
    ok &= check("Leefbaarometer zeer goed = goed, geen twijfel", not tw2 and sig2[0]["niveau"] == "goed")
    alle = json.dumps([sig, sig2, tekst], ensure_ascii=False)
    ok &= check("geen em dash of gedachtestreepje", "\u2014" not in alle and "\u2013" not in alle)
    # Door verrijk(): kleine VvE en fundering samen.
    ws = woningen()
    oud = next(w for w in ws if (w.get("construction_year") or 9999) < 1970)
    web = NepWeb([oud])
    web.pand[str(oud["global_id"])] = 3
    web.kea[str(oud["global_id"])] = (12.0, 0.1)
    uit = v.verrijk([oud], {}, cfg(), VANDAAG, http=web, ua=UA, log=STIL)[str(oud["global_id"])]
    ok &= check("door verrijk(): kleine VvE en fundering hoog = sterk",
                uit["bag"]["signalen"][0]["niveau"] == "let_op" and uit["fundering"]["signalen"][0]["niveau"] == "sterk"
                and uit["fundering"]["data"] == {"verschilzetting": "hoog", "paalrot": "zeer laag"})
    return ok


def test_robots() -> bool:
    print("robots.txt per host eerst")
    regels = v.robots_regels("User-agent: *\nAllow: /\nDisallow: /bzk/locatieserver/*\n")
    ok = check("PDOK: BAG mag", v.robots_mag(regels, "/kadaster/bag/ogc/v2/collections/pand/items?f=json"))
    ok &= check("PDOK: Locatieserver niet", not v.robots_mag(regels, "/bzk/locatieserver/search/v3_1/free?q=x"))
    ok &= check("leeg bestand = alles mag", v.robots_mag(v.robots_regels(""), "/lbm3/ows"))
    ok &= check("Disallow: / verbiedt alles", not v.robots_mag(v.robots_regels("User-agent: *\nDisallow: /\n"), "/x"))
    eigen = v.robots_regels("User-agent: *\nDisallow: /\n\nUser-agent: funda-dagelijkse-check\nAllow: /\n")
    ok &= check("eigen groep gaat voor '*'", v.robots_mag(eigen, "/x"))
    ok &= check("$ en * in patronen", not v.robots_mag(v.robots_regels("User-agent: *\nDisallow: /*.pdf$\n"), "/a/b.pdf")
                and v.robots_mag(v.robots_regels("User-agent: *\nDisallow: /*.pdf$\n"), "/a/b.pdf?x=1"))
    ws = woningen()[:3]
    web = NepWeb(ws)
    web.robots["data.rivm.nl"] = (200, b"User-agent: *\nDisallow: /geo/\n")
    cache: dict = {}
    uit = v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=STIL)
    ok &= check("verboden pad: alleen robots.txt opgevraagd", web.aantal("data.rivm.nl") == 1
                and web.aantal("data.rivm.nl", "/robots.txt") == 1)
    ok &= check("geluid onbekend met robots als reden",
                all("robots" in (x["geluid"]["reden"] or "") for x in uit.values()))
    web2 = NepWeb(ws)
    web2.robots["data.rivm.nl"] = (200, b"User-agent: *\nDisallow: /geo/\n")
    v.verrijk(ws, cache, cfg(), VANDAAG, http=web2, ua=UA, log=STIL)
    ok &= check("robots.txt zelfde dag uit de cache", web2.aantal("data.rivm.nl") == 0)
    web2b = NepWeb(ws)
    web2b.robots["data.rivm.nl"] = (200, b"User-agent: *\nDisallow: /geo/\n")
    v.verrijk(ws, cache, cfg(), dag(1), http=web2b, ua=UA, log=STIL)
    ok &= check("robots.txt volgende dag opnieuw (één keer)", web2b.aantal("data.rivm.nl") == 1
                and web2b.aantal("data.rivm.nl", "/robots.txt") == 1)
    web3 = NepWeb(ws)
    web3.robots["api.pdok.nl"] = (503, b"")
    uit3 = v.verrijk(ws, {}, cfg(), VANDAAG, http=web3, ua=UA, log=STIL)
    ok &= check("robots.txt met 5xx: host deze run niet gebruiken", web3.aantal("api.pdok.nl") == 1
                and {x["bag"]["status"] for x in uit3.values()} == {"onbekend"})
    return ok


def test_robots_een_dag() -> bool:
    """RFC 9309 par. 2.4: een gecachete robots.txt hooguit 24 uur gebruiken, tenzij hij onbereikbaar
    is. Eindreview: de cache hield hem 30 dagen vers, dus een nieuwe 'Disallow: /' werd tot een maand
    lang genegeerd. Nu: vers op de dag van ophalen; de laatste goede versie (hooguit 30 dagen) alleen
    als terugval bij een time-out of 5xx. Een weigering (401/403/429) is geen onbereikbaarheid."""
    print("robots.txt hooguit een dag gecacht, 30 dagen alleen als terugval bij onbereikbaar")
    url = "https://data.rivm.nl/geo/alo/wms?service=WMS&request=GetFeatureInfo"
    robots = "https://data.rivm.nl/robots.txt"

    def web(antwoord):
        calls: list[str] = []

        def http(u, timeout=None, headers=None):
            calls.append(u)
            if u.endswith("/robots.txt"):
                if isinstance(antwoord, Exception):
                    raise antwoord
                return antwoord
            return 200, b"{}"
        return http, calls

    def poging(cache, n, antwoord, keer=1, **kw):
        http, calls = web(antwoord)
        s = v.Sessie(cache, dag(n), http=http, ua=UA, pauze_s=0, **kw)
        uit = []
        for _ in range(keer):
            try:
                s.haal_json(url)
                uit.append("ok")
            except v.BronFout as exc:
                uit.append(f"gestopt: {exc}")
        return uit, calls

    def alles_mag() -> dict:   # gisteren gemeten: geen regels
        c: dict = {}
        v.cache_schrijf(c, "robots", "data.rivm.nl", VANDAAG, data={"regels": []})
        return c

    verbiedt = (200, b"User-agent: *\nDisallow: /\n")
    ok = True
    uit, calls = poging(alles_mag(), 0, verbiedt)
    ok &= check("zelfde dag: uit de cache", uit == ["ok"] and calls == [url], str(calls))
    uit, calls = poging(alles_mag(), 1, verbiedt)
    ok &= check("volgende dag: robots.txt opnieuw, nieuw verbod geldt meteen",
                calls == [robots] and uit == ["gestopt: robots.txt staat dit pad niet toe"], f"{uit} {calls}")
    uit, calls = poging(alles_mag(), 1, verbiedt, robots_dagen=30)
    ok &= check("robots_dagen 30 uit een oude config: toch hooguit een dag", calls == [robots], str(calls))
    ok &= check("standaard in de config: 1 dag", v.STANDAARD["bewaar_dagen"]["robots"] == 1)

    c = alles_mag()
    uit, calls = poging(c, 10, (503, b""), keer=3)
    ok &= check("onbereikbaar (503): laatste goede versie als terugval, één robots-verzoek per run",
                uit == ["ok"] * 3 and calls == [robots, url, url, url], f"{uit} {calls}")
    ok &= check("terugval laat de goede versie in de cache staan",
                c["robots"]["data.rivm.nl"] == {"fetched": VANDAAG, "data": {"regels": []}}, str(c["robots"]))
    uit, calls = poging(alles_mag(), 10, TimeoutError("nep"))
    ok &= check("onbereikbaar (time-out): ook de terugval", uit == ["ok"] and calls == [robots, url], f"{uit} {calls}")
    uit, calls = poging(alles_mag(), 31, (503, b""))
    ok &= check("terugval ouder dan 30 dagen: host deze run niet gebruiken",
                calls == [robots] and uit[0].startswith("gestopt"), f"{uit} {calls}")
    uit, calls = poging(alles_mag(), 1, (403, b""))
    ok &= check("weigering (403) is geen onbereikbaarheid: geen terugval",
                calls == [robots] and uit[0].startswith("gestopt"), f"{uit} {calls}")
    uit, calls = poging({}, 0, (503, b""))
    ok &= check("zonder eerdere versie: 503 stopt de host, zoals voorheen",
                calls == [robots] and uit[0].startswith("gestopt"), f"{uit} {calls}")
    return ok


def test_log() -> bool:
    print("Logregels: alleen aantallen, geen adressen, postcodes of coördinaten")
    ws = woningen()
    web = NepWeb(ws)
    web.status["dataderden.cbs.nl"] = 403
    logs: list[str] = []
    v.verrijk(ws, {}, cfg(max_calls_per_run=60), VANDAAG, http=web, ua=UA, log=logs.append)
    tekst = "\n".join(logs)
    ok = check("er zijn logregels", len(logs) >= 2 and "verzoeken van 60" in tekst, tekst)
    ok &= check("geen postcode", not re.search(r"\b\d{4}\s?[A-Z]{2}\b", tekst), tekst)
    ok &= check("geen coördinaten", not re.search(r"\b5[0-3]\.\d{3}|\b[3-7]\.\d{4}", tekst), tekst)
    straten = {re.sub(r"\s*\d.*$", "", w.get("title") or "") for w in ws}
    ok &= check("geen straatnamen", not any(s and s in tekst for s in straten))
    ok &= check("geen buurtnamen", not any((w.get("neighbourhood") or "~") in tekst for w in ws))
    ok &= check("gestopte host gemeld met status", "dataderden.cbs.nl deze run gestopt" in tekst and "403" in tekst)
    ok &= check("nieuwe bronnen in de log, per status geteld",
                all(re.search(rf"{b} \d+ (ok|onbekend|budget|uit)", tekst)
                    for b in ("kerncijfers", "veiligheid", "lucht", "klimaat", "erfgoed", "school")), tekst)
    web2 = NepWeb(ws)
    for w in ws:
        web2.gezicht.add(str(w["global_id"]))
    logs2: list[str] = []
    v.verrijk(ws, {}, cfg(), VANDAAG, http=web2, ua=UA, log=logs2.append)
    tekst2 = "\n".join(logs2)
    ok &= check("geen naam van een beschermd gezicht, buurt of gemeente en geen buurtcode in de log",
                not any(t in tekst2 for t in ("Binnenhof", "Gravenhage", "Voorburg", "BU9", "GM0518"))
                and not any((w.get("neighbourhood") or "~") in tekst2 for w in ws), tekst2)
    ok &= check("alleen regels die met [verrijking] beginnen", all(r.startswith("[verrijking] ") for r in logs2))
    return ok


def test_bag_matching() -> bool:
    print("BAG: toevoeging, meerdere panden, vreemde pand-link")
    pand = v.BAG_PAND_PREFIX
    def f(pc, nr, letter, toev, href, doel="woonfunctie"):
        return {"properties": {"postcode": pc, "huisnummer": nr, "huisletter": letter, "toevoeging": toev,
                               "gebruiksdoel": doel, "pand.href": [href]}}
    antw = {"features": [f("1234AB", 10, None, "1", pand + "a"), f("1234AB", 10, None, "2", pand + "a"),
                         f("1234AB", 10, "A", None, pand + "a", "winkelfunctie"), f("1234AB", 12, None, None, pand + "b")]}
    vbo, panden = v.bag_kies(antw, "1234AB", "10", "2")
    ok = check("toevoeging 2 exact", vbo["toevoeging"] == "2" and panden == [pand + "a"])
    vbo, panden = v.bag_kies(antw, "1234AB", "10", "A")
    ok &= check("huisletter A exact", vbo["huisletter"] == "A")
    vbo, panden = v.bag_kies(antw, "1234AB", "10", "")
    ok &= check("geen toevoeging, alles in één pand: pand wel, object niet", vbo is None and panden == [pand + "a"])
    vbo, panden = v.bag_kies(antw, "1234AB", "10", "-II")
    ok &= check("onbekende toevoeging, één pand: pand wel", vbo is None and panden == [pand + "a"])
    antw2 = {"features": [f("1234AB", 10, None, "1", pand + "a"), f("1234AB", 10, None, "2", pand + "b")]}
    ok &= check("twee panden zonder exacte treffer: geen keuze", v.bag_kies(antw2, "1234AB", "10", "")[1] == [])
    ok &= check("ander nummer telt niet", v.bag_kies(antw, "1234AB", "11", "")[1] == [])
    ws = woningen()[:1]
    web = NepWeb(ws)
    orig = web.__call__

    def vreemd(url, timeout=None, headers=None):
        st, body = orig(url, timeout=timeout, headers=headers)
        if "/verblijfsobject/items" in url:
            d = json.loads(body)
            for x in d["features"]:
                x["properties"]["pand.href"] = ["https://elders.example/pand/1"]
            body = json.dumps(d).encode()
        return st, body
    uit = v.verrijk(ws, {}, cfg(), VANDAAG, http=vreemd, ua=UA, log=STIL)
    ok &= check("pand-link naar een andere host wordt niet gevolgd",
                uit[str(ws[0]["global_id"])]["bag"]["status"] == "onbekend"
                and not any("elders.example" in u for u in web.calls))
    ws2 = copy.deepcopy(woningen()[:1])
    ws2[0]["latitude"] += 0.0003                   # punt net naast het adres: ruimere tweede poging
    web2 = NepWeb(woningen()[:1])
    web2.ws = woningen()[:1]
    uit2 = v.verrijk(ws2, {}, cfg(), VANDAAG, http=web2, ua=UA, log=STIL)
    ok &= check("ruimere tweede poging vindt het adres", uit2[str(ws2[0]["global_id"])]["bag"]["status"] == "ok"
                and sum("/verblijfsobject/" in u and "gebruiksdoel=" not in u for u in web2.calls) == 2)
    return ok


def test_vorm() -> bool:
    print("Vorm van de uitvoer: wat funda_beoordeling leest (contract in funda_beoordeling.py)")
    import funda_beoordeling as fb
    ws = woningen()
    web = NepWeb(ws)
    web.status["data.rivm.nl"] = 500
    uit = v.verrijk(ws, {}, cfg(), VANDAAG, http=web, ua=UA, log=STIL)
    w = uit[str(ws[0]["global_id"])]
    # Door de lezer van het model zelf: fb._bron() geeft (status, data, reden) per bron.
    gelezen = {b: fb._bron(w, b) for b in v.BRONNEN}
    ok = check("bronnen", set(w) >= {"bag", "fundering", "geluid", "buurt"})
    ok &= check("status zoals het model hem leest",
                {b: st for b, (st, _, _) in gelezen.items()}
                == {"bag": "ok", "fundering": w["fundering"]["status"], "geluid": "onbekend", "buurt": "ok",
                    "kerncijfers": "ok", "veiligheid": "ok", "lucht": "onbekend", "klimaat": "ok", "erfgoed": "ok",
                    "school": "ok"})
    ok &= check("bag: bouwjaar en aantal_vbo_pand", {"bouwjaar", "aantal_vbo_pand"} <= set(gelezen["bag"][1] or {}))
    ok &= check("geluid kapot: geen data, wel een reden",
                gelezen["geluid"][1] is None and bool(gelezen["geluid"][2]))
    ok &= check("buurt: kscore, onv, tevreden_woonomgeving",
                {"kscore", "onv", "tevreden_woonomgeving"} <= set(gelezen["buurt"][1] or {}))
    st_fu, fu, _ = gelezen["fundering"]
    ok &= check("fundering: verschilzetting en paalrot, of niet_nodig",
                st_fu == "niet_nodig" or set(fu or {}) == {"verschilzetting", "paalrot"})
    for b in v.BRONNEN:
        ok &= check(f"{b}: status, data, reden, signalen",
                    {"status", "data", "reden", "signalen"} <= set(w[b]))
    ok &= check("buurt: twijfel en delen", "twijfel" in w["buurt"] and set(w["buurt"]["delen"]) ==
                {"buurtcode", "leefbaarometer", "tevredenheid"})
    ok &= check("prioriteit: Past voor Krap voor onbekend voor Past niet",
                sorted(["PAST NIET", None, "KRAP", "PAST"], key=lambda p: v.prioriteit({"beoordeling": {"poort": p}}))
                == ["PAST", "KRAP", None, "PAST NIET"])
    ok &= check("prioriteit: poort en score uit d[\"_beoordeling\"]",
                v.prioriteit({"_beoordeling": {"poort": "KRAP", "score": 6.0}}) == (1, -6.0))
    return ok


def test_ua() -> bool:
    print("User-agent: één constante in funda_verrijking, door funda_zoek en funda_rapport hergebruikt")
    import funda_rapport
    import funda_sitemap_zoek
    import funda_zoek
    ok = check("de waarde zelf (met repo-link)", v.EERLIJKE_UA == UA)
    ok &= check("funda_zoek exporteert dezelfde constante als EERLIJKE_UA", funda_zoek.EERLIJKE_UA is v.EERLIJKE_UA)
    ok &= check("funda_rapport gebruikt dezelfde constante", funda_rapport.EERLIJKE_UA is v.EERLIJKE_UA)
    ok &= check("robots.txt: de naam voor de '/'", v.ROBOTS_AGENT == "funda-dagelijkse-check")
    ok &= check("niet voor www.funda.nl: daar het vaste Safari-profiel",
                funda_sitemap_zoek.UA != v.EERLIJKE_UA and "Safari" in funda_sitemap_zoek.UA)
    # Geen tweede kopie van de waarde in de code (tests mogen hem vastpinnen, zoals UA hierboven).
    code = sorted(HIER.glob("funda_*.py")) + sorted((HIER / "scripts").glob("*.py"))
    kopie = [p.name for p in code if p.name != "funda_verrijking.py"
             and "funda-dagelijkse-check/" in p.read_text(encoding="utf-8")]
    ok &= check("de waarde staat alleen in funda_verrijking.py", not kopie, str(kopie))
    web = NepWeb(woningen()[:1])
    v.verrijk(woningen()[:1], {}, cfg(), VANDAAG, http=web, log=STIL)
    ok &= check("zonder ua-parameter: EERLIJKE_UA in de header",
                {h.get("User-Agent") for h in web.headers} == {v.EERLIJKE_UA})
    return ok


def test_een_bron() -> bool:
    print("Eén bron: verrijkingsstandaard hier, klassen en drempels uit funda_beoordeling")
    import funda_beoordeling as fb
    ok = check("funda_beoordeling.STANDAARD heeft geen eigen verrijkingsblok", "verrijking" not in fb.STANDAARD)
    ok &= check("laad_config zonder override: geen verrijkingsblok", "verrijking" not in fb.laad_config({}))
    # De productieroute: funda_rapport geeft laad_config() door aan verrijk() en dus aan instellingen().
    ok &= check("standaard uit funda_verrijking.STANDAARD", v.instellingen(fb.laad_config({}))[0] == v.STANDAARD)
    eigen = {"beoordeling": {"verrijking": {"max_calls_per_run": 7, "bronnen": {"geluid": False}},
                             "drempels": {"geluid_rustig_lden": 45}}}
    vcfg, dr = v.instellingen(fb.laad_config(eigen))
    ok &= check("override beoordeling.verrijking werkt (via laad_config)",
                vcfg["max_calls_per_run"] == 7 and vcfg["bronnen"]["geluid"] is False
                and vcfg["bronnen"]["bag"] is True and vcfg["timeout_s"] == v.STANDAARD["timeout_s"]
                and vcfg["bewaar_dagen"] == v.STANDAARD["bewaar_dagen"], str(vcfg))
    ok &= check("override werkt ook op de hele persoonlijke config", v.instellingen(eigen)[0] == vcfg)
    ok &= check("override drempels werkt", dr["geluid_rustig_lden"] == 45)
    ok &= check("standaard ongewijzigd na een override", v.STANDAARD["max_calls_per_run"] == 90
                and v.STANDAARD["bronnen"]["geluid"] is True)
    ok &= check("LBM_KLASSE en FUND_KLASSE zijn die van funda_beoordeling",
                v.LBM_KLASSE is fb.LBM_KLASSE and v.FUND_KLASSE is fb.FUND_KLASSE)
    ok &= check("klassen van de Klimaateffectatlas zijn precies FUND_KLASSE, van laag naar hoog",
                all([k for _, k in grenzen] == list(fb.FUND_KLASSE) for grenzen in v.KEA_KLASSEN.values()))
    ok &= check("drempels van de verrijking komen uit funda_beoordeling.STANDAARD",
                v.DREMPELS == {k: fb.STANDAARD["drempels"][k] for k in v.DREMPEL_SLEUTELS}
                and v.instellingen({})[1] == v.DREMPELS)
    bron = (HIER / "funda_verrijking.py").read_text(encoding="utf-8")
    ok &= check("geen eigen kopie van de klassen in funda_verrijking.py",
                "LBM_KLASSE = " not in bron and "FUND_KLASSE = " not in bron)
    return ok


def test_doorverwijzing() -> bool:
    print("Doorverwijzingen: alleen dezelfde host, behalve robots.txt naar robots.txt")
    import urllib.request
    h = v._ZelfdeHost()

    def volgt(van: str, naar: str) -> bool:
        req = urllib.request.Request(van)
        return h.redirect_request(req, None, 301, "Moved", {}, naar) is not None
    ok = check("zelfde host via https", volgt("https://api.pdok.nl/a", "https://api.pdok.nl/b"))
    ok &= check("andere host niet", not volgt("https://data.rivm.nl/geo/x", "https://elders.example/geo/x"))
    ok &= check("http niet", not volgt("https://api.pdok.nl/a", "http://api.pdok.nl/a"))
    ok &= check("robots.txt naar robots.txt op een andere host wel (RFC 9309)",
                volgt("https://data-api.ecb.europa.eu/robots.txt", "https://data.ecb.europa.eu/robots.txt"))
    ok &= check("robots.txt naar een ander pad niet",
                not volgt("https://data-api.ecb.europa.eu/robots.txt", "https://elders.example/x"))
    return ok


class NepGeo:
    """Nep-HTTP voor de geocoding: robots.txt van api.pdok.nl en de collectie adres in de gemeten vorm.

    punten: postcode -> lijst van (lon, lat, status). Een postcode die er niet in staat, geeft een
    lege FeatureCollection, zoals PDOK bij een onbekende postcode."""

    def __init__(self, punten: dict | None = None, robots: tuple[int, bytes] | None = None):
        self.punten = punten or {}
        self.robots = robots or (200, b"User-agent: *\nAllow: /\nDisallow: /bzk/locatieserver/*\n")
        self.calls: list[str] = []
        self.timeouts: list = []
        self.headers: list[dict] = []
        self.status: int | None = None
        self.time_out = False

    def __call__(self, url: str, timeout=None, headers=None):
        self.calls.append(url)
        self.timeouts.append(timeout)
        self.headers.append(dict(headers or {}))
        d = urllib.parse.urlparse(url)
        if d.path == "/robots.txt":
            return self.robots
        if self.time_out:
            raise TimeoutError("nep")
        if self.status is not None:
            return self.status, b"{}"
        if d.hostname == "api.pdok.nl" and d.path.endswith("/adres/items"):
            pc = urllib.parse.parse_qs(d.query)["postcode"][0]
            basis = fixture("bag_adres_postcode.json")
            sjabloon = basis["features"][0]
            fs = []
            for lon, lat, status in self.punten.get(pc, []):
                f = copy.deepcopy(sjabloon)
                f["properties"].update({"postcode": pc, "status": status})
                f["geometry"]["coordinates"] = [lon, lat]
                fs.append(f)
            basis["features"], basis["numberReturned"] = fs, len(fs)
            return 200, json.dumps(basis).encode()
        return 404, b"{}"


def test_geocode() -> bool:
    """Postcode naar punt via de BAG-collectie adres op api.pdok.nl (CLAUDE.md, "Geocoding en routes")."""
    print("Geocoding van postcodes via PDOK BAG (adres)")
    ok = check("postcode_norm", v.postcode_norm("2511 bt") == "2511BT" and v.postcode_norm(" 2511BT ") == "2511BT"
               and v.postcode_norm("251BT") is None and v.postcode_norm(None) is None
               and v.postcode_norm("2511BT1") is None)
    ok &= check("coord_paar", v.coord_paar([52.1, 4.3]) == (52.1, 4.3) and v.coord_paar(("52", "4")) == (52.0, 4.0)
                and v.coord_paar([52.1]) is None and v.coord_paar(["x", 4]) is None and v.coord_paar(None) is None)
    url = v.postcode_url("2511BT")
    d = urllib.parse.urlparse(url)
    ok &= check("URL: BAG-collectie adres op api.pdok.nl, filter op postcode, f=json",
                d.hostname == "api.pdok.nl" and d.path == "/kadaster/bag/ogc/v2/collections/adres/items"
                and urllib.parse.parse_qs(d.query) == {"postcode": ["2511BT"], "limit": [str(v.GEOCODE_LIMIET)],
                                                       "f": ["json"]}, url)
    regels = v.robots_regels("User-agent: *\nAllow: /\nDisallow: /bzk/locatieserver/*\n")
    ok &= check("robots.txt van api.pdok.nl staat dit pad toe", v.robots_mag(regels, d.path + "?" + d.query))

    # Het echte (ingekorte) antwoord: 4 adressen, waarvan 1 ingetrokken. Gemiddelde van de 3 uitgegeven.
    echt = fixture("bag_adres_postcode.json")
    punt = v.postcode_punt_parse(echt, "2511BT")
    uitgegeven = [f["geometry"]["coordinates"] for f in echt["features"]
                  if f["properties"]["status"] == "Naamgeving uitgegeven"]
    verwacht = (round(sum(c[1] for c in uitgegeven) / 3, 6), round(sum(c[0] for c in uitgegeven) / 3, 6))
    ok &= check("echt antwoord: gemiddelde van de uitgegeven adressen, (lat, lon)",
                len(uitgegeven) == 3 and punt == verwacht and 52.07 < punt[0] < 52.08 and 4.31 < punt[1] < 4.32,
                str(punt))
    alleen_ingetrokken = copy.deepcopy(echt)
    alleen_ingetrokken["features"] = [f for f in alleen_ingetrokken["features"]
                                      if f["properties"]["status"] != "Naamgeving uitgegeven"]
    ok &= check("alleen een ingetrokken adres: dat punt",
                v.postcode_punt_parse(alleen_ingetrokken, "2511BT") == (52.078037, 4.317236))
    ok &= check("andere postcode in het antwoord telt niet", v.postcode_punt_parse(echt, "9999ZZ") is None)
    buiten = copy.deepcopy(echt)
    for f in buiten["features"]:
        f["geometry"]["coordinates"] = [52.07, 4.31]          # omgedraaid: geen punt in Nederland
    ok &= check("punt buiten Nederland telt niet", v.postcode_punt_parse(buiten, "2511BT") is None)
    ok &= check("leeg antwoord", v.postcode_punt_parse({"features": []}, "2511BT") is None
                and v.postcode_punt_parse({}, "2511BT") is None)

    # Door de Geocoder, met fictieve postcodes.
    web = NepGeo({"1011AB": [(4.90, 52.37, "Naamgeving uitgegeven"), (4.91, 52.38, "Naamgeving uitgegeven")]})
    g = v.Geocoder(http=web, ua=UA, slaap=STIL)
    punt, reden = g.punt("1011 ab")
    ok &= check("gevonden: (lat, lon), geen reden", punt == (52.375, 4.905) and reden is None, f"{punt} {reden}")
    ok &= check("eerst robots.txt van api.pdok.nl, dan de adresvraag",
                [urllib.parse.urlparse(u).path for u in web.calls]
                == ["/robots.txt", "/kadaster/bag/ogc/v2/collections/adres/items"], str(web.calls))
    ok &= check("eerlijke user-agent en een ruime time-out",
                {h.get("User-Agent") for h in web.headers} == {UA} and all(t >= 30 for t in web.timeouts),
                str(web.timeouts))
    g.punt("1011AB")
    ok &= check("zelfde postcode deze run: geen tweede verzoek", len(web.calls) == 2, str(len(web.calls)))
    punt, reden = g.punt("1012AB")
    ok &= check("onbekende postcode: None met reden, zonder postcode erin",
                punt is None and "niet gevonden" in (reden or "") and "1012" not in (reden or ""), str(reden))
    g.punt("1012AB")
    ok &= check("ook een mislukte postcode maar één poging per run, robots.txt één keer",
                len(web.calls) == 3 and sum(u.endswith("/robots.txt") for u in web.calls) == 1, str(web.calls))
    ok &= check("ongeldige postcode: geen verzoek", g.punt("onzin") == (None, "geen geldige postcode")
                and len(web.calls) == 3)
    ok &= check("alleen api.pdok.nl, nooit Nominatim of de Locatieserver",
                {urllib.parse.urlparse(u).hostname for u in web.calls} == {"api.pdok.nl"}
                and not any("locatieserver" in u or "nominatim" in u for u in web.calls))

    web = NepGeo({"1011AB": [(4.9, 52.37, "Naamgeving uitgegeven")]})
    web.time_out = True
    g = v.Geocoder(http=web, ua=UA, slaap=STIL)
    eerste, tweede = g.punt("1011AB"), g.punt("1012AB")
    ok &= check("time-out: None, en de host is deze run dicht (geen tweede poging)",
                eerste[0] is None and tweede[0] is None and len(web.calls) == 2 and "api.pdok.nl" in g.sessie.dicht,
                f"{eerste} {tweede} {web.calls}")
    for status in (403, 429, 503):
        web = NepGeo({"1011AB": [(4.9, 52.37, "Naamgeving uitgegeven")]})
        web.status = status
        g = v.Geocoder(http=web, ua=UA, slaap=STIL)
        punt, reden = g.punt("1011AB")
        g.punt("1012AB")
        ok &= check(f"status {status}: None, host dicht, niet omzeild", punt is None and str(status) in (reden or "")
                    and len(web.calls) == 2, f"{reden} {web.calls}")
    web = NepGeo({"1011AB": [(4.9, 52.37, "Naamgeving uitgegeven")]},
                 robots=(200, b"User-agent: *\nDisallow: /kadaster/\n"))
    punt, reden = v.Geocoder(http=web, ua=UA, slaap=STIL).punt("1011AB")
    ok &= check("robots.txt verbiedt het pad: alleen robots.txt opgevraagd",
                punt is None and "robots" in (reden or "") and len(web.calls) == 1, f"{reden} {web.calls}")
    web = NepGeo()

    def kapot(url, timeout=None, headers=None):
        web.calls.append(url)
        return (200, b"User-agent: *\nAllow: /\n") if url.endswith("/robots.txt") else (200, b"geen json")
    punt, reden = v.Geocoder(http=kapot, ua=UA, slaap=STIL).punt("1011AB")
    ok &= check("geen geldige JSON: None met reden, gooit niet", punt is None and "JSON" in (reden or ""), str(reden))
    return ok


def test_geocode_gedeelde_stand() -> bool:
    """Geocoding en verrijking spreken allebei api.pdok.nl aan en hebben één stand (CLAUDE.md, "Geocoding en
    routes"): een weigering geldt een dag voor beide en komt in de cache, een serverfout sluit de host de
    rest van de run ook voor de verrijking, robots.txt één keer per run. Een time-out van het zware
    postcodeverzoek gaat niet mee. Fictieve postcodes, de 13 fictieve woningen."""
    print("Geocoding en verrijking: één stand voor api.pdok.nl")
    ws = woningen()[:3]
    pdok_paden = ("/kadaster/bag/", "/cbs/wijken-en-buurten-2024/")
    ok = check("limit=1 in de adresvraag (stopt bij het eerste adres)", "&limit=1&" in v.postcode_url("1011AB"),
               v.postcode_url("1011AB"))

    # 1. Weigering bij de geocoding: de verrijking in dezelfde run stuurt niets naar api.pdok.nl.
    geo = NepGeo({"1011AB": [(4.9, 52.37, "Naamgeving uitgegeven")]})
    geo.status = 429
    g = v.Geocoder(http=geo, ua=UA, slaap=STIL, vandaag=VANDAAG, cache={})   # de cache, los geladen
    punt, reden = g.punt("1011AB")
    ok &= check("geocoding: 429 = geen punt", punt is None and "429" in (reden or ""), str(reden))
    cache: dict = {}                                                          # de cache van genereer_rapport
    web = NepWeb(ws)
    logs: list[str] = []
    uit = v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=logs.append, vooraf=g.sessie)
    ok &= check("verrijking dezelfde run: geen verzoek naar api.pdok.nl, ook geen robots.txt",
                web.aantal("api.pdok.nl") == 0, str([u for u in web.calls if "pdok" in u][:3]))
    ok &= check("en bag onbekend met de weigering als reden, andere hosts gewoon",
                all(uit[str(w["global_id"])]["bag"]["status"] == "onbekend"
                    and "429" in (uit[str(w["global_id"])]["bag"]["reden"] or "") for w in ws)
                and web.aantal("data.rivm.nl") > 0)
    ok &= check("weigering in funda_enrichment_cache.json (verrijking_weigering)",
                (cache.get("verrijking_weigering") or {}).get("api.pdok.nl") == {"datum": VANDAAG, "status": 429},
                str(cache.get("verrijking_weigering")))
    ok &= check("log: api.pdok.nl gestopt, alleen de reden",
                any("api.pdok.nl deze run gestopt: geweigerd (status 429)" in r for r in logs), str(logs))
    web2 = NepWeb(ws)
    v.verrijk(ws, cache, cfg(), VANDAAG, http=web2, ua=UA, log=STIL)
    ok &= check("volgende run dezelfde dag: nog steeds dicht", web2.aantal("api.pdok.nl") == 0)
    web3 = NepWeb(ws)
    uit3 = v.verrijk(ws, cache, cfg(), dag(1), http=web3, ua=UA, log=STIL)
    ok &= check("dag erna: opnieuw, en dan ok", web3.aantal("api.pdok.nl", "/kadaster/bag/") >= 1
                and all(uit3[str(w["global_id"])]["bag"]["status"] == "ok" for w in ws))

    # 2. Weigering bij de verrijking: de Geocoder (die de cache meekrijgt) vraagt die dag niets.
    cache = {"verrijking_weigering": {"api.pdok.nl": {"datum": VANDAAG, "status": 403}}}
    geo = NepGeo({"1011AB": [(4.9, 52.37, "Naamgeving uitgegeven")]})
    punt, reden = v.Geocoder(http=geo, ua=UA, slaap=STIL, vandaag=VANDAAG, cache=cache).punt("1011AB")
    ok &= check("eerdere weigering van de verrijking: geocoding stuurt niets, ook geen robots.txt",
                punt is None and "403" in (reden or "") and geo.calls == [], f"{reden} {geo.calls}")
    punt, _ = v.Geocoder(http=geo, ua=UA, slaap=STIL, vandaag=dag(1), cache=cache).punt("1011AB")
    ok &= check("dag erna: geocoding weer geprobeerd", punt == (52.37, 4.9) and len(geo.calls) == 2, str(geo.calls))

    # 3. Serverfout bij de geocoding: de rest van de run dicht, niet bewaard.
    geo = NepGeo({"1011AB": [(4.9, 52.37, "Naamgeving uitgegeven")]})
    geo.status = 503
    g = v.Geocoder(http=geo, ua=UA, slaap=STIL, vandaag=VANDAAG, cache={})
    g.punt("1011AB")
    cache = {}
    web = NepWeb(ws)
    v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=STIL, vooraf=g.sessie)
    ok &= check("503 bij de geocoding: verrijking deze run niet naar api.pdok.nl, geen weigering bewaard",
                web.aantal("api.pdok.nl") == 0 and not (cache.get("verrijking_weigering") or {}))
    web2 = NepWeb(ws)
    v.verrijk(ws, cache, cfg(), VANDAAG, http=web2, ua=UA, log=STIL)
    ok &= check("volgende run: weer geprobeerd", web2.aantal("api.pdok.nl", "/kadaster/bag/") >= 1)

    # 4. Time-out bij de geocoding: de verrijking gaat door, robots.txt niet opnieuw.
    geo = NepGeo({"1011AB": [(4.9, 52.37, "Naamgeving uitgegeven")]})
    geo.time_out = True
    g = v.Geocoder(http=geo, ua=UA, slaap=STIL, vandaag=VANDAAG, cache={})
    punt, _ = g.punt("1011AB")
    cache = {}
    web = NepWeb(ws)
    uit = v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=STIL, vooraf=g.sessie)
    ok &= check("time-out bij de geocoding: verrijking vraagt api.pdok.nl wel, en krijgt bag",
                punt is None and any(web.aantal("api.pdok.nl", p) for p in pdok_paden)
                and all(uit[str(w["global_id"])]["bag"]["status"] == "ok" for w in ws))
    ok &= check("robots.txt van api.pdok.nl één keer deze run (bij de geocoding)",
                sum(u.endswith("/robots.txt") for u in geo.calls) == 1 and web.aantal("api.pdok.nl", "/robots.txt") == 0)

    # 5. Geslaagd: robots.txt één keer, en in de cache.
    geo = NepGeo({"1011AB": [(4.9, 52.37, "Naamgeving uitgegeven")]})
    g = v.Geocoder(http=geo, ua=UA, slaap=STIL, vandaag=VANDAAG, cache={})
    g.punt("1011AB")
    cache = {}
    web = NepWeb(ws)
    v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=STIL, vooraf=g.sessie)
    ok &= check("geslaagd: robots.txt niet opnieuw, wel in de cache",
                web.aantal("api.pdok.nl", "/robots.txt") == 0 and web.aantal("api.pdok.nl", "/kadaster/bag/") >= 1
                and ((cache.get("robots") or {}).get("api.pdok.nl") or {}).get("fetched") == VANDAAG)

    # 6. neem_cache_over: per host de nieuwste, de Geocoder bij gelijke datum; verrijking uit = toch bewaard.
    nieuwer = {"robots": {"api.pdok.nl": {"fetched": dag(1), "data": {"regels": []}}}}
    v.neem_cache_over(nieuwer, g.sessie)
    ok &= check("neem_cache_over: een nieuwere versie blijft staan", nieuwer["robots"]["api.pdok.nl"]["fetched"] == dag(1))
    geo = NepGeo()
    geo.status = 429
    g = v.Geocoder(http=geo, ua=UA, slaap=STIL, vandaag=VANDAAG, cache={})
    g.punt("1011AB")
    cache = {"verrijking_weigering": "kapot"}
    v.verrijk(ws, cache, {"beoordeling": {"verrijking": {"aan": False}}}, VANDAAG, http=NepWeb(ws), ua=UA, log=STIL,
              vooraf=g.sessie)
    ok &= check("verrijking uit: de weigering van de geocoding komt toch in de cache",
                cache["verrijking_weigering"].get("api.pdok.nl", {}).get("status") == 429, str(cache))
    return ok


def test_school() -> bool:
    print("School: onderwijsgebouwen uit de BAG rond het punt (gemeten 11 dec 2026)")
    stadhuis, centraal, leeg = (fixture(f"bag_onderwijs_{n}.json") for n in ("stadhuis", "centraal", "leeg"))
    ok = check("stadhuis: 138 m; verbouwing telt, gevormd niet",
               v.school_parse(stadhuis, 52.0775, 4.3165) == {"afstand_m": 138, "aantal": 2, "straal_m": 200})
    ok &= check("centraal: een tweede doel naast onderwijsfunctie telt mee",
                v.school_parse(centraal, 52.0809, 4.3247) == {"afstand_m": 110, "aantal": 2, "straal_m": 200})
    ok &= check("niets gevonden: afstand None, aantal 0",
                v.school_parse(leeg, 52.0850, 4.3190) == {"afstand_m": None, "aantal": 0, "straal_m": 200})
    f0 = stadhuis["features"][0]
    lon, lat = f0["geometry"]["coordinates"]
    ok &= check("op het adrespunt zelf: 0 m", v.school_parse(stadhuis, lat, lon)["afstand_m"] == 0)
    zelfde_pand = {"features": [copy.deepcopy(f0), copy.deepcopy(f0)]}
    zelfde_pand["features"][1]["geometry"]["coordinates"] = [lon, lat + 30 / 111_320]
    ok &= check("twee verblijfsobjecten in één pand tellen als één, het dichtste geldt",
                v.school_parse(zelfde_pand, lat + 30 / 111_320, lon) == {"afstand_m": 0, "aantal": 1, "straal_m": 200})
    ver = {"features": [copy.deepcopy(f0)]}
    ok &= check("buiten de straal (hoek van de bbox) telt niet",
                v.school_parse(ver, lat + 0.0015, lon + 0.0024)["afstand_m"] is None)
    ok &= check("ander gebruiksdoel of status telt niet",
                v.school_parse({"features": [dict(f0, properties=dict(f0["properties"], gebruiksdoel="woonfunctie"))]}, lat, lon)["aantal"] == 0
                and v.school_parse({"features": [dict(f0, properties=dict(f0["properties"], status="Verblijfsobject ingetrokken"))]},
                                   lat, lon)["aantal"] == 0)
    ok &= check("gebruiksdoel als lijst", v.school_parse(
        {"features": [dict(f0, properties=dict(f0["properties"], gebruiksdoel=["kantoorfunctie", "onderwijsfunctie"]))]}, lat, lon)["aantal"] == 1)
    for kapot in ({}, {"features": "x"}, {"features": None}):
        try:
            v.school_parse(kapot, lat, lon)
            ok &= check(f"kapot antwoord {kapot} is een fout", False)
        except v.BronFout:
            pass
    woon = dict(f0, properties=dict(f0["properties"], gebruiksdoel="woonfunctie,onderwijsfunctie"))
    ok &= check("woonfunctie met onderwijsfunctie op het punt: misschien de woning zelf, telt niet",
                v.school_parse({"features": [woon]}, lat, lon)["afstand_m"] is None
                and v.school_parse({"features": [woon]}, lat + 50 / 111_320, lon)["afstand_m"] == 50)
    vol = {"features": [copy.deepcopy(f0) for _ in range(v.SCHOOL_LIMIET)], "numberReturned": v.SCHOOL_LIMIET}
    for antwoord in (vol, {"features": [copy.deepcopy(f0)], "numberReturned": v.SCHOOL_LIMIET}):
        try:
            v.school_parse(antwoord, lat, lon)
            ok &= check("volle pagina is een fout (de dichtste kan ontbreken)", False)
        except v.BronFout:
            pass
    ok &= check("limiet is het maximum van PDOK", v.SCHOOL_LIMIET == 1000)
    ok &= check("onverwachte features worden overgeslagen",
                v.school_parse({"features": [1, None, {"properties": []}, {"geometry": {"coordinates": "x"},
                                                                          "properties": dict(f0["properties"])}]}, lat, lon)["aantal"] == 0)

    # Door verrijk(): één verzoek per woning, met jokertekens en een bbox rond het punt.
    ws = woningen()[:3]
    gid = [str(w["global_id"]) for w in ws]
    web = NepWeb(ws)
    web.school[gid[0]] = [(40, "onderwijsfunctie", "Verblijfsobject in gebruik"),
                          (120, "bijeenkomstfunctie,onderwijsfunctie", "Verblijfsobject in gebruik")]
    web.school[gid[1]] = [(60, "onderwijsfunctie", "Verblijfsobject ingetrokken"),
                          (140, "onderwijsfunctie", "Verbouwing verblijfsobject")]
    cache: dict = {}
    logs: list[str] = []
    uit = v.verrijk(ws, cache, cfg(), VANDAAG, http=web, ua=UA, log=logs.append)
    a, b, c = (uit[g]["school"] for g in gid)
    ok &= check("dichtstbijzijnde onderwijsgebouw per woning",
                a["data"] == {"afstand_m": 40, "aantal": 2, "straal_m": 200}
                and b["data"] == {"afstand_m": 140, "aantal": 1, "straal_m": 200}
                and c["status"] == "ok" and c["data"]["afstand_m"] is None, str((a, b, c)))
    urls = [u for u in web.calls if "gebruiksdoel=" in u]
    ok &= check("één verzoek per woning, met *onderwijsfunctie* en een bbox",
                len(urls) == len(ws) and all("gebruiksdoel=*onderwijsfunctie*" in u and "bbox=" in u for u in urls), str(urls[:1]))
    ok &= check("robots.txt van api.pdok.nl eerst, één keer",
                web.aantal("api.pdok.nl", "/robots.txt") == 1 and web.calls.index("https://api.pdok.nl/robots.txt") < web.calls.index(urls[0]))
    ok &= check("eerlijke user-agent", all(h.get("User-Agent") == UA for h in web.headers))
    ok &= check("cache: per gehasht punt, alleen de velden van de allowlist",
                all(re.fullmatch(r"pt:[0-9a-f]{20}", k) for k in cache["school"])
                and all(set(e["data"]) == set(v.VELDEN["school"]) for e in cache["school"].values()))
    tekst = "\n".join(logs)
    ok &= check("log: alleen aantallen", re.search(r"school 3 ok", tekst) is not None
                and not re.search(r"\b5[0-3]\.\d{3}|\b[3-7]\.\d{4}|\b\d{4}\s?[A-Z]{2}\b|onderwijsfunctie|\b40 m", tekst), tekst)
    web2 = NepWeb(ws)
    uit2 = v.verrijk(ws, cache, cfg(), VANDAAG, http=web2, ua=UA, log=STIL)
    ok &= check("tweede run: uit de cache, geen verzoek",
                not any("gebruiksdoel=" in u for u in web2.calls) and uit2[gid[0]]["school"]["uit_cache"]
                and uit2[gid[0]]["school"]["data"]["afstand_m"] == 40)
    ok &= check("kosten: één verzoek per nieuwe woning",
                v.kosten(ws[0], v.Sessie({}, VANDAAG), {}, *v.instellingen(cfg(bronnen={b: b == "school" for b in v.BRONNEN})))
                == 2)   # robots.txt en het verzoek

    # Weigering en serverfout: de host stopt (ook voor de BAG), school onbekend, geen woning minder.
    for code in (401, 403, 429, 500):
        webx = NepWeb(ws)
        webx.status["api.pdok.nl"] = code
        cx: dict = {}
        uitx = v.verrijk(ws, cx, cfg(), VANDAAG, http=webx, ua=UA, log=STIL)
        ok &= check(f"{code}: school onbekend, één verzoek naar de host", len(uitx) == len(ws)
                    and {x["school"]["status"] for x in uitx.values()} == {"onbekend"}
                    and webx.aantal("api.pdok.nl") - webx.aantal("api.pdok.nl", "/robots.txt") == 1
                    and (code == 500 or cx["verrijking_weigering"]["api.pdok.nl"]["status"] == code))
    # Time-out: onbekend, fout in de cache (morgen opnieuw), de rest gaat door.
    web5 = NepWeb(ws)
    orig5 = web5.__call__

    def traag(url, timeout=None, headers=None):
        if "gebruiksdoel=" in url:
            web5.calls.append(url)
            raise TimeoutError("nep")
        return orig5(url, timeout=timeout, headers=headers)
    c5: dict = {}
    uit5 = v.verrijk(ws, c5, cfg(), VANDAAG, http=traag, ua=UA, log=STIL)
    ok &= check("time-out: school onbekend met een fout in de cache, BAG en erfgoed ok",
                {x["school"]["status"] for x in uit5.values()} == {"onbekend"}
                and all(e.get("fout") for e in c5["school"].values())
                and {x["bag"]["status"] for x in uit5.values()} == {"ok"} == {x["erfgoed"]["status"] for x in uit5.values()})
    # Kapot antwoord: alleen deze bron onbekend.
    for body in KAPOT:
        web6 = NepWeb(ws)
        uit6 = v.verrijk(ws, {}, cfg(), VANDAAG, http=_vervang(web6, lambda u: "gebruiksdoel=" in u, body), ua=UA, log=STIL)
        x = uit6[gid[0]]
        if x["school"]["status"] == "ok" and x["school"]["data"]["aantal"] == 0:
            continue                                  # een lijst zonder bruikbare features: niets gevonden
        ok &= check(f"kapot antwoord {body[:30]!r}: school onbekend, de rest ok",
                    x["school"]["status"] == "onbekend" and x["bag"]["status"] == "ok"
                    and not any("interne fout" in str(x[b_].get("reden")) for b_ in v.BRONNEN))
    # robots.txt verbiedt het pad: geen verzoek.
    web7 = NepWeb(ws)
    web7.robots["api.pdok.nl"] = (200, b"User-agent: *\nDisallow: /kadaster/bag/ogc/v2/collections/verblijfsobject\n")
    uit7 = v.verrijk(ws, {}, cfg(bronnen={"bag": False}), VANDAAG, http=web7, ua=UA, log=STIL)
    ok &= check("robots.txt verbiedt het pad: geen verzoek, school onbekend",
                not any("gebruiksdoel=" in u for u in web7.calls) and {x["school"]["status"] for x in uit7.values()} == {"onbekend"})
    # Uit: geen verzoek.
    web8 = NepWeb(ws)
    uit8 = v.verrijk(ws, {}, cfg(bronnen={"school": False}), VANDAAG, http=web8, ua=UA, log=STIL)
    ok &= check("schakelaar school uit: status uit, geen verzoek",
                {x["school"]["status"] for x in uit8.values()} == {"uit"} and not any("gebruiksdoel=" in u for u in web8.calls))
    return ok


def main() -> int:
    resultaten = [test_parsers(), test_nieuwe_parsers(), test_nieuwe_bronnen_run(), test_geen_bevolkingsveld(), test_gray_index(), test_volledige_run(), test_bron_faalt(), test_weigering(),
                  test_fout_opnieuw(), test_allowlist(), test_budget(), test_budget_per_woning(), test_kea_gecombineerd(),
                  test_leefbaarometer_kapot(), test_onverwachte_vormen(), test_uit(), test_signalen(), test_robots(), test_robots_een_dag(),
                  test_log(), test_bag_matching(), test_vorm(), test_ua(), test_een_bron(), test_doorverwijzing(), test_geocode(), test_geocode_gedeelde_stand(),
                  test_school()]
    print()
    if all(resultaten):
        print("Alle tests geslaagd.")
        return 0
    print("ER ZIJN TESTS GEFAALD.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
