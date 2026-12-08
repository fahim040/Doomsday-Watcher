import os
import json
import urllib.request
from seleniumbase import SB

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
DIAGNOSTIC_MODE = os.environ.get("DIAGNOSTIC_MODE", "false").lower() == "true"

SHOWTIMES_URL = "https://starcineplex.com/showtimes"
TARGET_MOVIES = ["doomsday", "dune"]
LIVE_TEST_MOVIES = ["resident evil", "japito jibon", "hunger games"]

# Optional: "shimanto", "bashundhara", "sks", "sony" — or "" for any branch
PREFERRED_BRANCH = ""

BRANCH_COORDS = {
    "shimanto": (23.7383, 90.3756, "Star Cineplex - Shimanto Shambhar"),
    "bashundhara": (23.7509, 90.3905, "Star Cineplex - Bashundhara City"),
    "sks": (23.7806, 90.4005, "Star Cineplex - SKS Tower"),
    "sony": (23.7985, 90.3537, "Star Cineplex - Sony Square"),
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


def send_location(lat, lon):
    tg_post("sendLocation", {"chat_id": CHAT_ID, "latitude": lat, "longitude": lon})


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
                body_text = (sb.cdp.get_text("body") or "").lower()
            except Exception:
                body_text = (sb.cdp.get_page_source() or "").lower()
    except Exception as e:
        if DIAGNOSTIC_MODE:
            send_alert(f"❌ <b>Browser error:</b>\n<code>{str(e)[:300]}</code>", include_button=False)
        raise

    cf_blocked = "just a moment" in title.lower() or "verify you are human" in body_text
    sees_live = any(m in body_text for m in LIVE_TEST_MOVIES)
    matched_target = next((m for m in TARGET_MOVIES if m in body_text), None)

    print(f"Title: {title} | Chars: {len(body_text)} | CF Blocked: {cf_blocked} | Live Movies: {sees_live}")

    if DIAGNOSTIC_MODE:
        msg = (
            f"🧪 <b>GitHub Cloud Browser Test</b>\n"
            f"• Page title: <code>{title[:60]}</code>\n"
            f"• Page length: {len(body_text)} chars\n"
            f"• Cloudflare passed: <b>{'NO ❌' if cf_blocked else 'YES ✅'}</b>\n"
            f"• Sees currently playing movies: <b>{'YES ✅' if sees_live else 'NO ❌'}</b>\n"
            f"• Target detected now: <b>{matched_target or 'None yet'}</b>"
        )
        send_alert(msg, include_button=False)
        return

    if cf_blocked or not matched_target:
        return

    if PREFERRED_BRANCH and PREFERRED_BRANCH.lower() not in body_text:
        return

    lat, lon, branch_name = BRANCH_COORDS.get(
        PREFERRED_BRANCH.lower(),
        (23.7509, 90.3905, "Star Cineplex Dhaka"),
    )
    for key, coords in BRANCH_COORDS.items():
        if key in body_text:
            lat, lon, branch_name = coords
            break

    send_alert(
        f"🚨 <b>TICKETS LIVE: {matched_target.upper()}!</b> 🚨\n\n"
        f"📍 <b>Branch:</b> {branch_name}\n"
        f"⚡ Tap below to grab seats immediately!"
    )
    send_location(lat, lon)


if __name__ == "__main__":
    main()
