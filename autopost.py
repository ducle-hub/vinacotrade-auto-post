#!/usr/bin/env python3
"""
Vinacotrade Facebook Auto Poster
--------------------------------
mode "news"     : RSS logistics -> Gemini tom tat (tieng Anh, co dan nguon) -> anh vuong + caption len Page
mode "sourcing" : chu de nguon hang VN (xoay vong) -> Gemini viet bai -> dang anh (Pixabay) hoac text len Page

Bien moi truong (dat trong GitHub Secrets):
  FB_PAGE_ID, FB_PAGE_TOKEN, GEMINI_API_KEY        (bat buoc)
  PIXABAY_API_KEY                                   (tuy chon - anh cho bai nguon hang)
  GEMINI_MODEL   (de trong = tu dong chon model Flash moi nhat)
  FB_GRAPH_VERSION (mac dinh v24.0)
  DRY_RUN=1      -> chi in bai ra log, khong dang
"""
import argparse
import calendar
import html
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser
import requests

from imagegen import build_image

ROOT = Path(__file__).parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
STATE_FILE = ROOT / "data" / "state.json"
UA = "Mozilla/5.0 (compatible; VinacotradeBot/1.0; +https://vinacotrade.com)"

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip()  # de trong = tu chon model Flash moi nhat
GRAPH = f"https://graph.facebook.com/{os.getenv('FB_GRAPH_VERSION', 'v24.0')}"
DRY_RUN = os.getenv("DRY_RUN", "0") == "1"
VN_TZ = timezone(timedelta(hours=7))


# ---------------------------------------------------------------- state
def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"seen_links": [], "topic_index": 0, "history": []}


def save_state(state):
    state["seen_links"] = state["seen_links"][-800:]
    state["history"] = state["history"][-200:]
    STATE_FILE.parent.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- helpers
def clean(text, limit=600):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def env(name):
    v = (os.getenv(name) or "").strip()  # bo dau cach / xuong dong thua khi dan secret
    if not v:
        sys.exit(f"Thieu bien moi truong {name}")
    return v


# ---------------------------------------------------------------- Gemini
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
_SKIP = ("image", "tts", "live", "audio", "embedding", "vision", "thinking", "exp", "robotics", "computer", "omni")


def _ver(name):
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
    return float(m.group(1)) if m else 0.0


def gemini_models():
    """Danh sach model Flash ma key dung duoc, moi nhat truoc (khong phai 'lite' uu tien hon)."""
    r = requests.get(f"{GEMINI_BASE}/models", timeout=30, params={"pageSize": 200},
                     headers={"x-goog-api-key": env("GEMINI_API_KEY")})
    r.raise_for_status()
    names = []
    for m in r.json().get("models", []):
        n = m["name"].split("/", 1)[-1]
        if "generateContent" not in m.get("supportedGenerationMethods", []):
            continue
        if "flash" not in n or any(k in n for k in _SKIP):
            continue
        names.append(n)
    names.sort(key=lambda n: ("preview" in n, "lite" in n, -_ver(n), n))
    return names


class _Resp:
    """Ket qua gia khi loi mang (timeout, mat ket noi)."""
    def __init__(self, err):
        self.status_code, self.text = 599, f"network error: {err}"


def _gemini_call(model, body, timeout=75):
    r = None
    for attempt in range(2):
        try:
            r = requests.post(f"{GEMINI_BASE}/models/{model}:generateContent", json=body,
                              timeout=(10, timeout), headers={"x-goog-api-key": env("GEMINI_API_KEY")})
        except requests.RequestException as e:
            r = _Resp(e)
        if r.status_code in (429, 500, 502, 504, 599) and attempt == 0:
            log(f"[!] {model} chua phan hoi ({r.status_code}), cho 10s roi thu lai")
            time.sleep(10)
            continue
        return r
    return r


def _is_permanent(r):
    """Loi khong the tu het: model khong ton tai / khong duoc phep / gioi han bang 0."""
    if r.status_code in (400, 403, 404):
        return True
    return r.status_code == 429 and "limit: 0" in r.text


def gemini_json(prompt, rounds=4):
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
    }
    dead = set()
    models = None
    for rnd in range(1, rounds + 1):
        if models is None:
            models = ([GEMINI_MODEL] if GEMINI_MODEL else []) + gemini_models()
            models = list(dict.fromkeys(models))  # bo trung, giu thu tu
            log(f"[i] Model Gemini kha dung: {models}")
        todo = [m for m in models if m not in dead]
        if not todo:
            sys.exit("Khong con model Gemini nao dung duoc - kiem tra GEMINI_API_KEY / goi cuoc")
        log(f"[i] Vong {rnd}/{rounds}: thu {todo}")
        for model in todo:
            r = _gemini_call(model, body)
            if r.status_code == 200:
                try:
                    parts = r.json()["candidates"][0]["content"]["parts"]
                    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                    text = re.sub(r"^```(json)?|```$", "", text.strip()).strip()
                    out = json.loads(text)
                    log(f"[i] Dung model: {model}")
                    return out
                except Exception as e:
                    log(f"[!] {model} tra ve du lieu loi ({e}) -> thu model khac")
                    continue
            msg = r.text[:160].replace("\n", " ")
            if _is_permanent(r):
                dead.add(model)
                log(f"[!] {model} loi {r.status_code} (bo qua han): {msg}")
            else:
                log(f"[!] {model} loi {r.status_code} (tam thoi): {msg}")
        if rnd < rounds:
            wait = 60 * rnd
            log(f"[i] Tat ca model dang ban, cho {wait}s roi thu lai...")
            time.sleep(wait)
    sys.exit("Gemini qua tai qua lau - lan chay sau se thu lai")


