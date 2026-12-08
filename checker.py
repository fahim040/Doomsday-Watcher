import os
import json
import html
import urllib.request
from seleniumbase import SB

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
DIAGNOSTIC_MODE = os.environ.get("DIAGNOSTIC_MODE", "false").lower() == "true"

SHOWTIMES_URL = "https://starcineplex.com/showtimes"
TARGET_MOVIE = "doomsday"

TARGET_BRANCHES = {
    "bashundhara": {
        "name": "Star Cineplex - Bashundhara City",
        "address": "Level 8, Bashundhara City Shopping Mall, Panthapath, Dhaka",
        "keywords": ["bashundhara", "boshundhara"],
        "lat": 23.7515,
        "lon": 90.3905,
    },
    "centrepoint": {
        "name": "Star Cineplex - Centrepoint",
        "address": "Centrepoint, Airport Road, Uttara, Dhaka",
        "keywords": ["centrepoint", "centerpoint"],
        "lat": 23.8527,
        "lon": 90.4059,
    },
    "shimanto": {
        "name": "Star Cineplex - Shimanto Shambhar",
        "address": "Shimanto Shambhar, Road 2, Dhanmondi, Dhaka",
        "keywords": ["shimanto"],
        "lat": 23.7373,
        "lon": 90.3773,
    },
}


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


def find_doomsday_branches(raw_text):
    """Checks for 'doomsday' and identifies which target branches appear nearby."""
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    found = False
    matched_branches = []

    for i, line in enumerate(lines):
        if TARGET_MOVIE in line.lower():
            found = True
            # Inspect surrounding lines (above and below) for branch names
            window = " ".join(lines[max(0, i - 25) : min(len(lines), i + 25)]).lower()
            for key, info in TARGET_BRANCHES.items():
                if any(kw in window for kw in info["keywords"]):
                    if key not in matched_branches:
                        matched_branches.append(key)

    return found, matched_branches


def extract_schedule_preview(raw_text):
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    picked = []
    seen = set()
    markers = (
        " pm",
        " am",
        "2d",
        "3d",
        "imax",
        "bashundhara",
        "centrepoint",
        "centerpoint",
        "shimanto",
    )

    for i, line in enumerate(lines):
        low = line.lower()
        if any(m in low for m in markers):
            if i > 0 and lines[i - 1] not in seen:
                picked.append(lines[i - 1])
                seen.add(lines[i - 1])
            if line not in seen:
                picked.append(line)
                seen.add(line)
        if len(picked) >= 30:
            break

    if not picked:
        picked = lines[:30]

    return "\n".join(picked)[:1500]


def main():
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
            try:
                raw_text = sb.cdp.get_text("body") or ""
            except Exception:
                raw_text = sb.cdp.get_page_source() or ""
    except Exception as e:
        if DIAGNOSTIC_MODE:
            send_alert(
                f"❌ <b>Browser error:</b>\n<code>{html.escape(str(e)[:300])}</code>",
                include_button=False,
            )
        raise

    body_lower = raw_text.lower()
    cf_blocked = "just a moment" in title.lower() or "verify you are human" in body_lower
    found, matched_branches = find_doomsday_branches(raw_text)

    print(
        f"Title: {title} | Chars: {len(raw_text)} | CF Blocked: {cf_blocked} | "
        f"Doomsday Found: {found} | Branches: {matched_branches}"
    )

    if DIAGNOSTIC_MODE:
        visible_branches = [
            info["name"]
            for info in TARGET_BRANCHES.values()
            if any(kw in body_lower for kw in info["keywords"])
        ]
        preview = extract_schedule_preview(raw_text)
        msg = (
            f"🧪 <b>Doomsday Watcher Diagnostic</b>\n"
            f"• Title: <code>{html.escape(title[:60])}</code>\n"
            f"• Cloudflare passed: <b>{'NO ❌' if cf_blocked else 'YES ✅'}</b>\n"
            f"• Target branches seen on page: <b>{len(visible_branches)}/3</b>\n"
            f"  <code>{html.escape(', '.join(visible_branches) or 'None')}</code>\n"
            f"• Doomsday detected now: <b>{'YES 🚨' if found else 'Not yet'}</b>\n\n"
            f"📋 <b>Live Page Preview:</b>\n"
            f"<pre>{html.escape(preview)}</pre>"
        )
        send_alert(msg, include_button=False)
        return

    if cf_blocked or not found:
        return

    # Send alert with matched target branches (or fallback to alerting anyway so you never miss the drop)
    if matched_branches:
        branch_list = "\n".join(f"📍 {TARGET_BRANCHES[k]['name']}" for k in matched_branches)
        send_alert(
            f"🚨 <b>AVENGERS: DOOMSDAY TICKETS LIVE!</b> 🚨\n\n"
            f"{branch_list}\n\n"
            f"⚡ Tap below immediately to select your seats!"
        )
        for key in matched_branches:
            send_branch_pin(TARGET_BRANCHES[key])
    else:
        send_alert(
            f"🚨 <b>AVENGERS: DOOMSDAY DETECTED ON SHOWTIMES!</b> 🚨\n\n"
            f"📍 Check Bashundhara City, Centrepoint &amp; Shimanto Shambhar now!\n"
            f"⚡ Tap below immediately to grab seats!"
        )
        send_branch_pin(TARGET_BRANCHES["bashundhara"])


if __name__ == "__main__":
    main()
