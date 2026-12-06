import json
import re
from types import SimpleNamespace

import httpx
import pytest
from flask import Flask, Blueprint, request, jsonify, g

from plugins.StationMix import create_blueprint, Services, CSRF_COOKIE


@pytest.fixture
def rig(monkeypatch):

    monkeypatch.setenv('STATION_MIX_OLLAMA_URL', 'http://model.internal:11434')
    monkeypatch.setenv('STATION_MIX_OPENAI_URL', 'https://provider.example/v1')
    monkeypatch.setenv('STATION_MIX_OPENAI_KEY', 'provider-test')
    settings = {'enabled': True, 'city': 'Private City', 'lat': 30., 'lon': 40., 'zone': 'Asia/Ho_Chi_Minh', 'provider': 'ollama', 'model': 'fast', 'pick_count': 2, 'vibe': 'warm'}
    seen = []
    output = ['{"order":[2,1]}']
    from threading import Event
    weather_released = Event()
    def send(req):
        seen.append(req)
        if req.url.host == 'api.open-meteo.com':
            if output[0] == 'BLOCK_WEATHER':
                weather_released.wait(4)
            return httpx.Response(200, json={'current': {'weather_code': 61}})
        if req.url.path.endswith('/models') or req.url.path == '/api/tags':
            return httpx.Response(200, json={'models': [{'name': 'fast'}], 'data': [{'id': 'fast'}]})
        if output[0] == 'BLOCK_WEATHER':
            return httpx.Response(200, json={'message': {'content': '{"order":[100,2]}'}})
        if output[0] == 'SLOW_TEST':
            import time
            time.sleep(1.6)
            return httpx.Response(200, json={'message': {'content': '{"order":[100,2]}'}})
        if output[0] is None:
            raise httpx.ReadTimeout('test timeout', request=req)
        return httpx.Response(200, json={'message': {'content': output[0]}, 'choices': [{'message': {'content': output[0]}}]})
    def save(key, edited):
        settings.clear()
        settings.update(edited)
    app = Flask(__name__)

    app.testing = True
    original = Blueprint('ivf_bp', __name__)
    @original.get('/api/similar_tracks')
    def get_similar_tracks_endpoint():
        if request.args.get('item_id') in (None, 'bad'):
            return jsonify(error='missing seed'), 400
        return jsonify([dict(item_id='secret-id-'+str(i), title='Private Title', author='Private Artist', distance=i/10) for i in range(int(request.args.get('n', 2)))])
    @app.before_request
    def auth():
        g.auth_method = None
        g.auth_role = 'admin'
    scores = lambda ids: [dict(item_id=i, tempo=121 if request.args.get('server') == 'nav' else 120, energy=.5, title='Private Title', mood_vector='relaxed:0.78,private:secret-value') for i in ids]
    app.register_blueprint(original)
    app.add_url_rule('/api/search_tracks', 'ivf_bp.search_tracks_endpoint', lambda: jsonify([{'item_id': 'seed', 'title': 'Selected Song', 'author': 'Artist', 'album': 'Album'}]) if request.args.get('search_query') == 'selected' and request.args.get('server') == 'nav' else jsonify([]))
    app.add_url_rule('/api/similar_artists', 'artist_similarity_bp.get_similar_artists_endpoint', lambda: (jsonify(request.args.to_dict(flat=False)), 400 if not request.args.get('artist') else 200))
    app.add_url_rule('/api/find_path', 'path_bp.find_path_endpoint', lambda: jsonify(seed=request.args.get('start_song_id')))
    app.register_blueprint(create_blueprint(Services(lambda k,d=None: settings, save, scores, lambda body, title: body), httpx.MockTransport(send)), url_prefix='/plugins/station_mix')
    return SimpleNamespace(client=app.test_client(), headers={}, admin={}, settings=settings, seen=seen, output=output, weather_released=weather_released)


ROUTE = '/plugins/station_mix/api/similar_tracks'
ADMIN = '/plugins/station_mix/settings'


