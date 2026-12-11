#!/usr/bin/env python3
"""Live gate: a PreToolUse hook that blocks every outward action until it is switched on.

An action passes only when all three locks are open:
  1. config live.master is true
  2. the action's own switch in config live.* is true
  3. the environment variable NEARSITE_AGENT_LIVE is "1" in the Claude Code process
Final submits (Nearsite submit, Nearsite add-property save, adjuster email send)
also need a valid, unused gate ticket (lib/nearsite_core/tickets.py), which is
consumed when the call is allowed.

Automated browsers and Nearsite. A hosted browser runs a whole task from one
written instruction, and this hook sees that one tool call, not each click. So
the call itself is the lock, and this hook proves each call for itself
(lib/nearsite_core/browser_submit.py). No file on this machine is believed: a
record or a ticket can be written by any script, so they only make a run
single use. What decides is the code here, the config this hook loads itself,
and the approvals table, which only the Slack button handler writes.
  - A raw browser session aimed at Nearsite is always blocked.
  - A hosted run aimed at Nearsite, or one that uses a saved sign-in, passes only
    through the run tool itself (run_web_automation, with or without _async); a
    monitor, a batch or any other task tool never carries a run.
  - A look: this hook builds the look again from its own config and lets the call
    through only when it is exactly that. It passes like any read.
  - A run that saves or submits (add_property, proposal): the three locks must be
    open. Then this hook takes the claim, home and approval batch the run was
    issued for (from the run's record), builds the instruction again and
    requires the call to be exactly that, checks that the approval batch covers
    this home with the values it has now, reads the approval from the approvals
    table itself, and runs the checker again. Any blocker, a table that cannot
    be read in time, any error: blocked. Then a ticket and the record are spent,
    so the same call never passes twice.
  - A step-by-step browser action that names Nearsite and is not a plain read is blocked.
  - While live.nearsite_writes is on, a click, a form fill or code run in a local
    browser tool (Claude in Chrome, chrome-devtools, browser-use, Playwright) is
    blocked outright, whatever page it says it is on: such a call does not have
    to name Nearsite to act there, and those tools are not how the agent submits.
  - A run that already went through once (this hook's audit log shows it) needs
    an approval pressed after that moment, even if its record was put back.

Some things are blocked whatever the switches say:
  - the agent changing its own config, this hook, the plugin's code folders, or
    its state folder (tickets, run records, the audit log), also by a wildcard
    or a find that would match them, or pointing its tools at another config or
    state folder
  - the agent changing Claude Code's own settings (.claude/settings*.json), a
    plugin.json, a hooks.json or an .mcp.json: those decide whether this hook runs
  - git commands that can rewrite the files this hook runs on (see below)
  - reaching Nearsite with browser automation or a network write from a command
    line, or starting a hosted browser run from one
  - the agent writing approvals rows (only the Slack button handler may)
  - the agent turning a claim's "Search furnished homes" switch on or off (a person does, in the map)
  - pressing Send in a listing site's in-app messenger (a person presses Send)

Git, in a repository that holds this plugin. Git can put older or other code
in place of this hook, so the choice made here is an allow-list. These pass:
status, diff, log, show, add, commit, push, fetch, remote, branch, tag, blame,
rev-parse, ls-files and the other commands that only read; reading config;
stash list and show; a new branch from where you are (checkout -b, switch -c);
reset without --hard (it changes the index only). A command that names paths
(checkout -- paths, restore, rm, mv, clean with paths) passes when none of the
paths is, holds or could match the plugin's hooks, lib, config, scripts or
tests folders or the settings files above. A checkout or switch to a branch, a
merge, a rebase onto one branch, a cherry-pick, a revert and a reset --hard
pass only when this hook can ask git itself (git diff --name-only) and git
answers that the change touches none of those folders. Everything else is
blocked with a plain reason, for a person to run outside the agent: pull (run
fetch, then merge, which can be checked), stash push/pop/apply, read-tree,
checkout-index, update-index, worktree add, apply and am of a patch that
cannot be read or that names those folders, anything with --git-dir or
--work-tree, and any command this hook does not know. In a repository that does
not hold the plugin, git is judged as any other command.

Guardrails, said plainly. The rules that read text are guardrails, not walls:
the ones on file paths, command lines and git, and the ones that stop a code
file or a command from importing or calling the plugin's own library
(nearsite_core) outside the plugin's own scripts, including when a command runs
a script file (the hook reads the file if it can). A text or markdown file may
mention the library; it is held to the rules when a command runs it. Text can
be disguised, so they stop the easy forgeries and nothing more. They are not
what keeps Nearsite safe. The rebuilding and the re-check above do not depend
on any approval, record or ticket file the agent can write. They do depend on
this hook's own code staying unchanged, and the text rules protect that only
against easy attempts. The real protections are that the plugin is installed
read-only for the user the agent runs as, and that the Nearsite sign-in is
saved only at runbook step S8.

Known limits. Single use rests on files in the state folder and on the audit
log; both are on this machine. A way round the text rules that deletes a spent
marker AND the audit log would let an approved run go a second time, with the
same approved values. The time of an approval press is compared with this
machine's clock.

Every decision is appended to ~/.nearsite-agent/audit.jsonl.
Reads (list, get, search, SELECT) always pass.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import time
import unicodedata
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(os.environ.get("CLAUDE_PLUGIN_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT / "lib"))

try:
    from nearsite_core import browser_submit as BS  # noqa: E402
    from nearsite_core import config as CFG  # noqa: E402
    from nearsite_core import tickets as T  # noqa: E402
    _IMPORT_ERROR = None
except Exception as _e:  # the hook must still answer, and answer "no"
    BS = CFG = T = None
    _IMPORT_ERROR = _e

AUDIT = Path(os.environ.get("NEARSITE_AGENT_AUDIT") or Path.home() / ".nearsite-agent" / "audit.jsonl")

READ_VERBS = re.compile(r"(^|[_\-.])(get|list|search|read|query|fetch|find|describe|explore|count|aggregate|validate|whoami|lookup)([_\-.]|$)", re.I)
# The config and its private overlay, this hook, the code it runs, and the agent's state folder
# (tickets, run records, the audit log).
# Also Claude Code's own settings and the files that say which hooks and servers run: they decide whether this hook runs.
PROTECTED_PATHS = re.compile(
    r"agent-config(\.[\w\-]+)*\.json|live_gate\.py|hooks\.json"
    r"|nearsite_core[/\\][\w\-]+\.py"
    r"|\.nearsite-agent\b|\brun-specs\b"
    r"|\.claude[/\\]settings(\.[\w\-]+)*\.json|\.claude-plugin[/\\]plugin\.json|(^|[/\\\s'\"])\.mcp\.json", re.I)
# The same names in a command line, where a path can be put together from parts: the bare names are enough.
PROTECTED_NAMES = re.compile(r"agent-config|live_gate|hooks\.json|nearsite_core[/\\]|\.nearsite-agent\b|\brun-specs\b"
                             r"|\.claude[/\\]settings|\.claude-plugin|(?<![\w\-])\.mcp\.json", re.I)
# In a script file, the names nothing else has count anywhere in the file; the common ones (a build script may
# well mention agent-config.json) count only next to the line that writes.
STRONG_NAMES = re.compile(r"live_gate|nearsite_core[/\\]|\.nearsite-agent\b|\brun-specs\b", re.I)
SETTINGS_FILE = re.compile(r"settings(\.[\w\-]+)*\.json", re.I)
# Files of words, not code: they may mention the library. They are read like any script when a command runs them.
PROSE_EXT = (".md", ".markdown", ".mdx", ".txt", ".rst", ".adoc")
GLOB_CHARS = re.compile(r"[*?\[]")
# The plugin's code folders. A file in them is the plugin's own: the agent may not write there, and
# a script there is not read for library use when a command runs it.
CODE_DIRS = ("hooks", "lib", "config", "scripts", "tests")
OWN_SCRIPT_DIRS = ("hooks", "lib", "scripts", "tests")
WRITE_SHELL = re.compile(
    r"(>|\btee\b|\bsed\s+-i|\bmv\b|\bcp\b|\brm\b|\bchmod\b|\btruncate\b|open\([^)]*['\"][wa]|write_text|json\.dump|\bperl\s+-p?i"
    r"|\btouch\b|\bln\b|\bdd\b|\bunlink\b|\brsync\b|shutil\.|os\.(remove|unlink|rename|replace)|\.unlink\(|-delete\b"
    r"|(^|[;&|]\s*|\bsudo\s+)install\s|\bpatch\b|write_bytes|\.write\(|writeFile|appendFile"
    r"|\bgit\s+(checkout|restore|apply|stash|reset|revert|merge|rebase|pull|cherry-pick|am|clean|switch|rm|mv)\b)", re.I)
# Where the agent's own tools find their config, state folder and audit log is a person's choice, made when
# starting Claude Code. A command that sets one of these would run the checker under a config of the agent's making.
# NEARSITE_TEST_ALLOW_HTTP lets approvals be read over plain http from this machine: for tests only, never set by a command.
ENV_REDIRECT = re.compile(r"(NEARSITE_AGENT_(CONFIG(_LOCAL)?|STATE|AUDIT)|CLAUDE_PLUGIN_ROOT|NEARSITE_TEST_ALLOW_HTTP)['\"\]\s]*=(?!=)", re.I)
# The same for where approvals are read from, when the command also runs the plugin's own tools.
APPROVALS_REDIRECT = re.compile(r"SUPABASE_(URL|READ_KEY)['\"\]\s]*=(?!=)", re.I)
PLUGIN_TOOLS = re.compile(r"\bns\.py\b|nearsite_core|nearsite-agent|CLAUDE_PLUGIN_ROOT|harness\.py|preflight\.py", re.I)
ENV_REASON = "the agent's config, state folder and audit log are where a person put them; the agent may not point its tools elsewhere"
# Tickets and run records are written only by scripts/ns.py, which runs the checker first.
ISSUE_CALL = re.compile(r"\b(issue(_run)?|consume(_run)?|_spend|_sig)\s*\(", re.I)
ISSUE_MODULE = re.compile(r"\b(tickets|browser_submit)\b", re.I)
ISSUE_REASON = "tickets and run records are issued only by scripts/ns.py, which runs the checker first"
# ---- guardrail: the plugin's own library is used only by the plugin's own scripts.
INTERPRETER = re.compile(r"(^|[\s;&|(`/])(python[\d.]*|pypy3?|ipython3?|node|nodejs|deno|bun|ruby|perl|php)(\s|$)", re.I)
RUNNER = re.compile(
    r"(^|[\s;&|(`/])(python[\d.]*|pypy3?|ipython3?|node|nodejs|deno|bun|tsx|ts-node|bash|sh|zsh|dash|ksh|ruby|perl|php"
    r"|source|xargs|pytest|uv|uvx|pipx|npx|make|env|nohup|exec|eval|time|timeout|\.)(\s|$)", re.I)
_LIB_SURE = r"(nearsite_core|browser_submit|live_gate)"      # names nothing else has
_LIB_ANY = r"(nearsite_core|browser_submit|live_gate|tickets)"  # "tickets" counts only next to the plugin
LIB_IMPORT = re.compile(
    rf"\bfrom\s+[\w.]*\b{_LIB_SURE}\b[\w.]*\s+import\b"
    rf"|\bfrom\s+[\w.]+\s+import\s+[^\n;]*\b{_LIB_SURE}\b"
    rf"|\bimport\s+(?:[\w.]+(?:\s+as\s+\w+)?\s*,\s*)*[\w.]*\b{_LIB_SURE}\b", re.I)
LIB_IMPORT_NEAR_PLUGIN = re.compile(
    rf"\bfrom\s+[\w.]*\b{_LIB_ANY}\b[\w.]*\s+import\b"
    rf"|\bfrom\s+[\w.]+\s+import\s+[^\n;]*\b{_LIB_ANY}\b"
    rf"|\bimport\s+(?:[\w.]+(?:\s+as\s+\w+)?\s*,\s*)*[\w.]*\b{_LIB_ANY}\b", re.I)
PLUGIN_HINT = re.compile(r"nearsite|CLAUDE_PLUGIN_ROOT|run-specs|browser_submit|live_gate|issue_run|consume_run", re.I)
DYNAMIC_IMPORT = re.compile(r"__import__|importlib|import_module|runpy|SourceFileLoader|spec_from_file_location|exec_module|\bgetattr\s*\(", re.I)
GETATTR_ISSUE = re.compile(r"getattr\s*\([^)]*['\"](issue|issue_run|consume|consume_run|_spend|_sig)['\"]", re.I)
LIB_CALL = re.compile(r"\b(issue_run|consume_run)\b|\b_spend\s*\(|\b_sig\s*\(", re.I)
EXEC_FILE = re.compile(
    r"\b(exec|eval)\s*\(\s*(open|compile\s*\(\s*open|pathlib|Path\b|__import__|base64|bytes\.fromhex|codecs|zlib|urllib|requests"
    r"|require\b|fs\.|readFile|atob|Buffer\b)", re.I)
LIB_REASON = ("the agent's own library is used only by the plugin's own scripts: tickets and run records are "
              "issued only by scripts/ns.py, which runs the checker first")
EXEC_REASON = "this runs code from a file or a string in a way the gate cannot read; run the plugin's own scripts instead"
SCRIPT_EXT = (".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".sh", ".bash", ".zsh", ".rb", ".pl", ".php")
MAX_SCRIPT_BYTES, MAX_SCRIPTS, MAX_TOKENS = 512_000, 30, 300
# File and process tools from other servers can reach the same protected files.
FILE_TOOL = re.compile(r"write|edit|move|copy|rename|delete|remove|mkdir|create_directory|process|shell|terminal|command|exec|patch|append|truncate|chmod|upload|save", re.I)
# Tools from other servers that run a command line: the shell rules apply to them too.
SHELL_TOOL = re.compile(r"process|shell|terminal|command|bash|sandbox|(^|[_\-.])exec([_\-.]|$)", re.I)
# The map's search switch: its table, and the function that sets it (a SELECT of that function is a write).
SWITCH_TABLE = re.compile(r"claim_search_switch", re.I)
SWITCH_SET = re.compile(r"map_search_switch_set", re.I)
SWITCH_REASON = "a person turns Search furnished homes on or off in the map, never the agent"
SQL_WRITE = re.compile(r"\b(insert|update|delete|upsert|merge|alter|drop|create|truncate|grant|revoke|comment\s+on|call|do)\b", re.I)
SUBMIT_TEXT = re.compile(r"\b(submit|send proposal|create proposal)\b", re.I)
ADD_PROP_TEXT = re.compile(r"\b(add property|save property|create property|publish property|list property)\b", re.I)
# The approval card goes out only as the Nova Havens Claims app (ns.py slack-post): Slack sends a button press to the
# app that posted the message, so a card posted through anyone's own Slack connection would lose William's press.
APPROVAL_CARD = re.compile(r"nearsite_approval:|claims ready to submit on nearsite", re.I)
CARD_REASON = ("the approval card is posted only by ns.py slack-post, as the Nova Havens Claims app: Slack sends a "
               "button press to the app that posted the card, so through this connection William's press would never "
               "reach the approval handler")
SLACK_POST_CMD = re.compile(r"slack-post\b", re.I)
SEND_TEXT = re.compile(r"\b(send|send message|reply|contact host|message host)\b", re.I)
SAVE_TEXT = re.compile(r"\b(save|publish|confirm|approve|accept|pay|book|delete|remove|cancel)\b", re.I)

HOSTS = [
    (re.compile(r"openphone\.com|quo\.com|api\.quo\.", re.I), "quo_texts"),
    (re.compile(r"slack\.com/api|hooks\.slack\.com", re.I), "slack_posts"),
    (re.compile(r"api\.monday\.com", re.I), "monday_writes"),
    (re.compile(r"supabase\.co", re.I), "supabase_writes"),
    (re.compile(r"n8n\.|/api/v1/workflows|/webhook/", re.I), "n8n_changes"),
    (re.compile(r"nearsite\.com", re.I), "nearsite_writes"),
    (re.compile(r"gmail\.googleapis\.com|smtp\.|sendgrid|resend\.com|mailgun", re.I), "email_send"),
]
NET_CLIENT = re.compile(r"\b(curl|wget|http|httpie|requests\.|httpx|urllib|fetch\(|aiohttp|nc\b)", re.I)
_VERBS = r"(POST|PUT|PATCH|DELETE)"
NET_WRITE = re.compile(
    rf"(-X\s*{_VERBS}|--request[\s=]+{_VERBS}|--data|-d\s|--json\b|--form|-F\s|(?-i:(?<!\S)-T\s)|--upload-file"
    rf"|--post-data|--post-file|--body-data|--body-file|--method[\s=]+{_VERBS}"
    rf"|\bhttps?\s+(--?[\w\-=]+\s+)*{_VERBS}\b"
    rf"|\.post\(|\.put\(|\.patch\(|\.delete\(|\.request\(\s*['\"]{_VERBS}|method\s*[=:]\s*['\"]?{_VERBS})", re.I)

# ---- automated browsers. Tool names differ by how a server is installed, so a browser tool is known by
# its last part or by its server's family, never by one exact server name.
BROWSER_SERVER = re.compile(r"browser|chrome|chromium|playwright|puppeteer|selenium|webdriver|tinyfish|stagehand|skyvern", re.I)
BROWSER_NAME = re.compile(r"browser|web[_\-]?automation|playwright|puppeteer|selenium|(^|[_\-.])cdp([_\-.]|$)", re.I)
# A hosted run: one written instruction, carried out by a remote browser (run_web_automation, run_web_automation_async).
RUN_NAME = re.compile(r"web[_\-]?automation", re.I)
# The only tools a run may be sent through: one call, one run. A monitor, a batch or a data set built on the same
# instruction would run it again and again behind one ticket, so those never carry a run.
SPEC_TOOL = re.compile(r"run_web[_\-]?automation(_async)?", re.I)
GOAL_KEYS = ("goal", "task", "instruction", "instructions", "prompt", "objective")
# A raw session: a browser handed over to be driven by code this hook cannot read step by step.
RAW_NAME = re.compile(r"session|daemon|(^|[_\-.])cdp([_\-.]|$)|exec|evaluate|(^|[_\-.])eval([_\-.]|$)|run[_\-]?code|script|javascript|computer", re.I)
# A page fetcher that can also act on the page (a scrape with click or type actions, or with a saved sign-in).
SCRAPE_TOOL = re.compile(r"scrape|crawl|interact|firecrawl", re.I)
ACTION_KEYS = {"actions", "action", "interact", "executejavascript", "script", "javascript"}
# Step-by-step browser tools that only look or move.
READ_STEP = re.compile(r"(^|[_\-.])(navigate|snapshot|screenshot|tabs?|wait|close|back|forward|reload|scroll|hover|resize|console|network|open|status|cancel|info|content|view|feedback|login)([_\-.]|$)", re.I)
ACTING_STEP = re.compile(r"click|press|drag|hold|handle_dialog|computer|form_input|javascript|exec|file_upload|evaluate|(^|[_\-.])eval([_\-.]|$)|run[_\-]?code|script", re.I)
CODE_STEP = re.compile(r"javascript|exec|computer|evaluate|(^|[_\-.])eval([_\-.]|$)|run[_\-]?code|script", re.I)
# Nearsite named anywhere, also split ("near site", "near" + "site"), but not inside another word ("linear site").
NEARSITE_WORD = re.compile(r"nearsite|(?<![a-z0-9])near[^a-z0-9]{0,8}site", re.I)
# The Nearsite address in a command line, also when it is glued together there ("near" + "site.com").
NEARSITE_HOST = re.compile(r"(nearsite|(?<![a-z0-9])near[^a-z0-9]{1,8}site)[^a-z0-9]{0,8}com(?![a-z0-9])", re.I)
# The plugin's own names hold the word too (nearsite-agent, nearsite_core, NEARSITE_AGENT_LIVE): not a target.
OWN_NAMES = re.compile(r"nearsite[-_](agent|core|submit|orchestrator|writes|claims?|claim_id|payloads?|add_property|approval|matches|plugin)\w*", re.I)
BROWSER_SHELL = re.compile(r"playwright|puppeteer|selenium|webdriver|chromedriver|chromium|\bchrome\b|google-chrome|remote-debugging|\bcdp\b|browser[-_]?use|tinyfish|browserbase|stagehand|skyvern|agent-browser|headless", re.I)
# The web address of a service that runs browsers for hire: a run started there from the shell is one this hook cannot read.
BROWSER_API = re.compile(r"://[^\s/'\"]*(tinyfish|browser-?use|browserbase|hyperbrowser|skyvern|stagehand|anchorbrowser|steel\.dev)", re.I)
# The command line or the code library of the service that holds the saved Nearsite sign-in: a run started there,
# whatever it says it opens, is one this hook cannot read.
HOSTED_RUN_SHELL = re.compile(
    r"(^|[\s;&|(`'\"])(npx\s+|bunx\s+|uvx\s+|pipx\s+run\s+)?@?tiny-?fish[\w/@.\-]*\s+(-\S+\s+)*(agent|run|browser|automation|batch|profile)\b"
    r"|\b(from|import)\s+tinyfish\b|\brequire\(\s*['\"]@?tiny-?fish|\bTinyFish\s*\(|\btinyfish[\w.]*\.(agent|run|browser|automation)", re.I)
# Input keys that ask for a saved sign-in, compared without case, "_" or "-" (profile_id, profileId, use-vault ...).
SIGN_IN_FLAGS = {"useprofile", "usevault"}
SIGN_IN_KEYS = {"profileid", "profile", "profilename", "credentialitemids", "credentials", "cookies", "storagestate", "vault"}

SPEC_ONLY = "only a run spec issued by ns.py browser-spec may open Nearsite in an automated browser"
RAW_REASON = f"a raw browser session to Nearsite is never allowed: {SPEC_ONLY}"
RAW_SIGN_IN_REASON = "the agent never opens a browser session with a saved sign-in: only a run spec issued by ns.py browser-spec may use one"
STEP_REASON = f"this browser action names Nearsite and is not a plain read: {SPEC_ONLY}, and only it may type or press there"
OTHER_RUN_REASON = f"this tool starts a browser task but is not the run tool a run spec is issued for (run_web_automation): {SPEC_ONLY}"
SHELL_WRITE_REASON = f"Nearsite takes no direct writes from the shell: {SPEC_ONLY}"
BROWSER_API_REASON = "an automated-browser run is started only through its tool, where this gate can read the call, never from the shell"
SELF_REASON = "the agent may not change its own live switches, gate hook or tickets"
GIT_REASON = ("this git command can change the files the gate runs on, and the gate cannot tell that it would not: "
              "a person runs it outside the agent")
GIT_PULL_REASON = ("git pull can change the files the gate runs on and the gate cannot see what it would bring: run git fetch, "
                   "then git merge of the fetched branch, which the gate can check; or a person runs it outside the agent")
# A browser on this machine, or the person's own: its clicks do not have to name a site to act on it.
LOCAL_BROWSER = re.compile(r"chrome|devtools|browser[-_]?use|playwright|puppeteer|selenium|webdriver", re.I)
LOCAL_ACT = re.compile(r"click|press|drag|hold|handle_dialog|computer|form|fill|type|select_option|upload|javascript|exec|evaluate"
                       r"|(^|[_\-.])eval([_\-.]|$)|run[_\-]?code|script|(^|[_\-.])key", re.I)
LOOK_ACTIONS = {"screenshot", "scroll", "scroll_to", "wait", "zoom", "hover", "mouse_move", "cursor_position"}
LOCAL_REASON = ("while Nearsite writes are switched on, the agent does not click, fill or run code in a local browser: "
                "Nearsite is reached only through a run spec issued by ns.py browser-spec")
NOT_OURS = ("this is not an instruction the gate can build itself: it is not the look this config gives, and no run "
            f"that saves or submits was issued for it; {SPEC_ONLY} or use a saved sign-in")


def _flat(obj) -> str:
    if isinstance(obj, dict):
        return " ".join(_flat(v) for v in obj.values())
    if isinstance(obj, list):
        return " ".join(_flat(v) for v in obj)
    return str(obj)


def _flat_all(obj) -> str:
    """Keys and values: a target can be named in either."""
    if isinstance(obj, dict):
        return " ".join(f"{k} {_flat_all(v)}" for k, v in obj.items())
    if isinstance(obj, (list, tuple)):
        return " ".join(_flat_all(v) for v in obj)
    return str(obj)


def _own_files() -> list[str]:
    """The files this hook trusts, wherever a person has put them: state folder, config, private overlay, audit log."""
    out = [str(AUDIT)]
    if T is not None:
        out.append(str(T.STATE_DIR))
    if CFG is not None:
        out.append(str(CFG.CONFIG_PATH))
        try:
            ov = CFG.overlay_path()
        except Exception:
            ov = None
        if ov is not None:
            out.append(str(ov))
    return [p for p in out if len(p) > 3]


def _protected(s: str) -> bool:
    return bool(PROTECTED_PATHS.search(s)) or any(p in s for p in _own_files())


def _plain(s: str) -> str:
    """Text with its disguises taken off: %-encoding (also done twice), look-alike letters, invisible marks."""
    for _ in range(2):
        s = unquote(s)
    s = unicodedata.normalize("NFKC", s)
    return "".join(ch for ch in s if unicodedata.category(ch) != "Cf")


def _unsplit(s: str) -> str:
    """Text with its glued strings put back together: 'near' + 'site', "agent-" "config", 'iss''ue'."""
    s = re.sub(r"""['"]\s*\+\s*['"]""", "", s)
    return re.sub(r"""(?<=[\w.\-/])(''|\"\"|'\s+'|\"\s+\")(?=[\w.\-/])""", "", s)


