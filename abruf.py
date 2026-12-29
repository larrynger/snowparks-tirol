#!/usr/bin/env python3
"""Liest den Status der Snowparks von den Seiten der Skigebiete und schreibt status.js.

Aufruf:  python3 abruf.py
Regel:   Nur eindeutige Angaben werden übernommen. Klappt etwas nicht, bleibt der
         letzte bekannte Stand mit seinem alten Datum stehen.
"""
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.robotparser
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

ZIEL = Path(__file__).with_name("status.js")
KOPF = "// Automatisch erzeugt von abruf.py. Nicht von Hand ändern.\nconst STATUS = "
BOT = "SnowparkStatusBot/0.1"
WIEN = ZoneInfo("Europe/Vienna")

# Von den Seiten gewünschter Mindestabstand in Sekunden
PAUSEN = {"www.stubai.at": 10, "www.stubaier-gletscher.com": 10}

OFFEN = {"open", "check", "offen", "geöffnet"}
ZU = {"closed", "close", "xmark", "geschlossen"}
VORBEREITUNG = {"prepare", "tilde", "in preparation", "in vorbereitung"}

# Zeile einer Statustabelle auf den Stubaier Seiten: Symbol, evtl. Typ, Name
STUBAI = r'<i class="fa-solid fa-(\w+)"></i> </td> (?:<td class="type[^>]*>[^<]*</td> )?<td[^>]*>{}</td>'
SERFAUS = r'<span class="ms-2 pb-1">([^<]+)</span> </td> <td>{}</td>'
ZILLERTAL = r'<\w+ class="status status-(\w+)(?:(?!class="status ).)*?item-name"> ?{} ?</div>'