def test_reorders_stock_rows_but_never_exports_metadata(rig):
    res = rig.client.get(ROUTE, query_string={'item_id':'seed','server':'nav','n':2,'eliminate_duplicates':'true'}, headers=rig.headers)
    assert [t['item_id'] for t in res.json] == ['secret-id-1','secret-id-0']
    body = rig.seen[-1].content.decode()
    assert 'rain' in body and '121' in body and 'warm' in body
    assert 'relaxed' in body and '0.78' in body and 'secret-value' not in body
    assert all(v not in body for v in ('Private City','Private Title','Private Artist','secret-id','core-test','proxy-test'))
    assert 'authorization' not in rig.seen[-1].headers


@pytest.mark.parametrize('output', [None, '{"order":[1,1]}', '{"order":[true,2]}', '{"order":[2,1],"tools":[]}', 'prose', '{"order":[2]}'])
def test_invalid_or_slow_model_preserves_original_body(rig, output):
    rig.output[0] = output
    q = '?item_id=seed&n=2'
    assert rig.client.get(ROUTE+q, headers=rig.headers).json == rig.client.get('/api/similar_tracks'+q).json


def test_both_routes_work_over_direct_http_without_auth(rig):
    assert rig.client.get(ADMIN).status_code == 200
    assert rig.client.get(ROUTE+'?item_id=seed').status_code == 200
    assert rig.client.get('/plugins/station_mix/api/find_path?start_song_id=seed').json == {'seed':'seed'}


def test_disabled_and_upstream_error_pass_through(rig):
    rig.settings['enabled'] = False
    assert rig.client.get(ROUTE+'?item_id=seed',headers=rig.headers).data == rig.client.get('/api/similar_tracks?item_id=seed').data
    assert rig.client.get(ROUTE,headers=rig.headers).status_code == 400
    assert not rig.seen


def test_admin_model_selection_and_csrf(rig):
    res = rig.client.get(ADMIN, headers=rig.admin)
    assert res.status_code == 200
    cookie = rig.client.get_cookie(CSRF_COOKIE, path=ADMIN)
    assert cookie and not cookie.secure and cookie.http_only and cookie.same_site == 'Strict'
    data = {'provider':'openai','model':'fast','city':'City','lat':'20','lon':'30','zone':'UTC','action':'save'}
    assert rig.client.post(ADMIN,headers=rig.admin,data=data).status_code == 403
    res = rig.client.get(ADMIN, headers=rig.admin)
    data['csrf'] = re.search(r'name="csrf" value="([^"]+)"', res.text)[1]
    assert rig.client.post(ADMIN, headers={'Sec-Fetch-Site':'cross-site'}, data=data).status_code == 403
    rig.client.set_cookie(CSRF_COOKIE, 'b' * 32, path=ADMIN)
    assert rig.client.post(ADMIN,headers=rig.admin,data=data).status_code == 403
    rig.client.set_cookie(CSRF_COOKIE, cookie.value, path=ADMIN)
    assert rig.client.post(ADMIN,headers=rig.admin,data=data).status_code == 200
    assert rig.settings['provider'] == 'openai'
    rig.settings['enabled'] = True
    assert rig.client.get(ROUTE+'?item_id=seed&n=2',headers=rig.headers).status_code == 200
    assert rig.seen[-1].url.path == '/v1/chat/completions'
    assert rig.seen[-1].headers['authorization'] == 'Bearer provider-test'
    assert json.loads(rig.seen[-1].content)['model'] == 'fast'


def test_selects_requested_count_from_all_hundred(rig):
    rig.settings['pick_count'] = 5
    rig.output[0] = json.dumps({'order': [100, 15, 2]})
    result = rig.client.get(ROUTE+'?item_id=seed&n=3')
    assert [row['item_id'] for row in result.json] == ['secret-id-99', 'secret-id-14', 'secret-id-1']
    messages = json.loads(rig.seen[-1].content)['messages']
    data = json.loads(messages[1]['content'])
    assert len(data['candidates']) == 100 and data['pick_count'] == 3
    assert 'no DJ speech' in messages[0]['content']
    assert 'Private Artist' not in messages[1]['content']


def test_choose_city_and_preview_without_saving(rig):
    page = rig.client.get(ADMIN, headers=rig.admin).text
    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    data = {'csrf':csrf, 'provider':'ollama','model':'fast','city_choice':json.dumps(['Paris',48.85,2.35,'Europe/Paris'])}
    chosen = rig.client.post(ADMIN, headers=rig.admin, data={**data, 'action':'choose'})
    assert 'value="Paris"' in chosen.text and 'Station clock:' in chosen.text
    rig.output[0] = json.dumps({'order': [2, 1, *range(3, 13)]})
    preview = rig.client.post(ADMIN, headers=rig.admin, data={**data, 'action':'test', 'seed':'seed', 'count':'12'})
    assert 'Reranked' in preview.text and 'Station order' in preview.text
    assert rig.settings['city'] == 'Private City'