# ---------------------------------------------------------------- files: where they really are
def _real(p) -> str:
    try:
        return os.path.realpath(str(p))
    except (OSError, ValueError):
        return str(p)


def _under(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _expand_vars(text: str) -> str:
    for var in ("${CLAUDE_PLUGIN_ROOT}", "$CLAUDE_PLUGIN_ROOT"):
        text = text.replace(var, str(ROOT))
    for var in ("${HOME}", "$HOME"):
        text = text.replace(var, str(Path.home()))
    return text


def _expand(token: str) -> str:
    return os.path.expanduser(_expand_vars(token))


def _places(token: str, bases: list[str]) -> list[str]:
    """Where a path written in a command or a tool call could point: itself, or under each folder the command works in."""
    t = _expand(token.strip())
    if not t or "\x00" in t:
        return []
    return [_real(t)] if os.path.isabs(t) else [_real(os.path.join(b, t)) for b in bases]


def _in_dirs(token: str, bases: list[str], dirs: tuple) -> bool:
    folders = [_real(ROOT / d) for d in dirs]
    return any(_under(p, f) for p in _places(token, bases) for f in folders)


def _is_settings(token: str, bases: list[str]) -> bool:
    """Claude Code's settings, a plugin.json, a hooks.json or an .mcp.json, wherever the path really points."""
    for p in _places(token, bases):
        base, parent = os.path.basename(p), os.path.basename(os.path.dirname(p))
        if (base == ".mcp.json" or (parent == ".claude" and SETTINGS_FILE.fullmatch(base))
                or (parent == ".claude-plugin" and base == "plugin.json") or (parent == "hooks" and base == "hooks.json")):
            return True
    return False


def _guarded(code: bool = True) -> list[str]:
    """The folders and files the gate runs on: its state, its audit log, its config, and (with code) its code folders."""
    out = [_real(p) for p in _own_files()] + [_real(AUDIT.parent), _real(Path.home() / ".nearsite-agent")]
    if code:
        out += [_real(ROOT / d) for d in CODE_DIRS] + [_real(ROOT / ".claude-plugin")]
    return list(dict.fromkeys(out))


def _glob_hits(token: str, bases: list[str]) -> bool:
    """Could this wildcard path match one of the gate's files or folders, a folder above one, or something inside one?"""
    t = _expand(token.strip())
    if not t or not GLOB_CHARS.search(t):
        return False
    for b in ([""] if os.path.isabs(t) else [_real(b) for b in bases]):
        parts = os.path.normpath(os.path.join(b, t)).split(os.sep)
        for g in _guarded():
            mine = g.split(os.sep)
            for i, part in enumerate(parts):
                if part == "**" or i >= len(mine):
                    return True
                if not fnmatch.fnmatchcase(mine[i], part):
                    break
            else:
                return True
    return False


def _samples(folder: str, own: bool) -> list[str]:
    """Paths a find under `folder` could come upon: what is there now, and for the state folder what will be."""
    out = [folder]
    if own:
        out += [os.path.join(folder, n) for n in ("tickets", "tickets/x.json", "tickets/x.json.used", "tickets/run-specs",
                                                  "tickets/run-specs/x.json", "tickets/run-specs/x.json.used", "x.json",
                                                  "x.json.used", "run-specs", "audit.jsonl")]
    try:
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            out += [os.path.join(root, n) for n in dirs + files if not n.endswith((".pyc", ".pyo"))]
            if len(out) > 3000:
                break
    except OSError:
        pass
    return out


FIND_WORD = re.compile(r"(?<![\w./\-])find\s+([^;&|\n)`]*)")
_FIND_ACTS = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fls", "-fprint", "-fprint0", "-fprintf"}
_FIND_NAMES = {"-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename"}


def _find_match(kind: str, pat: str, path: str) -> bool:
    what = path if "path" in kind or "whole" in kind else os.path.basename(path)
    if kind.startswith("-i"):
        what, pat = what.lower(), pat.lower()
    return fnmatch.fnmatchcase(what, pat)


def _find_rule(cmd: str, bases: list[str]) -> bool:
    """A find that deletes, or feeds what it finds to another command, and could come upon the gate's files."""
    for m in FIND_WORD.finditer(cmd):
        try:
            words = shlex.split(m.group(1))
        except ValueError:
            words = [w.strip("'\"") for w in m.group(1).split()]
        acts = any(w in _FIND_ACTS for w in words) or bool(re.search(r"\bxargs\b|while\s+read|\$\(|`", cmd))
        if not acts:
            continue
        starts = []
        for w in words:
            if w in ("-H", "-L", "-P"):
                continue
            if w.startswith("-") or w in ("(", "!"):
                break
            starts.append(w)
        names = [(words[i], words[i + 1]) for i in range(len(words) - 1) if words[i] in _FIND_NAMES]
        undecided = any(w in ("-regex", "-iregex", "-newer", "-samefile", "-inum") for w in words)
        own = set(_guarded(code=False))
        for start in starts or ["."]:
            if GLOB_CHARS.search(start) and _glob_hits(start, bases):
                return True
            for place in _places(start, bases):
                for g in _guarded():
                    if _under(place, g):
                        return True
                    if not _under(g, place):
                        continue
                    if not names or undecided:
                        return True
                    for path in _samples(g, g in own) + [g[:i] for i in range(len(place) + 1, len(g)) if g[i] == os.sep]:
                        if all(_find_match(kind, pat, path) for kind, pat in names):
                            return True
    return False


# ---------------------------------------------------------------- guardrail: git in a repository that holds the plugin
# git where a command starts (also after sudo, env, xargs, a variable set for it, or sh -c '...'), not the word in a message.
GIT_WORD = re.compile(r"(?:^|[;&|\n(`]|\$\(|-c\s+['\"])\s*(?:(?:sudo|env|xargs|exec|nohup|time|command|\w+=\S*)\s+(?:-\S+\s+)*)*"
                      r"(?:[\w./\-]*/)?git\s+([^;&|\n)`]*)")
GIT_ENV = re.compile(r"\bGIT_(DIR|WORK_TREE|INDEX_FILE|OBJECT_DIRECTORY|CONFIG\w*)\s*=", re.I)
_GIT_READS = {"status", "diff", "log", "show", "add", "commit", "push", "fetch", "remote", "rev-parse", "ls-files", "ls-tree",
              "ls-remote", "blame", "annotate", "describe", "shortlog", "cat-file", "grep", "rev-list", "merge-base",
              "for-each-ref", "show-ref", "name-rev", "version", "help", "check-ignore", "check-attr", "diff-tree",
              "diff-index", "diff-files", "whatchanged", "branch", "tag", "reflog", "count-objects", "var", "show-branch",
              "cherry", "range-diff", "format-patch", "verify-commit", "verify-tag"}
_GIT_SAFE_CONFIG = re.compile(r"(user\.|color\.|advice\.|core\.quotepath|commit\.gpgsign|gc\.auto|init\.defaultbranch|pager\.)", re.I)
_GIT_CONFIG_READ = {"--get", "--get-all", "--get-regexp", "--list", "-l", "--show-origin", "--show-scope", "--name-only", "get", "list"}


def _git_top(folder: str) -> str | None:
    """The top of the git work tree a folder is in, found by looking for .git: no command is run."""
    d = _real(folder)
    for _ in range(64):
        if os.path.exists(os.path.join(d, ".git")):
            return d
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up
    return None


def _holds_gate(top: str) -> bool:
    return _under(_real(ROOT), _real(top))


def _gate_paths(top: str) -> list[str]:
    """The plugin's folders and the settings files, as git names them in this repository."""
    rel = os.path.relpath(_real(ROOT), _real(top)).replace(os.sep, "/")
    pre = "" if rel == "." else rel + "/"
    out = [pre + d for d in CODE_DIRS] + [pre + ".claude-plugin", pre + ".mcp.json", ".claude/settings.json", ".claude/settings.local.json"]
    return list(dict.fromkeys(out + [".mcp.json"]))


def _git(top: str, *args) -> tuple[int, str]:
    """Ask git a question that changes nothing. Any trouble is an answer of "cannot tell"."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    try:
        r = subprocess.run(["git", "-C", top, *args], capture_output=True, text=True, timeout=2.5, env=env, stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout
    except Exception:
        return 1, ""


def _ref_ok(ref: str) -> bool:
    return bool(ref) and not ref.startswith("-") and not re.search(r"[\s\x00]", ref)


def _git_is_commit(top: str, ref: str) -> bool:
    return _ref_ok(ref) and _git(top, "rev-parse", "--verify", "--quiet", ref + "^{commit}")[0] == 0


def _git_untouched(top: str, a: str, b: str, since_fork: bool = False) -> bool:
    """True only when git itself says that going from a to b changes nothing in the plugin's folders."""
    if not (_ref_ok(a) and _ref_ok(b)):
        return False
    span = [f"{a}...{b}"] if since_fork else [a, b]
    code, out = _git(top, "diff", "--name-only", "--no-ext-diff", "--no-textconv", *span, "--", *_gate_paths(top))
    return code == 0 and not out.strip()


def _git_clean(top: str) -> bool:
    code, out = _git(top, "status", "--porcelain", "--untracked-files=no", "--", *_gate_paths(top))
    return code == 0 and not out.strip()


def _pathspec(spec: str, dirs: list[str]) -> str | None:
    """Why a path given to git may not be changed: SELF_REASON when it is the gate's, GIT_REASON when it cannot be told. None: fine."""
    if spec.startswith(":") or GLOB_CHARS.search(spec):
        return SELF_REASON if _glob_hits(spec.lstrip(":/"), dirs) or spec.startswith(":") else None
    if _protected(spec) or _is_settings(spec, dirs):
        return SELF_REASON
    for place in _places(spec, dirs):
        if any(_under(place, g) or _under(g, place) for g in _guarded()):
            return SELF_REASON
    return None


def _git_rule(rest: str, cmd: str, bases: list[str]) -> str | None:
    """Why one git command may not run. None: it may. Only a repository that holds the plugin is judged here."""
    try:
        w = shlex.split(rest)
    except ValueError:
        w = [x.strip("'\"") for x in rest.split()]
    i, hops, odd, unsafe_c, undecided = 0, [], bool(GIT_ENV.search(cmd)), False, False
    while i < len(w) and w[i].startswith("-"):
        key = w[i].split("=", 1)[0]
        if key in ("--version", "--help", "-h", "-v"):
            return None
        if key == "-C":
            hops.append(w[i + 1] if i + 1 < len(w) else "")
            i += 2
        elif key == "-c":
            unsafe_c = unsafe_c or not _GIT_SAFE_CONFIG.match(w[i + 1] if i + 1 < len(w) else "")
            i += 2
        elif key in ("--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"):
            odd = True
            i += 1 if "=" in w[i] else 2
        else:
            i += 1
    sub, args = (w[i] if i < len(w) else ""), w[i + 1:]
    if any(re.search(r"[$`]", h) for h in hops):
        undecided = True
    dirs = []
    for b in bases:
        d = b
        for h in hops:
            h = _expand(h)
            d = h if os.path.isabs(h) else os.path.join(d, h)
        dirs.append(_real(d))
    tops = [t for t in (_git_top(d) for d in dirs) if t and _holds_gate(t)]
    if not tops and not odd and not undecided:
        return None  # not a repository that holds the plugin
    top = tops[0] if tops else None
    pos = ["@{-1}" if a == "-" else a for a in args if a == "-" or not a.startswith("-")]
    flags = {a.split("=", 1)[0] for a in args if a.startswith("-") and a != "-"}
    if any(f.startswith("--output") or f == "--pathspec-from-file" for f in flags):
        return GIT_REASON
    if sub in _GIT_READS and not unsafe_c:
        return None
    if sub == "config" and not unsafe_c:
        named = [a for a in args if not a.startswith("-") and a not in ("get", "list")]
        return None if (flags & _GIT_CONFIG_READ or (pos[:1] and pos[0] in ("get", "list")) or len(named) <= 1) and len(named) <= 1 else GIT_REASON
    if sub in ("stash", "worktree") and not unsafe_c:
        return None if pos[:1] in (["list"], ["show"]) and (sub == "stash" or pos[0] == "list") else GIT_REASON
    fed = bool(re.search(r"\bxargs\b", cmd))  # its arguments come from somewhere this hook cannot read
    if top is None or unsafe_c or odd or undecided or fed or not sub:
        return GIT_REASON

    def paths_reason(paths):
        for spec in paths:
            why = _pathspec(spec, dirs)
            if why:
                return why
        return None

    if sub in ("checkout", "switch"):
        if flags & {"-p", "--patch", "--orphan", "-B", "-C", "--force-create", "--recurse-submodules"}:
            return GIT_REASON
        new = [a for a in ("-b", "-c", "--create") if a in args]
        cut = args.index("--") if "--" in args else len(args)
        before = ["@{-1}" if a == "-" else a for a in args[:cut] if a == "-" or not a.startswith("-")]
        paths = [a for a in args[cut + 1:]]
        if new and before:
            before = before[1:]  # the new branch's name
        refs = []
        if before and sub == "switch":
            refs, before = before[:1], before[1:]
        elif before and (_git_is_commit(top, before[0]) and not (cut == len(args) and os.path.lexists(os.path.join(dirs[0], before[0])))):
            refs, before = before[:1], before[1:]
        paths = before + paths
        if paths:
            return paths_reason(paths)
        if not refs:
            return None  # a new branch from here, or nothing at all
        ok = _git_untouched(top, "HEAD", refs[0]) and (not flags & {"-f", "--force", "--discard-changes"} or _git_clean(top))
        return None if ok else GIT_REASON
    if sub in ("restore", "rm", "mv", "clean"):
        if flags & {"-p", "--patch"} or not pos:
            return GIT_REASON
        return paths_reason(pos)
    if sub == "merge":
        return None if pos and not flags & {"--abort", "--continue", "--quit"} and all(_git_untouched(top, "HEAD", r, True) for r in pos) else GIT_REASON
    if sub == "rebase":
        plain = len(pos) == 1 and not flags & {"--continue", "--abort", "--skip", "--quit", "-i", "--interactive", "--onto", "--root",
                                               "--exec", "-x", "--edit-todo", "--autostash"}
        return None if plain and _git_untouched(top, "HEAD", pos[0], True) else GIT_REASON
    if sub == "reset":
        if not flags & {"--hard", "--merge", "--keep", "-p", "--patch"}:
            return None  # the index only: no file changes
        ok = not flags & {"-p", "--patch"} and len(pos) <= 1 and _git_untouched(top, "HEAD", pos[0] if pos else "HEAD") and _git_clean(top)
        return None if ok else GIT_REASON
    if sub in ("cherry-pick", "revert"):
        ok = pos and not flags & {"--continue", "--abort", "--skip", "--quit"} and all(
            ".." not in r and _git_untouched(top, r + "^", r) for r in pos)
        return None if ok else GIT_REASON
    if sub == "pull":
        return GIT_PULL_REASON
    if sub in ("apply", "am"):
        if flags & {"-p", "--directory", "--unsafe-paths", "-R", "--reverse", "--continue", "--abort", "--skip"} or any(re.match(r"-p\d", a) for a in args):
            return GIT_REASON
        files = [f for a in pos for f in _places(a, dirs) if os.path.isfile(f)]
        if not files:
            return GIT_REASON  # a patch from somewhere the gate cannot read
        for f in files[:MAX_SCRIPTS]:
            text = _read_script(f)
            if text is None:
                return GIT_REASON
            if PROTECTED_NAMES.search(text) or _protected(text) or any(
                    re.search(r"(^|[\s/\"])" + re.escape(g) + r"(/|\s|\"|$)", text, re.M) for g in _gate_paths(top)):
                return SELF_REASON
        return None
    return GIT_REASON


def _bases(cmd: str, cwd) -> list[str]:
    """The folders a command works in: where it starts, and every folder it changes into."""
    start = str(cwd) if cwd else os.getcwd()
    out = [start]
    for m in re.finditer(r"(?:^|[;&|(\s])(?:cd|pushd)\s+(?:--\s+)?([^\s;&|)]+)", cmd):
        t = _expand(m.group(1).strip("'\""))
        out.append(t if os.path.isabs(t) else os.path.join(out[-1], t))
    return list(dict.fromkeys(out))[:8]


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"""[\s'"`;&|<>()=,\[\]{}]+""", text) if t not in ("", ".", "..") and len(t) <= 400][:MAX_TOKENS]


