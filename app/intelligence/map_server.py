"""Loopback-only, token-addressed public-evidence atlas; no arbitrary file routes."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from app.intelligence.feeds import ALL_FEEDS
from app.intelligence.view import REGIONS
from app import concurrency

ASSETS = Path(__file__).resolve().parents[1] / 'assets/intelligence-map'


def coordinate_place(name):
    """Recognize bounded 2D coordinates before considering a network geocoder."""
    import re
    number = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)'
    text = name.strip()
    coordinate_like = text.lower().startswith('geo:') or bool(re.fullmatch(r'[+\-\d.\s,;NSEW]+', text, re.I))
    if text.lower().startswith('geo:'):
        text = text[4:]
        coordinate_like = True
    pair = re.fullmatch(rf'({number})\s*,\s*({number})', text)
    hemispheres = re.fullmatch(rf'({number})\s*([NS])\s*[,; ]+\s*({number})\s*([EW])', text, re.I)
    if pair:
        latitude, longitude = map(float, pair.groups())
    elif hemispheres:
        lat, ns, lon, ew = hemispheres.groups()
        # Hemisphere notation is unsigned; conflicting signs are ambiguous.
        if lat.startswith(('-', '+')) or lon.startswith(('-', '+')):
            return {'found': False, 'error': 'Use unsigned numbers with N/S and E/W.'}
        latitude = float(lat) * (-1 if ns.upper() == 'S' else 1)
        longitude = float(lon) * (-1 if ew.upper() == 'W' else 1)
    elif coordinate_like and (',' in text or name.lower().startswith('geo:') or hemispheres):
        return {'found': False, 'error': 'Use latitude, longitude or latitude N/S longitude E/W; geo: accepts two coordinates only.'}
    else:
        return None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return {'found': False, 'error': 'Latitude must be between -90 and 90; longitude between -180 and 180.'}
    return {'found': True, 'name': f'{latitude:.4f}, {longitude:.4f}', 'latitude': latitude, 'longitude': longitude,
            'source': 'coordinates supplied in the search'}


def video_sources():
    """CSP sources for every allowlisted publisher video host (HLS needs connect + media)."""
    from app.intelligence.providers import MEDIA_HOSTS, MEDIA_PORTS
    sources = set()
    for network, (_images, videos, _pages) in MEDIA_HOSTS.items():
        ports = [port for port in MEDIA_PORTS.get(network, (None,)) if port not in (None, 443)]
        for host in videos:
            sources.add('https://' + host)
            sources.update(f'https://{host}:{port}' for port in ports)
    sources.update({'https://*.googlevideo.com', 'https://cam.pc.cdn.bitgravity.com'})
    return ' '.join(sorted(sources))


VIDEO_SOURCES = video_sources()


class IntelligenceMapServer:
    def __init__(self, manager):
        self.manager = manager
        self.token = secrets.token_hex(24)
        service = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                parsed = urlsplit(self.path)
                prefix = '/' + service.token + '/'
                expected = '127.0.0.1:' + str(self.server.server_port)
                if self.headers.get('Host') != expected or not parsed.path.startswith(prefix):
                    self.respond(404, b'Not found', 'text/plain')
                    return
                origin = self.headers.get('Origin')
                if origin and origin != 'http://' + expected:
                    self.respond(403, b'Origin not allowed', 'text/plain')
                    return
                name = parsed.path[len(prefix):]
                query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
                try:
                    if name in ('', 'index.html', 'map.css', 'map.js', 'atlas-ui.js', 'favicon.svg', 'vendor/leaflet.js',
                                'vendor/leaflet.css', 'vendor/hls.js'):
                        target = ASSETS / (name or 'index.html')
                        mime = 'text/html' if target.suffix == '.html' else 'text/css' if target.suffix == '.css' else 'image/svg+xml' if target.suffix == '.svg' else 'application/javascript'
                        self.respond(200, target.read_bytes(), mime)
                    elif name == 'land':
                        self.respond(200, (ASSETS.parent / 'world-land.json').read_bytes(), 'application/json')
                    elif name == 'config':
                        self.json({'regions': REGIONS, 'feeds': [{'key': feed.key, 'title': feed.title} for feed in ALL_FEEDS]})
                    elif name == 'data':
                        bbox = json.loads(query['bbox']) if query.get('bbox') else None
                        value = manager.dashboard(query=query.get('query', ''), feed=query.get('feed', ''), bbox=bbox,
                                                  limit=1000, offset=int(query.get('offset', '0')), located_only=True)
                        if query.get('media'):
                            cameras = manager.cameras(query=query.get('query', ''), feed=query.get('feed', ''), bbox=bbox,
                                                      limit=1000, offset=int(query.get('offset', '0')), media=query['media'],
                                                      located_only=True)
                            value.update(events=cameras['cameras'], total_matching=cameras['total_matching'],
                                         next_offset=cameras['next_offset'], basis=cameras['basis'])
                        self.json({key: value[key] for key in ('events', 'total_matching', 'next_offset', 'sources', 'monitor', 'aggregates', 'basis')})
                    elif name == 'points':
                        self.json(manager.points(query=query.get('query', ''), feed=query.get('feed', ''),
                                                 media=query.get('media', '')))
                    elif name == 'health':
                        self.json(manager.source_health())
                    elif name == 'live':
                        self.json(service.live_layer(query))
                    elif name == 'deep':
                        deep = getattr(service.manager, 'deep', None)
                        if deep is None:
                            raise ValueError('The deep look is not available in this session.')
                        latitude, longitude = float(query.get('lat', 'nan')), float(query.get('lon', 'nan'))
                        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                            raise ValueError('Give a point with lat and lon.')
                        self.json(deep.look(radius_km=float(query.get('radius_km', '25')), reason=query.get('reason') == '1',
                                            latitude=latitude, longitude=longitude))
                    elif name == 'place':
                        self.json(service.place(query.get('name', '')))
                    elif name == 'location':
                        self.json(service.my_location())
                    elif name == 'fires':
                        explore = getattr(service.manager, 'explore', None)
                        if explore is None:
                            raise ValueError('Fire hotspots are not available in this session.')
                        bounds = [float(query.get(key, 'nan')) for key in ('s', 'w', 'n', 'e')]
                        if not all(-180 <= value <= 180 for value in bounds):
                            raise ValueError('Give the map bounds s, w, n, e in degrees.')
                        items = explore.hotspots_in(*bounds, limit=2500)
                        self.json({'items': items, 'count': len(items), 'source': 'NASA FIRMS · VIIRS NOAA-20, last 24 hours'})
                    elif name == 'aurora':
                        aurora = getattr(getattr(service.manager, 'explore', None), 'aurora', None)
                        if aurora is None:
                            raise ValueError('The aurora forecast is not available in this session.')
                        bounds = [float(query.get(key, 'nan')) for key in ('s', 'w', 'n', 'e')]
                        self.json(aurora.cells(*bounds))
                    elif name == 'storms':
                        cyclones = getattr(getattr(service.manager, 'explore', None), 'cyclones', None)
                        if cyclones is None:
                            raise ValueError('Tropical cyclone forecasts are not available in this session.')
                        self.json(cyclones.map_layer())
                    elif name in ('seas', 'power'):
                        # Fifth wave (2026-12-19): offshore sites in European seas and power plants inside the view.
                        explore = getattr(service.manager, 'explore', None)
                        source = getattr(explore, 'seas' if name == 'seas' else 'power_plants', None)
                        if source is None:
                            raise ValueError('This layer is not available in this session.')
                        bounds = [float(query.get(key, 'nan')) for key in ('s', 'w', 'n', 'e')]
                        self.json(source.layer(*bounds) if name == 'seas' else source.layer(*bounds, fuel=query.get('fuel', '')))
                    elif name == 'plates':
                        plates = getattr(getattr(service.manager, 'explore', None), 'plates', None)
                        if plates is None:
                            raise ValueError('The plate model is not available in this session.')
                        self.json(plates.layer())
                    elif name == 'radio':
                        radio = getattr(getattr(service.manager, 'explore', None), 'radio', None)
                        if radio is None:
                            raise ValueError('Radio is not available in this session.')
                        bounds = [float(query.get(key, 'nan')) for key in ('s', 'w', 'n', 'e')]
                        # The owner switched this layer on or moved the map: their own request, so their robots.txt
                        # choice applies as it does in chat (access_routes.for_owner_request).
                        from app.execution import execution_scope
                        with execution_scope(explicitly_requested=True):
                            rows = radio.layer_rows(*bounds)
                        service.radio_seen = {row['id']: row for row in rows if row.get('id')}  # what Play may start
                        self.json({'items': [{key: row[key] for key in ('id', 'name', 'latitude', 'longitude', 'country',
                                                                         'language', 'tags', 'codec', 'bitrate', 'frequency',
                                                                         'call_sign', 'working', 'votes')} for row in rows],
                                   'count': len(rows), 'source': 'Radio Browser (radio-browser.info), community directory',
                                   'playing': getattr(service.manager.explore, 'radio_player').status()
                                   if getattr(service.manager.explore, 'radio_player', None) else {}})
                    elif name == 'radio-coverage':
                        radio = getattr(getattr(service.manager, 'explore', None), 'radio', None)
                        if radio is None:
                            raise ValueError('Radio is not available in this session.')
                        self.json(radio.station(query.get('call', ''), query.get('band', '')))
                    elif name in ('netlines', 'wifi'):
                        utilities = getattr(getattr(service.manager, 'explore', None), 'utilities', None)
                        if utilities is None:
                            raise ValueError('This layer is not available in this session.')
                        latitude, longitude = float(query.get('lat', 'nan')), float(query.get('lon', 'nan'))
                        if name == 'wifi':
                            self.json(utilities.connectivity_at(latitude, longitude, float(query.get('radius_km', '2'))))
                        else:
                            bounds = [float(query.get(key, 'nan')) for key in ('s', 'w', 'n', 'e')]
                            value = utilities.sea_lines(*bounds)
                            if float(query.get('zoom', '0')) >= 11 and -90 <= latitude <= 90 and -180 <= longitude <= 180:
                                try:
                                    value['land'] = utilities.lines_around(latitude, longitude, 3.0)
                                except ValueError as exc:
                                    value['land_unavailable'] = str(exc)
                            self.json(value)
                    elif name == 'reach':
                        reach = getattr(getattr(service.manager, 'explore', None), 'reach', None)
                        if reach is None:
                            raise ValueError('Travel reach is not available in this session.')
                        latitude, longitude = float(query.get('lat', 'nan')), float(query.get('lon', 'nan'))
                        minutes = int(float(query.get('minutes', '15')))
                        self.json(reach.around(latitude, longitude, minutes, query.get('mode', 'walk')))
                    elif name == 'gnss':
                        gnss = getattr(service.manager, 'gnss', None)
                        if gnss is None:
                            raise ValueError('GPS interference is not available in this session.')
                        latitude, longitude = float(query.get('lat', 'nan')), float(query.get('lon', 'nan'))
                        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                            raise ValueError('Give a point with lat and lon.')
                        radius = max(50.0, min(float(query.get('radius_km', '460')), 460.0))
                        value = gnss.at(latitude, longitude, radius)
                        self.json({'cells': gnss.grid(latitude, longitude, radius), 'area': value['area'],
                                   'not_refreshed': value['not_refreshed'], 'caveat': value['caveat'], 'source': value['source']})
                    elif name == 'trade':
                        from app.trade_routes import chokepoints
                        self.json(chokepoints(service.manager, getattr(service.manager, 'markets', None)))
                    elif name == 'iss':
                        self.json(service.require_live().iss(track_minutes=95))
                    elif name == 'around':
                        fusion = getattr(service.manager, 'fusion', None)
                        if fusion is None:
                            raise ValueError('Place fusion is not available in this session.')
                        self.json(fusion.around(latitude=float(query.get('lat', 'nan')), longitude=float(query.get('lon', 'nan')),
                                                radius_km=float(query.get('radius_km', '16'))))
                    elif name == 'resources':
                        self.json(manager.resources(query=query.get('query', '')))
                    elif name == 'objects':
                        self.json(service.tool('intelligence_objects', {'since_hours': 72, 'limit': 50}))
                    elif name == 'correlate':
                        self.json(service.tool('intelligence_correlate', {'object_id': query.get('id', '')}))
                    elif name == 'search':
                        self.json(service.tool('intelligence_search', {'query': query.get('query', ''), 'limit': 30}))
                    elif name == 'event':
                        result = service.tool('intelligence_event', {'event_id': query.get('id', '')})
                        self.json(result)
                    elif name == 'frame':
                        result = service.tool('intelligence_camera_frame', {'event_id': query.get('id', '')})
                        content = Path(result['path']).read_bytes()
                        self.respond(200, content, 'image/png' if content.startswith(b'\x89PNG') else 'image/jpeg',
                                     {'X-Frame-Fetched-At': result['fetched_at'], 'X-Frame-Cached': str(result['cached'])})
                    elif name == 'camera/play':
                        self.json(service.tool('intelligence_camera_play', {'event_id': query.get('id', '')}))
                    elif name == 'views':
                        self.json(service.tool('intelligence_views', {'action': 'list'}))
                    else:
                        self.respond(404, b'Not found', 'text/plain')
                except Exception as exc:
                    self.respond(400, json.dumps({'error': str(exc)[:1000]}).encode(), 'application/json')

            def do_POST(self):
                expected = '127.0.0.1:' + str(self.server.server_port)
                route = urlsplit(self.path).path
                if (self.headers.get('Host') != expected or self.headers.get('Origin') != 'http://' + expected
                        or route not in ('/' + service.token + '/views', '/' + service.token + '/radio')):
                    self.respond(403, b'Origin or route not allowed', 'text/plain')
                    return
                if route.endswith('/radio'):
                    # Play a station the radio layer listed (by its id, never an address from the page), or stop.
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 1024 or self.headers.get_content_type() != 'application/json':
                            raise ValueError('Supply a small JSON radio request.')
                        arguments = json.loads(self.rfile.read(length))
                        explore = getattr(service.manager, 'explore', None)
                        player = getattr(explore, 'radio_player', None)
                        if player is None or not isinstance(arguments, dict) or arguments.get('action') not in ('play', 'stop'):
                            raise ValueError('Use play with a listed station, or stop.')
                        if arguments['action'] == 'stop':
                            self.json(player.stop())
                            return
                        station = getattr(service, 'radio_seen', {}).get(str(arguments.get('id') or ''))
                        if station is None:
                            raise ValueError('That station is not on the radio layer now.')
                        status = player.play(station)
                        explore.radio.click(station['id'])
                        self.json({**status, 'station': station['name']})
                    except Exception as exc:
                        self.respond(400, json.dumps({'error': str(exc)[:1000]}).encode(), 'application/json')
                    return
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= 8192 or self.headers.get_content_type() != 'application/json':
                        raise ValueError('Supply a bounded JSON view request.')
                    arguments = json.loads(self.rfile.read(length))
                    if not isinstance(arguments, dict) or arguments.get('action') not in ('save', 'open', 'delete'):
                        raise ValueError('Use save, open or delete for a view.')
                    self.json(service.tool('intelligence_views', arguments))
                except Exception as exc:
                    self.respond(400, json.dumps({'error': str(exc)[:1000]}).encode(), 'application/json')

            def json(self, value):
                self.respond(200, json.dumps(value, allow_nan=False).encode(), 'application/json')

            def respond(self, status, content, mime, extra=None):
                self.send_response(status)
                self.send_header('Content-Type', mime + ('; charset=utf-8' if mime.startswith('text/') else ''))
                self.send_header('Content-Length', str(len(content)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Referrer-Policy', 'strict-origin-when-cross-origin')
                self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                                 # data: is Leaflet's blank tile when a layer unloads; it never reaches the network.
                                 "img-src 'self' blob: data: https://tile.openstreetmap.org https://mesonet.agron.iastate.edu https://gibs.earthdata.nasa.gov "
                                 "https://wms.gebco.net https://tiles.macrostrat.org; "
                                 f"connect-src 'self' {VIDEO_SOURCES}; media-src 'self' blob: {VIDEO_SOURCES}; worker-src 'self' blob:; frame-ancestors 'none'; base-uri 'self'")
                for key, value in (extra or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(content)
        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.httpd.daemon_threads = True
        self.url = f'http://127.0.0.1:{self.httpd.server_port}/{self.token}/'
        self.thread = concurrency.thread(target=self.httpd.serve_forever, name='hayat-world-atlas', daemon=True, context=concurrency.FRESH)
        self.thread.start()

    def place(self, name):
        """Where a typed place is, so the search box can take the map there; found=False when it names none."""
        name = ' '.join(str(name or '').split())[:120]
        coordinates = coordinate_place(name)
        if coordinates is not None:
            return coordinates
        if not name:
            return {'found': False}
        fusion = getattr(self.manager, 'fusion', None)
        try:
            if fusion is not None:
                found = fusion.resolve(name)
            else:
                geocoded = self.require_live().geocode(name)
                if not geocoded:
                    return {'found': False}
                found = {'name': ', '.join(part for part in (geocoded['name'], geocoded.get('region'), geocoded.get('country')) if part),
                         'latitude': geocoded['latitude'], 'longitude': geocoded['longitude']}
        except ValueError:
            return {'found': False}
        return {'found': True, 'name': found['name'], 'latitude': found['latitude'], 'longitude': found['longitude']}

    #: What the atlas may show about "My location": how it was read and how good it is. The network
    #: operator, IP details and anything else the location tool knows stay out of the browser.
    LOCATION_FIELDS = ('method', 'precise', 'accuracy_m', 'accuracy', 'source', 'observed_at',
                       'why_not_precise', 'how_to_get_precise', 'note')

    def my_location(self):
        """This computer's own position for "My location", with how it was read (never the last explored place)."""
        reader = getattr(getattr(self.manager, 'fusion', None), 'my_location', None)
        if reader is None:
            return {'found': False, 'reason': 'This computer\'s location is not available in this session.'}
        try:
            value = reader() or {}
        except ValueError as exc:
            return {'found': False, 'reason': str(exc)[:300]}
        result = {key: value[key] for key in self.LOCATION_FIELDS if value.get(key) not in (None, '')}
        windows = value.get('windows_location') if isinstance(value.get('windows_location'), dict) else {}
        result['windows'] = {key: str(windows[key])[:120] for key in ('status', 'permission') if windows.get(key)}
        try:
            latitude, longitude = float(value['latitude']), float(value['longitude'])
        except (KeyError, TypeError, ValueError):
            return {**result, 'found': False,
                    'reason': value.get('note') or value.get('why_not_precise') or 'No position could be read.'}
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180) or latitude != latitude or longitude != longitude:
            return {**result, 'found': False, 'reason': 'The location service returned an impossible position.'}
        place = value.get('place') if isinstance(value.get('place'), dict) else {}
        return {**result, 'found': True, 'latitude': latitude, 'longitude': longitude,
                'label': str(place.get('label') or '')[:160]}

    def require_live(self):
        live = getattr(self.manager, 'live', None)
        if live is None:
            raise ValueError('Live layers are not available in this session.')
        return live

    #: Live map layers: what each draws, and the widest radius one request may ask for.
    LIVE_LAYERS = {'aircraft': 460.0, 'vessels': 300.0, 'transit': 40.0, 'military': 20000.0, 'sensors': 50.0}

    def live_layer(self, query):
        """Moving things around the map centre for the atlas's live layers (rate-limited and cached upstream).

        'military' is worldwide (every military aircraft broadcasting ADS-B, whatever the map shows);
        'sensors' are the river gauges and citizen air-quality sensors around the centre."""
        kind = query.get('kind', '')
        if kind not in self.LIVE_LAYERS:
            raise ValueError('kind must be aircraft, military, vessels, transit or sensors.')
        latitude, longitude = float(query.get('lat', 'nan')), float(query.get('lon', 'nan'))
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError('lat and lon must be a real map position.')
        radius = max(1.0, min(float(query.get('radius_km', '100')), self.LIVE_LAYERS[kind]))
        live = self.require_live()
        if kind == 'military':
            aviation = getattr(self.manager, 'aviation', None)
            if aviation is None:
                raise ValueError('Aviation data is not available in this session.')
            items = aviation.military()
            return {'kind': kind, 'items': items[:600], 'count': len(items), 'radius_km': None, 'worldwide': True,
                    'source': 'adsb.lol worldwide military feed (ADS-B); aircraft that do not broadcast are absent'}
        if kind == 'sensors':
            value = live.sensors(latitude, longitude, radius)
            items, gaps = value['items'], value['unavailable']
            return {'kind': kind, 'items': items[:400], 'count': len(items), 'radius_km': radius, 'unavailable': gaps,
                    'source': 'USGS river gauges (US); PEGELONLINE water gauges and BfS gamma probes (Germany); '
                              'Sensor.Community citizen air sensors (uncalibrated)'
                              + (f" · not answering now: {', '.join(gaps)}" if gaps else '')}
        items = getattr(live, kind)(latitude, longitude, radius)
        if kind == 'transit':  # the operators actually read for this view
            source = ', '.join(sorted({str(item.get('operator')) for item in items if item.get('operator')})) \
                or 'operators\' live feeds (none covers this view)'
        else:
            source = {'aircraft': 'adsb.lol (ADS-B)', 'vessels': 'Fintraffic Digitraffic AIS (Baltic)'}[kind]
        result = {'kind': kind, 'items': items[:500], 'count': len(items), 'radius_km': radius, 'source': source}
        south, north, west, east = self.VESSEL_COVERAGE
        if kind == 'vessels' and not (south <= latitude <= north and west <= longitude <= east):
            # LiveData.vessels answers [] here without asking anyone: "none" would wrongly suggest an empty sea.
            result['outside_coverage'] = (f'The ship feed covers the Baltic only: centre the map between '
                                          f'{south}–{north}° N and {west}–{east}° E.')
        return result

    #: The map-centre box Digitraffic AIS answers for (LiveData.vessels); outside it no ship source exists.
    VESSEL_COVERAGE = (53, 67, 9, 32)

    def tool(self, name, arguments):
        if self.manager.registry is None:
            raise ValueError('Camera/evidence actions require the normal tool registry.')
        from app.gui_features import run_declared_tool
        result = run_declared_tool(SimpleNamespace(registry=self.manager.registry), name, arguments)
        if not result.success:
            raise ValueError(result.error)
        return result.output

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
