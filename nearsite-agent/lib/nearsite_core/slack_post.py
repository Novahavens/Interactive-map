"""Posts the approval card to Slack as the Nova Havens Claims app.

Slack sends a button press only to the app that posted the message. A card posted through
someone's own Slack connection would send William's Approve press to that connection, never to
the approval handler, so the press would be lost. The card therefore goes out with the app's own
bot token, to the channel the private settings name, and only when the slack_posts switch is on.

Settings:
  approvals.slack_channel      the channel id the card goes to (private overlay), e.g. the test channel
  NEARSITE_SLACK_BOT_TOKEN     the app's bot token (xoxb-...), an environment variable, never in a file

The token is never printed, logged or returned. This is the only code that posts the card.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

from . import config as CFG

POST_URL = "https://slack.com/api/chat.postMessage"
TOKEN_ENV = "NEARSITE_SLACK_BOT_TOKEN"
_CHANNEL = re.compile(r"[CG][A-Z0-9]{6,20}")
_TOKEN = re.compile(r"xoxb-[A-Za-z0-9-]{10,}")


def channel(cfg: dict) -> str:
    return str(cfg.get("approvals", {}).get("slack_channel") or "").strip()


def problems(card, cfg: dict, env) -> list[str]:
    """Why the card cannot be posted now, in plain words; [] when it can."""
    out = []
    if not CFG.is_live("slack_posts", cfg, env):
        out.append("Slack posts are switched off (live.master, live.slack_posts and NEARSITE_AGENT_LIVE=1 must all be on).")
    if not _CHANNEL.fullmatch(channel(cfg)):
        out.append("approvals.slack_channel is not set to a Slack channel id in the private settings.")
    if not _TOKEN.fullmatch(str(env.get(TOKEN_ENV) or "")):
        out.append(f"{TOKEN_ENV} is not set to the Nova Havens Claims app's bot token.")
    blocks = card.get("blocks") if isinstance(card, dict) else None
    actions = [b for b in blocks or [] if isinstance(b, dict) and b.get("type") == "actions"]
    if not isinstance(blocks, list) or len(actions) != 1 or not str(actions[0].get("block_id", "")).startswith("nearsite_approval:"):
        out.append("This is not an approval card made by ns.py slack-card.")
    elif isinstance(card, dict) and card.get("derived") is not True:
        out.append("The card was not derived from full home records, so its approval would open nothing. Build it again from full records.")
    return out


def _send(body: dict, token: str, timeout: float = 15.0) -> dict:
    req = urllib.request.Request(POST_URL, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8", "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def post_card(card: dict, cfg: dict, env=None, send=_send) -> dict:
    """Post the card. Returns {"posted", "channel", "ts", "problems"}; never the token."""
    env = env if env is not None else os.environ
    found = problems(card, cfg, env)
    ch = channel(cfg)
    if found:
        return {"posted": False, "channel": ch or None, "ts": None, "problems": found}
    body = {"channel": ch, "text": card.get("text") or "Claims ready to submit on Nearsite", "blocks": card["blocks"],
            "unfurl_links": False, "unfurl_media": False}
    try:
        r = send(body, env[TOKEN_ENV])
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return {"posted": False, "channel": ch, "ts": None, "problems": [f"Slack could not be reached ({type(e).__name__}). Nothing was posted."]}
    if not isinstance(r, dict) or not r.get("ok"):
        err = str((r or {}).get("error") or "unknown") if isinstance(r, dict) else "unknown"
        hint = " Invite the app to the channel first (/invite @Nova Havens Claims)." if err == "not_in_channel" else ""
        return {"posted": False, "channel": ch, "ts": None, "problems": [f"Slack refused the post: {err}.{hint}"]}
    return {"posted": True, "channel": r.get("channel") or ch, "ts": r.get("ts"), "problems": []}