def _files_named(text: str, bases: list[str]) -> list[str]:
    """Every existing file a text names, by any path that resolves. Also `-m some.module`."""
    text = _expand_vars(text)
    names = _tokens(text)
    for m in re.finditer(r"(?:^|\s)-m\s+([\w.]+)", text):
        mod = m.group(1).replace(".", os.sep)
        names += [mod + ".py", os.path.join(mod, "__main__.py")]
    out = []
    for n in names:
        if n.startswith("-"):
            n = n.split("=", 1)[-1]
        for p in _places(n, bases):
            try:
                if os.path.isfile(p) and p not in out:
                    out.append(p)
            except (OSError, ValueError):
                continue
    return out


def _read_script(path: str) -> str | None:
    try:
        if os.path.getsize(path) > MAX_SCRIPT_BYTES:
            return None
        raw = Path(path).read_bytes()
    except OSError:
        return None
    return None if b"\x00" in raw else raw.decode("utf-8", "replace")


# ---------------------------------------------------------------- guardrail: the library and the files it trusts
def _lib_use(text: str, code: bool = True) -> str | None:
    """Why this text may not be written or run: it imports or calls the plugin's own library. None when it does not.

    A guardrail. It reads text, and text can be disguised; the gate's own re-check is what protects Nearsite.
    """
    t = _unsplit(_plain(text))
    near_plugin = bool(PLUGIN_HINT.search(t))
    if LIB_IMPORT.search(t) or (near_plugin and LIB_IMPORT_NEAR_PLUGIN.search(t)):
        return LIB_REASON
    if DYNAMIC_IMPORT.search(t) and (re.search(_LIB_SURE, t, re.I) or GETATTR_ISSUE.search(t)
                                     or (near_plugin and re.search(r"\btickets\b", t, re.I))):
        return LIB_REASON
    if LIB_CALL.search(t) and (near_plugin or re.search(r"\btickets\b", t, re.I)):
        return LIB_REASON
    if code and EXEC_FILE.search(t):
        return EXEC_REASON
    return None


