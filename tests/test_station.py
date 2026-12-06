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
    settings = {'enabled': True, 'city': 'Private City', 'lat': 30., 'lon': 40., 'zone': 'Asia/Ho_Chi_Minh', 'provider': 'ollama', 'model': 'fast', 'vibe': 'warm'}
    seen = []
    output = ['{"order":[2,1]}']
    def send(req):
        seen.append(req)
        if req.url.host == 'api.open-meteo.com':
            return httpx.Response(200, json={'current': {'weather_code': 61}})
        if req.url.path.endswith('/models') or req.url.path == '/api/tags':
            return httpx.Response(200, json={'models': [{'name': 'fast'}], 'data': [{'id': 'fast'}]})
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
    app.add_url_rule('/api/find_path', 'path_bp.find_path_endpoint', lambda: jsonify(seed=request.args.get('start_song_id')))
    app.register_blueprint(create_blueprint(Services(lambda k,d=None: settings, save, scores, lambda body, title: body), httpx.MockTransport(send)), url_prefix='/plugins/station_mix')
    return SimpleNamespace(client=app.test_client(), headers={}, admin={}, settings=settings, seen=seen, output=output)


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
    assert rig.client.get(ROUTE+q, headers=rig.headers).data == rig.client.get('/api/similar_tracks'+q).data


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
    assert rig.client.get(ROUTE+'?item_id=seed',headers=rig.headers).status_code == 200
    assert rig.seen[-1].url.path == '/v1/chat/completions'
    assert rig.seen[-1].headers['authorization'] == 'Bearer provider-test'
    assert json.loads(rig.seen[-1].content)['model'] == 'fast'


def test_large_mix_only_reorders_prefix(rig):
    rig.output[0] = json.dumps({'order': [2, 1, *range(3, 13)]})
    q = '?item_id=seed&n=15'
    baseline = rig.client.get('/api/similar_tracks'+q).json
    result = rig.client.get(ROUTE+q, headers=rig.headers)
    assert result.json == [baseline[1], baseline[0], *baseline[2:]]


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
    assert raw('station-stock') == rig.client.get('/api/similar_tracks?item_id=seed&n=2').json
    assert raw('station-api') == rig.client.get(ROUTE+'?item_id=seed&n=2').json
    assert 'Distance' in preview.text and 'Private Artist' in preview.text


def test_preview_shows_stock_error_without_calling_model(rig):
    page = rig.client.get(ADMIN).text
    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    data = dict(csrf=csrf, provider='ollama', model='fast', city='City', lat='20', lon='30', zone='UTC', count='2', seed='bad', action='test')
    response = rig.client.post(ADMIN, data=data)
    assert 'HTTP 400' in response.text and 'missing seed' in response.text
    assert 'No prompt submitted' in response.text and not rig.seen