# parks:  Name wie in parks.js -> Muster, dessen Klammer den Status liefert
# text:   Muster auf den reinen Text anwenden (Tags werden zu "|")
# mehrere: der Park hat mehrere Lines und gilt als offen, sobald eine offen ist
# stand:  Muster für das Datum, das die Seite selbst nennt (Tag, Monat, Jahr)
QUELLEN = [
    {"url": "https://nordkette.com/", "text": True,
     "parks": {"Nordkette Skylinepark": r"Skylinepark ist (?:heute |derzeit |aktuell )?(geöffnet|geschlossen)\b"}},
    {"url": "https://www.axamer-lizum.at/winter", "text": True,
     "parks": {"Golden Roofpark": r"\|Golden Roofpark\|(Geöffnet|Geschlossen|In Vorbereitung)(?=\|)"}},
    {"url": "https://www.kuehtai.info/winter/skigebiet/bahnen-lifte/",
     "parks": {"KPark": r'card-name">KPark</span> ?<span class="[^"]*"> ?([^<]+?) ?</span>'}},
    {"url": "https://www.stubai.at/skigebiete/schlick2000/schlick-live/geoeffnete-anlagen/",
     "parks": {"Stubaipark Schlick 2000": STUBAI.format(r"Snowpark \(angrenzend[^<]*\)")}},
    {"url": "https://www.stubaier-gletscher.com/winter/snowpark/",
     "stand": r"last update: (\d+)\.(\d+)\.(\d+)", "mehrere": {"Stubai Zoo XL"},
     "parks": {"Stubai Zoo Spring Garden": STUBAI.format(r"Spring Garden[^<]*"),
               "Stubai Zoo XL": STUBAI.format(r"Stubai Zoo [^<]*[Ll]ine")}},
    {"url": "https://www.ischgl.com/en/activities/ischgl-snow-park_activity_100178213",
     "stand": r"Last update:(?: |<[^>]*>)*(\d+)\.(\d+)\.(\d+)",
     "parks": {"Snowpark Ischgl": r'slope-status-item__status"> ?([^<]+?) ?</div> <div[^>]*> <div[^>]*></div> <div class="text-center"> ?Ischgl Snowpark ?</div>'}},
    {"url": "https://www.serfaus-fiss-ladis.at/en/Winter-holiday/Ski-area",
     "parks": {"Snowpark Fiss": SERFAUS.format("Snowpark Fiss"),
               "Snowpark Serfaus": SERFAUS.format("Snowpark Serfaus")}},
    {"url": "https://www.zillertalarena.com/winter/skigebiet/lifte-pisten/",
     "parks": {"Snowpark Gerlos": ZILLERTAL.format("Snowpark Gerlos"),
               "Action-Park Kreuzwiese": ZILLERTAL.format("Action-Park Kreuzwiese"),
               "Funpark Gerlosplatte": ZILLERTAL.format("Funpark Gerlosplatte")}},
    {"url": "https://www.skiarlberg.at/en/st-anton/winter/highlights-in-the-ski-resort/stanton-park",
     "parks": {"stanton park": r'content-hero__live-info[^>]*> <div class="live-info__status[^>]*></div> <div>([^<]+)</div>'}},
    {"url": "https://www.skiarlberg.at/en/lech-zuers/winter/highlights-in-the-ski-resort/fun-parks", "text": True,
     "parks": {"Snowpark Lech": r"\|Snow park Lech\|(open|closed|in preparation)(?=\|)",
               "Family Park Lech": r"\|Lech family park\|(open|closed|in preparation)(?=\|)"}},
    {"url": "https://www.nauders.com/en/Your-Nauders/Summer--winter-mountain-lifts/Facilities-In-Nauders",
     "mehrere": {"Goldpark Nauders"},
     "parks": {"Goldpark Nauders": r'class="status status--(\w+)"(?:(?!class="status ).)*?> Goldpark (?:Funline|Slopestyle) <'}},
    {"url": "https://www.soelden.com/de/live-infos/status",
     "parks": {"AREA 47 Snowpark Sölden": r"Snowpark Giggijoch&quot;,&quot;state&quot;:&quot;(\w+)&quot;"}},
    {"url": "https://www.gurgl.com/de/live-infos/status",
     "parks": {"Familypark Obergurgl": r"Familypark Obergurgl&quot;,&quot;state&quot;:&quot;(\w+)&quot;"}},
    {"url": "https://www.wildkogel-arena.at/de/bergbahnen-wildkogel/anlagen-pisten.html",
     "parks": {"Familypark Wildkogel": r'data-state="(\w+)"(?:(?!data-state).)*?<span>Funslope / Familypark</span>'}},
    {"url": "https://www.skijuwel.com/en/winter/lifts-and-pistes",
     "parks": {"Snowpark Schatzberg": r'table__status--(\w+)"></span> </td> <td[^>]*data-sort="Snowpark Schatzberg"'}},
    {"url": "https://www.steinplatte.tirol/de/snowpark.html",
     "stand": r"Zuletzt aktualisiert am (?:<!-- -->)?(\d+)\.(\d+)\.(\d+)",
     "parks": {"Snowpark Steinplatte": r'label">([^<]+)</p></div></div><div class="[^"]*"><span>Snowpark Steinplatte</span>'}},
    {"url": "https://www.almbahn.at/fileadmin/php/livestates.php?group=almbahn_lifte",
     "stand": r'"ZULETZT_AKTUALISIERT":"(\d+)\.(\d+)\.(\d+)',
     "parks": {"Snowpark Ehrwalder Alm": r'"NAME":"Snowpark"[^{}]*?"STATUS":"([^"]*)"'}},
]


class Fehler(Exception):
    pass


def laden(url):
    """Holt eine Seite mit curl, das die Zertifikate des Systems prüft."""
    r = subprocess.run(
        ["curl", "-sSL", "--fail", "--max-time", "40", "--proto", "=https", "--proto-redir", "=https", "-A", BOT, url],
        capture_output=True)
    if r.returncode:
        raise Fehler(r.stderr.decode("utf8", "replace").strip() or f"curl-Fehler {r.returncode}")
    return r.stdout.decode("utf8", "replace")


def erlaubt(url):
    """Beachtet robots.txt und wartet die gewünschte Zeit zwischen zwei Abrufen.

    PAUSEN gilt immer, auch wenn die robots.txt gerade fehlt oder keine Pause nennt."""
    pause = PAUSEN.get(urlsplit(url).netloc, 1)
    try:
        zeilen = laden(urljoin(url, "/robots.txt")).splitlines()
    except Fehler as e:
        if "404" in str(e):
            print(f"Hinweis: keine robots.txt bei {url}, Pause {pause} s")
            time.sleep(pause)
            return
        raise Fehler(f"robots.txt nicht lesbar: {e}")
    regeln = urllib.robotparser.RobotFileParser()
    regeln.parse(zeilen)
    if not regeln.can_fetch(BOT, url):
        raise Fehler("robots.txt erlaubt den Abruf nicht")
    genannt = regeln.crawl_delay(BOT) or 0
    pause = min(max(pause, genannt), 60)
    if pause > 1:
        print(f"Pause {pause} s vor {url} (robots.txt nennt {genannt or 'keine'})")
    time.sleep(pause)