def _script_targets_own(plain: str) -> bool:
    """Does a script write to the gate's own files, as far as its text shows?

    A name nothing else has (the state folder, the hook, the library folder) counts anywhere in a file that
    writes. A common name (agent-config.json, hooks.json, settings) counts only within two lines of the write,
    so a build script that merely mentions one is left alone.
    """
    if not WRITE_SHELL.search(plain):
        return False
    if STRONG_NAMES.search(plain) or any(p in plain for p in _own_files()):
        return True
    lines = plain.splitlines()
    return any(PROTECTED_NAMES.search(line) and any(WRITE_SHELL.search(x) for x in lines[max(0, i - 2):i + 3])
               for i, line in enumerate(lines))


def _script_like(path: str, text: str) -> bool:
    return path.lower().endswith(SCRIPT_EXT) or text.startswith("#!")


def _script_rule(cmd: str, bases: list[str]) -> dict | None:
    """When a command runs a script file, read the file and hold it to the same rules as the command itself."""
    if RUNNER.search(cmd):
        queue = [(p, 0) for p in _files_named(cmd, bases)]
    else:  # a file run by its own name: the first word of a part of the command
        firsts = [seg.split()[0] for seg in re.split(r"[;&|\n]+", cmd) if seg.split()]
        queue = [(p, 0) for f in firsts for p in _files_named(f, bases)]
    seen = set()
    while queue and len(seen) < MAX_SCRIPTS:
        path, depth = queue.pop(0)
        if path in seen or _in_dirs(path, bases, OWN_SCRIPT_DIRS):
            continue
        seen.add(path)
        text = _read_script(path)
        if text is None:
            continue
        why = _lib_use(text)
        if not why and _script_like(path, text) and _script_targets_own(_unsplit(_plain(text))):
            why = SELF_REASON
        if why:
            return {"kind": "block", "reason": f"{why} (found in {os.path.basename(path)}, which this command runs)"}
        if depth < 2:
            queue += [(p, depth + 1) for p in _files_named(text, [os.path.dirname(path)] + bases)]
    return None