def test_search_select_and_inspect_pipeline(rig):
    import html
    page = rig.client.get(ADMIN).text
    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    form = dict(csrf=csrf, provider='ollama', model='fast', city='City', lat='20', lon='30', zone='UTC', count='2', track_query='selected', server='nav')
    found = rig.client.post(ADMIN, data={**form, 'action':'search_tracks'})
    assert 'Selected Song' in found.text and 'value="seed"' in found.text
    assert not rig.seen
    preview = rig.client.post(ADMIN, data={**form, 'action':'test', 'seed':'seed'})
    assert 'AudioMuse-AI response' in preview.text and 'Station Mix API response' in preview.text
    assert 'LLM prompt' in preview.text and 'Selected Song' in found.text
    def raw(name):
        body = re.search(rf'id="{name}"[^>]*>(.*?)</pre>', preview.text, re.S)
        assert body
        return json.loads(html.unescape(body[1]))
    prompt = raw('station-prompt')
    assert prompt == json.loads(rig.seen[-1].content)['messages']
    assert 'Private Title' not in json.dumps(prompt)
    assert '121' in prompt[1]['content']
    assert raw('station-stock') == rig.client.get('/api/similar_tracks?item_id=seed&n=100').json
    assert raw('station-api') == rig.client.get(ROUTE+'?item_id=seed&n=2').json
    assert 'Distance' in preview.text and 'Private Artist' in preview.text


def test_preview_shows_stock_error_without_calling_model(rig):
    page = rig.client.get(ADMIN).text
    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    data = dict(csrf=csrf, provider='ollama', model='fast', city='City', lat='20', lon='30', zone='UTC', count='2', seed='bad', action='test')
    response = rig.client.post(ADMIN, data=data)
    assert 'HTTP 400' in response.text and 'missing seed' in response.text
    assert 'No prompt submitted' in response.text and not rig.seen



def test_install_hook_accepts_core_database_connection(monkeypatch):
    import sys
    from unittest.mock import MagicMock
    from plugins.StationMix import register

    db = MagicMock()
    api = SimpleNamespace(get_db=lambda: db, get_score_data_by_ids=lambda ids: [],
                          render_page=str, table=lambda name: f'plugin_station_mix__{name}')
    monkeypatch.setitem(sys.modules, 'plugin.api', api)
    monkeypatch.setitem(sys.modules, 'app_server_context', SimpleNamespace(resolve_input_item_ids=dict))
    hooks = []
    register(SimpleNamespace(on_install=hooks.append, add_blueprint=lambda bp: None))
    hooks[0](db)  # AudioMuse-AI 3.8 calls hook(db).
    assert 'CREATE TABLE IF NOT EXISTS plugin_station_mix__station' in db.cursor.return_value.__enter__.return_value.execute.call_args.args[0]
    db.commit.assert_called_once()



def test_provider_urls_and_openrouter(rig, monkeypatch):
    monkeypatch.setenv('STATION_MIX_OLLAMA_ALLOWED_URLS', 'http://other.internal:11434')
    monkeypatch.setenv('STATION_MIX_OPENAI_KEY', 'provider-test')
    monkeypatch.setenv('STATION_MIX_OPENROUTER_KEY', 'router-test')
    page = rig.client.get(ADMIN).text
    assert 'Ollama base URL' in page and 'OpenAI-compatible base URL' in page and 'OpenRouter' in page
    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    form = dict(csrf=csrf, city='City', lat='20', lon='30', zone='UTC', enabled='on', action='save', model='fast')
    rig.client.post(ADMIN, data={**form,'provider':'ollama','ollama_url':'http://other.internal:11434/'})
    assert rig.settings['ollama_url'] == 'http://other.internal:11434'
    rig.client.get(ROUTE+'?item_id=seed&n=2')
    assert rig.seen[-1].url.host == 'other.internal'
    before=len(rig.seen)
    rig.client.post(ADMIN, data={**form,'provider':'ollama','ollama_url':'http://unapproved.internal','action':'models'})
    assert len(rig.seen)==before
    res = rig.client.post(ADMIN, data={**form,'provider':'openrouter','model':'vendor/model','openrouter_url':'https://unapproved.internal'})
    assert 'router-test' not in res.text
    rig.client.get(ROUTE+'?item_id=seed&n=2')
    assert str(rig.seen[-1].url) == 'https://openrouter.ai/api/v1/chat/completions'
    assert rig.seen[-1].headers['authorization'] == 'Bearer router-test'
    assert json.loads(rig.seen[-1].content)['model'] == 'vendor/model'



