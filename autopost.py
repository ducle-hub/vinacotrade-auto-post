#!/usr/bin/env python3
"""
Vinacotrade Facebook Auto Poster
--------------------------------
mode "news"     : RSS logistics -> Gemini tom tat (tieng Anh, co dan nguon) -> dang link post len Page
mode "sourcing" : chu de nguon hang VN (xoay vong) -> Gemini viet bai -> dang anh (Pixabay) hoac text len Page

Bien moi truong (dat trong GitHub Secrets):
  FB_PAGE_ID, FB_PAGE_TOKEN, GEMINI_API_KEY        (bat buoc)
  PIXABAY_API_KEY                                   (tuy chon - anh cho bai nguon hang)
  GEMINI_MODEL   (mac dinh gemini-2.5-flash)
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
from pathlib import Path

import feedparser
import requests

ROOT = Path(__file__).parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
STATE_FILE = ROOT / "data" / "state.json"
UA = "Mozilla/5.0 (compatible; VinacotradeBot/1.0; +https://vinacotrade.com)"

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GRAPH = f"https://graph.facebook.com/{os.getenv('FB_GRAPH_VERSION', 'v24.0')}"
DRY_RUN = os.getenv("DRY_RUN", "0") == "1"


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
    v = os.getenv(name)
    if not v:
        sys.exit(f"Thieu bien moi truong {name}")
    return v


# ---------------------------------------------------------------- Gemini
def gemini_json(prompt):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
    }
    for attempt in range(3):
        r = requests.post(url, json=body, timeout=90,
                          headers={"x-goog-api-key": env("GEMINI_API_KEY")})
        if r.status_code in (429, 500, 503) and attempt < 2:
            time.sleep(15 * (attempt + 1))
            continue
        r.raise_for_status()
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        text = re.sub(r"^```(json)?|```$", "", text.strip()).strip()
        return json.loads(text)
    raise RuntimeError("Gemini khong phan hoi")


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
Return JSON: {{"index": <number>, "message": "<post text>"}}"""
    out = gemini_json(prompt)
    idx = int(out.get("index", 0))
    it = items[idx if 0 <= idx < len(items) else 0]
    return it, out["message"].strip() + "\n\n" + CTA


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
Return JSON: {{"message": "<post text>", "image_query": "<2-4 English words to search a stock photo of this product>"}}"""
    out = gemini_json(prompt)
    return out["message"].strip() + "\n\n" + CTA, out.get("image_query") or topic


def pixabay_image(query):
    key = os.getenv("PIXABAY_API_KEY")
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
def fb_post(message, link=None, image_url=None):
    if DRY_RUN:
        log("\n===== DRY RUN (khong dang) =====")
        log(message)
        log(f"link={link} image={image_url}")
        return "dry-run"
    page, token = env("FB_PAGE_ID"), env("FB_PAGE_TOKEN")
    if image_url:
        r = requests.post(f"{GRAPH}/{page}/photos", timeout=60,
                          data={"url": image_url, "caption": message, "access_token": token})
    else:
        data = {"message": message, "access_token": token}
        if link:
            data["link"] = link
        r = requests.post(f"{GRAPH}/{page}/feed", timeout=60, data=data)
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
    it, msg = make_news_post(items)
    pid = fb_post(msg, link=it["link"])
    state["seen_links"].append(it["link"])
    state["history"].append({"t": int(time.time()), "mode": "news", "title": it["title"], "id": pid})


def run_sourcing(state):
    topics = CONFIG["sourcing_topics"]
    idx = state.get("topic_index", 0) % len(topics)
    topic = topics[idx]
    recent = [h["title"] for h in state["history"] if h["mode"] == "sourcing"][-5:]
    msg, query = make_sourcing_post(topic, recent)
    pid = fb_post(msg, image_url=pixabay_image(query))
    state["topic_index"] = idx + 1
    state["history"].append({"t": int(time.time()), "mode": "sourcing", "title": topic, "id": pid})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["news", "sourcing"])
    args = ap.parse_args()
    state = load_state()
    (run_news if args.mode == "news" else run_sourcing)(state)
    if not DRY_RUN:
        save_state(state)


if __name__ == "__main__":
    main()
