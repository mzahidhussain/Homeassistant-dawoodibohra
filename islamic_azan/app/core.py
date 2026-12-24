"""Settings, schedule and mumineen.org feed. No Home Assistant code here, so it can be tested alone."""
import copy, datetime as dt, json, math, os, re, uuid
from urllib.parse import parse_qs, parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

FEED = "https://mumineen.org/api/v1"
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
PRAYERS = [
    # id, label, feed field, minutes, kind, message
    ("fajr", "Fajr azan (wake up)", "fajr", -10, "audio", ""),
    ("zawaal", "Zawaal azan (Zuhr)", "zawaal", 0, "audio", ""),
    ("zohr_end", "Zuhr ending soon", "zohr_end", -10, "announce", "Zuhr namaz time finishes in 10 minutes."),
    ("maghrib_notice", "Maghrib notice", "maghrib", -10, "announce", "Maghrib is in 10 minutes."),
    ("maghrib", "Maghrib azan", "maghrib", 0, "audio", ""),
]
DEFAULTS = {
    "enabled": False,  # master switch: nothing plays on schedule until the owner turns it on
    "location": {"id": 222, "name": "Al-Husayni Masjid London, UK", "latitude": 51.542843,
                 "longitude": -0.364166, "timezone": "Europe/London"},
    "system": "Google",  # Google or Alexa; Wi-Fi speakers always work beside either
    "tts_entity": "", "speakers": [], "volume": 40,
    "prayers": [{"id": p[0], "enabled": True, "offset": p[3], "message": p[5], "audio": "",
                 "speakers": [], "volume": None} for p in PRAYERS],
    "surahs": [{"id": "surah%d" % n, "name": "Surah %d" % n, "enabled": False, "time": t, "audio": "",
                "days": [0, 1, 2, 3, 4, 5, 6], "speakers": [], "volume": None}
               for n, t in ((1, "08:00"), (2, "20:00"))],
    "events": {"enabled": False, "time": "09:00", "day_before": True, "speakers": []},
    # Notifications: phones are notify services of the Home Assistant app; web is the bell in Home Assistant
    "alerts": {"phones": [], "web": True, "prayers": True, "surahs": False},
}


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return copy.deepcopy(default)


def save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def _names(v):
    if not isinstance(v, list) or any(not isinstance(x, str) for x in v):
        raise ValueError("Expected a list of names")
    return v[:50]


def _vol(v, optional):
    if v is None and optional:
        return None
    v = int(v)
    if not 0 <= v <= 100:
        raise ValueError("Volume must be 0 to 100")
    return v


def _time(v):
    if not TIME.match(str(v)):
        raise ValueError("Time must look like 08:30")
    return v


def clean(raw):
    """Check settings sent by the page and return a complete, safe copy."""
    s = copy.deepcopy(DEFAULTS)
    s["enabled"] = bool(raw.get("enabled"))
    l = raw.get("location") or s["location"]
    lat, lon = float(l["latitude"]), float(l["longitude"])
    if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Location is not valid")
    try:
        ZoneInfo(l["timezone"])
    except Exception:
        raise ValueError("Time zone is not valid")
    s["location"] = {"id": l.get("id"), "name": str(l["name"])[:100], "latitude": lat, "longitude": lon,
                     "timezone": l["timezone"]}
    if raw.get("system", "Google") not in ("Google", "Alexa"):
        raise ValueError("Choose Google or Alexa")
    s["system"] = raw.get("system", "Google")
    s["tts_entity"] = str(raw.get("tts_entity") or "")
    s["speakers"], s["volume"] = _names(raw.get("speakers", [])), _vol(raw.get("volume", 40), False)
    given = {p["id"]: p for p in raw.get("prayers", [])}
    for p in s["prayers"]:
        g = given.get(p["id"])
        if g:
            offset = int(g.get("offset", p["offset"]))
            if not -120 <= offset <= 120:
                raise ValueError("Minutes must be between -120 and 120")
            p.update(enabled=bool(g.get("enabled")), offset=offset, message=str(g.get("message") or "")[:300],
                     audio=str(g.get("audio") or ""), speakers=_names(g.get("speakers", [])),
                     volume=_vol(g.get("volume"), True))
    given = {p["id"]: p for p in raw.get("surahs", [])}
    for p in s["surahs"]:
        g = given.get(p["id"])
        if g:
            p.update(enabled=bool(g.get("enabled")), name=str(g.get("name") or p["name"])[:80],
                     time=_time(g.get("time")), audio=str(g.get("audio") or ""),
                     days=sorted({int(d) for d in g.get("days", []) if 0 <= int(d) <= 6}),
                     speakers=_names(g.get("speakers", [])), volume=_vol(g.get("volume"), True))
    e = raw.get("events") or {}
    s["events"] = {"enabled": bool(e.get("enabled")), "time": _time(e.get("time", "09:00")),
                   "day_before": bool(e.get("day_before", True)), "speakers": _names(e.get("speakers", []))}
    a = raw.get("alerts") or {"phones": e.get("phones", [])}     # before 0.4.0 only events had phones
    s["alerts"] = {"phones": _names(a.get("phones", [])), "web": bool(a.get("web", True)),
                   "prayers": bool(a.get("prayers", True)), "surahs": bool(a.get("surahs", False))}
    return s