def test_model_can_finish_after_old_cutoff(rig):
    rig.output[0] = 'SLOW_TEST'
    response = rig.client.get(ROUTE+'?item_id=seed&n=2')
    assert [r['item_id'] for r in response.json] == ['secret-id-99','secret-id-1']


def test_preview_reports_timeout_next_to_prompt(rig):
    rig.output[0] = None
    page = rig.client.get(ADMIN).text
    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    response = rig.client.post(ADMIN, data=dict(csrf=csrf, provider='ollama', model='fast', city='City', lat='20', lon='30', zone='UTC', count='2', seed='seed', action='test'))
    assert 'Provider outcome: timed out' in response.text
    assert 'Model reply not received' in response.text



def test_configurable_timeouts_and_opt_in_metadata(rig):
    page = rig.client.get(ADMIN).text
    assert 'Navidrome model timeout' in page
    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    form = dict(csrf=csrf, provider='ollama', model='fast',city='City',lat='20',lon='30',zone='UTC',count='2',seed='seed',enabled='on',model_timeout='4',preview_timeout='14',include_track_names='on')
    preview = rig.client.post(ADMIN,data={**form,'action':'test','preview_timeout':'17'})
    assert '17.0 s Test Mix limit' in preview.text
    assert rig.seen[-1].extensions['timeout']['read'] == 17
    assert 'model_timeout' not in rig.settings
    rig.client.post(ADMIN,data={**form,'action':'save'})
    assert rig.settings['model_timeout'] == 4 and rig.settings['preview_timeout'] == 14
    rig.client.get(ROUTE+'?item_id=seed&n=2')
    call = rig.seen[-1]
    assert call.extensions['timeout']['read'] == 4
    payload = json.loads(json.loads(call.content)['messages'][1]['content'])
    assert payload['seed_audio']['title'] == 'Private Title'
    assert payload['candidates'][0]['artist'] == 'Private Artist'
    rejected = rig.client.post(ADMIN,data={**form,'action':'save','model_timeout':'-1'})
    assert 'timeout must be' in rejected.text
    assert rig.settings['model_timeout'] == 4



@pytest.mark.parametrize('value, expected', [('120',120), ('0',None)])
def test_timeout_has_no_plugin_cap(rig, value, expected):
    page = rig.client.get(ADMIN).text
    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    form = dict(csrf=csrf, action='save',provider='ollama', model='fast',city='City',lat='20',lon='30',zone='UTC',count='2',enabled='on',model_timeout=value,preview_timeout=value)
    assert 'Station saved.' in rig.client.post(ADMIN,data=form).text
    rig.client.get(ROUTE+'?item_id=seed&n=2')
    assert rig.seen[-1].extensions['timeout']['read'] == expected


@pytest.mark.parametrize('reply,fallback', [('{"order":[2,1]}',False), ('{"order":[1,2]}',False), ('bad output',True), (None,True)])
def test_console_logs_prompt_reply_and_fallback(rig, caplog, reply, fallback):
    rig.output[0] = reply
    with caplog.at_level('INFO', logger='audiomuse.plugin'):
        rig.client.get(ROUTE+'?item_id=seed&n=2')
    records = [r.message for r in caplog.records if r.message.startswith('Station Mix ')]
    assert len(records) == 1
    event = json.loads(records[0].removeprefix('Station Mix '))
    assert event['prompt'] == json.loads(rig.seen[-1].content)['messages']
    assert event['model_reply'] == reply and event['fallback'] is fallback
    assert 'Authorization' not in records[0]