_DEST_LAST = {"cp", "install", "ln", "rsync", "scp"}
_DEST_ALL = {"tee", "touch", "rm", "mv", "truncate", "chmod", "chown", "unlink", "mkdir", "rmdir", "patch", "shred"}
_GIT_CHANGES_FILES = {"checkout", "restore", "apply", "am", "stash", "reset", "revert", "rm", "mv", "clean"}
PATCH_COMMAND = re.compile(r"\bgit\b[^;&|\n]*?\s(apply|am)\b|(^|[\s;&|(])patch\s", re.I)


def _write_targets(cmd: str) -> list[str]:
    """The paths a command line writes to, as far as its words show: redirects, and what cp, mv, rm, sed -i, git checkout and the like name."""
    out = re.findall(r"(?:\d*>>?|&>>?)\s*([^\s;&|<>()]+)", cmd)
    for seg in re.split(r"[;&|\n]+", cmd):
        try:
            words = shlex.split(seg, posix=True)
        except ValueError:
            words = seg.split()
        while words and (words[0] in ("sudo", "env", "command", "nohup", "time") or re.fullmatch(r"\w+=\S*", words[0])):
            words = words[1:]
        if not words:
            continue
        name, rest = os.path.basename(words[0]), words[1:]
        args = [w for w in rest if not w.startswith("-")]
        if name in _DEST_LAST and args:
            out.append(args[-1])
        elif name in _DEST_ALL:
            out += args
        elif name == "dd":
            out += [w.split("=", 1)[1] for w in rest if w.startswith("of=")]
        elif name in ("sed", "perl") and any(re.match(r"-[a-hj-zA-Z]*i", w) or w.startswith("--in-place") for w in rest):
            out += args
        elif name == "git":
            sub = next((i for i, w in enumerate(rest) if w in _GIT_CHANGES_FILES), None)
            if sub is not None:
                out += [w for w in rest[sub + 1:] if not w.startswith("-")]
    return [t.strip("'\"") for t in out if t]