def place_key(loc):
    return "%s,%s,%s" % (loc["latitude"], loc["longitude"], loc["timezone"])


def event_text(events, day, day_before):
    out = []
    for name in events.get(day.isoformat(), []):
        out.append("Today: " + name)
    if day_before:
        for name in events.get((day + dt.timedelta(1)).isoformat(), []):
            out.append("Tomorrow: " + name)
    return ". ".join(out)


def notice(p, at):
    """What a phone shows for a prayer time."""
    if p["message"]:
        return p["message"]
    name, clock, n = {"fajr": "Fajr", "zawaal": "Zuhr", "zohr_end": "Zuhr end", "maghrib_notice": "Maghrib", "maghrib": "Maghrib"}[p["id"]], at.strftime("%H:%M"), p["offset"]
    if not n:
        return "It is time for %s, %s." % (name, clock)
    return "%s %s at %s, %d minutes %s." % (name, "is" if n < 0 else "was", clock, abs(n), "from now" if n < 0 else "ago")


def day_items(settings, feed, day):
    """Everything planned for one day, in time order. Times are timezone aware."""
    tz = ZoneInfo(settings["location"]["timezone"])
    times = feed.get("times", {}) if feed.get("place") == place_key(settings["location"]) else {}
    today, out = times.get(day.isoformat(), {}), []
    info = {p[0]: p for p in PRAYERS}

    def add(item, label, kind, at, **more):
        out.append({"id": item["id"], "label": label, "kind": kind, "at": at, "enabled": item["enabled"],
                    "audio": item.get("audio", ""), "message": item.get("message", ""),
                    "speakers": item.get("speakers") or settings["speakers"],
                    "volume": settings["volume"] if item.get("volume") is None else item["volume"], **more})

    for p in settings["prayers"]:
        _, label, field, _, kind, _ = info[p["id"]]
        if field in today:
            at = dt.datetime.strptime(today[field], "%Y-%m-%d %H:%M:%S").replace(tzinfo=tz)
            add(p, label, kind, at + dt.timedelta(minutes=p["offset"]), notice=notice(p, at))
    for p in settings["surahs"]:
        if day.weekday() in p["days"]:
            add(p, p["name"], "surah", dt.datetime.combine(day, dt.time.fromisoformat(p["time"]), tz), notice="Surah time: " + p["name"])
    e = settings["events"]
    text = event_text(feed.get("events", {}), day, e["day_before"])
    if text:
        at = dt.datetime.combine(day, dt.time.fromisoformat(e["time"]), tz)
        add({"id": "events", "enabled": e["enabled"], "message": "Miqaat announcement. " + text}, "Miqaat", "events", at, notice=text)
        out[-1].update(speakers=e["speakers"])
    return sorted(out, key=lambda x: x["at"].timestamp())


def pick_speakers(chosen, main, found, system):
    """Keep only speakers of the chosen system and Wi-Fi speakers. If none are left, use the main ones."""
    other = {"Google": "Alexa", "Alexa": "Google"}[system]
    def keep(ids):
        out = []
        for i in ids:
            group = found.get(i, {}).get("group") or ("Alexa" if i.startswith("alexa:") else "")
            if group != other:
                out.append(i)
        return out
    return keep(chosen) or keep(main)


