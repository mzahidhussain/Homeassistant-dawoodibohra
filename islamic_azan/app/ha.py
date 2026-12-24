"""Home Assistant client and speaker playback."""
import asyncio, json, logging, time
log = logging.getLogger("azan")
# Home Assistant integrations for speakers that are not Google or Alexa
WIFI = ["sonos", "bluesound", "heos", "linkplay", "wiim", "yamaha_musiccast", "denonavr", "bang_olufsen", "bose_soundtouch",
        "soundtouch", "squeezebox", "apple_tv", "openhome", "frontier_silicon", "music_assistant", "snapcast", "dlna_dmr"]
SPEAKERS = """{% set ns = namespace(o=[]) %}{% for p in ['cast','alexa_devices'] + WIFI_LIST %}
{% for e in integration_entities(p) if e.split('.')[0] in ['media_player','notify'] %}{% set d = device_id(e) %}
{% set ns.o = ns.o + [[p, e, d, (device_attr(d,'name_by_user') or device_attr(d,'name')) if d else e, device_attr(d,'model') if d else '', states(e), state_attr(e,'device_class') or '']] %}
{% endfor %}{% endfor %}{{ ns.o | to_json }}""".replace("WIFI_LIST", json.dumps(WIFI))


class HA:
    def __init__(self, http, url, token):
        self.http, self.url, self.head = http, url.rstrip("/"), {"Authorization": "Bearer " + token}

    async def req(self, method, path, body=None):
        async with self.http.request(method, self.url + path, json=body, headers=self.head) as r:
            text = await r.text()
            if r.status >= 400:
                raise RuntimeError("Home Assistant said %d: %s" % (r.status, text[:200]))
            return text

    async def call(self, domain, service, **data):
        await self.req("POST", "/services/%s/%s" % (domain, service), data)

    async def state(self, entity):
        return json.loads(await self.req("GET", "/states/" + entity))

    async def states(self):
        return json.loads(await self.req("GET", "/states"))

    async def speakers(self):
        rows = json.loads(await self.req("POST", "/template", {"template": SPEAKERS}))
        out, echo = [], {}
        for platform, entity, device, name, model, state, kind in rows:
            if platform == "alexa_devices":
                x = echo.setdefault(device, {"id": "alexa:%s" % device, "group": "Alexa", "name": name, "model": model or "",
                                            "state": state, "player": "", "announce": "", "speak": ""})
                if entity.startswith("media_player."):
                    x["player"] = entity
                elif entity.endswith("_announce"):
                    x["announce"] = entity
                elif entity.endswith("_speak"):
                    x["speak"] = entity
            elif entity.startswith("media_player."):
                if platform != "cast" and (kind == "tv" or (platform == "dlna_dmr" and kind != "speaker")):
                    continue
                out.append({"id": entity, "group": "Google" if platform == "cast" else "Wi-Fi", "platform": platform, "name": name, "model": model or "", "state": state,
                            "video": platform == "cast" and kind != "speaker" and model != "Google Cast Group"})
        return sorted(out + list(echo.values()), key=lambda x: (x["group"], x["name"]))

    async def phones(self):
        for d in json.loads(await self.req("GET", "/services")):
            if d["domain"] == "notify":
                return sorted(x for x in d["services"] if x.startswith("mobile_app_"))
        return []


