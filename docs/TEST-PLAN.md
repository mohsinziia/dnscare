# DNSCare test plan and results

**Course project 3 · 22 December 2026 · Windows, Python 3.13.9, Edge**

The tests cover the application on main at commit f12b19a. The screenshots and recording show the same application code. Manual and scheduled checks share the same DNS checker.

## Repeatable network demonstration

Install the dependencies as described in the README. Run `python lab.py` from the project directory. The lab starts one temporary UDP DNS server on the loopback interface. It sends queries through dnspython to that server on a dynamically allocated port and evaluates the replies with the application's own rules. It needs no public DNS access. Each row times a full check including record queries and rule evaluation. The script exits with an error if the A response or diagnostic rule differs from the expected outcome.

| Input | Expected response and finding | Observed | Elapsed |
|---|---|---|---:|
| working.demo.test | A record 192.0.2.10, R15 | OK, R15 | 43.3 ms |
| missing.demo.test | NXDOMAIN, R1 | NXDOMAIN, R1 | 29.1 ms |
| failure.demo.test | SERVFAIL, R3 | SERVFAIL, R3 | 30.0 ms |
| working.demo.test again | Successful lookup after failures | OK, R15 | 27.8 ms |

All four checks matched. NXDOMAIN means the name is absent. SERVFAIL means the resolver could not complete the lookup. The last check repeats a working name to verify the checker remains usable. It does not measure outage recovery time. These timings describe individual checks on the local machine. See [lab output](lab-results.txt).

## Application checks

| Procedure | Pass criterion | Observation |
|---|---|---|
| Run `python -m pytest -q` | No failed tests | [70 passed in 5.37 s](tests.txt) |
| Check example.com and open Records | Four resolver results and a verdict | Healthy across four resolvers. One separate API run took 322 ms. |
| Trace the A record | Root and TLD referrals lead to an answer | Answer returned in 1,017 ms in the API run. |
| Analyze example.com | Authoritative replies with matching SOA serials | Both servers agreed. All six probes succeeded. The API run took 1,139 ms. |
| Check missing.invalid | Explain a missing name and suggest a correction | The page identified the absent name and suggested checking spelling and registration. |
| Watch example.com and open History | A stored snapshot appears | A baseline appeared in the browser. In a separate temporary database, marking the watch due and calling monitor.tick() produced a second snapshot. History and snapshot pages both returned HTTP 200. |

Live answers and delays vary. The browser recording uses the live network. The scheduler check advanced the due state manually. To test wall-clock scheduling, leave the app running with a five-minute watch and refresh History after six minutes. The scheduler polls once per minute.

## Screenshots

[Enter a domain](01-search.png) · [Read the verdict](02-result.png) · [Compare records](03-records.png) · [Follow referrals](04-trace.png) · [Verify servers](05-servers.png) · [Diagnose a failure](06-failure.png) · [Add a watch](07-monitor.png) · [Inspect history](08-history.png)
