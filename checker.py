import os
import re
import json
import html
import urllib.request
from seleniumbase import SB

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
DIAGNOSTIC_MODE = os.environ.get("DIAGNOSTIC_MODE", "false").lower() == "true"

SHOWTIMES_URL = "https://starcineplex.com/showtimes"
TARGET_MOVIE = "doomsday"

# Only these 5 branches trigger Telegram alerts (Narayanganj / NRG excluded)
TARGET_BRANCHES = {
    "BSC": {
        "name": "Star Cineplex - Bashundhara City",
        "address": "Level 8, Bashundhara City Shopping Mall, Panthapath, Dhaka",
        "lat": 23.7515,
        "lon": 90.3905,
    },
    "CPU": {
        "name": "Star Cineplex - Centrepoint",
        "address": "Centrepoint, Airport Road, Uttara, Dhaka",
        "lat": 23.8527,
        "lon": 90.4059,
    },
    "SS": {
        "name": "Star Cineplex - Shimanto Shambhar",
        "address": "Shimanto Shambhar, Road 2, Dhanmondi, Dhaka",
        "lat": 23.7373,
        "lon": 90.3773,
    },
    "BMM": {
        "name": "Star Cineplex - Bangladesh Military Museum",
        "address": "Bangladesh Military Museum, Bijoy Sarani, Dhaka",
        "lat": 23.7638,
        "lon": 90.3858,
    },
    "SNY": {
        "name": "Star Cineplex - Sony Square",
        "address": "Level 4, Sony Square, Section 2, Mirpur, Dhaka",
        "lat": 23.8003,
        "lon": 90.3543,
    },
}

# Used only to split the page into separate branch sections cleanly
BRANCH_HEADER_RE = re.compile(
    r"\b(?:"
    r"(?P<BLI>BLI\s+Bali\s+Arcade)|"
    r"(?P<BMM>BMM\s+Bangladesh\s+Military)|"
    r"(?P<BSC>BSC\s+B[ao]shundhara\s+City)|"
    r"(?P<CPU>CPU\s+Cent(?:re|er)point)|"
    r"(?P<FLS>FLS\s+Finlay\s+Square)|"
    r"(?P<SS>SS\s+Shimanto\s+Shambhar)|"
    r"(?P<NRG>NRG\s+Shimanto\s+Tower)|"
    r"(?P<SKS>SKS\s+SKS\s+Tower)|"
    r"(?P<SNY>SNY\s+Sony\s+Square)"
    r")\b",
    re.IGNORECASE,
)
TIME_RE = re.compile(r"\b\d{1,2}:\d{2}\s*(?:AM|PM)\b", re.IGNORECASE)


def tg_post(method, payload):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode("utf-8")


def send_alert(text, include_button=True):
    payload = {"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML"}
    if include_button:
        payload["reply_markup"] = {
            "inline_keyboard": [[{"text": "🎟 Book Tickets Now", "url": SHOWTIMES_URL}]]
        }
    tg_post("sendMessage", payload)


def send_branch_pin(branch_info):
    tg_post(
        "sendVenue",
        {
            "chat_id": CHAT_ID,
            "latitude": branch_info["lat"],
            "longitude": branch_info["lon"],
            "title": branch_info["name"],
            "address": branch_info["address"],
        },
    )


def get_page_text(sb):
    try:
        text = sb.cdp.evaluate("document.body ? document.body.innerText : ''")
        if text:
            return str(text)
    except Exception:
        pass
    try:
        return sb.cdp.get_text("body") or ""
    except Exception:
        return sb.cdp.get_page_source() or ""


def get_date_tabs(sb):
    js = """
    (() => {
      const rx = /^(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\\s+\\d{1,2}\\s+[A-Za-z]{3}/i;
      const els = Array.from(document.querySelectorAll('button, a, [role="tab"]'));
      const seen = [];
      for (const el of els) {
        const txt = (el.innerText || '').replace(/\\s+/g, ' ').trim();
        if (rx.test(txt) && txt.length <= 22 && !seen.includes(txt)) {
          seen.push(txt);
        }
      }
      return seen;
    })()
    """
    try:
        tabs = sb.cdp.evaluate(js)
        return tabs if isinstance(tabs, list) else []
    except Exception:
        return []


def click_date_tab(sb, label):
    js = f"""
    (() => {{
      const target = {json.dumps(label)};
      const els = Array.from(document.querySelectorAll('button, a, [role="tab"]'));
      for (const el of els) {{
        const txt = (el.innerText || '').replace(/\\s+/g, ' ').trim();
        if (txt === target) {{
          el.click();
          return true;
        }}
      }}
      return false;
    }})()
    """
    try:
        return bool(sb.cdp.evaluate(js))
    except Exception:
        return False


def slice_schedule_area(raw_text):
    match = re.search(r"sony\s+square,\s*mirpur\s+sny", raw_text, re.IGNORECASE)
    return raw_text[match.end() :] if match else raw_text