BRAND = CONFIG["brand"]
CTA = (f"📩 Need a reliable partner in Vietnam? {BRAND['name']} – {BRAND['tagline']}\n"
       f"🌐 {BRAND['website']}  |  WhatsApp {BRAND['whatsapp']}  |  {BRAND['email']}")

STYLE_RULES = """
Writing rules:
- English, for foreign B2B buyers/importers (UK, US, EU, Australia, Asia).
- Write entirely in your own words. Never copy sentences from the source. Max 1 short quote is NOT allowed either - paraphrase.
- Do NOT invent numbers, company names, prices or facts that are not given. If unsure, stay general.
- Professional, clear, friendly. Short paragraphs. 1-3 relevant emojis max.
- No markdown (no **, no #headers). Plain text suitable for Facebook.
"""


# ---------------------------------------------------------------- NEWS
def fetch_news(state):
    seen = set(state["seen_links"])
    max_age = CONFIG["news_max_age_hours"] * 3600
    now = time.time()
    items = []
    for f in CONFIG["feeds"]:
        try:
            resp = requests.get(f["url"], headers={"User-Agent": UA}, timeout=30)
            resp.raise_for_status()
            feed = feedparser.parse(resp.content)
        except Exception as e:
            log(f"[!] Bo qua {f['name']}: {e}")
            continue
        n = 0
        for e in feed.entries:
            link = e.get("link")
            if not link or link in seen:
                continue
            t = e.get("published_parsed") or e.get("updated_parsed")
            ts = calendar.timegm(t) if t else now
            if now - ts > max_age:
                continue
            items.append({
                "source": f["name"], "title": clean(e.get("title"), 200),
                "summary": clean(e.get("summary") or e.get("description")),
                "link": link, "ts": ts,
            })
            n += 1
        log(f"[+] {f['name']}: {n} tin moi")

    kws = CONFIG["priority_keywords"]

    def score(it):
        text = (it["title"] + " " + it["summary"]).lower()
        s = sum(2 if k == "vietnam" else 1 for k in kws if k in text)
        return (s, it["ts"])

    items.sort(key=score, reverse=True)
    return items[: CONFIG["news_candidates"]]


def make_news_post(items):
    listing = "\n".join(
        f"[{i}] ({it['source']}) {it['title']}\n    {it['summary'][:400]}"
        for i, it in enumerate(items))
    prompt = f"""You are the social media editor of {BRAND['name']}, a Vietnam sourcing agent
helping foreign companies find suppliers in Vietnam and ship internationally.

Below are recent logistics / trade news items. Pick the ONE most useful for foreign importers
who buy from Vietnam or Asia (prefer Vietnam-related, freight rates, tariffs, supply chain shifts).
Then write a Facebook post about it, based ONLY on the title and summary given.

{listing}

Post structure:
1. Hook line (1 sentence).
2. What happened: 2-3 sentences, paraphrased summary.
3. "Why it matters for importers:" 1-2 sentences of practical takeaway (no invented facts).
4. "Source: <source name>" (the link will be attached separately, do not write the URL).
5. 3-5 hashtags, including #Vinacotrade and #VietnamSourcing.
{STYLE_RULES}
Also write:
- "headline": a punchy English headline for the image, max 12 words, no hashtags/emojis.
- "image_query": 2-4 English words to search a stock photo that fits the story
  (e.g. "container port", "cargo ship", "air cargo", "factory workers", "warehouse").
Return JSON: {{"index": <number>, "message": "<post text>", "headline": "...", "image_query": "..."}}"""
    out = gemini_json(prompt)
    idx = int(out.get("index", 0))
    it = items[idx if 0 <= idx < len(items) else 0]
    msg = out["message"].strip() + f"\n\n🔗 Read more: {it['link']}\n\n" + CTA
    return it, msg, out.get("headline") or it["title"], out.get("image_query") or "container shipping"


