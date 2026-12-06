# Station Mix for AudioMuse-AI

Station Mix makes Navidrome Instant Mix sensitive to your station’s local time, weather, and optional vibe. AudioMuse-AI supplies the sonic shortlist; your selected model picks and sequences tracks for smooth transitions and variety. No separate player, Caddy rules, or playback changes are required.

## Install

1. Run **AudioMuse-AI 3.8.0 or newer** with plugin installation and Python dependencies supported (for example, a container deployment). Install the existing **AudioMuse-AI plugin for Navidrome** separately if you plan to use Instant Mix. Your library should already be analyzed in AudioMuse-AI.
2. In **AudioMuse-AI → Manage Plugins → Repositories**, add:

   ```text
   https://raw.githubusercontent.com/nguyentn1197/audiomuse-ai-station-mix-plugin/refs/heads/main/manifest.json
   ```

3. In **Catalog**, select **Station Mix 0.1.0**, install it, and click **Apply now (restart)**. The station starts disabled. If you installed a higher-numbered development build, select **0.1.0** explicitly in the Catalog version selector; this release will not appear as a newer automatic update. Installing over the existing plugin keeps its station settings. Don't uninstall first.
4. Open **Manage Plugins → Station Mix → Settings**, or visit `/plugins/station_mix/settings` on your AudioMuse-AI host.

Station Mix adds no separate login. AudioMuse-AI's own access policy still applies. If you run it without authentication, keep it on a trusted network: anyone who can reach it can change the station and trigger model calls. HTTPS alone does not restrict access.

## Configure an AI provider

Add the relevant variables to the **AudioMuse-AI Flask/web container**, not Navidrome. After changing container environment variables, recreate that container using your deployment manager. Don't commit API keys or put them in a base URL.

| Provider | Flask environment variables | Station Mix settings |
| --- | --- | --- |
| **Ollama** | `STATION_MIX_OLLAMA_URL` for the default base (e.g. `http://ollama:11434`); optional `STATION_MIX_OLLAMA_ALLOWED_URLS` and `STATION_MIX_OLLAMA_KEY`. | Select **Ollama**. Leave the URL blank to use the default, or enter an approved base URL without `/api`. Select an installed model. |
| **OpenAI-compatible** | `STATION_MIX_OPENAI_URL` for the default API base (e.g. `https://provider.example/v1`); optional `STATION_MIX_OPENAI_ALLOWED_URLS` and `STATION_MIX_OPENAI_KEY`. | Select **OpenAI-compatible**. Leave the URL blank for the default, or enter an approved base including `/v1` if your server uses it. The model must support Chat Completions JSON-object output. |
| **OpenRouter** | `STATION_MIX_OPENROUTER_KEY` is required. | Select **OpenRouter** and choose or enter a `provider/model` ID that supports JSON-object output. The base URL is fixed at `https://openrouter.ai/api/v1`. |

- The `_ALLOWED_URLS` variables accept comma-separated exact base URLs. Defaults set with `_URL` are approved automatically. Use an address reachable **from the Flask container**; `localhost` refers to the container itself. Do not include credentials, a query string, or a fragment in a base URL.
- A bearer key requires HTTPS to its provider. Keyless Ollama or compatible servers can use private HTTP. Each provider has its own key; none is displayed in the UI.
- **List models** queries the selected provider. If discovery is unavailable, enter the **Model ID** manually. One provider and model are active per station. There is no automatic cloud fallback.

## Station options

- **Enable ranking for Navidrome:** Off initially. When off, the live track endpoint uses stock AudioMuse-AI behavior. Test Mix can still try ranking.
- **Station name:** Optional label. **Find a city → Search → Use city** fills the city, latitude, longitude, and IANA timezone. You can edit them manually and check the displayed station clock. Open-Meteo receives city search text or rounded coordinates; absent weather is omitted from the model prompt.
- **Station vibe:** Optional note, up to 300 characters. Local daypart, weather, and the vibe influence the mix without replacing sonic fit.
- **Include seed and candidate titles and artists:** Off by default. When on, names go to the selected provider. When off, the model gets audio features, sonic distances, anonymous artist groups, and station context, not track names. The app always resolves the displayed title and artist from its library.
- **Navidrome model timeout:** Defaults to **6 seconds**. **Test Mix model timeout:** Defaults to **20 seconds**. Enter seconds (decimals allowed) or **0** to disable that Station Mix deadline. Navidrome, the web server, the provider, and proxies may have their own deadlines. Concurrent work can fall back instead of waiting behind an earlier request.
- **Test Mix tracks to pick:** **1–100**, default **20**. This only controls the preview. For live requests, Station Mix uses the request's `n` (default 20 if omitted or not an integer, clamped to 1–100).
- **Save station** persists settings. A preview uses current form values without saving them.

## Test Mix and logs

1. Optionally enter a **Media-server ID** (a configured name or ID); otherwise the default is used.
2. Search analyzed songs by **title, artist, or album**, select a **seed track**, and click **Run Test Mix**.
3. Compare the stock matches and the final picks. Expand the request parameters, JSON bodies, exact LLM prompt, and available model reply. Picks include a short **Why** when the model provides a valid reason. The preview shows the provider outcome, elapsed time, and whether the stock order was used. It does not touch the Navidrome queue.

The Flask container logs a `Station Mix` record with the prompt, bounded reply, selected titles and reasons, elapsed time, and fallback status. Selected library titles are present in the logs; opted-in names and your vibe also appear in the prompt. Provider keys and headers are not logged. With ranking enabled, a failed model call returns the closest available tracks in stock order, without invented reasons.

## Connect Navidrome

1. Open **Navidrome → Settings → Plugins → AudioMuse-AI** and set its **AudioMuse-AI API URL** to:

   ```text
   http://AUDIOMUSE_HOST:PORT/plugins/station_mix
   ```

   Use no trailing slash and don't append `/api/similar_tracks`. Use the host reachable from Navidrome. If AudioMuse-AI already requires an API token, keep the existing Navidrome plugin token configured; Station Mix does not change core authentication.
2. Set **Instant Mix source** to **Similar Song**, save, then enable ranking in Station Mix and save the station.
3. In Navidrome, open a song's menu and click **Instant Mix**. Station Mix requests up to **100 sonic candidates**, sends the available shortlist to the model, and returns up to the count requested by Navidrome. Navidrome may prepend the seed or add tracks if the returned list is short. This does not add continuous autoplay. Per-pick reasons are available in Test Mix, the API, and logs, not the stock Navidrome queue UI.

| Integration route | Behavior |
| --- | --- |
| `/api/similar_tracks` | Ranks tracks when enabled; otherwise stock behavior. |
| `/api/similar_artists` | Stock AudioMuse-AI lookup, including its errors. |
| `/api/find_path` | Stock AudioMuse-AI sonic path. |

These routes are relative to the Station Mix base URL. For other Navidrome recommendation modes, use the original unprefixed AudioMuse-AI URL. To roll back the integration, restore that original URL before removing Station Mix. To pause ranking without removing anything, uncheck **Enable ranking for Navidrome** and save.

## Development

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q
./build.sh --check
```

The local tests simulate model providers. To publish a new catalog package, add a higher version entry to `plugins/StationMix/plugin.json` and open a PR; the release workflow packages it when merged into `main`. Published ZIPs are immutable.
