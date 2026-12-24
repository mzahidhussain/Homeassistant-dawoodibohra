"""Dawoodi Bohra Azan: settings page, audio library and scheduler for Home Assistant."""
import asyncio, datetime as dt, json, logging, os, socket
from urllib.parse import unquote
from zoneinfo import ZoneInfo
import aiohttp, mutagen
from aiohttp import web
import core
from ha import HA, Player

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("azan")
ADDON = "SUPERVISOR_TOKEN" in os.environ
DATA = os.environ.get("AZAN_DATA", "/data")
UI_PORT, AUDIO_PORT = 8791, 8790
MAX = 100 * 1024 * 1024
TYPES = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".ogg": "audio/ogg", ".flac": "audio/flac", ".wav": "audio/wav"}
BY_TYPE = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/aac": ".aac",
           "audio/ogg": ".ogg", "audio/flac": ".flac", "audio/wav": ".wav", "audio/x-wav": ".wav"}
HERE = os.path.dirname(os.path.abspath(__file__))


def lan_ip():
    if os.environ.get("AZAN_HOST"):
        return os.environ["AZAN_HOST"]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))   # sends nothing; only asks which address faces the network
        return s.getsockname()[0]


def bad(message, status=400):
    return web.json_response({"error": message}, status=status)


class App:
    def __init__(self):
        os.makedirs(DATA + "/audio", exist_ok=True)
        self.settings = core.clean(core.load(DATA + "/settings.json", core.DEFAULTS))
        self.feed = core.load(DATA + "/feed.json", {})
        self.library = core.load(DATA + "/library.json", {})
        self.state = core.load(DATA + "/state.json", {"fired": [], "history": [], "volumes": {}})
        self.places, self.feed_error, self.next_fetch = [], "", 0
        self.waiting, self.fetch_lock, self.jobs = set(), asyncio.Lock(), set()

    async def start(self):
        self.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60))
        url = "http://supervisor/core/api" if ADDON else os.environ["HA_URL"] + "/api"
        self.ha = HA(self.http, url, os.environ["SUPERVISOR_TOKEN" if ADDON else "HA_TOKEN"])
        self.player = Player(self.ha, lambda a: "http://%s:%d/audio/%s" % (lan_ip(), AUDIO_PORT, a["file"]), self.state["volumes"])
        self.spawn(self.loop())

    def spawn(self, job):
        t = asyncio.create_task(job)
        self.jobs.add(t); t.add_done_callback(self.jobs.discard)

    def save_state(self):
        core.save(DATA + "/state.json", self.state)

    # ---- feed
    async def refresh(self, force=False):
        async with self.fetch_lock:
            loc, now = self.settings["location"], dt.datetime.now(dt.timezone.utc)
            fresh = self.feed.get("place") == core.place_key(loc) and \
                now - dt.datetime.fromisoformat(self.feed["fetched"]) < dt.timedelta(days=7)
            if fresh and not force:
                return
            try:
                feed = await core.fetch_feed(self.http, loc, now.astimezone(ZoneInfo(loc["timezone"])).date())
                core.save(DATA + "/feed.json", feed)
                self.feed, self.feed_error = feed, ""
                log.info("Saved a year of times for %s", loc["name"])
            except Exception as e:
                self.feed_error = "Could not read mumineen.org: %s" % (str(e) or type(e).__name__)
                log.warning(self.feed_error)

    async def get_places(self):
        if not self.places:
            async with self.http.get(core.FEED + "/location/all") as r:
                r.raise_for_status()
                self.places = (await r.json(content_type=None))["data"]
        return self.places

    # ---- schedule
    async def loop(self):
        n = 0
        while True:
            try:
                if n % 360 == 0:
                    self.spawn(self.refresh())
                if n % 30 == 0 and not self.player.busy():
                    await self.player.learn_volumes()
                self.tick(dt.datetime.now(dt.timezone.utc))
            except Exception:
                log.exception("Scheduler problem")
            n += 1
            await asyncio.sleep(10)

    def tick(self, now):
        if not self.settings["enabled"]:
            self.waiting.clear()
            return
        today = now.astimezone(ZoneInfo(self.settings["location"]["timezone"])).date()
        for item in core.day_items(self.settings, self.feed, today):
            key = "%s|%s" % (item["id"], item["at"].isoformat())
            late = (now - item["at"]).total_seconds()
            if not item["enabled"] or late < 0 or key in self.state["fired"]:
                continue
            if late > (2700 if key in self.waiting else 120):
                continue
            if item["kind"] == "surah" and self.player.busy():
                self.waiting.add(key)     # azan first, then the surah
                continue
            self.waiting.discard(key)
            self.state["fired"] = (self.state["fired"] + [key])[-200:]
            self.save_state()
            self.spawn(self.run(item))

    async def notify(self, item, alerts, test):
        """Phones through the Home Assistant app, and the bell in Home Assistant itself."""
        if not alerts["prayers" if item["kind"] in ("audio", "announce") else "surahs"] and item["kind"] != "events":
            return []
        group = item["kind"] if item["kind"] in ("events", "surah") else "prayer"
        title, tag = item["label"] + (" (test)" if test else ""), "azan_and_surah_" + group      # a new one replaces the last of its group
        jobs = [(p.replace("mobile_app_", ""), self.ha.call("notify", p, title=title, message=item["notice"], data={
            "tag": tag, "channel": "Azan and miqaat", "importance": "high", "ttl": 0, "priority": "high",
            "push": {"interruption-level": "time-sensitive"}})) for p in alerts["phones"]]
        if alerts["web"]:
            jobs.append(("Home Assistant website", self.ha.call("persistent_notification", "create", title=title, message=item["notice"], notification_id=tag)))

        async def send(name, job):
            try:
                await asyncio.wait_for(job, 20)
                return name + ": notification sent"
            except Exception as e:
                return "%s: notification failed (%s)" % (name, str(e) or "no answer")
        return await asyncio.gather(*(send(*j) for j in jobs))

    async def run(self, item, test=False, s=None):
        s = s or self.settings
        # sent at the same moment as the sound, so a slow phone cannot delay the azan, and a silent speaker cannot stop the alert
        sent, played = await asyncio.gather(self.notify(item, s["alerts"], test), self.sound(item, s))
        results = list(played) + list(sent)
        log.info("%s: %s", item["label"], results)
        self.state["history"] = ([{"at": dt.datetime.now(dt.timezone.utc).isoformat(), "test": test,
                                   "label": item["label"], "results": results}] + self.state["history"])[:40]
        self.save_state()
        return results

    async def sound(self, item, s):
        audio = self.library.get(item["audio"]) if item["kind"] in ("audio", "surah") else None
        if item["kind"] in ("audio", "surah") and not audio:
            return ["No recording chosen"]
        if item["speakers"] or item["kind"] != "events":
            try:
                main = [] if item["kind"] == "events" else s["speakers"]
                return await self.player.play(item, audio, s["tts_entity"],
                                              lambda found: core.pick_speakers(item["speakers"], main, found, s["system"]))
            except Exception as e:
                return ["Failed: %s" % e]
        return []

    # ---- page
    def view(self):
        tz = ZoneInfo(self.settings["location"]["timezone"])
        today, days = dt.datetime.now(tz).date(), []
        for n in range(2):
            d = today + dt.timedelta(n)
            days.append({"date": d.isoformat(), "hijri": self.feed.get("hijri", {}).get(d.isoformat(), ""), "items": [
                {"id": i["id"], "label": i["label"], "time": i["at"].strftime("%H:%M"), "past": i["at"] < dt.datetime.now(tz),
                 "enabled": i["enabled"]} for i in core.day_items(self.settings, self.feed, d)]})
        current = self.feed.get("place") == core.place_key(self.settings["location"])
        near = [(today + dt.timedelta(n)).isoformat() for n in range(2)]     # today and tomorrow only
        coming = [{"date": d, "names": self.feed["events"][d], "hijri": self.feed["hijri"].get(d, "")} for d in near if d in self.feed.get("events", {})]
        return {"settings": self.settings, "labels": {p[0]: {"label": p[1], "kind": p[4]} for p in core.PRAYERS},
                "library": self.library, "days": days, "events": coming, "history": self.state["history"][:15],
                "feed": {"ok": current, "fetched": self.feed.get("fetched"), "until": max(self.feed["times"]) if current else None, "error": self.feed_error}}

    async def h_state(self, _):
        return web.json_response(self.view())

    async def h_save(self, r):
        try:
            new = core.clean(await r.json())
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            return bad(str(e))
        moved = core.place_key(new["location"]) != core.place_key(self.settings["location"])
        core.save(DATA + "/settings.json", new)
        self.settings = new
        if moved:
            await self.refresh()
        return web.json_response(self.view())

    async def h_refresh(self, _):
        await self.refresh(True)
        return web.json_response(self.view())

    async def h_devices(self, _):
        states = await self.ha.states()
        return web.json_response({"speakers": await self.ha.speakers(), "phones": await self.ha.phones(),
                                  "voices": [{"id": s["entity_id"], "name": s["attributes"].get("friendly_name", s["entity_id"])} for s in states if s["entity_id"].startswith("tts.")]})

    async def h_scan(self, _):
        from zeroconf import ServiceStateChange
        from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf
        kinds, seen = {"_googlecast._tcp.local.": "Google", "_amzn-alexa._tcp.local.": "Alexa", "_amzn-wplay._tcp.local.": "Alexa", "_sonos._tcp.local.": "Wi-Fi"}, set()
        def on(zeroconf, service_type, name, state_change):
            if state_change is ServiceStateChange.Added:
                seen.add((service_type, name))
        z = AsyncZeroconf()
        try:
            b = AsyncServiceBrowser(z.zeroconf, list(kinds), handlers=[on])
            await asyncio.sleep(5)
            out = []
            for t, name in sorted(seen):
                info = AsyncServiceInfo(t, name)
                await info.async_request(z.zeroconf, 1500)
                props = {k: v for k, v in (info.properties or {}).items() if v}
                label = props.get(b"fn", props.get(b"n", name.split("._")[0].encode())).decode("utf-8", "replace").split("@")[-1]
                if {"group": kinds[t], "name": label} not in out:
                    out.append({"group": kinds[t], "name": label})
            await b.async_cancel()
        finally:
            await z.async_close()
        return web.json_response(out)

    async def h_places(self, r):
        places, q = await self.get_places(), r.query.get("q", "").strip().lower()
        if r.query.get("home"):
            c = json.loads(await self.ha.req("GET", "/config"))
            found = [core.nearest(places, c["latitude"], c["longitude"])]   # worked out here, so the home address is not sent out
        else:
            found = [p for p in places if q in ("%s %s %s" % (p["name"], p.get("state") or "", p["country"])).lower()][:30] if len(q) > 1 else []
        return web.json_response([{"id": p["id"], "name": ", ".join(x for x in (p["name"], p.get("state"), p["country"]) if x), "latitude": p["latitude"],
                                   "longitude": p["longitude"], "timezone": p["timezone"]} for p in found])

    # ---- audio library
    def _keep(self, tmp, name, ext, source_url=""):
        try:
            seconds = mutagen.File(tmp).info.length
        except Exception:
            seconds = 0
        if not seconds:
            os.unlink(tmp)
            raise ValueError("That is not a playable audio file")
        i = core.new_id()
        os.replace(tmp, DATA + "/audio/" + i + ext)
        self.library[i] = {"id": i, "name": name[:100] or "Recording", "file": i + ext, "seconds": round(seconds, 1), "source_url": source_url}
        core.save(DATA + "/library.json", self.library)

    async def _write(self, chunks, tmp):
        size = 0
        try:
            with open(tmp, "wb") as f:
                async for c in chunks:
                    size += len(c)
                    if size > MAX:
                        raise ValueError("The file is bigger than 100 MB")
                    f.write(c)
        except BaseException:
            os.unlink(tmp)
            raise

    async def h_upload(self, r):
        part = await (await r.multipart()).next()
        if part is None or not part.filename:
            return bad("No file received")
        name, ext = os.path.splitext(os.path.basename(unquote(part.filename)))
        ext = ext.lower()
        if ext not in TYPES:
            return bad("Please choose an MP3, M4A, AAC, OGG, FLAC or WAV file")
        async def chunks():
            while True:
                c = await part.read_chunk(65536)
                if not c:
                    return
                yield c
        tmp = DATA + "/audio/" + core.new_id() + ".part" + ext
        try:
            await self._write(chunks(), tmp)
            self._keep(tmp, name, ext)
        except ValueError as e:
            return bad(str(e))
        return web.json_response(self.view())

    async def h_url(self, r):
        body = await r.json()
        name = str(body.get("name", "")).strip()
        try:
            video = core.youtube_id(str(body.get("url", "")))
            if video:
                return await self.add_youtube(video, name)
            url = core.direct_link(str(body.get("url", "")))
            async with self.http.get(url, timeout=aiohttp.ClientTimeout(total=300)) as a:
                if a.status in (401, 403):
                    return bad("That file is private. Make it public, or use a signed (temporary) link")
                a.raise_for_status()
                given = (a.content_disposition.filename if a.content_disposition else "") or unquote(a.url.path)
                stem, ext = os.path.splitext(os.path.basename(given))
                ext = ext.lower()
                if a.content_type == "text/html":
                    return bad("That link opens a web page, not an audio file. Check that the file is shared with anyone who has the link")
                if ext not in TYPES:
                    ext = BY_TYPE.get(a.content_type)
                if not ext:
                    return bad("That does not look like an MP3, M4A, AAC, OGG, FLAC or WAV file")
                tmp = DATA + "/audio/" + core.new_id() + ".part" + ext
                await self._write(a.content.iter_chunked(65536), tmp)
            self._keep(tmp, name or stem, ext, url)
        except ValueError as e:
            return bad(str(e))
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            return bad("Could not get that recording: %s" % (e or "it took too long"))
        return web.json_response(self.view())

    async def add_youtube(self, video, name):
        """Keeps only the link. YouTube itself plays it, on a Google screen or TV."""
        link = "https://www.youtube.com/watch?v=" + video
        async with self.http.get("https://www.youtube.com/oembed", params={"format": "json", "url": link}) as r:
            if r.status != 200:
                return bad("YouTube says that video is private or does not exist")
            title = (await r.json(content_type=None)).get("title", "")
        i = core.new_id()
        self.library[i] = {"id": i, "name": (name or title or "YouTube video")[:100], "file": "", "seconds": 0, "source_url": link, "youtube": video}
        core.save(DATA + "/library.json", self.library)
        return web.json_response(self.view())

    async def h_audio_delete(self, r):
        a = self.library.get(r.match_info["id"])
        if not a:
            return bad("Recording not found", 404)
        if any(x["audio"] == a["id"] for x in self.settings["prayers"] + self.settings["surahs"]):
            return bad("This recording is in use. Choose another one first")
        del self.library[a["id"]]
        if a["file"]:
            os.unlink(DATA + "/audio/" + a["file"])
        core.save(DATA + "/library.json", self.library)
        return web.json_response(self.view())

    async def h_audio(self, r):
        a = self.library.get(r.match_info["file"].split(".")[0])
        if not a or a["file"] != r.match_info["file"]:
            raise web.HTTPNotFound()
        return web.FileResponse(DATA + "/audio/" + a["file"], headers={"Content-Type": TYPES[os.path.splitext(a["file"])[1]]})

    async def h_test(self, r):
        want = r.match_info["id"]
        day = dt.datetime.now(ZoneInfo(self.settings["location"]["timezone"])).date()
        try:      # test what is on the page now, saved or not
            s = core.clean(await r.json()) if r.can_read_body else json.loads(json.dumps(self.settings))
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            return bad(str(e))
        for p in s["surahs"]:
            p["days"] = list(range(7))
        for item in core.day_items(s, self.feed, day):
            if item["id"] == want:
                results = await self.run(item, True, s)
                audio = self.library.get(item["audio"]) or {}
                return web.json_response({"results": results, "playing": any(": playing" in x for x in results),
                                          "seconds": audio.get("seconds", 0)})
        if want == "events":
            text = "This is a test. There is no miqaat today%s." % (" or tomorrow" if s["events"]["day_before"] else "")
            item = {"id": want, "label": "Miqaat", "kind": "events", "audio": "", "message": text, "notice": text,
                    "speakers": s["events"]["speakers"], "volume": s["volume"]}
            results = await self.run(item, True, s)
            if not item["speakers"]:
                results = ["No speakers are ticked for miqaat, so nothing was spoken"] + results
            return web.json_response({"results": results, "playing": False, "seconds": 0})
        return bad("Nothing to test yet. Check that the prayer times have loaded")

    async def h_notify_test(self, r):
        alerts = core.clean(await r.json())["alerts"]
        if not alerts["phones"] and not alerts["web"]:
            return bad("Tick a phone or the Home Assistant website first")
        item = {"label": "Dawoodi Bohra Azan", "kind": "events", "notice": "Notifications are working. Azan and miqaat alerts will look like this."}
        return web.json_response({"results": await self.notify(item, alerts, True)})

    async def h_check(self, r):
        """Can this recording be played, and on which of the chosen speakers?"""
        body = await r.json()
        s, a = core.clean(body["settings"]), self.library.get(body["audio"])
        if not a:
            return web.json_response({"ok": False, "message": "That recording is no longer saved. Choose another one"})
        if a.get("youtube"):
            try:
                async with self.http.get("https://www.youtube.com/oembed", params={"format": "json", "url": a["source_url"]},
                                         timeout=aiohttp.ClientTimeout(total=15)) as y:
                    if y.status >= 500 or y.status == 429:
                        raise aiohttp.ClientError()
                    if y.status != 200:
                        return web.json_response({"ok": False, "message": "YouTube says this video is private, removed or cannot be played here"})
            except (aiohttp.ClientError, asyncio.TimeoutError):
                return web.json_response({"ok": False, "message": "Could not reach YouTube to check this video. Try again in a minute"})
            text = "The video is available"
        else:
            try:
                length = mutagen.File(DATA + "/audio/" + a["file"]).info.length
            except Exception:
                return web.json_response({"ok": False, "message": "The saved file is missing or damaged. Add it again"})
            text = "The file is good, %d min %d s" % divmod(round(length), 60)
        found = {x["id"]: x for x in await self.ha.speakers()}
        can, cannot = [], []
        for i in core.pick_speakers(core._names(body.get("speakers", [])), s["speakers"], found, s["system"]):
            x = found.get(i)
            if not x:
                cannot.append("%s (not found)" % i)
            elif x["state"] == "unavailable":
                cannot.append(x["name"] + " (offline)")
            elif x["group"] == "Alexa":
                cannot.append(x["name"] + " (an Echo cannot play recordings)")
            elif a.get("youtube") and not x.get("video"):
                cannot.append(x["name"] + " (cannot play YouTube)")
            else:
                can.append(x["name"])
        text += ". Will play on: " + ", ".join(can) if can else ", but none of your chosen speakers can play it"
        if cannot:
            text += ". Will not play on: " + ", ".join(cannot)
        return web.json_response({"ok": bool(can), "partly": bool(can and cannot), "message": text})

    async def h_stop(self, _):
        await self.player.stop()
        return web.json_response({})


