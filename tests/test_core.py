"""Run: python -m unittest discover -s tests   (uses a pretend Home Assistant; makes no sound)"""
import asyncio, datetime as dt, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "islamic_azan", "app"))
os.environ["AZAN_DATA"] = tempfile.mkdtemp()
import core, ha, server
UTC = dt.timezone.utc


def feed(s, day, **t):
    base = {"fajr": "07:04", "zawaal": "12:01", "zohr_end": "13:17", "maghrib": "15:56", **t}
    return {"place": core.place_key(s["location"]), "times": {day: {k: "%s %s:00" % (day, v) for k, v in base.items()}},
            "events": {day: ["A"], (dt.date.fromisoformat(day) + dt.timedelta(1)).isoformat(): ["B"]}, "hijri": {}}


class Fake:
    def __init__(self): self.calls = []; self.st = {"state": "off", "attributes": {"volume_level": 0.2}}
    async def speakers(self): return [{"id": "media_player.g", "group": "Google", "name": "G", "state": "off"},
        {"id": "media_player.s", "group": "Wi-Fi", "platform": "sonos", "name": "S", "state": "off"},
        {"id": "alexa:d1", "group": "Alexa", "name": "E", "state": "on", "player": "", "announce": "notify.e_announce", "speak": "notify.e_speak"}]
    async def state(self, e): return self.st
    async def states(self): return getattr(self, "all", [])
    async def call(self, d, s, **k):
        self.calls.append((s, k))
        if s in ("play_media", "speak"): self.st["state"] = "playing"
        if s == "media_stop": self.st["state"] = "idle"


