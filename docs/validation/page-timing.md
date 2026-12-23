# Page timing, live site

Measured 23 Dec 2026 on https://noisefloor.theintelligence.company: headless Chrome (Playwright), 1280x800 at device
scale 2.5, a new browser context for each load, three loads a page, medians. One machine and one connection, so compare
with later runs on the same machine only.

| Page | First paint (ms) | Load event (ms) | Last file in (ms) | Main thread blocked (ms) | Requests | Transferred (KB) | Failed requests |
|---|---|---|---|---|---|---|---|
| / | 836 | 882 | 1301 | 633 | 32 | 499 | 0 |
| /map | 628 | 806 | 2711 | 2066 | 58 | 1209 | 0 |
| /charts | 952 | 1124 | 1465 | 1387 | 24 | 300 | 0 |
| /space | 668 | 1102 | 1236 | 527 | 41 | 339 | 0 |
| /sea | 680 | 999 | 1555 | 1048 | 25 | 541 | 0 |
| /sources | 868 | 918 | 1002 | 604 | 16 | 194 | 0 |

"Main thread blocked" sums the gaps over 50 ms seen by a message-channel heartbeat from the start of the page until the
network went quiet. The map page's figure is the largest: it draws its layers after load.