class Player:
    """Plays one thing at a time per speaker and puts volume (and Sonos music) back afterwards."""
    def __init__(self, ha, audio_url, volumes):
        self.ha, self.audio_url = ha, audio_url
        self.known = volumes      # last volume seen for each speaker while we were not using it
        self.saved, self.tasks, self.until, self.kind = {}, {}, {}, {}
        self.stops, self.echoes = 0, {}      # stops counts Stop presses, so a sound that is still starting gives up

    def busy(self):
        now = time.monotonic()
        return any(t > now for t in self.until.values())

    async def learn_volumes(self):
        for s in await self.ha.states():
            v = s["attributes"].get("volume_level")
            if s["entity_id"].startswith("media_player.") and v is not None and s["entity_id"] not in self.until:
                self.known[s["entity_id"]] = v

    async def play(self, item, audio, tts, choose=None):
        """Returns one plain-English result per speaker."""
        found = {s["id"]: s for s in await self.ha.speakers()}
        if choose:
            item = {**item, "speakers": choose(found)}
        if not item["speakers"]:
            return ["No speaker chosen"]

        async def one(sid, volume=None):
            s = found.get(sid)
            if not s:
                return "%s: not found in Home Assistant" % sid
            try:
                return "%s: %s" % (s["name"], await (self._alexa(s, item, audio) if s["group"] == "Alexa" else self._player(s, item, audio, tts, volume)))
            except Exception as e:
                log.exception("Playing on %s failed", sid)
                return "%s: failed (%s)" % (s["name"], e)
        chosen = list(dict.fromkeys(item["speakers"]))
        groups = [x for x in chosen if found.get(x, {}).get("model") == "Google Cast Group"]
        singles = [x for x in chosen if x not in groups and found.get(x, {}).get("group") == "Google"]
        if not groups or not singles:
            return await asyncio.gather(*(one(x) for x in chosen))

        # A Google group and a speaker inside it cannot be started at the same moment: one cuts the other off.
        # Start the group, see which speakers it covers, then start only the rest.
        async def google():
            volumes, out, stops = {}, {}, self.stops
            for x in singles:
                try:
                    volumes[x] = self.saved[x]["volume"] if x in self.saved else await self._volume(x)
                except Exception:
                    volumes[x] = self.known.get(x)
            out.update(zip(groups, await asyncio.gather(*(one(x) for x in groups))))
            await asyncio.sleep(2)
            media = set()
            for g in groups:
                if out[g].endswith(": playing"):
                    media.add((await self.ha.state(g))["attributes"].get("media_content_id"))
            media.discard(None)

            async def rest(x):
                if self.stops != stops:
                    return "%s: stopped" % found[x]["name"]
                try:
                    now = await self.ha.state(x)
                    if now["state"] in ("playing", "buffering") and now["attributes"].get("media_content_id") in media:
                        return await self._join(found[x], item, audio, volumes[x])
                except Exception:
                    log.exception("Could not check %s", x)
                return await one(x, volumes[x])
            out.update(zip(singles, await asyncio.gather(*(rest(x) for x in singles))))
            return out
        others = [x for x in chosen if x not in groups and x not in singles]
        done, *more = await asyncio.gather(google(), *(one(x) for x in others))
        done.update(zip(others, more))
        return [done[x] for x in chosen]

    async def _volume(self, e):
        return (await self.ha.state(e))["attributes"].get("volume_level", self.known.get(e))

    async def _join(self, s, item, audio, volume):
        """This speaker is already playing because its group is. Set its volume and put it back later."""
        e = s["id"]
        old = self.tasks.pop(e, None)
        if old:
            old.cancel()
        wait = (audio["seconds"] if audio else 20) + 5
        self.saved.setdefault(e, {"volume": volume, "sonos": False})
        self.until[e], self.kind[e] = time.monotonic() + wait, item["kind"]
        self.tasks[e] = asyncio.create_task(self._finish(e, wait))
        await self.ha.call("media_player", "volume_set", entity_id=e, volume_level=item["volume"] / 100)
        return "%s: playing with its group" % s["name"]

    async def _alexa(self, s, item, audio):
        if s["player"]:
            await self.ha.call("media_player", "volume_set", entity_id=s["player"], volume_level=item["volume"] / 100)
        if not audio:
            target = s["announce"] or s["speak"]
            if not target:
                return "this Echo has no announcement option"
            await self.ha.call("notify", "send_message", entity_id=target, message=item["message"])
            return "announcement sent"
        if audio.get("youtube"):
            return "Alexa cannot play a YouTube link. Use a Google screen or TV"
        self.echoes[s["id"]] = s["player"]
        # Echo speakers cannot be handed a file on the home network. A short public https clip may work.
        url = audio.get("source_url", "")
        if url.startswith("https://") and audio["seconds"] <= 240 and s["speak"]:
            safe = url.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
            await self.ha.call("notify", "send_message", entity_id=s["speak"], message='<speak><audio src="%s"/></speak>' % safe)
            return "sent as an Alexa clip (Alexa may refuse it)"
        return "Alexa cannot play this recording. Use a Google or Wi-Fi speaker"

    async def _player(self, s, item, audio, tts, volume=None):
        e = s["id"]
        if s["state"] == "unavailable":
            return "speaker is offline"
        video = audio.get("youtube") if audio else None
        if video and not s.get("video"):
            return "YouTube links only play on Google screens and TVs. Use an MP3 for this speaker"
        old = self.tasks.pop(e, None)
        if old:
            old.cancel()
        stops = self.stops
        seconds = 10800 if video else audio["seconds"] if audio else 20
        self.until[e], self.kind[e] = time.monotonic() + seconds + 15, item["kind"]
        try:
            if e not in self.saved:
                v = await self._volume(e) if volume is None else volume
                self.saved[e] = {"volume": v, "sonos": s.get("platform") == "sonos"}
                if s.get("platform") == "sonos":
                    await self.ha.call("sonos", "snapshot", entity_id=e)
            old = self.saved[e]
            await self.ha.call("media_player", "volume_set", entity_id=e, volume_level=item["volume"] / 100)
            ok = False
            for attempt in range(2):
                if self.stops != stops:
                    self.saved[e] = old      # Stop came while we were setting the volume, so put it back again
                    await self._restore(e)
                    return "stopped"
                try:
                    await self._send(e, item, audio, video, tts)
                except RuntimeError:       # a speaker that is waking up or changing over can refuse the first try
                    if attempt:
                        raise
                    log.warning("%s refused, trying once more", e)
                    await asyncio.sleep(3)
                    continue
                for _ in range(20 if video else 10):
                    await asyncio.sleep(1)
                    if self.stops != stops:
                        await self.ha.call("media_player", "media_stop", entity_id=e)   # it may have begun after Stop
                        return "stopped"
                    if (await self.ha.state(e))["state"] in ("playing", "buffering"):
                        ok = True
                        break
                if ok or not audio:   # a short announcement can finish before we see it, so never repeat it
                    break
        except BaseException:
            self.tasks[e] = asyncio.create_task(self._finish(e, 0))
            raise
        self.until[e] = time.monotonic() + (seconds + 5 if ok else 0)
        self.tasks[e] = asyncio.create_task(self._watch(e, video) if ok and video else self._finish(e, seconds + 5 if ok else 0))
        if ok:
            return "playing"
        return "speaker did not start playing" if audio else "announcement sent, but playback was not seen"

    async def _send(self, e, item, audio, video, tts):
        if video:
            await self.ha.call("media_player", "play_media", entity_id=e, media_content_type="cast",
                               media_content_id=json.dumps({"app_name": "youtube", "media_id": video}))
        elif audio:
            await self.ha.call("media_player", "play_media", entity_id=e, media_content_type="music",
                               media_content_id=self.audio_url(audio))
        elif not tts:
            raise ValueError("no voice chosen for announcements")
        else:
            await self.ha.call("tts", "speak", entity_id=tts, media_player_entity_id=e, message=item["message"])

    async def _watch(self, e, video):
        """YouTube does not tell us the length, and may start another video by itself. Stop when ours ends."""
        started, quiet, end = False, 0, time.monotonic() + 10800
        while time.monotonic() < end and quiet < 3:
            await asyncio.sleep(5)
            try:
                s = await self.ha.state(e)
            except Exception:
                continue
            now = s["attributes"].get("media_content_id")
            started = started or now == video
            if started and now and now != video:
                break
            quiet = 0 if s["state"] in ("playing", "buffering", "paused") else quiet + 1
        try:
            await self.ha.call("media_player", "media_stop", entity_id=e)
        except Exception:
            log.exception("Could not stop %s", e)
        await self._restore(e)

    async def _finish(self, e, wait):
        await asyncio.sleep(wait)
        for _ in range(60):   # let the end of the recording play out
            try:
                if (await self.ha.state(e))["state"] not in ("playing", "buffering"):
                    break
            except Exception:
                pass
            if not wait:
                break
            await asyncio.sleep(2)
        await self._restore(e)

    async def _restore(self, e):
        old = self.saved.pop(e, None)
        self.until.pop(e, None); self.tasks.pop(e, None)
        if not old:
            return
        try:
            if old["volume"] is not None:
                await self.ha.call("media_player", "volume_set", entity_id=e, volume_level=old["volume"])
            if old["sonos"]:
                await self.ha.call("sonos", "restore", entity_id=e)
        except Exception:
            log.exception("Could not put %s back", e)

    async def stop(self):
        self.stops += 1
        for sid, player in list(self.echoes.items()):
            try:
                if player:
                    await self.ha.call("media_player", "media_stop", entity_id=player)
                else:
                    await self.ha.call("alexa_devices", "send_text_command", device_id=sid[6:], text_command="stop")
            except Exception:
                log.exception("Could not stop %s", sid)
        self.echoes.clear()
        ours = []
        try:      # also anything we started before the app was restarted
            ours = [s["entity_id"] for s in await self.ha.states() if s["state"] in ("playing", "buffering", "paused")
                    and str(s["attributes"].get("media_content_id", "")).startswith(self.audio_url({"file": ""}))]
        except Exception:
            log.exception("Could not look for playing speakers")
        for e in dict.fromkeys(list(self.saved) + ours):
            t = self.tasks.pop(e, None)
            if t:
                t.cancel()
            try:
                await self.ha.call("media_player", "media_stop", entity_id=e)
            except Exception:
                log.exception("Could not stop %s", e)
            await self._restore(e)