def test_selection_reasons_attach_by_playback_order(rig, caplog):
    rig.output[0] = json.dumps({'order':[100,2], 'reasons':['Keeps the seed’s energy steady.', 'Eases the pace.']})
    with caplog.at_level('INFO', logger='audiomuse.plugin'):
        picks = rig.client.get(ROUTE+'?item_id=seed&n=2').json
    assert [r['item_id'] for r in picks] == ['secret-id-99','secret-id-1']
    assert picks[0]['title'] == 'Private Title'
    assert [r['selection_reason'] for r in picks] == ['Keeps the seed’s energy steady.', 'Eases the pace.']
    event = json.loads(next(r.message.removeprefix('Station Mix ') for r in caplog.records if r.message.startswith('Station Mix ')))
    assert event['picks'][0] == {'title':'Private Title','reason':'Keeps the seed’s energy steady.'}
    assert 'Private Title' not in json.dumps(event['prompt'])


def test_invalid_reasons_do_not_break_valid_selection(rig):
    rig.output[0] = json.dumps({'order':[100,2], 'reasons':['Only one reason']})
    picks = rig.client.get(ROUTE+'?item_id=seed&n=2').json
    assert [r['item_id'] for r in picks] == ['secret-id-99','secret-id-1']
    assert not any('selection_reason' in r for r in picks)



@pytest.mark.parametrize('include_names', [False, True])
def test_model_reply_uses_single_order_array(rig, include_names):
    rig.settings['include_track_names'] = include_names
    rig.output[0] = json.dumps({'order': [
        dict(id=100, title='Wrong title' if include_names else None, artist=None, reason='Maintains energy.'),
        dict(id=2, title=None, artist=None, reason='Changes the pace.')
    ]})
    picks = rig.client.get(ROUTE+'?item_id=seed&n=2').json
    assert [row['item_id'] for row in picks] == ['secret-id-99', 'secret-id-1']
    assert picks[0]['title'] == 'Private Title' and picks[0]['author'] == 'Private Artist'
    assert [row['selection_reason'] for row in picks] == ['Maintains energy.', 'Changes the pace.']
    system = json.loads(rig.seen[-1].content)['messages'][0]['content']
    assert '"order":[{"id":' in system and '"reasons"' not in system
    assert ('Copy title and artist' in system) == include_names


@pytest.mark.parametrize('ids', [[100,100], [101,2], [True,2]])
def test_invalid_object_ids_fall_back(rig, ids):
    rig.output[0] = json.dumps({'order': [dict(id=i, title=None, artist=None, reason='Good fit.') for i in ids]})
    picks = rig.client.get(ROUTE+'?item_id=seed&n=2').json
    assert [row['item_id'] for row in picks] == ['secret-id-0', 'secret-id-1']
    assert not any('selection_reason' in row for row in picks)



def test_slow_weather_does_not_block_the_model(rig):
    rig.output[0] = 'BLOCK_WEATHER'
    try:
        picks = rig.client.get(ROUTE+'?item_id=seed&n=2').json
        assert [r['item_id'] for r in picks] == ['secret-id-99', 'secret-id-1']
        assert 'weather' not in json.loads(json.loads(rig.seen[-1].content)['messages'][1]['content'])['context']
    finally:
        rig.weather_released.set()


def test_previous_timed_out_model_is_reported_as_busy(rig, caplog):
    rig.output[0] = 'SLOW_TEST'
    rig.settings['model_timeout'] = .05
    with caplog.at_level('INFO', logger='audiomuse.plugin'):
        rig.client.get(ROUTE+'?item_id=seed&n=2')
        rig.client.get(ROUTE+'?item_id=seed&n=2')
    events = [json.loads(r.message.removeprefix('Station Mix ')) for r in caplog.records if r.message.startswith('Station Mix ')]
    assert events[0]['provider_outcome'] == 'timed out'
    assert events[1]['provider_outcome'] == 'busy; request not sent'
    assert events[1]['fallback'] and events[1]['prompt'] is None
    assert sum(r.url.path == '/api/chat' for r in rig.seen) == 1


@pytest.mark.parametrize('query', ['?artist=x&n=5&server=nav&include_component_matches=false&x=a&x=b', '?n=5'])
def test_similar_artists_passes_through_stock(rig, query):
    stock = rig.client.get('/api/similar_artists'+query)
    result = rig.client.get('/plugins/station_mix/api/similar_artists'+query)
    assert (result.status_code, result.data) == (stock.status_code, stock.data)
    assert not rig.seen
