# Station Mix — AudioMuse-AI plugin

One shared station and one AudioMuse-AI settings page. Choose a city/timezone and optionally a vibe; select Ollama or OpenAI-compatible and a model. Test Mix shows two orders for a seed without changing playback. With the feature enabled, Navidrome appends `/api/similar_tracks` to the configured plugin base URL in Similar Song mode. Only the first 12 returned candidates can be reordered; the stock count, filters and membership are preserved. This also affects raw sonic recommendations on that integration, not the normal AudioMuse-AI address. It does not refill a finished queue.

## Install and configure

1. Requires AudioMuse-AI 3.8.0 with core authentication off for login-free operation. No proxy, login, or proxy secret is required. **Anyone who can reach the app can change the station and trigger model calls**, so keep it on a trusted network; HTTPS alone does not limit access.
2. Set one or both provider URLs in Flask: `STATION_MIX_OLLAMA_URL` (base before `/api`, e.g. `http://ollama:11434`) and `STATION_MIX_OPENAI_URL` (base including `/v1`, e.g. `https://api.openai.com/v1`). Optional provider credentials: `STATION_MIX_OLLAMA_KEY` and `STATION_MIX_OPENAI_KEY` (credentials require HTTPS to the provider). OpenAI-compatible models must support Chat Completions JSON object mode.
3. In AudioMuse-AI → Manage Plugins → Repositories, add the catalog below. Install Station Mix from the Catalog and apply the app restart. The station starts disabled.

   ```text
   https://raw.githubusercontent.com/nguyentn1197/audiomuse-ai-station-mix-plugin/refs/heads/main/manifest.json
   ```
4. Open AudioMuse-AI → Manage Plugins → Station Mix → Settings, or visit `/plugins/station_mix/settings` directly. Set the city, timezone and model. Test Mix searches analyzed songs by title, artist, or album; select one seed and set the requested count (and optionally media server name or ID). It runs with the current form values without saving or changing playback. It shows the stock and final tracks in order, their response bodies, the exact system/user messages submitted to the provider call, and the model reply when available. It tests ranking even when the saved station is off. The external model receives only audio features, distance, daypart, coarse weather and optional vibe text. Open-Meteo receives the city query or rounded coordinates.
5. In the existing Navidrome integration, set the AudioMuse-AI API URL to `http://AUDIOMUSE_HOST:PORT/plugins/station_mix` (no trailing slash), and leave the source set to **Similar Song**. The plugin appends `/api/similar_tracks` to this base URL. Sonic path passes through to the original core handler. For other recommendation modes, use the original unprefixed AudioMuse-AI base URL.
6. Verify actual Navidrome queue order from multiple seed tracks, stock failover, and performance with your selected model. The provider wait is limited to 1.5 seconds per mix; cold local models can fall back to stock. Weather is cached for up to ten minutes and its wait is separate (0.45 seconds). Concurrent provider requests fail back rather than queuing. No automatic cloud fallback.

Rollback: turn off the station on its settings page to preserve stock ordering. If the plugin or its route is removed, restore Navidrome's API base URL to its original value *before* removing the plugin. Restart or recreate production services only after clearing those changes with the operator.

Local checks: `python -m pip install Flask 'httpx>=0.27,<1' pytest` and `python -m pytest -q`. The HTTP providers are simulated in tests; this does not measure actual local/cloud model speed.

Run `./build.sh --check` to verify committed packages. To publish a new version, add a version entry at the top of `plugins/StationMix/plugin.json`; the build workflow publishes it after a PR is merged into `main`.