def parse_branch_sections(schedule_text):
    matches = list(BRANCH_HEADER_RE.finditer(schedule_text))
    sections = []
    for i, m in enumerate(matches):
        code = m.lastgroup
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(schedule_text)
        sections.append((code, schedule_text[start:end]))
    return sections


def extract_times_near_movie(section_text, keyword):
    idx = section_text.lower().find(keyword)
    if idx == -1:
        return []
    snippet = section_text[idx : idx + 700]
    times = []
    for t in TIME_RE.findall(snippet):
        norm = " ".join(t.upper().split())
        if norm not in times:
            times.append(norm)
    return times[:8]


def main():
    per_date_debug = []
    hits = {}
    unparsed_fallback_dates = []

    try:
        with SB(uc=True, xvfb=True, test=True, incognito=True) as sb:
            sb.activate_cdp_mode(SHOWTIMES_URL)
            sb.sleep(5)
            try:
                sb.solve_captcha()
            except Exception:
                pass
            sb.sleep(6)

            title = sb.cdp.get_title() or ""
            first_text = get_page_text(sb)
            cf_blocked = (
                "just a moment" in title.lower()
                or "verify you are human" in first_text.lower()
            )

            date_tabs = [] if cf_blocked else get_date_tabs(sb)
            tabs_to_scan = date_tabs if date_tabs else ["Default View"]

            for idx, date_label in enumerate(tabs_to_scan):
                if idx > 0 and date_tabs:
                    if click_date_tab(sb, date_label):
                        sb.sleep(3)
                text = first_text if idx == 0 else get_page_text(sb)
                schedule_text = slice_schedule_area(text)
                sections = parse_branch_sections(schedule_text)

                codes_seen = []
                for code, _ in sections:
                    if code not in codes_seen:
                        codes_seen.append(code)

                if sections:
                    times_count = len(TIME_RE.findall(schedule_text))
                    per_date_debug.append(
                        f"• {date_label}: {', '.join(codes_seen)} ({times_count} showtimes)"
                    )
                    for code, sec_text in sections:
                        if code in TARGET_BRANCHES and TARGET_MOVIE in sec_text.lower():
                            times = extract_times_near_movie(sec_text, TARGET_MOVIE)
                            hits.setdefault(code, []).append((date_label, times))
                else:
                    snippet = re.sub(r"\s+", " ", schedule_text).strip()[:120]
                    per_date_debug.append(f"• {date_label}: unparsed ({snippet})")
                    if TARGET_MOVIE in schedule_text.lower():
                        unparsed_fallback_dates.append(date_label)

    except Exception as e:
        if DIAGNOSTIC_MODE:
            send_alert(
                f"❌ <b>Browser error:</b>\n<code>{html.escape(str(e)[:300])}</code>",
                include_button=False,
            )
        raise

    print(
        f"Title: {title} | CF Blocked: {cf_blocked} | "
        f"Dates: {tabs_to_scan} | Hits: {list(hits.keys())}"
    )

    if DIAGNOSTIC_MODE:
        target_codes = "/".join(TARGET_BRANCHES.keys())
        msg = (
            f"🧪 <b>Final Multi-Date Diagnostic</b>\n"
            f"• Title: <code>{html.escape(title[:60])}</code>\n"
            f"• Cloudflare passed: <b>{'NO ❌' if cf_blocked else 'YES ✅'}</b>\n"
            f"• Date tabs scanned: <b>{len(tabs_to_scan)}</b>\n"
            f"{html.escape(chr(10).join(per_date_debug))}\n"
            f"• Doomsday in target branches ({target_codes}): "
            f"<b>{', '.join(hits.keys()) if hits else 'Not yet'}</b>"
        )
        send_alert(msg, include_button=False)
        return

    if cf_blocked:
        return

    if hits:
        lines = ["🚨 <b>AVENGERS: DOOMSDAY TICKETS LIVE!</b> 🚨\n"]
        for code, date_entries in hits.items():
            b_name = TARGET_BRANCHES[code]["name"]
            lines.append(f"📍 <b>{b_name}</b>")
            for d_label, times in date_entries:
                t_str = ", ".join(times) if times else "Check site for times"
                lines.append(f"  • {d_label}: {t_str}")
            lines.append("")
        lines.append("⚡ Tap below immediately to grab your seats!")

        send_alert("\n".join(lines))
        for code in hits:
            send_branch_pin(TARGET_BRANCHES[code])

    elif unparsed_fallback_dates:
        send_alert(
            f"🚨 <b>AVENGERS: DOOMSDAY DETECTED ON SHOWTIMES!</b> 🚨\n\n"
            f"📅 Dates: {', '.join(unparsed_fallback_dates)}\n"
            f"📍 Check Bashundhara City, Centrepoint, Shimanto Shambhar, Military Museum &amp; Sony Square now!"
        )
        send_branch_pin(TARGET_BRANCHES["BSC"])


if __name__ == "__main__":
    main()