# ---------------------------------------------------------------- SOURCING
def make_sourcing_post(topic, recent_titles):
    prompt = f"""You are the social media editor of {BRAND['name']}, a Vietnam sourcing agent.
Write a Facebook post introducing Vietnam as a sourcing destination for: "{topic}".

Post structure:
1. Catchy hook line.
2. Why buy this product from Vietnam: 2-3 short points (general, well-known facts only;
   you may mention well-known producing regions/provinces if you are confident).
3. "Sourcing tips:" 2-3 practical bullets (e.g. MOQ, samples, certifications, factory audit,
   packaging, Incoterms) - use "•" as bullet.
4. One line on how {BRAND['name']} helps: find & verify suppliers, QC, consolidate, ship door-to-door.
5. 4-6 hashtags including #Vinacotrade #VietnamSourcing #MadeInVietnam.
{STYLE_RULES}
Avoid repeating these recent post angles: {recent_titles}
Return JSON: {{"message": "<post text>", "headline": "<punchy image headline, max 10 words>", "image_query": "<2-4 English words to search a stock photo of this product>"}}"""
    out = gemini_json(prompt)
    return (out["message"].strip() + "\n\n" + CTA, out.get("headline") or f"Source {topic} from Vietnam",
            out.get("image_query") or topic)


def pixabay_image(query):
    key = os.getenv("PIXABAY_API_KEY", "").strip()
    if not key:
        return None
    try:
        r = requests.get("https://pixabay.com/api/", timeout=30, params={
            "key": key, "q": query[:90], "image_type": "photo",
            "orientation": "horizontal", "safesearch": "true", "per_page": 20})
        hits = r.json().get("hits", [])
        if not hits:
            return None
        hit = hits[int(time.time()) % min(len(hits), 10)]
        return hit.get("largeImageURL")
    except Exception as e:
        log(f"[!] Pixabay loi: {e}")
        return None


# ---------------------------------------------------------------- Facebook
def fb_post(message, image_bytes):
    if DRY_RUN:
        out = ROOT / "preview"
        out.mkdir(exist_ok=True)
        (out / "preview.jpg").write_bytes(image_bytes)
        (out / "caption.txt").write_text(message, encoding="utf-8")
        log("\n===== DRY RUN (khong dang) =====")
        log(message)
        log("Anh xem truoc: tai o muc Artifacts > preview")
        return "dry-run"
    page, token = env("FB_PAGE_ID"), env("FB_PAGE_TOKEN")
    r = requests.post(f"{GRAPH}/{page}/photos", timeout=120,
                      data={"caption": message, "access_token": token},
                      files={"source": ("post.jpg", image_bytes, "image/jpeg")})
    if r.status_code != 200:
        sys.exit(f"Facebook loi {r.status_code}: {r.text}")
    pid = r.json().get("post_id") or r.json().get("id")
    log(f"[OK] Da dang: https://facebook.com/{pid}")
    return pid


# ---------------------------------------------------------------- main
def run_news(state):
    items = fetch_news(state)
    if not items:
        log("Khong co tin moi phu hop - bo qua lan nay.")
        return
    it, msg, headline, query = make_news_post(items)
    img = build_image(headline, "LOGISTICS NEWS", BRAND, pixabay_image(query))
    pid = fb_post(msg, img)
    state["seen_links"].append(it["link"])
    state["history"].append({"t": int(time.time()), "mode": "news", "title": it["title"], "id": pid})


def run_sourcing(state):
    topics = CONFIG["sourcing_topics"]
    idx = state.get("topic_index", 0) % len(topics)
    topic = topics[idx]
    recent = [h["title"] for h in state["history"] if h["mode"] == "sourcing"][-5:]
    msg, headline, query = make_sourcing_post(topic, recent)
    img = build_image(headline, "VIETNAM SOURCING", BRAND, pixabay_image(query))
    pid = fb_post(msg, img)
    state["topic_index"] = idx + 1
    state["history"].append({"t": int(time.time()), "mode": "sourcing", "title": topic, "id": pid})


def _posted_today(state, mode, now_vn):
    day = now_vn.strftime("%Y-%m-%d")
    for h in state["history"]:
        t = datetime.fromtimestamp(h["t"], VN_TZ).strftime("%Y-%m-%d")
        if h["mode"] == mode and t == day and h.get("id") != "dry-run":
            return True
    return False


def run_auto(state):
    """Chay moi gio: dang bu loai bai nao den gio ma hom nay chua dang."""
    now_vn = datetime.now(VN_TZ)
    sch = CONFIG.get("schedule", {})
    plan = [("news", sch.get("news_hour", 14), run_news),
            ("sourcing", sch.get("sourcing_hour", 20), run_sourcing)]
    for mode, hour, fn in plan:
        if now_vn.hour >= hour and not _posted_today(state, mode, now_vn):
            log(f"[i] {now_vn:%H:%M} gio VN - hom nay chua co bai {mode} -> dang")
            fn(state)
            return
    log(f"[i] {now_vn:%H:%M} gio VN - chua den gio hoac da dang du, bo qua")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["news", "sourcing", "auto"])
    args = ap.parse_args()
    state = load_state()
    {"news": run_news, "sourcing": run_sourcing, "auto": run_auto}[args.mode](state)
    if not DRY_RUN:
        save_state(state)


if __name__ == "__main__":
    main()