class Schedule(unittest.TestCase):
    def times(self, day, **t):
        s = core.clean({"enabled": True})
        return {i["id"]: i for i in core.day_items(s, feed(s, day, **t), dt.date.fromisoformat(day))}

    def test_offsets(self):
        i = self.times("2026-12-24")
        self.assertEqual({k: v["at"].strftime("%H:%M") for k, v in i.items() if k != "events"},
            {"fajr": "06:54", "zawaal": "12:01", "zohr_end": "13:07", "maghrib_notice": "15:46", "maghrib": "15:56", "surah1": "08:00", "surah2": "20:00"})
        self.assertEqual(i["events"]["message"], "Miqaat announcement. Today: A. Tomorrow: B")

    def test_notices_and_old_phones(self):
        at = dt.datetime(2026, 12, 24, 7, 6)
        self.assertEqual(core.notice({"id": "fajr", "offset": -10, "message": ""}, at), "Fajr is at 07:06, 10 minutes from now.")
        self.assertEqual(core.notice({"id": "maghrib", "offset": 0, "message": ""}, at), "It is time for Maghrib, 07:06.")
        self.assertEqual(core.notice({"id": "maghrib_notice", "offset": -10, "message": "Soon"}, at), "Soon")
        old = json.loads(json.dumps(core.DEFAULTS)); del old["alerts"]; old["events"]["phones"] = ["mobile_app_x"]
        self.assertEqual(core.clean(old)["alerts"], {"phones": ["mobile_app_x"], "web": True, "prayers": True, "surahs": False})
        self.assertEqual(core.clean(core.clean(old)), core.clean(old))

    def test_only_today_and_tomorrow(self):
        ev = {"2026-12-23": ["past"], "2026-12-26": ["later"]}; day = dt.date(2026, 12, 24)
        self.assertEqual(core.event_text(ev, day, True), "")
        ev.update({"2026-12-24": ["now"], "2026-12-25": ["next"]})
        self.assertEqual(core.event_text(ev, day, True), "Today: now. Tomorrow: next")
        self.assertEqual(core.event_text(ev, day, False), "Today: now")

    def test_summer_time(self):
        self.assertEqual(self.times("2027-06-15", fajr="03:23")["fajr"]["at"].astimezone(UTC).strftime("%H:%M"), "02:13")

    def test_wrong_city_times_never_used(self):
        s = core.clean({}); f = feed(s, "2026-12-24")
        s["location"]["latitude"] = 42.59
        self.assertNotIn("fajr", {i["id"] for i in core.day_items(s, f, dt.date(2026, 12, 24))})

    def test_links(self):
        for given, want in (("s3://azans/a.mp3", "https://azans.s3.amazonaws.com/a.mp3"), ("s3://my.bucket/a b/azan.mp3", "https://s3.amazonaws.com/my.bucket/a%20b/azan.mp3"),
                ("https://drive.google.com/file/d/AB_c-1/view?usp=sharing", "https://drive.google.com/uc?export=download&id=AB_c-1"),
                ("https://www.dropbox.com/scl/fi/x/azan.mp3?rlkey=k&dl=0", "https://www.dropbox.com/scl/fi/x/azan.mp3?rlkey=k&dl=1"),
                ("https://github.com/a/b/blob/main/z.mp3", "https://raw.githubusercontent.com/a/b/main/z.mp3"),
                ("https://b.s3.eu-west-2.amazonaws.com/z.mp3?X-Amz-Signature=q%2Fw", "https://b.s3.eu-west-2.amazonaws.com/z.mp3?X-Amz-Signature=q%2Fw"),
                ("http://192.0.2.5:8000/z.mp3", "http://192.0.2.5:8000/z.mp3")):
            self.assertEqual(core.direct_link(given), want)
        for bad in ("file:///etc/passwd", "s3://bucket", "azan.mp3"):
            with self.assertRaises(ValueError): core.direct_link(bad)

    def test_youtube(self):
        for u in ("https://youtu.be/jNQXAC9IVRw?si=x", "https://www.youtube.com/watch?v=jNQXAC9IVRw&t=3", "https://youtube.com/shorts/jNQXAC9IVRw"):
            self.assertEqual(core.youtube_id(u), "jNQXAC9IVRw")
        self.assertEqual(core.youtube_id("https://example.com/watch?v=jNQXAC9IVRw"), "")

    def test_only_chosen_system_plays(self):
        found = {"g": {"group": "Google"}, "alexa:e": {"group": "Alexa"}, "w": {"group": "Wi-Fi"}}
        every = ["g", "alexa:e", "w"]
        self.assertEqual(core.pick_speakers(every, [], found, "Google"), ["g", "w"])
        self.assertEqual(core.pick_speakers(every, [], found, "Alexa"), ["alexa:e", "w"])
        self.assertEqual(core.pick_speakers(["alexa:e"], ["g"], found, "Google"), ["g"])
        self.assertEqual(core.pick_speakers(["alexa:gone"], [], {}, "Google"), [])

    def test_bad_settings(self):
        for bad in ({"volume": 101}, {"system": "Other"}, {"surahs": [{"id": "surah1", "time": "25:00"}]}, {"location": {"latitude": 99, "longitude": 0, "name": "x", "timezone": "Europe/London"}}):
            with self.assertRaises(ValueError): core.clean(bad)


