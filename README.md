# PoGo Raid & News Hub

A fan-made Pokémon GO companion: events and news, raid bosses with counters, field research, eggs, Team Rocket, shop deals, type meta and a PvP tab (GO Battle League rotation, meta rankings, best teams with estimated win rates, counters and movesets). All times are Malaysia time (UTC+8).

* **Site:** GitHub Pages, rebuilt every morning at 6:47 AM MYT by `.github/workflows/daily.yml`. Run it by hand from the Actions tab ("Daily refresh" → Run workflow).
* **Data:** ScrapedDuck (events, raids, research, eggs, Rocket), PvPoke and PokeMiners game masters, PokeMiners icons, Rplus/Pokemon-shiny for shiny releases.
* **PvP:** `pvp.py` reads the weekly GO Battle League rotation from ScrapedDuck and the meta from PvPoke rankings, then runs its own simple 1-on-1 battle simulation (0, 1 and 2 shields) against the top 30 to pick teams and estimate win rates.
* **News:** `news/news.json`. Summaries may be written by hand or by Claude; `tools/news_fallback.py` adds a basic summary for any new post that has none.
* **Shop:** `news/shop.json`, edited by hand or by Claude. Prices as `US$4.99` or `250 PokéCoins`; the page converts them to RM using the `fx` block.
* **Phone alerts:** set the repository variable `NTFY_TOPIC` and subscribe to that topic in the free ntfy app.
* **Raid boss rankings:** the build ranks each current boss as a PvE attacker and in PvP (PvPoke), shown under Raids > Rankings. It also writes `news/raid_ranks.json`, which the morning alert reads.

Not affiliated with Niantic, Scopely or The Pokémon Company.