@web.middleware
async def guard(request, handler):
    if ADDON and request.remote not in ("172.30.32.2", "127.0.0.1"):
        return bad("Open this page from the Home Assistant sidebar", 403)
    if request.method != "GET" and request.headers.get("X-Azan") != "1":
        return bad("Blocked", 403)
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except Exception as e:
        log.exception("Request failed")
        return bad(str(e) or type(e).__name__, 500)


async def main():
    a = App()
    await a.start()
    ui = web.Application(middlewares=[guard], client_max_size=MAX + 1024 * 1024)
    async def page(_):
        return web.FileResponse(HERE + "/static/index.html", headers={"Cache-Control": "no-store"})
    ui.add_routes([web.get("/", page), web.get("/api/state", a.h_state), web.put("/api/settings", a.h_save), web.post("/api/refresh", a.h_refresh),
                   web.get("/api/devices", a.h_devices), web.get("/api/scan", a.h_scan), web.get("/api/places", a.h_places),
                   web.post("/api/audio/upload", a.h_upload), web.post("/api/audio/url", a.h_url), 
                   web.delete("/api/audio/{id}", a.h_audio_delete), web.get("/audio/{file}", a.h_audio), web.post("/api/test/{id}", a.h_test), web.post("/api/stop", a.h_stop),
                   web.post("/api/check", a.h_check), web.post("/api/notify-test", a.h_notify_test)])
    media = web.Application()          # the only part the rest of the network can reach: recordings, read only
    media.add_routes([web.get("/audio/{file}", a.h_audio)])
    for app, host, port in ((ui, "0.0.0.0" if ADDON else "127.0.0.1", UI_PORT), (media, "0.0.0.0", AUDIO_PORT)):
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, host, port).start()
    log.info("Ready")
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