def nearest(places, lat, lon):
    def dist(p):
        a, b = math.radians(lat), math.radians(float(p["latitude"]))
        x = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(math.radians(float(p["longitude"]) - lon) / 2) ** 2
        return 12742 * math.asin(math.sqrt(min(1, x)))
    return min(places, key=dist)


async def fetch_feed(http, loc, today):
    """A year of times and events. Raises if the site's answer is incomplete, so a good saved copy is never lost."""
    async def get(path, **params):
        async with http.get(FEED + path, params=params, headers={"Accept": "application/json"}) as r:
            r.raise_for_status()
            return await r.json(content_type=None)
    end = today + dt.timedelta(364)
    data = (await get("/salaat", start=today.isoformat(), end=end.isoformat(), latitude=str(loc["latitude"]),
                      longitude=str(loc["longitude"]), timezone=loc["timezone"]))["data"]
    for n in range(365):
        d = (today + dt.timedelta(n)).isoformat()
        for field in ("fajr", "zawaal", "zohr_end", "maghrib"):
            if not str(data.get(d, {}).get(field, "")).startswith(d):
                raise ValueError("The website's times are incomplete for " + d)
    events, hijri, day = {}, {}, today
    while day <= end:
        month = await get("/calendar/" + day.isoformat(), greg="true")
        for x in month["days"]:
            y, m, d = x["hijri_date"].split("-")
            hijri[x["gregorian_date"]] = "%d %s %s" % (int(d), month["hijri_month_name_short"], y)
        for x in month["miqats"]:
            events.setdefault(x["gregorian_date"], []).append(x["name"])
        after = dt.date.fromisoformat(max(x["gregorian_date"] for x in month["days"])) + dt.timedelta(1)
        if after <= day:
            raise ValueError("The website's calendar did not move forward")
        day = after
    gaps = [d for d in data if d not in hijri]
    if gaps:
        raise ValueError("The website gave no Islamic date for " + gaps[0])
    return {"place": place_key(loc), "fetched": dt.datetime.now(dt.timezone.utc).isoformat(),
            "times": data, "events": events, "hijri": hijri}


def direct_link(url):
    """Turn the usual sharing links into links to the file itself."""
    u = urlsplit(url.strip())
    host, path = (u.hostname or "").lower(), u.path
    if u.scheme.lower() == "s3":
        key = path.lstrip("/")
        if not host or not key:
            raise ValueError("An S3 address looks like s3://bucket/azan.mp3")
        key = quote(unquote(key))
        if "." in u.netloc:   # a secure connection does not accept dots in this position
            return "https://s3.amazonaws.com/%s/%s" % (u.netloc, key)
        return "https://%s.s3.amazonaws.com/%s" % (u.netloc, key)   # finds the bucket in any region
    if u.scheme.lower() not in ("http", "https") or not host:
        raise ValueError("The link must start with http://, https:// or s3://")
    if host in ("drive.google.com", "docs.google.com"):
        m = re.search(r"/file/d/([\w-]+)", path)
        i = m.group(1) if m else parse_qs(u.query).get("id", [""])[0]
        if i:
            return "https://drive.google.com/uc?export=download&id=" + i
    if host in ("dropbox.com", "www.dropbox.com"):
        q = [(k, v) for k, v in parse_qsl(u.query) if k not in ("dl", "raw")] + [("dl", "1")]
        return urlunsplit((u.scheme, u.netloc, path, urlencode(q), ""))
    if host == "github.com" and "/blob/" in path:
        return "https://raw.githubusercontent.com" + path.replace("/blob/", "/", 1)
    return url.strip()


def youtube_id(url):
    """The video id in a YouTube link, or an empty string."""
    u = urlsplit(url.strip())
    host = (u.hostname or "").lower()
    if host == "youtu.be":
        i = u.path.strip("/")
    elif host in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"):
        m = re.match(r"/(?:shorts|live|embed)/([^/]+)", u.path)
        i = m.group(1) if m else parse_qs(u.query).get("v", [""])[0]
    else:
        return ""
    return i if re.fullmatch(r"[\w-]{11}", i) else ""


def new_id():
    return uuid.uuid4().hex[:12]