class Running(unittest.IsolatedAsyncioTestCase):
    async def app(self, busy=False):
        a = server.App(); a.settings["enabled"] = True; a.feed = feed(a.settings, "2026-12-24"); a.state["fired"] = []
        for p in a.settings["surahs"]: p["enabled"] = True
        a.ran = []
        async def run(item): a.ran.append(item["id"])
        a.run = run; a.player = type("P", (), {"busy": lambda s: s.b, "b": busy})()
        return a

    async def test_once_and_not_late(self):
        a = await self.app(); t = dt.datetime(2026, 12, 24, 15, 56, 5, tzinfo=UTC)
        a.tick(t); a.tick(t + dt.timedelta(seconds=10)); await asyncio.sleep(0)
        self.assertEqual(a.ran, ["maghrib"])
        b = await self.app(); b.tick(t + dt.timedelta(minutes=3)); await asyncio.sleep(0)
        self.assertEqual(b.ran, [])

    async def test_surah_waits_for_azan(self):
        a = await self.app(True); t = dt.datetime(2026, 12, 24, 20, 0, 1, tzinfo=UTC)
        a.tick(t); await asyncio.sleep(0); self.assertEqual(a.ran, [])
        a.player.b = False; a.tick(t + dt.timedelta(minutes=5)); await asyncio.sleep(0)
        self.assertEqual(a.ran, ["surah2"])

    async def test_master_switch(self):
        a = await self.app(); a.settings["enabled"] = False
        a.tick(dt.datetime(2026, 12, 24, 15, 56, 5, tzinfo=UTC)); await asyncio.sleep(0)
        self.assertEqual(a.ran, [])

    async def test_play_then_stop_restores(self):
        f = Fake(); p = ha.Player(f, lambda a: "http://x/audio/" + a["file"], {})
        item = {"kind": "audio", "speakers": ["media_player.g", "media_player.s", "alexa:d1"], "volume": 50, "message": ""}
        r = await p.play(item, {"file": "a.mp3", "seconds": 200}, "")
        self.assertEqual(r[:2], ["G: playing", "S: playing"]); self.assertIn("cannot play", r[2]); self.assertTrue(p.busy())
        await p.play(item, {"file": "a.mp3", "seconds": 200}, "")     # a second sound must not lose the first volume
        await p.stop()
        self.assertFalse(p.busy()); self.assertFalse(p.tasks)
        self.assertEqual([k["volume_level"] for s, k in f.calls if s == "volume_set"][-1], 0.2)
        self.assertEqual(sum(s == "snapshot" for s, _ in f.calls), 1); self.assertEqual(sum(s == "restore" for s, _ in f.calls), 1)

    async def test_youtube_only_on_screens(self):
        f = Fake(); p = ha.Player(f, lambda a: "http://x/audio/" + a["file"], {}); base = f.speakers
        async def speakers(): return await base() + [{"id": "media_player.hub", "group": "Google", "name": "Hub", "state": "off", "video": True}]
        f.speakers = speakers
        r = await p.play({"kind": "surah", "speakers": ["media_player.hub", "media_player.g", "alexa:d1"], "volume": 30, "message": ""},
                         {"youtube": "jNQXAC9IVRw", "seconds": 0}, "")
        self.assertEqual(r[0], "Hub: playing"); self.assertIn("only play on Google screens", r[1]); self.assertIn("cannot play", r[2])
        self.assertEqual(sum(s == "play_media" for s, _ in f.calls), 1); self.assertTrue(p.busy())
        await p.stop(); self.assertFalse(p.busy())

    async def test_stop_while_starting(self):
        f = Fake(); p = ha.Player(f, lambda a: "http://x/audio/" + a["file"], {}); real = f.call
        async def call(d, s, **k):
            await real(d, s, **k); f.st["state"] = "off"     # a slow speaker: not playing yet
        f.call = call
        job = asyncio.create_task(p.play({"kind": "audio", "speakers": ["media_player.g"], "volume": 50, "message": ""}, {"file": "a.mp3", "seconds": 200}, ""))
        await asyncio.sleep(0.5); await p.stop()
        self.assertEqual(await job, ["G: stopped"]); self.assertFalse(p.busy()); self.assertFalse(p.saved)
        self.assertEqual(sum(s == "play_media" for s, _ in f.calls), 1)
        self.assertEqual([k["volume_level"] for s, k in f.calls if s == "volume_set"][-1], 0.2)

    async def test_stop_after_restart_and_echo(self):
        f = Fake(); p = ha.Player(f, lambda a: "http://x/audio/" + a["file"], {}); p.echoes = {"alexa:d1": ""}
        f.all = [{"entity_id": "media_player.g", "state": "playing", "attributes": {"media_content_id": "http://x/audio/a.mp3"}},
                 {"entity_id": "media_player.tv", "state": "playing", "attributes": {"media_content_id": "film"}}]
        await p.stop()
        self.assertEqual(f.calls, [("send_text_command", {"device_id": "d1", "text_command": "stop"}), ("media_stop", {"entity_id": "media_player.g"})])

    async def test_group_with_its_own_speakers(self):
        st = {x: {"state": "off", "attributes": {"volume_level": v}} for x, v in (("media_player.grp", 0.3), ("media_player.in", 0.1), ("media_player.out", 0.2))}
        f = Fake(); f.calls = []; refused = []
        async def speakers(): return [{"id": x, "group": "Google", "name": x[13:], "state": "off", "model": "Google Cast Group" if x.endswith("grp") else "Mini"} for x in st]
        async def state(e): return {"state": st[e]["state"], "attributes": dict(st[e]["attributes"])}
        async def call(d, s, **k):
            f.calls.append((s, k)); e = k["entity_id"]
            if s == "volume_set": st[e]["attributes"]["volume_level"] = k["volume_level"]
            if s == "play_media":
                if e.endswith("out") and not refused:
                    refused.append(1); raise RuntimeError("Home Assistant said 500")
                for x in ([e, "media_player.in"] if e.endswith("grp") else [e]):
                    st[x]["state"] = "playing"; st[x]["attributes"]["media_content_id"] = k["media_content_id"]
            if s == "media_stop": st[e]["state"] = "idle"
        f.speakers, f.state, f.call = speakers, state, call
        p = ha.Player(f, lambda a: "http://x/audio/" + a["file"], {})
        r = await p.play({"kind": "audio", "speakers": ["media_player.in", "media_player.out", "media_player.grp"], "volume": 50, "message": ""}, {"file": "a.mp3", "seconds": 200}, "")
        self.assertEqual(r, ["in: playing with its group", "out: playing", "grp: playing"])
        self.assertEqual([k["entity_id"][13:] for s, k in f.calls if s == "play_media"], ["grp", "out", "out"])
        await p.stop()
        self.assertEqual([st["media_player." + x]["attributes"]["volume_level"] for x in ("in", "out", "grp")], [0.1, 0.2, 0.3])
        self.assertFalse(p.saved or p.tasks or p.until)

    async def test_miqaat_on_every_kind_of_speaker(self):
        a = server.App(); f = Fake(); a.ha = f; a.player = ha.Player(f, lambda x: "", {}); a.save_state = lambda: None
        s = core.clean(json.loads(json.dumps(core.DEFAULTS))); s["tts_entity"] = "tts.x"
        s["events"].update(enabled=True, speakers=["media_player.g", "media_player.s", "alexa:d1"])
        s["alerts"]["phones"] = ["mobile_app_x"]
        item = [i for i in core.day_items(s, feed(s, "2026-12-24"), dt.date(2026, 12, 24)) if i["id"] == "events"][0]
        self.assertEqual(item["message"], "Miqaat announcement. Today: A. Tomorrow: B")
        r = await a.run(item, False, s)      # Google chosen: Google and Wi-Fi speak, Echo stays silent
        self.assertEqual(r[:2], ["G: playing", "S: playing"]); self.assertEqual(len(r), 4)
        self.assertEqual({k["media_player_entity_id"] for n, k in f.calls if n == "speak"}, {"media_player.g", "media_player.s"})
        self.assertEqual([k["message"] for n, k in f.calls if n == "mobile_app_x"], ["Today: A. Tomorrow: B"])
        await a.player.stop(); f.calls.clear(); s["system"] = "Alexa"
        r = await a.run(item, False, s)      # Alexa chosen: Echo and Wi-Fi speak, Google stays silent
        self.assertEqual(r[:2], ["S: playing", "E: announcement sent"])
        self.assertIn(("send_message", {"entity_id": "notify.e_announce", "message": item["message"]}), f.calls)
        self.assertNotIn("media_player.g", str(f.calls)); await a.player.stop()

    async def test_announce(self):
        f = Fake(); p = ha.Player(f, lambda a: "http://x/audio/" + a["file"], {})
        await p.play({"kind": "announce", "speakers": ["media_player.g", "alexa:d1"], "volume": 30, "message": "Hi"}, None, "tts.x")
        self.assertIn(("send_message", {"entity_id": "notify.e_announce", "message": "Hi"}), f.calls)
        self.assertIn(("speak", {"entity_id": "tts.x", "media_player_entity_id": "media_player.g", "message": "Hi"}), f.calls)
        await p.stop()


if __name__ == "__main__": unittest.main()