def deuten(wort):
    w = html.unescape(wort).strip().lower()
    if w in OFFEN:
        return {"status": "offen"}
    if w in ZU:
        return {"status": "geschlossen"}
    if w in VORBEREITUNG:
        return {"status": "geschlossen", "statusInfo": "In Vorbereitung"}
    raise Fehler(f"unbekannte Statusangabe {wort!r}")


def auswerten(seite, quelle, heute):
    """Gibt (gefundene Parks, Fehlermeldungen) zurück."""
    roh = re.sub(r"(?s)<(script|style|svg)\b.*?</\1>", "", seite)
    roh = re.sub(r"\s+", " ", roh)
    if quelle.get("text"):
        roh = re.sub(r"\s*\|[\s|]*", "|", html.unescape(re.sub(r"<[^>]+>", "|", roh)))
    stand = heute
    if "stand" in quelle:
        m = re.search(quelle["stand"], roh)
        if not m:
            return {}, [f"{n}: Datum der Seite nicht gefunden" for n in quelle["parks"]]
        t, mo, j = map(int, m.groups())
        stand = min(date(j + 2000 if j < 100 else j, mo, t), heute)
    gefunden, fehler = {}, []
    for name, muster in quelle["parks"].items():
        try:
            werte = [deuten(w) for w in re.findall(muster, roh)]
            if not werte:
                raise Fehler("Angabe auf der Seite nicht gefunden")
            if name in quelle.get("mehrere", ()):
                wert = next((w for w in werte if w["status"] == "offen"), werte[0])
            elif all(w == werte[0] for w in werte):
                wert = werte[0]
            else:
                raise Fehler("widersprüchliche Angaben")
            gefunden[name] = {**wert, "geprueft": stand.isoformat()}
        except Fehler as e:
            fehler.append(f"{name}: {e}")
    return gefunden, fehler


def bisher():
    try:
        return json.loads(ZIEL.read_text("utf8").removeprefix(KOPF).rstrip().rstrip(";"))["parks"]
    except (OSError, ValueError, KeyError):
        return {}


def abfragen(quelle, heute):
    try:
        erlaubt(quelle["url"])
        return auswerten(laden(quelle["url"]), quelle, heute)
    except (Fehler, ValueError) as e:
        return {}, [f"{n}: {e}" for n in quelle["parks"]]


def main():
    jetzt = datetime.now(WIEN)
    parks, probleme, neu = bisher(), [], 0
    # Verschiedene Server gleichzeitig, Seiten desselben Servers nacheinander mit Pause.
    server = {}
    for q in QUELLEN:
        server.setdefault(urlsplit(q["url"]).netloc, []).append(q)
    with ThreadPoolExecutor(len(server)) as pool:
        gruppen = pool.map(lambda qs: [abfragen(q, jetzt.date()) for q in qs], server.values())
        ergebnisse = [e for g in gruppen for e in g]
    for gefunden, fehler in ergebnisse:
        parks.update(gefunden)
        probleme += fehler
        neu += len(gefunden)
        for n, w in gefunden.items():
            print(f"{w['status']:<12} {w['geprueft']}  {n}")
    for p in probleme:
        print("NICHT AKTUALISIERT:", p, file=sys.stderr)
    if not neu:
        sys.exit("Kein Status abgerufen, status.js bleibt unverändert.")
    daten = {"abgerufen": jetzt.isoformat(timespec="minutes"), "parks": dict(sorted(parks.items()))}
    tmp = ZIEL.with_suffix(".tmp")
    tmp.write_text(KOPF + json.dumps(daten, ensure_ascii=False, indent=2) + ";\n", "utf8")
    os.replace(tmp, ZIEL)
    print(f"{neu} Parks aktualisiert, {len(probleme)} nicht.")


if __name__ == "__main__":
    main()
