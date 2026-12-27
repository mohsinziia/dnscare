# DNSCARE — DNS Configuration and Resolution Assistant

DNSCare compares DNS records from Google, Cloudflare, Quad9 and OpenDNS. It explains resolution failures, suggests fixes and tracks changes over time. The domain check runs 15 diagnostic rules. The authoritative server analyzer adds six more.

## Live website

[Open DNSCare](https://dnscare.vercel.app) · [Deployment history](https://github.com/mohsinziia/dnscare/actions/workflows/deploy.yml)

Every push to `main`, including a merged pull request, runs the tests and deploys the passing build to Vercel. Pull requests run tests only. The deployment job uses GitHub OIDC for short-lived access to the DNSCare project. The team, project and policy identifiers in the workflow are public configuration. No personal access token is needed.

On the website, keep the Monitor page open for checks. The browser stores up to eight watches and 50 summaries per domain. Clearing site data removes that history. The local version below uses SQLite and runs the scheduler while the server is running.

## Computer Networks project 3

Start the app, enter **example.com**, then open **Records** to compare the four resolvers. Use **Trace** to see how a resolver follows referrals and **Servers** to check authoritative replies. Try **missing.invalid** for a failure explanation. Watch example.com and open its history to see the saved baseline. The scheduler runs while the application is open.

- [Download the 50-second captioned walkthrough](docs/DNSCare-demo.mp4?raw=true)
- [Read the test plan, results and screenshot gallery](docs/TEST-PLAN.md)
- Run `python lab.py` after installation for an offline DNS demonstration using real UDP messages on loopback.

![DNSCare home page](docs/01-search.png)

## Architecture

![DNSCare architecture](docs/architecture.svg)


## Run locally

```bash
python -m venv venv
# Windows PowerShell
.\venv\Scripts\Activate.ps1
# On Linux or macOS use source venv/bin/activate instead
python -m pip install -r requirements.txt
python app.py                  # open http://127.0.0.1:5000
```

Stop the server with Ctrl+C before running `python -m pytest -q` in the same terminal.

If every query times out, your network probably blocks outbound port 53 to public
resolvers (campus Wi-Fi, firewalls). Try a phone hotspot.

## DNS lookup and network traceroute

**Trace a DNS lookup** follows DNS referrals from the root through the TLD to the authoritative server. It runs on the website without a local installation.

**Trace from this device** on the report globe measures IPv4 router hops from your computer. Start this version with `python app.py` on port 5000. Windows uses the built-in `tracert.exe`. macOS and Linux use `traceroute` (install it first if missing). Open the report on https://dnscare.vercel.app, allow local network access and pop-ups if prompted, then confirm **Trace and share** in the local report. You can also open http://127.0.0.1:5000 directly and choose **Run traceroute** without sharing results with the hosted tab.

If the browser cannot check whether DNSCare is running, start the app and choose **Open local report**. This opens the confirmation window directly. You can also use **Import traceroute** without running the local app.

The local app resolves the domain independently, so a CDN may return a different destination. Review the address before sharing. DNSCare sends public addresses to IPWHOIS for approximate locations. The shared result includes public addresses, timings and approximate locations. Private router addresses are omitted.

**Import traceroute** works without a local server. Copy the command for your OS, run it in a terminal and paste the output from hop 1 into the form. The pasted text goes to DNSCare for parsing. Asterisks mean a router did not respond. The globe labels an unconfirmed destination separately. Live diagnostics stop after 30 hops or 40 seconds, then location lookup may take additional time.

## Pages

| Route | Purpose |
|---|---|
| `/` | Home, search box, failure guide |
| `/check?domain=` | Run a check, render the result |
| `/api/check?domain=` | Same check as JSON |
| `/trace?domain=&type=` | DNS hierarchy trace: root → TLD → authoritative → answer |
| `/api/trace?domain=&type=` | Same trace as JSON |
| `/servers?domain=` | Authoritative name server analyzer (R16–R21) |
| `/api/servers?domain=` | Same analysis as JSON |
| `/monitor` | Watch list, 24 h alert banner, add form |
| `/domain/<domain>` | Event log, status timeline, last 50 snapshots |
| `/snapshot/<id>` | A stored result, rendered like a live check |

## Structure

```
app.py        Flask routes, rate limiting, starts the scheduler
checker.py    dnspython queries (thread pool) -> result dict -> rules.evaluate
rules.py      R1..R15, diagnostic findings and overall health status
monitor.py    diff(old, new), check_and_record(), APScheduler tick
db.py         SQLite: watched_domains, snapshots, events
authns.py      name server analyzer: probes every NS directly (AA flag, SOA serial, loss, networks)
hierarchy.py  iterative resolution trace (real non-recursive queries, injectable network for tests)
present.py    result dict -> template view model (pure, testable)
utils.py      domain cleaning/validation (IDNA), time helpers, RateLimiter
resolvers.py  the resolver list (one line to add or remove one)
templates/, static/style.css, static/app.js
tests/        test_utils, test_rules, test_monitor_diff, test_hierarchy, test_authns, test_app
```

Web requests and the scheduler share `run_check(domain)`, so there is one piece of
check logic. All theme colours live as tokens at the top
of `static/style.css`; components only use `var(--…)`. The expandable sample on the home page uses illustrative data and makes no DNS requests. JavaScript is optional
progressive enhancement (tabs, copy buttons, loading overlay).

## Reading a DNSCare report

### What does each record tell you?

| Record | What to look for |
|---|---|
| A | An IPv4 address for the name |
| AAAA | An IPv6 address for the name |
| NS | The name servers responsible for a zone |
| MX | The servers that receive email. Lower numbers mean higher priority. |
| TXT | Text such as a domain verification code or an SPF policy |
| CNAME | Another name that this alias points to |
| SOA | Zone details, including a serial number that helps compare copies of the zone |

DNSCare also looks up a TXT record at `_dmarc` under the domain. For
`example.com`, that means checking `_dmarc.example.com` for a DMARC email policy.

### Why can two resolvers give different answers?

**Check** asks four recursive resolvers to find the answers. Each resolver
can reuse a cached answer until its time to live (TTL) expires. If an address
changed recently, one resolver may still have the old address cached.
A site may also serve different addresses to different regions.

**Trace** shows iterative resolution. For example, a root server directs
the query to the .com servers, which point to the authoritative servers
for example.com. Those servers can answer for the domain.

### What does a failed lookup mean?

- **NXDOMAIN** means the queried name does not exist.
- **NO_ANSWER** means the lookup returned no record of the requested type.
  A name can have an A record without an AAAA record.
- **SERVFAIL** means the server could not complete the lookup.
- **TIMEOUT** means DNSCare did not receive a reply in time.

### How do checks run?

The checker uses a pool of up to 32 threads so it can wait for several DNS
replies at once. A normal check starts with eight lookups per resolver.
If it finds mail servers, it also checks their addresses.

Monitor lets you repeat checks every 5, 15, 30 or 60 minutes. The default
is 15 minutes. On the hosted site, keep the Monitor page open. When running
locally, keep the Python server running.

## Diagnostic decisions

- **R9 is `info`**, not a warning.
- **R1 and R3 stop evaluation.** If the domain does not exist or nothing answers,
  the other rules would only add noise.
- **R8 compares definitive answers** (OK, NO_ANSWER, NXDOMAIN), ignoring resolvers that failed; failures are R4's job.
- **R12 uses the highest TTL seen** across resolvers, because resolvers return the
  remaining cache TTL, which would give false "TTL too low" alarms.
- **R13 only counts answers not reached through the alias**, since resolvers follow CNAMEs.
- **R2, R6, R14 apply to apex domains** (two labels, or a name that answers its own SOA) to avoid subdomain noise.
- Null MX (`0 .`) is treated as "no mail on purpose": no R6, R7, R10 or R11.
- Removing a watched domain also deletes its history.
- Monitor diff skips RECORD_CHANGED for a type when every resolver failed (that is an outage, shown via status/findings).

## Known limitations / next steps

- CDN domains rotate A records, so watching them can log RECORD_CHANGED often.
- DNSSEC validation is not implemented (stretch/future work).
- Rate limiting is in-memory and per process.
- Fonts load from Google Fonts; offline, the UI falls back to system fonts.

## DNS hierarchy trace (Trace page)

Resolves a name the way a recursive resolver does on a cold cache: ask a root
server, follow the referral to the TLD servers, follow the next referral to the
domain's authoritative servers, read the answer. Each query is sent with
recursion off straight to that server, so referrals, glue records, the AA flag
and per-step latency are real. Unreachable or lame servers are skipped and shown;
a referral loop is stopped. Needs outbound UDP/TCP port 53 to the root servers.

## Name server analyzer (Servers page)

Finds the delegation with the hierarchy trace, then sends each name server three
non-recursive SOA queries. Rules: **R16** lame/unreachable server (no answer or no AA flag),
**R17** SOA serial mismatch, **R18** parent and zone NS sets differ, **R19** all servers in one /24,
**R20** unstable server (some probes lost), **R21** NS hostname without an address. A name that is
not a zone apex (for example `www.example.com`) is reported as not applicable. Limits: one IPv4 per
server, "different networks" means different /24 blocks (no ASN lookup), and a serial mismatch
right after a change can be normal propagation.

## UI notes (Oxide Design System)

The interface uses these Oxide conventions.

- **Dark-first**, light opt-in with the sun/moon button in the nav (saved in the browser).
- **OKLCH colour scales** and semantic tokens (`--bg-*`, `--text-*`, `--border-*`) at the top of
  `static/style.css`. Charcoal and warm white surfaces use lime actions, ochre information and clay pending states.
- **Mono uppercase chrome** (buttons, badges, table headers, nav) with ~4% tracking; sans for prose
  with optical tracking. Inter and JetBrains Mono stand in for the proprietary SuisseIntl and GT America Mono.
- **Tight geometry:** radii 1/2/4/6 px; hairline-plus-ambient-shadow elevation; flat backgrounds, no gradients.
- **Buttons:** primary, secondary, ghost, danger; 40 px base and 32 px `.btn-sm`; `scale(0.97)` on press;
  2 px accent focus ring; disabled drops pointer events.
- **Listbox dropdown** (arrow keys, type-ahead, Esc), a status badge always carries a label and icon.
- **ASCII** appears as the illustration language (home page diagram, trace connectors, list markers).
- The pulse mark uses the same lime as the primary action. The home page uses a static SVG to illustrate the four resolvers.