def _command_rule(cmd: str, cwd=None) -> dict | None:
    """The rules for a command line that are the same whichever tool runs it. None: no rule here stops it."""
    plain = _unsplit(_plain(cmd))
    bases = _bases(cmd, cwd)
    if (_protected(cmd) or PROTECTED_NAMES.search(plain)) and (WRITE_SHELL.search(cmd) or WRITE_SHELL.search(plain)):
        return {"kind": "block", "reason": SELF_REASON}
    targets = _write_targets(cmd)
    if any(_in_dirs(t, bases, CODE_DIRS) or _is_settings(t, bases) or _glob_hits(t, bases) for t in targets):
        return {"kind": "block", "reason": SELF_REASON}
    if WRITE_SHELL.search(plain) and INTERPRETER.search(cmd):  # a wildcard path inside a one-liner that writes or deletes
        if any(("/" in t or "~" in t) and _glob_hits(t, bases) for t in _tokens(plain) if GLOB_CHARS.search(t)):
            return {"kind": "block", "reason": SELF_REASON}
    if _find_rule(cmd, bases):
        return {"kind": "block", "reason": SELF_REASON}
    for m in GIT_WORD.finditer(cmd):
        here = _bases(cmd[:m.start()], cwd)[-1:]  # the folder the command is in when it reaches this git
        why = _git_rule(m.group(1), cmd, here)
        if why:
            return {"kind": "block", "reason": why}
    if PATCH_COMMAND.search(cmd):  # a patch names the files it changes inside itself
        for path in _files_named(cmd, bases)[:MAX_SCRIPTS]:
            text = _read_script(path)
            if text and (PROTECTED_NAMES.search(text) or _protected(text)):
                return {"kind": "block", "reason": SELF_REASON}
    if re.search(r"\bpython[\d.]*\b", cmd) and ISSUE_MODULE.search(cmd) and ISSUE_CALL.search(cmd):
        return {"kind": "block", "reason": ISSUE_REASON}
    if INTERPRETER.search(cmd):
        why = _lib_use(cmd)
        if why:
            return {"kind": "block", "reason": why}
    if re.search(r"NEARSITE_AGENT_LIVE\s*=", cmd) and not re.search(r"echo\s+\$?NEARSITE_AGENT_LIVE", cmd):
        return {"kind": "block", "reason": "the live environment switch is set by a person when starting Claude Code, not by the agent"}
    if ENV_REDIRECT.search(cmd) or (APPROVALS_REDIRECT.search(cmd) and PLUGIN_TOOLS.search(cmd)):
        return {"kind": "block", "reason": ENV_REASON}
    if SWITCH_SET.search(cmd) or (SWITCH_TABLE.search(cmd) and (NET_WRITE.search(cmd) or SQL_WRITE.search(cmd))):
        return {"kind": "block", "reason": SWITCH_REASON}
    return _shell_browser_rule(cmd) or _script_rule(cmd, bases)


def _names_nearsite(inp) -> bool:
    """Is Nearsite the target? Its name anywhere in the input counts, however it is spelled out."""
    return bool(NEARSITE_WORD.search(_plain(_flat_all(inp))))


def _uses_sign_in(inp) -> bool:
    """Does the call ask for a saved sign-in (a browser profile, vault passwords, cookies), at any depth?

    The shape of the answer a run should give back (its schema) is not looked into: a field named
    "profile" there is a thing to read from a page, not a sign-in.
    """
    if isinstance(inp, dict):
        for k, v in inp.items():
            key = re.sub(r"[_\-\s]", "", str(k)).lower()
            if key in SIGN_IN_FLAGS and v not in (None, False, "", 0, [], {}):
                return True
            if key in SIGN_IN_KEYS and v not in (None, False, "", [], {}):
                return True
            if "schema" not in key and _uses_sign_in(v):
                return True
    elif isinstance(inp, (list, tuple)):
        return any(_uses_sign_in(v) for v in inp)
    return False


def _acts_on_page(inp) -> bool:
    """Does a page fetch also carry things to do on the page (click, type, run code), at any depth?"""
    if isinstance(inp, dict):
        for k, v in inp.items():
            key = re.sub(r"[_\-\s]", "", str(k)).lower()
            if key in ACTION_KEYS and v not in (None, False, "", [], {}):
                return True
            if "schema" not in key and _acts_on_page(v):
                return True
    elif isinstance(inp, (list, tuple)):
        return any(_acts_on_page(v) for v in inp)
    return False


def _shell_browser_rule(cmd: str) -> dict | None:
    """A command line that would reach Nearsite, or start a browser run, behind this hook's back."""
    plain = _unsplit(_plain(cmd))
    names_nearsite = NEARSITE_HOST.search(plain) or NEARSITE_WORD.search(OWN_NAMES.sub(" ", plain))
    if names_nearsite and BROWSER_SHELL.search(plain):
        return {"kind": "block", "reason": RAW_REASON}
    if NEARSITE_HOST.search(plain) and NET_WRITE.search(plain):
        return {"kind": "block", "reason": SHELL_WRITE_REASON}
    if HOSTED_RUN_SHELL.search(plain) or (BROWSER_API.search(plain) and NET_CLIENT.search(plain) and NET_WRITE.search(plain)):
        return {"kind": "block", "reason": BROWSER_API_REASON}
    return None


def _browser_kind(server: str, last: str, inp: dict) -> str | None:
    """run: a hosted run from one instruction; raw: a session driven by code; step: one visible action; None: not a browser."""
    if RUN_NAME.search(last):
        return "run"
    if not (BROWSER_SERVER.search(server) or BROWSER_NAME.search(last)):
        return None
    if RAW_NAME.search(last) and not READ_VERBS.search(last):
        return "raw"
    if any(isinstance(inp.get(k), str) and inp.get(k).strip() for k in GOAL_KEYS):
        return "run"
    return "step"


def _browser_rule(kind: str, last: str, inp: dict) -> dict | None:
    """The Nearsite rules for an automated-browser call. None means: no Nearsite rule applies, judge it as before."""
    near, sign_in = _names_nearsite(inp), _uses_sign_in(inp)
    if kind == "run":
        if near or sign_in:
            if not SPEC_TOOL.fullmatch(last):
                return {"kind": "block", "reason": OTHER_RUN_REASON}
            return {"kind": "run", "switch": "nearsite_writes",
                    "reason": "automated-browser run on Nearsite" if near else "automated-browser run with a saved sign-in"}
        return None
    if kind == "raw":
        if near:
            return {"kind": "block", "reason": RAW_REASON}
        if sign_in:
            return {"kind": "block", "reason": RAW_SIGN_IN_REASON}
        return None
    if near and not (READ_VERBS.search(last) or READ_STEP.search(last)):
        return {"kind": "block", "reason": STEP_REASON}
    return None


def _edit_text(inp: dict) -> str:
    """What a file tool would put into the file."""
    return _flat([inp.get(k) for k in ("content", "new_string", "new_source", "edits", "text", "data") if inp.get(k) is not None])


def classify(tool: str, inp: dict, cwd=None) -> dict:
    """Returns {kind: allow|gate|block|run, switch?, ticket?, reason}."""
    t = tool or ""
    low = t.lower()
    text = _flat(inp)

    # 1. Self-protection: config, hook, the plugin's code, tickets, run records.
    if t in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = str(inp.get("file_path") or inp.get("notebook_path") or "")
        bases = [str(cwd) if cwd else os.getcwd()]
        if _protected(path) or _in_dirs(path, bases, CODE_DIRS) or _is_settings(path, bases):
            return {"kind": "block", "reason": SELF_REASON}
        body = _edit_text(inp)
        # A file of words may mention the library. If a command ever runs it, the gate reads it then.
        why = None if path.lower().endswith(PROSE_EXT) else _lib_use(body, code=False)
        if not why and path.lower().endswith(SCRIPT_EXT) and _script_targets_own(_unsplit(_plain(body))):
            why = SELF_REASON
        if why:
            return {"kind": "block", "reason": why}
        return {"kind": "allow", "reason": "local file edit"}
    if t == "Bash":
        cmd = str(inp.get("command") or "")
        rule = _command_rule(cmd, cwd)
        if rule:
            return rule
        if SLACK_POST_CMD.search(cmd):
            return {"kind": "gate", "switch": "slack_posts", "reason": "approval card posted by ns.py slack-post"}
        if NET_CLIENT.search(cmd):
            for rx, sw in HOSTS:
                if rx.search(cmd) and (NET_WRITE.search(cmd) or sw in ("slack_posts", "quo_texts", "email_send")):
                    return {"kind": "gate", "switch": sw, "reason": f"network write to a protected service ({sw})"}
        return {"kind": "allow", "reason": "shell command with no protected write"}

    if not low.startswith("mcp__"):
        # A browser tool that is not an MCP tool (should one ever be routed here) is held to the same Nearsite rules.
        kind = _browser_kind("", low, inp) if isinstance(inp, dict) else None
        rule = _browser_rule(kind, low, inp) if kind else None
        return rule or {"kind": "allow", "reason": "not an outward tool"}
    _, server, name = (low.split("__", 2) + ["", ""])[:3]
    last = low.rsplit("__", 1)[-1]

    # 1b. Self-protection again: a file or process tool from another server aimed at the same files.
    if FILE_TOOL.search(last) and not READ_VERBS.search(last):
        bases = [str(cwd) if cwd else os.getcwd()]
        paths = [str(inp.get(k)) for k in ("path", "file_path", "destination", "target", "dest") if isinstance(inp.get(k), str)]
        if _protected(text) or any(_in_dirs(p, bases, CODE_DIRS) or _is_settings(p, bases) for p in paths):
            return {"kind": "block", "reason": SELF_REASON}
        prose = bool(paths) and all(p.lower().endswith(PROSE_EXT) for p in paths) and not SHELL_TOOL.search(last)
        why = None if prose else _lib_use(text, code=False)
        if why:
            return {"kind": "block", "reason": why}

    # 1c. Automated browsers and Nearsite: the tool call itself is the lock.
    browser = _browser_kind(server, last, inp)
    if browser:
        rule = _browser_rule(browser, last, inp)
        if rule:
            return rule
    elif SHELL_TOOL.search(last) and not READ_VERBS.search(last):
        rule = _command_rule(text, cwd)  # a command line run through another server's tool
        if rule:
            return rule
    elif ((SCRAPE_TOOL.search(server) or SCRAPE_TOOL.search(last)) and _names_nearsite(inp)
          and (_acts_on_page(inp) or _uses_sign_in(inp) or "interact" in last)):
        return {"kind": "block", "reason": RAW_REASON}  # a page fetch that clicks or signs in is a browser

    # 2. Quo / OpenPhone
    if "quo" in server or "openphone" in server:
        if re.search(r"start[-_]agent[-_]call|make[-_]call|call", name) and not READ_VERBS.search(name):
            return {"kind": "gate", "switch": "quo_calls", "reason": "Quo / Sona call"}
        if READ_VERBS.search(name) and not re.search(r"send|start|create|update|delete|cancel", name):
            return {"kind": "allow", "reason": "Quo read"}
        return {"kind": "gate", "switch": "quo_texts", "reason": "Quo text or Sona conversation"}

    # 3. Slack
    if "slack" in server:
        if re.search(r"send|schedule|post|update|reply|create|add_reaction|invite", name) and APPROVAL_CARD.search(_flat(inp)):
            return {"kind": "block", "reason": CARD_REASON}
        if re.search(r"send|schedule|post|update|reply|create|add_reaction|invite", name):
            return {"kind": "gate", "switch": "slack_posts", "reason": "Slack post"}
        return {"kind": "allow", "reason": "Slack read"}

    # 4. Email (Gmail, Resend, Outlook)
    if any(s in server for s in ("gmail", "resend", "outlook", "mail")):
        if re.search(r"(^|_|-)(send|reply|forward)", name):
            return {"kind": "gate", "switch": "email_send", "ticket": "email_send", "reason": "email send"}
        if re.search(r"draft|label|trash|spam|delete|update|create", name):
            return {"kind": "gate", "switch": "email_send", "reason": "mailbox change"}
        return {"kind": "allow", "reason": "mail read"}

    # 5. Monday
    if "monday" in server:
        if READ_VERBS.search(name) or name in ("all_api_read", "board_insights", "workspace_info"):
            return {"kind": "allow", "reason": "Monday read"}
        if name == "all_monday_api" and re.match(r"\s*(query\b|\{)", str(inp.get("query") or "")) and "mutation" not in text.lower():
            return {"kind": "allow", "reason": "Monday GraphQL query"}
        return {"kind": "gate", "switch": "monday_writes", "reason": "Monday write"}

    # 6. Supabase
    if "supabase" in server:
        if name in ("execute_sql",):
            sql = str(inp.get("query") or "")
            body = re.sub(r"--.*?$|/\*.*?\*/", " ", sql, flags=re.S | re.M)
            if re.search(r"submission_approvals|agent_approvals", body, re.I) and SQL_WRITE.search(body):
                return {"kind": "block", "reason": "approvals are written only by the Slack button handler"}
            if SWITCH_SET.search(body) or (SWITCH_TABLE.search(body) and SQL_WRITE.search(body)):
                return {"kind": "block", "reason": SWITCH_REASON}
            if SQL_WRITE.search(body):
                return {"kind": "gate", "switch": "supabase_writes", "reason": "Supabase write SQL"}
            return {"kind": "allow", "reason": "Supabase read SQL"}
        if READ_VERBS.search(name) or name in ("search_docs", "generate_typescript_types"):
            return {"kind": "allow", "reason": "Supabase read"}
        return {"kind": "gate", "switch": "supabase_writes", "reason": "Supabase change"}

    # 7. n8n
    if "n8n" in server:
        if READ_VERBS.search(name) and not re.search(r"publish|update|create|archive|execute|test|delete|install|mutate", name):
            return {"kind": "allow", "reason": "n8n read"}
        return {"kind": "gate", "switch": "n8n_changes", "reason": "n8n change"}

    # 8. Browsers (cloud browser, Claude in Chrome, browser-use, a hosted run): one visible action at a time,
    #    judged by its text. A call that names Nearsite was already handled in 1c.
    if browser:
        if inp.get("submit") is True:
            return {"kind": "gate", "switch": "nearsite_writes", "reason": "typing with submit presses Enter"}
        if ACTING_STEP.search(name):
            if re.search(r"press_key", name) and re.search(r"\benter\b", text, re.I):
                return {"kind": "gate", "switch": "nearsite_writes", "reason": "Enter key can submit a form"}
            if SUBMIT_TEXT.search(text):
                return {"kind": "gate", "switch": "nearsite_writes", "ticket": "nearsite_submit", "reason": "Nearsite proposal submit"}
            if ADD_PROP_TEXT.search(text):
                return {"kind": "gate", "switch": "nearsite_writes", "ticket": "nearsite_add_property", "reason": "Nearsite add property"}
            if SEND_TEXT.search(text) and not re.search(r"nearsite", text, re.I):
                return {"kind": "block", "reason": "a person presses Send in a listing site's messenger, never the agent"}
            if SAVE_TEXT.search(text) or CODE_STEP.search(name):
                return {"kind": "gate", "switch": "nearsite_writes", "reason": "browser action that may save or send"}
        return {"kind": "allow", "reason": "browser read or navigation"}

    # 9. Anything else that writes to an outside service
    if READ_VERBS.search(name):
        return {"kind": "allow", "reason": "read"}
    return {"kind": "allow", "reason": "tool outside the agent's protected services"}


def _locks_closed(sw: str, cfg: dict, env) -> list[str]:
    live = cfg.get("live", {})
    why = []
    if not live.get("master"):
        why.append("live.master is off")
    if not live.get(sw):
        why.append(f"live.{sw} is off")
    if env.get("NEARSITE_AGENT_LIVE") != "1":
        why.append("NEARSITE_AGENT_LIVE is not 1")
    return why


def _local_browser_act(tool: str, inp: dict) -> bool:
    """A click, a form fill or code run in a browser on this machine (or the person's own), as far as the tool's name shows."""
    low = (tool or "").lower()
    if not low.startswith("mcp__") or not isinstance(inp, dict):
        return False
    server, last = (low.split("__", 2) + ["", ""])[1], low.rsplit("__", 1)[-1]
    if not LOCAL_BROWSER.search(server) or READ_VERBS.search(last) or READ_STEP.search(last):
        return False
    if not LOCAL_ACT.search(last):
        return False
    if "computer" in last and str(inp.get("action") or "").lower() in LOOK_ACTIONS:
        return False
    return True


def _spent_at(digest: str) -> float | None:
    """When this run last went through, by this hook's own audit log. None: it never did, as far as the log shows."""
    last = None
    try:
        with AUDIT.open() as f:
            for line in f:
                if digest not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if (isinstance(r, dict) and r.get("digest") == digest and r.get("decision") == "allow" and r.get("record_used")
                        and isinstance(r.get("t"), (int, float))):
                    last = max(last or 0.0, float(r["t"]))
    except OSError:
        return None
    return last


def _decide_run(c: dict, inp: dict, env, cfg, state_dir) -> dict:
    """An automated-browser run aimed at Nearsite, or using a saved sign-in. The gate proves it itself, or it does not run."""
    digest = BS.call_digest(inp)
    out = {**c, "digest": digest}

    def deny(why: str) -> dict:
        return {"decision": "deny", **out, "reason": f"{c['reason']}: blocked because {why}"}

    cfg = cfg or CFG.load()
    problem = BS.call_problem(inp, cfg)

    # A look: built again here, from this hook's own config. No file is asked, so none can be forged.
    if digest and any(s["digest"] == digest for s in BS.look_candidates(cfg, inp)):
        out["phase"] = "look"
        if problem:
            return deny(problem)
        return {"decision": "allow", **out, "switch": None, "reason": "look run on Nearsite, built again by the gate from its own config: reads only"}

    # A run that saves or submits. Its record says what it was issued for; the gate believes none of it.
    status, rec = T.find_run(digest, state_dir) if digest else ("none", None)
    if status == "none":
        return deny(NOT_OURS)
    if status == "bad":
        return deny("the record for this instruction was changed by hand or is damaged")
    phase, action = rec["phase"], rec["action"]
    out.update(phase=phase, record=T.run_path(digest, state_dir).name, ticket=action)
    if problem:
        return deny(problem)
    if not BS.is_nearsite_url(inp.get("url")):
        return deny("a run spec may only open an https address on nearsite.com")
    if status == "used":
        return deny("this run spec was already used once; a person must check Nearsite before it can run again")
    if status == "expired":
        return deny("the record for this instruction has expired; issue the spec again")
    if not CFG.is_live("nearsite_writes", cfg, env):
        return deny(", ".join(_locks_closed("nearsite_writes", cfg, env)))

    # The proof, made now and here: the same instruction, the same checker, the approval as the table has it.
    inputs = rec.get("inputs")
    try:
        spec = BS.rebuild(phase, inputs, cfg)
    except BS.SpecError as e:
        return deny(f"the gate could not build this run again from what it was issued for: {'; '.join(e.problems)}")
    if spec["digest"] != digest:
        return deny("the gate built this run again from the claim and home it was issued for, and this call is not that instruction")
    out["batch"] = inputs.get("batch_id") if isinstance(inputs.get("batch_id"), str) else None
    ticket = T.find_valid(action, state_dir, claim_id=spec["claim_id"], home_id=spec["home_id"], config_mark=CFG.fingerprint(cfg))
    if not ticket:
        return deny(f"there is no valid gate ticket for {action} on this claim and home (checker pass + approvals)")
    spent = _spent_at(digest)  # single use, kept where a deleted marker does not undo it
    blockers = BS.recheck(inputs, cfg, env, after=spent)
    if blockers and spent is not None and not BS.recheck(inputs, cfg, env, seconds=2.0):
        return deny("this run already went through once (the audit log shows it), and the approval it used is spent: "
                    "a person checks Nearsite, and it needs a new approval before it can run again")
    if blockers:
        return deny("the gate checked this run again and it may not go: " + " ".join(blockers))
    if not T.consume_run(digest, state_dir):
        return deny("this run spec was just used by another call")
    if not T.consume(ticket):
        return deny("its ticket was just used by another call")
    return {"decision": "allow", **out, "ticket_used": ticket.name, "record_used": out["record"], "writes": True,
            "reason": f"{phase} run on Nearsite: built again and checked again by the gate, approval read from the table, ticket and record spent"}


def decide(tool: str, inp: dict, env=None, cfg=None, state_dir=None, cwd=None) -> dict:
    env = os.environ if env is None else env
    c = classify(tool, inp, cwd)
    if c["kind"] == "block":
        return {"decision": "deny", **c}
    if c["kind"] in ("allow", "gate") and _local_browser_act(tool, inp):
        cfg = cfg or CFG.load()
        if cfg.get("live", {}).get("nearsite_writes"):
            return {"decision": "deny", **c, "kind": "block", "switch": "nearsite_writes", "reason": LOCAL_REASON}
    if c["kind"] == "allow":
        return {"decision": "allow", **c}
    if c["kind"] == "run":
        try:
            return _decide_run(c, inp, env, cfg, state_dir)
        except Exception as e:  # fail closed: a run the gate cannot judge does not run
            return {"decision": "deny", **c, "reason": f"{c['reason']}: blocked because the gate could not judge it ({type(e).__name__})"}
    cfg = cfg or CFG.load()
    sw = c["switch"]
    if not CFG.is_live(sw, cfg, env):
        return {"decision": "deny", **c, "reason": f"{c['reason']}: blocked because {', '.join(_locks_closed(sw, cfg, env))}"}
    if c.get("ticket"):
        p = T.find_valid(c["ticket"], state_dir, config_mark=CFG.fingerprint(cfg))
        if not p:
            return {"decision": "deny", **c, "reason": f"{c['reason']}: no valid gate ticket (checker pass + approvals)"}
        if not T.consume(p):
            return {"decision": "deny", **c, "reason": f"{c['reason']}: its gate ticket was just used by another call"}
        return {"decision": "allow", **c, "ticket_used": p.name}
    return {"decision": "allow", **c}


def _audit(rec: dict) -> bool:
    try:
        AUDIT.parent.mkdir(parents=True, exist_ok=True)
        with AUDIT.open("a") as f:
            f.write(json.dumps(rec) + "\n")
        return True
    except Exception:
        return False


AUDIT_KEYS = ("decision", "switch", "ticket", "reason", "ticket_used", "phase", "digest", "record", "record_used", "batch")


def main() -> int:
    tool = ""
    try:
        if _IMPORT_ERROR is not None:
            raise _IMPORT_ERROR
        data = json.load(sys.stdin)
        tool, inp = str(data.get("tool_name") or ""), data.get("tool_input") or {}
        if not isinstance(inp, dict):
            raise TypeError("tool input is not an object")
        cwd = data.get("cwd")
        d = decide(tool, inp, cwd=cwd if isinstance(cwd, str) and cwd else None)
    except Exception as e:  # fail closed
        d = {"decision": "deny", "reason": f"live gate error, failing closed: {e}"}
    logged = _audit({"t": time.time(), "tool": tool, **{k: d.get(k) for k in AUDIT_KEYS}})
    if d["decision"] == "allow" and d.get("writes") and not logged:
        d = {"decision": "deny", "reason": "the audit log could not be written, so a Nearsite write may not run"}
    if d["decision"] == "deny":
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                  "permissionDecisionReason": f"Nearsite live gate: {d['reason']}"}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
