"""Everything HAYAT can do, in plain words, with the tools behind each part.

One catalog serves three readers:

* a beginner, who sees each area, what it is for, phrases to try, and
  whether it is ready or needs a setup step (the "What can HAYAT do?" window);
* HAYAT itself, which answers "what can you do?", "help" and "can you ...?"
  from this catalog and the live registry instead of guessing; and
* the planner, which uses the same words to offer the right tools, so every
  registered tool is reachable from ordinary language.

Every registered tool belongs to an area. A test fails if one does not, so a
tool added later cannot become a power HAYAT has but does not know about.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from typing import Any
from app.revenue_catalog import CATALOG as REVENUE_TOOLS


@dataclass(frozen=True)
class Capability:
    key: str
    title: str
    icon: str
    summary: str
    how: str
    examples: tuple[str, ...]
    #: Exact tool names, or prefixes ending in "*".
    tools: tuple[str, ...] = ()
    #: Words people use for this area; whole words or short phrases.
    keywords: tuple[str, ...] = ()
    #: A window that helps with this area: a HayatGUI method name, "view:<name>" or "studio:<name>".
    opens: str = ""
    opens_label: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


CATALOG: tuple[Capability, ...] = (
    Capability('avatar', 'My animated face and expressions', '☺',
               'A digital face with chat expressions, gestures, eye and head movements, hair motion and voice lip sync. '
               'Displayed emotions do not establish subjective feelings or consciousness.',
               'Open Studios > HAYAT\'s face (live, lip-synced), or its expression library. Ask for an expression, '
               'then say "reset your face" to return to automatic reactions.',
               ('Do you have a face?', 'Smile', 'Wink', 'Nod', 'Show your expressions', 'Reset your face'),
               tools=('avatar_*',), keywords=('avatar', 'face', 'facial', 'expressions', 'emotions', 'smile', 'wink',
                                             'nod', 'gestures', 'movements', 'lip sync'),
               opens='_open_face_library', opens_label='Face expression library'),
    Capability('networking', 'Private networking', '🤝',
               'Find people to contact for a goal (founders, executives, researchers, developers, recruiters) from public '
               'professional sources, organize contacts privately, prepare unsent introductions and track follow-ups.',
               'Open Studios > Private networking > Find people to contact and describe who you want to reach, e.g. "CTOs of '
               'fintech companies in UAE". Save the ones you want to the contact book. '
               'Find professional contacts gives public name/organization sources and team routes. '
               'Select deep for broader bounded discovery, or Public web through Tor for a required local Tor route. '
               'Add facts you know or public professional sources; record contact consent, '
               'inspect matching evidence and review a draft. Nothing is sent automatically.',
               ('Find people to contact: founders of fintech startups in India', 'Find top machine learning researchers in India',
                'Show my private networking contacts', 'Draft an introduction to a saved contact'),
               tools=('networking_*', 'public_contact_search', 'people_find'),
               keywords=('networking', 'saved contacts', 'collaboration', 'introductions', 'people to contact', 'find people',
                         'founders', 'recruiters', 'investors',
                                                 'outreach', 'follow-ups', 'friendship', 'professional network',
                                                 'professional contacts', 'team contacts', 'directory'),
               opens='_open_networking', opens_label='Private networking'),
    Capability('replica', 'Replica app studio', '🧩',
               'Plan and generate original app code with HAYAT, then run local parity, image, contrast, review, brand and listing checkers.',
               'Open Studios > Replica app studio. Choose a project, prepare a workflow and inspect missing prerequisites. '
               'Generate bounded slices with HAYAT, then verify the generated app; deploy prepares a checklist.',
               ('Replica workflows', 'Prepare replica recon in data/work/replica-app',
                'Run replica recon in data/work/replica-app: Plan an original offline task list'),
               tools=('replica_*',), keywords=('replica', 'app studio', 'clone app', 'feature parity', 'brand sweep'),
               opens='_open_replica_workspace', opens_label='Replica app studio'),
    Capability('invention', 'Invention and executive reasoning', '◇',
               'Develop testable ideas with goals, a skeptical critic and saved experiment rounds, then work the '
               'formula out and simulate it.',
               'Open Invention, create a goal and optionally supply numeric acceptance cases, then run bounded cycles. '
               'With cases, Work it out fits standard shapes without a model, unknown constants in a proposal are '
               'fitted, and Simulate sweeps each input, ranks what matters most and runs a Monte Carlo of every case. '
               'Experiment Lab checks declared dimensions and unit scales, converts units, and tests unseen cases '
               'without refitting or changing frozen acceptance cases. Theory proves each case exactly, works out the '
               'units every constant must carry and names the physical constant it matches, derives the law from units '
               'alone, proves properties and claims with sympy, and picks the measurement that tells rival formulas apart.',
               ('Create invention project: design a low-cost water monitor', 'List invention projects',
                'Prefrontal cortex status', 'Dual brain status',
                'Has anyone patented a solar water purifier made from clay?',
                'Check prior art and feasibility for a bicycle that charges a phone from braking'),
               tools=('invention_*', 'prefrontal_cortex_status', 'dual_brain_status'),
               keywords=('invention', 'invent', 'prototype', 'prefrontal', 'dual brain', 'simulate', 'simulation',
                         'prior art', 'patent', 'patented', 'novelty', 'feasibility', 'feasible',
                         'work it out', 'fit a formula', 'sensitivity', 'monte carlo', 'theory', 'proof', 'prove',
                         'derive the law', 'dimensional analysis'),
               opens='view:invention', opens_label='Invention Workbench'),
    Capability('learning_atlas', 'Learning atlas', '◈',
        'Explore twelve fields, find prerequisite gaps, and track your assessed understanding and review dates.',
        'Open Studios → Learning atlas. Select a topic, prepare a lesson or quiz, then press Send.',
        ('Show learning roadmap', 'Show learning atlas', 'Help me understand everything'),
        keywords=('roadmap', 'education', 'understanding', 'understand everything', 'curriculum', 'learning atlas'),
        opens='_open_learning_atlas', opens_label='Learning atlas'),
    Capability(
        'public_intelligence', 'Global intelligence workspace', '🌍',
        'Public feeds, about 43,400 cameras, maps, weather, alerts, space, fires, transit, airspace, typhoons, aurora, tides, airport weather, seas, rivers, radiation, plates, power plants, rocks and travel reach.',
        'Ask "Play live camera in Delaware in chat" for a public stream, then "Pause camera", "Next camera" or "Stop camera". After "Find public cameras in London", say "play" or "play the second one". Dead streams are skipped; London plays clips and New York refreshing stills, labelled as not live. Global intelligence also provides maps, publisher directories, weather and retained evidence. Everyday questions work too: planes over a city, rain tomorrow, earthquakes or storms near a place, space weather, a world brief, and watching a place for a hazard. Also: "next rocket launch", "when can I see the ISS?", "radar over Chicago", "satellite image of Dubai", "fire hotspots near Los Angeles", "directions from Detroit to Ann Arbor", "bike share near Paris", "what plane is UAE1". It also watches the world as one picture: military aircraft that broadcast, emergency squawks, '
        'what flew near a place at a given time, conflict and attack reports merged across outlets and marked CONFIRMED, LIKELY, UNVERIFIED or '
        'FALSE/CONTRADICTED, what was near an event before and after it, unusual patterns, official maritime security warnings, ports, and '
        'identifying the aircraft, ships, vehicles, landmarks, weather or smoke a public camera shows (never people). '
        'And: typhoons and cyclones worldwide (JTWC beside NHC), the chance of seeing the northern or southern lights tonight, '
        'high and low tide times on US coasts, and an airport\'s METAR and TAF in plain words. '
        'And: offshore wind farms, oil and gas platforms, shipwrecks and dumped munitions in European seas, water levels on '
        'German rivers, the gamma dose rate in Germany, which tectonic plate a place is on and the nearest boundary, power '
        'plants near a place or in a country, the rocks under a place, how far you can walk, cycle or drive in a given time, '
        'USGS river cameras, and a credited aircraft photo once you set a research contact.',
        ('Play live camera in Delaware in chat', 'Next camera', 'Stop camera', 'Show global intelligence', 'Open world atlas', 'Find public cameras in London', 'Which planes are flying over Dubai?', 'Will it rain in Lahore tomorrow?', 'Any earthquakes near Tokyo right now?', 'Give me a world brief', 'Watch Istanbul for earthquakes', 'Show camera directories', 'Recall intelligence knowledge about floods', 'Analyze intelligence in Europe', 'Refresh intelligence feeds',
         'What new sources did you find?', 'Discover new camera sources', 'When is the next rocket launch?', 'When can I see the ISS?',
         'Show me the weather radar over Chicago', 'Satellite image of Dubai', 'Any fire hotspots near Los Angeles?',
         'Directions from Detroit to Ann Arbor', 'Bike share near Paris', 'What plane is UAE1?', 'Deep look at Denver',
         'Deep analysis of Chicago', 'Which fires are growing near Los Angeles?', 'Where are the buses in Toronto?',
         'Is there GPS jamming near Gdansk?', 'Can I fly a drone in Washington DC?', 'Show fire perimeters near Fresno',
         'Any orca sightings near Friday Harbor?', 'Street view of the Eiffel Tower', 'Test the public cameras',
         'Are the cameras in Delaware working?', 'How high is La Paz above sea level?', 'Is Miami in the hurricane cone?', 'Data centres near Frankfurt', 'Are there licence plate readers near Atlanta?',
         'Show military aircraft worldwide', 'What aircraft were near Detroit at 14:20?', 'What conflicts are active worldwide?',
         'Show major events over the last 24 hours', 'What official sources confirm this attack?', 'Any piracy warnings?',
         'Are ships being attacked in the Red Sea?', 'Identify what is on the camera near Dover', 'Search intelligence for port of Rotterdam',
         'Can I see the northern lights in Tromsø tonight?', 'When is high tide in Boston?', 'METAR for KJFK',
         'Where is the typhoon heading?', 'Offshore wind farms near Aberdeen', 'Water level of the Rhine at Cologne',
         'Radiation levels in Munich', 'Which tectonic plate is Tokyo on?', 'Nuclear power plants in France',
         'What rock is under Edinburgh?', 'How far can I walk in 15 minutes from Alexanderplatz?',
         'What is the air quality in Delhi right now?', 'Museums in Vienna', 'Vegan restaurants in Porto', 'Hotels near the Eiffel Tower', "What's in the news today?"),
        tools=('intelligence_*', 'discovery_*', 'space_launches', 'satellites_overhead', 'satellite_pass', 'aircraft_info', 'weather_map',
               'satellite_image', 'fire_hotspots', 'fire_clusters', 'route_directions', 'bike_share', 'traffic_count',
               'transit_vehicles', 'gps_interference', 'airspace_check', 'fire_perimeters', 'whale_sightings', 'street_photo',
               'place_elevation', 'tropical_cyclones', 'mapped_infrastructure', 'plate_readers',
               'aurora_forecast', 'tide_times', 'airport_weather', 'offshore_sites', 'water_levels', 'radiation_levels',
               'tectonic_plates', 'power_plants', 'geology_at', 'travel_reach', 'air_quality', 'weather_forecast', 'place_guide', 'news_headlines'), keywords=('global intelligence', 'news', 'headlines', 'travel guide', 'restaurants', 'museums', 'hotels', 'sights', 'things to do', 'places to eat', 'discovery', 'new sources', 'discover', 'intelligence feeds', 'intelligence alerts',
            'osiris', 'earthquake', 'natural events', 'space weather', 'watch region', 'zoom', 'pan', 'world situation', 'event revisions', 'cctv', 'webcam', 'camera', 'street map', 'world atlas', 'weather', 'source recall', 'planes', 'flights', 'air traffic', 'forecast', 'rain', 'storm', 'hurricane', 'wildfire', 'flood', 'world brief',
            'rocket', 'launch', 'satellite', 'iss', 'space station', 'radar', 'directions', 'route', 'bike share', 'fire hotspots', 'traffic',
            'deep look', 'sitrep', 'situation report', 'growing fires', 'buses', 'trams', 'public transport', 'gps jamming', 'elevation', 'above sea level', 'hurricane cone', 'tropical storm forecast', 'data centres', 'dams', 'military bases', 'plate readers', 'alpr',
            'gps interference', 'spoofing', 'drone', 'no fly zone', 'airspace', 'tfr', 'fire perimeter', 'whales', 'orca',
            'street view', 'street photo', 'test cameras', 'cameras working', 'broken cameras', 'military aircraft',
            'military aviation', 'squawk', 'emergency squawk', 'conflicts', 'conflict', 'attack', 'airstrike', 'explosion', 'osint',
            'confirmed', 'unverified', 'correlate', 'maritime', 'piracy', 'shipping threats', 'red sea', 'port of', 'identify',
            'aurora', 'northern lights', 'southern lights', 'kp index', 'tide', 'tides', 'high tide', 'low tide', 'tide times',
            'metar', 'taf', 'airport weather', 'flight category', 'ifr', 'vfr', 'typhoon', 'cyclone', 'jtwc',
            'offshore', 'wind farm', 'oil rig', 'oil platform', 'shipwreck', 'wreck', 'dumped munitions', 'water level', 'river level',
            'pegel', 'gauge', 'radiation', 'gamma dose', 'dose rate', 'tectonic plate', 'plate boundary', 'fault line',
            'power plant', 'power station', 'nuclear plant', 'coal plant', 'solar farm', 'geology', 'bedrock', 'rocks under',
            'isochrone', 'how far can i walk', 'travel time area', 'river cameras', 'aircraft photo',
            'air quality', 'aqi', 'air pollution', 'smog', 'pm2.5', 'pm10'),
        opens='_open_intelligence', opens_label='Global intelligence',
    ),
    Capability(
        'radio_connectivity', 'Radio, electricity and connectivity', '📻',
        'Radio stations near a place with frequencies, U.S. call signs, channels and coverage, listening to a station, electricity access, and mapped Wi-Fi, masts, cables and power lines.',
        'Ask "radio stations near Lahore", "radio stations called Jazz FM", or "what is the frequency of WAMU" for a U.S. '
        'station\'s FCC licence: frequency or channel, class, transmitter, power and the area its signal covers. '
        '"Play BBC Radio 4" listens through HAYAT\'s own audio player, and "stop the radio" ends it. The station directory '
        '(Radio Browser) closes its API to robots, so HAYAT uses it only for what you ask, and only when Research access is set '
        'to skip robots.txt for your own requests. "Is there electricity in Chad?" gives the share of people with power '
        'and the power plants nearby. "Free Wi-Fi near Alexanderplatz" and "cell towers near Leeds" list what OpenStreetMap '
        'has mapped: mapped infrastructure, not a coverage map. On the atlas: radio stations, night lights, undersea cables '
        'and pipelines, and power and telecom lines.',
        ('Radio stations near Lahore', 'What is the frequency of WAMU?', 'Play BBC Radio 4', 'Stop the radio',
         'Is there electricity in Chad?', 'Free Wi-Fi near Alexanderplatz', 'Cell towers near Leeds'),
        tools=('radio_stations', 'radio_station', 'radio_play', 'radio_stop', 'electricity_access', 'connectivity_near'),
        keywords=('radio', 'radio station', 'fm', 'am radio', 'frequency', 'call sign', 'broadcaster', 'listen to radio',
                  'tune in', 'electricity', 'power supply', 'electrification', 'wifi', 'wi-fi', 'hotspot', 'cell tower',
                  'mobile mast', 'telecom mast', 'mobile signal', 'internet access', 'undersea cable', 'power line'),
        opens='_open_intelligence', opens_label='Global intelligence',
    ),
    Capability(
        'markets', 'Markets & Trade Center', '📈',
        'Crypto and stocks streamed live, charts with expected ranges and a measured track record, world events by industry, '
        'alerts. Read-only: it never trades.',
        'Ask "bitcoin price", "show me the ETH chart for the week", "biggest crypto gainers today", "bitcoin fees" or "eth gas", '
        '"add solana to my watchlist", or "alert me when bitcoin goes above 90000". Open the Trade Center for the full market. '
        'Stocks too: "apple stock price", "how are stocks doing". "Bitcoin forecast" gives expected ranges with HAYAT’s own '
        'track record, never a promise. "Will bitcoin go up next year" or "bitcoin possibilities" measures every period from '
        '1 hour to 1 year; "compare my watchlist over a month" ranks markets. "Which signals work for bitcoin" tests ten '
        'signals on its own past and says which survive the luck test; "what drives bitcoin" shows what it moves with and '
        'splits today’s move. The Trade Center has a 3D view of markets, odds and links. "Which markets are affected by '
        'today’s events" lines events up with industries. The Trade Center’s page World prices has 45 metals, fuels, farm goods, currencies and '
        'share indexes in one table, each with a chart. Exchange rates and the prices of gold, oil and other raw materials: '
        '"100 dollars in rupees", "gold price in Dubai", "is the euro up this week?", "tell me when gold goes above 3700". '
        '"Buy", "sell", "swap" or "send" crypto or stocks is always stopped and explained.',
        ('Bitcoin price', 'How much is ETH?', 'Show me the bitcoin chart', 'Biggest crypto gainers today', 'Bitcoin order book',
         'Bitcoin fees', 'ETH gas', 'Web3 stats', 'Add solana to my watchlist', 'Alert me when bitcoin goes above 90000',
         'Apple stock price', 'How are stocks doing?', 'Bitcoin forecast', 'Which markets are affected by today’s events?',
         'What are the chances bitcoin goes up this week?', 'Why is NVDA down?', 'How is world trade?',
         'When is the next fed meeting?', 'Any rumors about NVDA?', 'Will bitcoin go up next year?',
         'Compare my watchlist over a month', 'Which signals work for bitcoin?', 'What drives bitcoin?',
         'Give me a full bitcoin brief', 'How good have your market predictions been?',
         'How are big funds positioned in bitcoin futures?', 'How does bitcoin react to earthquakes?',
         'Is the news about nvidia negative?', 'Convert 100 dollars to rupees', 'What is the gold price in Dubai?',
         'Is the euro up this week?', 'How is the stock market doing?', 'Is the stock market open today?', 'Show me the gold chart for the year',
         'Open world prices'),
        tools=('market_*', 'currency_convert', 'commodity_price', 'stock_index'), keywords=('exchange rate', 'stock market', 'dow jones', 'nasdaq', 'currency', 'dollars', 'rupees', 'euro', 'gold price', 'oil price', 'commodity', 'crypto', 'bitcoin', 'btc', 'ethereum', 'eth', 'coin', 'token', 'price', 'chart',
            'order book', 'trade center', 'trading', 'market', 'watchlist', 'price alert', 'gas', 'fees', 'mempool', 'web3',
            'blockchain', 'solana', 'dogecoin', 'stock', 'stocks', 'shares', 'forecast', 'outlook', 'prediction', 'industry',
            'sector', 'live price', 'scenarios', 'chances', 'odds', 'probability', 'analysis', 'why is', 'world trade',
            'shipping', 'chokepoint', 'trade routes', 'fed meeting', 'fomc', 'economic calendar', 'earnings', 'jobs report',
            'rumor', 'rumors', 'rumour', 'rumours', 'market news', 'crypto news', 'headlines', 'possibilities', 'time period',
            'long term', 'next year', 'next month', 'signals', 'backtest', 'predictable', 'correlated', 'correlation',
            'drives', 'what moves', '3d'),
        opens='_open_markets', opens_label='Trade Center',
    ),
    Capability(
        'accounts', 'Accounts & sign-in', '🔑',
        'Connect your own Google, Microsoft, GitHub, LinkedIn, Notion and Slack accounts, then read your mail, calendar, files, '
        'repositories and channels. Sending or creating anything waits for your confirmation.',
        'Open Studios → Accounts & sign-in and pick a way to sign in, easiest first: a code you approve on the provider’s '
        'page, your browser, or a pasted token. HAYAT never sees your password. Then ask "check my gmail", "my outlook '
        'calendar", "my github notifications", "search notion for invoices" or "which accounts are connected?".',
        ('Check my gmail', 'Which accounts are connected?', 'My outlook calendar', 'My github notifications',
         'Search notion for invoices', 'Connect my google account'),
        tools=('account_*',), keywords=('account', 'accounts', 'sign in', 'sign-in', 'login', 'log in', 'connect', 'gmail',
            'outlook', 'google calendar', 'onedrive', 'google drive', 'github', 'notion', 'slack', 'linkedin', 'webhook', 'oauth',
            'token', 'inbox'),
        opens='_open_accounts', opens_label='Accounts & sign-in',
    ),
    Capability(
        'jobs', 'Jobs & applications', '💼',
        'Search public jobs, compare CV evidence, simulate skills and plan practice in Career radar. Track applications '
        'and conditional interview forecasts. Sending requires your confirmation.',
        'Say "read my CV from C:\\path\\cv.pdf" (or use Studios → Jobs), then "find data analyst jobs", "show my job matches", '
        '"show job 12", "what should I learn", "find hidden jobs at Stripe", "what are my chances", "prepare an application for '
        'job 12" and "send my application for job 12". Say "I will relocate" to keep on-site roles elsewhere. Every few hours '
        'HAYAT searches on its own and tells you about strong matches; it never sends an application without your confirmation.',
        ('Find python jobs', 'Show my job matches', 'What should I learn', 'Find hidden jobs at Stripe',
         'What are my chances', 'Prepare an application for job 3', 'Show my career radar'),
        tools=('job_*',), keywords=('jobs', 'career', 'cv', 'resume', 'résumé', 'job application', 'job applications',
            'my applications', 'apply for', 'apply to job', 'cover letter', 'vacancy', 'vacancies', 'hiring', 'recruiter',
            'job matches', 'job search', 'remote jobs', 'what to learn', 'what should i learn', 'skills to learn',
            'learning plan', 'skill gap', 'hidden jobs', 'careers page', 'company jobs', 'my chances', 'response rate',
            'reply rate', 'my odds', 'relocate', 'willing to relocate', 'career radar', 'job skill scenario', 'job search strategy'),
        opens='_open_jobs', opens_label='Jobs',
    ),
    Capability(
        'web3', 'Web3 explorer & agentic web', '⛓',
        'Blockchain networks, blocks, any address, transaction or ENS name, DeFi totals, and how ready a website is '
        'for AI agents (Web 4.0). Read-only: nothing is signed or sent.',
        'Ask "look up vitalik.eth", paste a Bitcoin or Ethereum address or transaction hash, "latest bitcoin blocks", '
        '"bitcoin hashrate", "lightning network", "layer 2 gas", "how much is locked in DeFi" or "biggest stablecoins". '
        'For the agentic web: "is stripe.com ready for AI agents?" or "does nytimes.com block AI crawlers?". '
        'Open the Web3 explorer for networks, live blocks, the explorer, DeFi and the agent-web check.',
        ('Look up vitalik.eth', 'Watch vitalik.eth', 'Latest bitcoin blocks', 'Bitcoin hashrate', 'Lightning network', 'Layer 2 gas',
         'How much is locked in DeFi?', 'Biggest stablecoins', 'Is stripe.com ready for AI agents?',
         'Does nytimes.com block AI crawlers?'),
        tools=('web3_*', 'web4_*'), keywords=('web3', 'web 3.0', 'web 4.0', 'web4', 'agentic web', 'explorer', 'address',
            'address balance', 'watch address', 'watched addresses', 'transaction', 'tx', 'ens', 'block', 'blocks', 'hashrate', 'mining', 'lightning', 'layer 2', 'l2',
            'optimism', 'zksync', 'defi', 'tvl', 'stablecoin', 'llms.txt', 'ai crawlers', 'gptbot', 'agent card', 'mcp'),
        opens='_open_web3', opens_label='Web3 explorer',
    ),
    Capability(
        "chat", "Talk and get answers", "💬",
        "Ask anything in your own words, in English, Hinglish, Hindi, Urdu, Arabic or Telugu. HAYAT answers with an AI "
        "model on this computer: quick when you chat, careful when it matters.",
        "Type in the box at the bottom and press Send, or press Enter. You can also ask ChatGPT, Claude or Gemini a "
        "single question once you connect them. The Speed button beside the box chooses Auto, Fast, "
        "Medium or Deep; casual talk stays quick in every setting, and \"think harder\" gets more thought for one "
        "message. \"Ask Claude: ...\" sends just that question through Studios -> Connected AI.",
        ("Explain how compound interest works, simply",
         "Help me write a polite message asking for a day off",
         "Fast mode", "Ask Claude: what is a good name for a bakery?", "kya haal hai bhai"),
        keywords=("explain", "answer", "question", "write", "summarise", "summarize", "chat", "talk", "advice",
                  "idea", "ideas", "help me write", "fast mode", "deep mode", "speed", "chatgpt", "claude", "gemini",
                  "hinglish", "hindi", "urdu", "telugu"),
    ),
    Capability(
        "voice", "Talk out loud", "🎙",
        "Speak to HAYAT and hear it answer, with push-to-talk, hands-free listening, or wake words: it answers to "
        "\"Hayat\" and \"Jarvis\", in English, Hindi, Urdu, Arabic and Telugu.",
        "Press Start voice below the chat. Hold Ctrl+Space to talk, or say \"listen for Jarvis\" and then just say "
        "\"Jarvis, ...\" or \"Hayat, ...\". Saying only the name gets \"Yes?\" and, if you were away, what happened. "
        "Choose how it talks with \"warm and conversational\", \"calm and professional\" or \"expressive and "
        "energetic\", and teach a word with \"pronounce Mohsin as Moh-sin\". It knows your voice from other people's "
        "and from its own (\"learn my voice\", then \"only listen to me\"), stays out of conversations between other "
        "people, and saves news for a pause.",
        ("Start voice", "Listen for Jarvis", "Always listen", "Use the male voice", "Calm and professional",
         "Stop listening"),
        keywords=("voice", "speak", "microphone", "mic", "listen", "hear", "out loud", "say it", "wake word", "jarvis",
                  "hey hayat", "always listen", "male voice", "female voice", "accent", "speaking style", "tone",
                  "pronounce", "pronunciation", "sound human", "my voice", "only listen to me", "other people",
                  "someone else talking"),
        opens="studio:voice", opens_label="Voice settings",
    ),
    Capability(
        "research", "Search the internet", "🔎",
        "Look things up on the web, read pages and papers, and report back with sources you can check.",
        "Ask a question about something current, or start with \"Research ...\". Searches run in the "
        "background and report back when done. Figures about countries and towns come from the World Bank, Our World in Data and "
        "Wikidata, and a figure of every country can be shown on a map.",
        ("Research the best laptop under 800 dollars",
         "What is the latest version of Python?",
         "Find research papers about sleep and memory",
         "What does the research say about intermittent fasting?",
         "Is GitHub down?",
         "What is India's GDP?",
         "Which countries have the most people?",
         "How many people live in Nairobi?",
         "Show life expectancy around the world on a map",
         "How many people die of malaria each year?",
         "Where does the world's electricity come from?"),
        tools=("web_search", "wide_web_search", "onion_research", "onion_navigate", "onion_sites", "tor_web_research", "research_browser_handoff", "research_topic", "public_web_fetch", "public_api_get", "public_download", "bounded_crawl",
               "page_read", "capture_web_page", "page_data", "page_data_save", "github_research", "open_source_search", "paper_research", "learn_public_document",
               "public_document_learning_status", "track_public_source", "check_public_source_change",
               "public_source_profile", "public_person_research", "public_data_sources", "public_data_search", "public_indicator_read",
               "mcp_zero_cost_web_research", "tax_authorities", "state_agencies",
               "research_access_check", "research_access_history", "research_access_settings", "chemical_compound", "site_status", "country_figures", "world_statistics"),
        keywords=("research", "search", "internet", "web", "online", "latest", "news", "look up", "find out",
                  "paper", "papers", "studies", "evidence", "github", "source", "sources", "current", "today",
                  "molecular weight", "chemical formula", "compound", "pubchem", "gdp", "population", "countries", "life expectancy", "inflation rate", "unemployment rate", "statistic", "statistics", "deaths per year", "people die of", "electricity come from", "our world in data"),
        opens="_open_searches", opens_label="Searches",
    ),
    Capability(
        "memory", "Remember and recall", "🧠",
        "Keep what you tell it and what it learns, bring it back when it matters, and keep a running understanding "
        "of what you are doing, what worked before and what is likely next.",
        "Tell it something to remember, or ask what it knows. Ask \"what am I working on?\" or \"where did we leave "
        "off?\". Open Memory in the left bar to browse.",
        ("Remember that my sister's birthday is on 12 May",
         "What do you remember about my project?",
         "What do you know about solar panels, and where did you learn it?",
         "Where did we leave off?", "What have you learned from mistakes?",
         "How connected is your memory network?",
         "Import my ChatGPT history from D:/Downloads/chatgpt-export",
         "Forget what I told you about my old address",
         "How reliable are your answers, by my verdicts?", "What are my goals?"),
        tools=("recall_memory_page", "knowledge_search", "knowledge_conflicts", "explain_knowledge",
               "export_knowledge", "import_knowledge", "situation_report", "memory_network", "import_chat_history",
               "memory_forget_find", "memory_forget", "memory_forget_matching", "self_review_report", "conversation_topics",
               "dialogue_state", "cognitive_development", "memory_retention", "cognitive_scorecard", "forecast_ledger", "usefulness_report"),
        keywords=("remember", "memory", "recall", "know", "knowledge", "forget", "remind me what",
                  "leave off", "working on", "situation", "learned from", "next", "memory network",
                  "neural connections", "neurons", "topics", "talked about", "development stage", "scorecard",
                  "retention", "forecast record"),
        opens="_open_knowledge", opens_label="Knowledge Library",
    ),
    Capability(
        "files", "Files and documents", "📁",
        "Find your own files by name, kind, date or the words inside them, open them, read, write and organise files, and make PDF or Word documents.",
        "Name the file or folder, or drag a file onto the window for HAYAT to read. After a search say \"open the second one\", \"show it in its folder\" or \"summarise the first one\".",
        ("Make a PDF of my meeting notes",
         "What's in my Downloads folder?",
         "Find files with 'invoice' in the name",
         "Where is my CV?",
         "What did I download today?",
         "Which of my files mention solar panels?",
         "Show me my latest screenshots"),
        tools=("list_folder", "read_file", "write_file", "append_file", "create_folder", "copy_file", "move_file",
               "delete_file", "search_files", "file_exists", "get_file_info", "write_pdf", "write_docx",
               "open_project_folder", "download_public_file", "read_editable_file", "save_edited_file", "edit_file", "write_spreadsheet", "write_presentation", "read_document_for_edit", "read_spreadsheet_for_edit", "edit_document_text", "edit_spreadsheet_cells",
               "calculate", "zip_folder", "extract_zip", "find_my_files", "open_my_file"),
        keywords=("file", "files", "where is my", "folder", "document", "pdf", "word", "docx", "save", "read", "rename",
                  "download", "copy", "move", "delete", "latest screenshots", "my screenshots"),
    ),
    Capability(
        "text_analysis", "Analyze text", "🔤",
        "Measure a text's readability, key words, tone and parts of speech, from pasted text or a file, on this computer.",
        "Say \"sentiment of: …\", \"how readable is notes.md\" or \"keywords in report.txt\". \"Set up language tools\" "
        "downloads NLTK's language data once (about 22 MB) so every part is exact.",
        ("Sentiment of: I love this phone but the battery is awful", "How readable is docs/network.md",
         "Keywords in notes.txt", "Set up language tools"),
        tools=("text_analyze", "text_tools_setup"),
        keywords=("sentiment", "readability", "readable", "keywords", "tone", "word count", "text analysis", "nltk"),
    ),
    Capability(
        "charts", "Draw charts", "📊",
        "Turn figures into a line, bar or pie chart in the chat: figures you type, a CSV or Excel file, or figures I look up. I plot functions too.",
        "Write the names and the figures: \"make a pie chart: rent 800, food 300, fun 150\". Name a file to draw from it: \"chart revenue by month from sales.csv\". The picture can be opened in full size, copied, or shown "
        "in its folder. Without figures, say what it is about, \"draw a chart of the tallest buildings in the world\": I read them from a table on the web and name the page. Prices have their own charts: "
        "\"show me the gold chart for the year\".",
        ("Make a pie chart: rent 800, food 300, fun 150", "Make a bar chart: Monday 5, Tuesday 8, Wednesday 3", "Draw a chart of the tallest buildings in the world", "Plot y = x^2 - 3x from -2 to 5"),
        tools=("draw_chart", "plot_function", "chart_from_web"),
        keywords=("bar chart", "pie chart", "line chart", "graph", "plot", "draw a chart", "make a chart", "histogram", "diagram of figures"),
    ),
    Capability(
        "tables", "Ask your spreadsheets", "🧮",
        "Answer questions about your own Excel, CSV or JSON tables with exact figures: totals, rankings, changes over time, differences and links.",
        "Name the file, or attach it, and ask as you would ask a colleague: \"which region sold most in sales.xlsx?\". Then go on: \"and by month?\", \"only for the North\", \"as a chart\". Every figure is counted on all rows "
        "on this computer; \"show the calculation\" gives the query. \"Analyse sales.xlsx\" gives an overview with what stands out. I also look for the rule behind a table: \"find the rule behind readings.csv\", \"what do the returned orders in orders.csv have in common?\". "
        "I try thousands of rules, keep only those that fit every row, and say so when the table does not decide. The file is only read.",
        ("Total sales by month in sales.xlsx", "Which product sold most in my sales spreadsheet?", "Analyse expenses.csv", "Is the difference between the two groups in trial.csv real?", "Chart average price by month from sales.xlsx",
         "What do the returned orders in orders.csv have in common?"),
        tools=("table_question", "find_rule"),
        keywords=("rule behind", "have in common", "spreadsheet", "spreadsheets", "excel", "csv", "tsv", "xlsx", "xlsm", "workbook", "rows", "columns", "by month", "average by", "total by", "correlation", "pivot table"),
        opens="_open_scientific_workbench", opens_label="Scientific Workbench",
    ),
    Capability(
        "media", "Make images and videos", "🎨",
        "Create images, download and play videos in chat, edit clips, and create local preview links.",
        "Describe what you want, or press Create image. Everything runs on this computer.",
        ("Create an image of a sunset over mountains",
         "Make a short video of ocean waves",
         "Describe what happens in this video",
         "Play this YouTube video, then make three clips from it",
         "Trim the second clip from 5 to 20 seconds",
         "Create a link for that video"),
        tools=("generate_image", "generate_video", "image_generation_status", "image_generation_history",
               "video_generation_history", "image_gallery", "image_preview", "rate_generated_media", "video_analyze",
               "video_tools_status", "inspect_video_link", "download_video", "analyze_video_clips",
               "search_play_video", "create_video_clip", "make_video_clips", "video_preview", "play_video", "assess_video", "video_player_control", "edit_video_clip", "share_video_result",
               "media_quality_learning_status"),
        keywords=("image", "picture", "photo", "draw", "art", "logo", "wallpaper", "video", "animation", "gallery",
                  "clips", "clipping", "viral", "reels", "shorts", "youtube"),
        opens="view:gallery", opens_label="Gallery",
    ),
    Capability(
        "senses", "See through the camera and screen", "👁",
        "Look through the webcam or at your screen and say what is there, including reading text.",
        "Ask it to look, or press Eye. The camera only turns on when you ask, and never in privacy mode.",
        ("Turn on the camera and tell me what you see",
         "What's on my screen right now?",
         "Read the text in the picture I copied",
         "Read the text in this screenshot",
         "Describe the image D:/photos/receipt.png"),
        tools=("camera_*", "my_camera_*", "screen_read*", "people_status", "detect_people", "display_status", "display_screenshot", "describe_screen", "describe_image",
               "clipboard_analyze_image", "read_text_from_image", "ocr_status", "enhance_low_light",
               "sensory_fusion_status", "move_active_window_to_display"),
        keywords=("camera", "webcam", "see", "look", "screen", "screenshot", "display", "monitor", "eye", "watch",
                  "image", "picture", "photo", "ocr", "read text", "scan", "extract text",
                  "night vision", "low light", "brighten", "dark photo", "too dark"),
    ),
    Capability(
        'image_files', 'Image files and source evidence', '▧',
        'Inspect technical image metadata, compare local duplicates, make a plain background transparent and verify '
        'exact copies on public source pages.',
        'Open Studios → Local image tools for offline inspection/comparison. For publication evidence, use Searches → '
        'Image research, or provide a quoted local image path and a public page in chat. Hash discovery checks '
        'Wikimedia Commons only; it is not an exhaustive web search. Photos are not uploaded or used to identify people.',
        ('Check local image toolkit', 'Inspect local image "D:/photos/source.png"',
         'Compare local images "D:/photos/source.png" and "D:/photos/copy.png"',
         'Find image copies on the web for "D:/photos/source.png"',
         'Remove the background from "D:/photos/product.png"'),
        tools=('local_image_inspect', 'local_image_compare', 'local_image_toolkit_status',
               'local_image_remove_background', 'image_source_search', 'image_source_check_page'),
        keywords=('local image', 'local images', 'local image toolkit', 'image tools', 'image copies', 'image sources',
                  'duplicate images', 'image metadata', 'phash', 'exif', 'remove background', 'transparent background'),
        opens='_open_local_image_tools', opens_label='Open local image tools',
    ),
    Capability(
        "owner_check", "Confirm it's really you", "🔐",
        "Ask Windows Hello to check your fingerprint, face or PIN before a sensitive step. Windows keeps the "
        "biometric and answers only yes or no; HAYAT never sees it, and only you are enrolled.",
        "Say the word, or HAYAT asks at the moment it matters. If Hello isn't set up, it tells you how to add it "
        "in Windows Settings. It confirms you are present; it never looks anyone up.",
        ("Confirm it's me with Windows Hello",
         "Is Windows Hello set up on this machine?",
         "Prove it's me before a sensitive step"),
        tools=("verify_owner_present", "owner_verification_status"),
        keywords=("windows hello", "verify me", "confirm it's me", "confirm its me", "owner check", "prove it's me",
                  "fingerprint", "face unlock", "pin", "biometric", "am i verified"),
    ),
    Capability(
        "people_recognition", "Recognise people you enrol", "🧑",
        "Recognise only the people you enrol with their consent, in your own photos, and flag faces you haven't "
        "enrolled. Sensitive templates use Windows account encryption; close ties stay unnamed. Nobody is looked up online.",
        "Open Studios → Enrolled people (local), choose a local image and explicitly confirm consent before enrollment. "
        "Compare against your gallery; cosine scores are not identity probabilities. Forget removes local templates. "
        "Needs verified OpenCV models ('set up face recognition' downloads them manually).",
        ("Enroll Sam's face for recognition",
         "Which of my enrolled people is in this picture?",
         "Who is enrolled for face recognition?",
         "Forget the enrolled person Sam",
         "Set up face recognition"),
        tools=("face_enroll", "face_recognize", "face_list_enrolled", "face_forget", "face_clear_all",
               "face_recognition_status", "face_models_setup"),
        keywords=("face recognition", "recognise face", "recognize face", "enroll", "enrol", "enrolled people",
                  "who is in this photo", "face gallery", "forget person",
                  "set up face recognition", "face models"),
    ),
    Capability(
        "computer", "Use apps and the computer", "🖱",
        "Open programs, Windows' settings pages and HAYAT's own windows by name, press buttons and menus, type into boxes, read a "
        "window, use the clipboard, list devices, and find where the computer is.",
        "Say which app and what to do; the name in your Start menu is enough. Risky actions ask you first. Command windows and "
        "administration tools stay with you. Location comes from Windows location, or roughly from your internet address, and it "
        "always says which.",
        ("Open Notepad and write a shopping list", "Open Chrome", "Open Bluetooth settings", "Open the Trade Center", "Show me Nairobi on the map", "Click the Save button in notepad",
         "What buttons are in the calculator app?", "Press Ctrl+S in Notepad", "Copy 'see you at 5' to the clipboard",
         "List my devices", "Where am I right now?"),
        tools=("computer_*", "ui_read", "ui_elements", "ui_click", "ui_type", "ui_keys", "open_by_name", "launch_application", "close_application",
               "discover_applications", "application_state", "notepad_edit", "clipboard_read_text", "clipboard_write_text", "clipboard_status",
               "list_devices", "device_location"),
        keywords=("open", "launch", "start the program", "app", "application", "program", "settings page", "click", "type", "mouse", "keyboard", "shortcut", "hotkey",
                  "notepad", "chrome", "clipboard", "close", "devices", "device", "usb", "bluetooth",
                  "plugged in", "location", "located", "loaction", "where am i", "where are we", "gps"),
    ),
    Capability(
        "computer_basics", "Volume, lock and battery", "🔊",
        "Turn the sound up, down or off, lock the computer, and read how full its battery is.",
        "Say it as you would to a person. The answer says what Windows reports afterwards. The computer is locked only when you ask for it yourself, "
        "here or from your phone; unlocking stays with you and Windows. \"Mute\" alone is HAYAT's own voice while that is on.",
        ("Turn the volume up", "Volume 30", "Mute the computer", "How loud is it?", "Lock my computer", "How much battery is left?", "Is it charging?"),
        tools=("volume_read", "volume_set", "lock_computer", "battery_status"),
        keywords=("volume", "louder", "quieter", "loud", "mute", "unmute", "speakers", "lock", "lock screen", "battery", "charging", "charged"),
    ),
    Capability(
        "wifi_sensing", "Wi-Fi sensing (CSI)", "📶",
        "Connect a Wi-Fi channel state information (CSI) device, check it is live, record it, and sense movement.",
        "Plug in an ESP32 running ESP32-CSI-Tool or esp-csi and say \"connect CSI\", or send CSI over UDP from "
        "your own network. Windows gives no CSI from the built-in card, so without a device it reads signal "
        "strength and says so. Calibrate once in a still room for dependable movement answers. Add \"with the "
        "camera\" to cross-check movement; the camera opens only for that check. Studios > Wi-Fi sensing shows it "
        "live.",
        ("Connect CSI", "Is CSI connected?", "Is anyone moving? Check the Wi-Fi sensing",
         "Is anyone moving? Check Wi-Fi sensing with the camera too", "Calibrate CSI", "Show CSI recordings"),
        tools=("csi_*", "sensing_*"),
        opens="_open_sensing", opens_label="Wi-Fi sensing",
        keywords=("csi", "channel state", "channel state information", "wifi sensing", "wi-fi sensing", "esp32",
                  "subcarrier", "rssi", "motion sensing", "presence"),
    ),
    Capability(
        "home_network", "Home network & router", "📡",
        "See the Wi-Fi router you are connected to, its signal and health, nearby Wi-Fi networks, and the devices on your network.",
        "Ask about your router or internet. HAYAT reads Windows and the router's own status page (only the router, "
        "never a password) and changes nothing. Device names need the IEEE maker list, downloaded once when you ask.",
        ("Check my router", "Who is on my wifi?", "Show nearby wifi networks", "How is my internet?",
         "Update device vendor names"),
        tools=("network_*",),
        keywords=("router", "gateway", "modem", "5g signal", "wifi network", "wifi channel", "internet connection",
                  "who is on my wifi", "devices on my network", "lan", "ssid", "latency", "ping"),
        opens="_open_router", opens_label="Router & home network",
    ),
    Capability(
        "browser", "Browse websites for you", "🌐",
        "Open web pages in its own browser, read them, click through, fill in fields and take screenshots, or open a site in your browser.",
        "Give it a website address or name and what to do there. Logging in and paying stay with you. An address that looks like a trick "
        "is shown to you before it is opened.",
        ("Go to wikipedia.org and read the main page", "Open youtube.com in the browser", "Open YouTube and search for lofi music",
         "Take a screenshot of example.com"),
        tools=("browser_*", "open_website"),
        keywords=("website", "browser", "page", "url", "site", "tab", "web page", "scroll"),
    ),
    Capability(
        "act_online", "Act for you online, with your OK", "✅",
        "Fill in sign-up, registration and application forms, and publish your website, only after you confirm.",
        "Ask it to fill a form or publish your site. You see every value and a screenshot first, type any password "
        "yourself, and confirm. Then it acts once, checks the result, and you say whether it is right.",
        ("Fill in the contact form on example.com with my name Mohsin and email me@example.com",
         "Publish my business website", "Show pending actions"),
        tools=("form_fill_prepare", "publish_website_prepare", "pending_actions"),
        keywords=("publish", "register", "registration", "sign up", "signup", "fill", "form", "submit", "apply",
                  "application", "put online", "go live", "confirm", "pending", "online form"),
        opens="_show_confirmation", opens_label="Pending confirmations",
    ),
    Capability(
        "code", "Write and run code", "💻",
        "Write programs, run Python, PowerShell and CMD commands, and explain errors.",
        "Ask for a program, or start with \"Run PowerShell:\" or \"Run CMD:\" for an exact command.",
        ("Write a Python program that renames photos by date", "Run PowerShell: Get-Date",
         "Explain this error: ModuleNotFoundError: No module named 'requests'"),
        tools=("terminal", "powershell", "python_*", "sandbox_run_python", "code_*", "lab_*", "serena_*"),
        keywords=("code", "program", "python", "script", "run", "command", "powershell", "terminal", "cmd", "error",
                  "debug", "traceback", "serena", "symbol", "refactor"),
    ),
    Capability(
        "messages", "Messages and email", "✉",
        "Keep contacts, and send email or WhatsApp messages from your own accounts.",
        "Save a contact first, then ask HAYAT to send. It only sends when you ask it to.",
        ("Save Ahmed's email as ahmed@example.com", "Email Ahmed that the report is ready",
         "Send a WhatsApp to mom saying I'm on my way"),
        tools=("email_send", "whatsapp_send", "contact_*"),
        keywords=("email", "mail", "whatsapp", "message", "send", "contact", "contacts", "text"),
        opens="_open_business", opens_label="Email setup (Business)",
    ),
    Capability(
        "location_privacy", "Keep your location private", "🛰",
        "See who can learn where you are, and keep HAYAT from giving it away.",
        "HAYAT names places on this computer, holds messages and web requests that would send your precise location, "
        "strips GPS from photos it sends, and rounds positions it sends to public lookups. The check lists apps and "
        "websites allowed your location, what your internet address reveals and photos with GPS.",
        ("Who can see my location?", "Set up private place names", "Remove the location from holiday.jpg",
         "Can anyone track my location?"),
        tools=("location_privacy_check", "location_places_setup", "location_share_once", "photo_location_strip",
               "location_open_setting"),
        keywords=("location privacy", "who can see my location", "track my location", "hide my location",
                  "private place names", "gps from photo", "geotag", "location from photo"),
        opens="_open_location_privacy", opens_label="Location privacy",
    ),
    Capability(
        "reverse_engineer", "Reverse engineer a binary or app", "🔬",
        "Take a program apart and see how it works, all on this computer.",
        "HAYAT uses REA (an open-source reverse-engineering engine) to open a target you own or are authorised to "
        "examine and report what it finds with evidence: native executables, Go/Rust/WASM/.NET/Android, JavaScript "
        "and Electron apps, firmware and captures. Ask it to open a file, then list the functions or strings, "
        "decompile one function, search, or trace a feature. Opening, extracting, running or editing notes wait for "
        "your confirmation; plain inspection does not.",
        ("Reverse engineer C:\\apps\\thing.exe", "What's inside app.asar", "List the functions", "Decompile main",
         "Show me the strings", "Reverse-engineering tools"),
        tools=("reverse_engineer_status", "reverse_engineer_tools", "reverse_engineer_overview", "reverse_engineer_read",
               "reverse_engineer_act", "reverse_engineer_link"),
        keywords=("reverse engineer", "reverse engineering", "decompile", "disassemble", "pseudocode", "binary",
                  "executable", "malware", "apk", "electron", "asar", "dll", "firmware", "strings in", "take apart"),
        opens="_open_reverse_engineer", opens_label="Reverse engineering",
    ),
    Capability(
        "research_lab", "Robustness, code security and model discovery", "🧪",
        "Measure how HAYAT holds up against noisy and deceptive input, review its own code and packages for "
        "security weaknesses, and find out whether something in a table can be predicted.",
        "Ask in plain words, or open the Research lab. Robustness runs four measured suites. Code security scans "
        "HAYAT's own code (or a project you registered) and tests a patch on an isolated copy; it never applies one. "
        "Model discovery compares models against a baseline and says so when nothing predictable is found. Cause "
        "and effect estimates how much one column changes another after allowing for the rest, with refutation "
        "tests; it is an observational estimate, never a proof. The graph network learns to predict missing links "
        "and is scored against simple rules on links it never saw. Fuzzing tries generated inputs on HAYAT's own "
        "text handlers in a child process and keeps the smallest input that breaks one. The skill laboratory measures "
        "whether learned strategies, a small trained network and discovered concepts each solve problems they "
        "never saw, in a small exact domain, and learns a named skill from your own examples.",
        ("How robust are you?", "Scan your code for security problems",
         "Check your packages for known vulnerabilities", "Predict revenue from D:/data/sales.csv",
         "Discover a model for BTC", "Show the robustness report",
         "What is the effect of discount on sales in D:/data/sales.csv"),
        tools=("robustness_lab", "code_defense", "model_discover", "causal_analyze", "graph_learn", "fuzz_lab", "skill_lab"),
        keywords=("robustness", "adversarial", "injection guard", "vulnerabilities", "security findings",
                  "security review", "model discovery", "predictable", "automl", "causal", "cause and effect",
                  "graph neural network", "link prediction"),
        opens="_open_research_lab", opens_label="Research lab",
    ),
    Capability(
        "privacy_masks", "Masks: Tor and a masked browser", "🎭",
        "Layers that hide where your connection comes from, run by HAYAT itself: Tor and a masked browser.",
        "Tor covers HAYAT's own web reading: set it up once (21 MB), then mask HAYAT; it is remembered. The masked "
        "browser is your own Edge or Chrome in a separate profile through that Tor, for your browsing. One page can go "
        "through Tor by itself, and an onion address always does. No VPN app is "
        "installed; one that is connected is still checked for DNS and IPv6 leaks. Public cameras can connect directly "
        "while the rest stays masked: many camera publishers refuse Tor.",
        ("How untrackable am I?", "Turn Tor on", "Is Tor on?", "What is my IP address?", "Read https://www.bbc.com/news through Tor", "Open masked browser", "Set up Tor",
         "Let cameras connect directly"),
        tools=("privacy_masks_status", "tor_setup", "hayat_mask_on", "hayat_mask_off", "masked_browser_open",
               "cameras_route_direct", "cameras_route_masked"),
        keywords=("tor", "mask", "untrackable", "leak test", "dns leak", "ipv6 leak", "masked browser", "browse anonymously",
                  "anonymous", "hide my ip", "vpn"),
        opens="_open_location_privacy", opens_label="Location privacy & masks",
    ),
    Capability(
        "email_check", "Check an email address's setup", "🛡",
        "Check an address's mail provider, SPF, DMARC and DKIM, and whether it is printed on its website.",
        "Give the address. An address has no location and its holder is never traced; for your own address "
        "(\"check my email address ...\") the check also says where you are now.",
        ("Check my email address me@mydomain.com", "Check the mail setup of sales@example.com",
         "Is my email me@mydomain.com set up correctly?"),
        tools=("email_address_check",),
        keywords=("spf", "dmarc", "dkim", "mx record", "deliverability", "spam folder", "mail setup",
                  "check my email", "set up correctly", "where is my email"),
    ),
    Capability(
        "scam_check", "Check a link or message for scams", "🛡",
        "Tell whether a text, an email, a screenshot or a QR code looks like a scam, and whose a link really is, before you open it.",
        "Paste the message with \"is this a scam?\", or attach a picture of it and ask. For a link, ask \"is … safe?\" or \"who owns …?\". "
        "The link stays closed unless you say \"look at the page\" (\"who owns …?\" reads the site's front page), and only the site's name is sent to three protective name services.",
        ("Is this a scam? Royal Mail: your parcel is waiting, pay £1.45 at royalmail-fee.top", "Is paypa1.com safe?", "Who owns example.com?",
         "Should I trust this message?"),
        tools=("link_check", "message_check"),
        keywords=("scam", "scams", "phishing", "fraud", "is it safe", "safe link", "fake message", "suspicious", "legit", "smishing", "qr code", "who owns"),
        opens="_open_security", opens_label="Security",
    ),
    Capability(
        "computer_safety", "Keep your computer and accounts safe", "🔒",
        "See whether this computer is protected and who uses its camera, start a virus scan, find out whether a password has been leaked, "
        "and get the right steps after a scam.",
        "Ask in chat. Protection is read from Windows and never changed: the reply names the page where you switch it on. Passwords are checked in Studios → Security, never in chat: "
        "only the first five characters of a check value leave this computer. Say what happened (\"I gave my card details to a fake site\") and the steps come in the order that counts.",
        ("Is my computer safe?", "Is my firewall on?", "Scan my computer for viruses", "Is someone using my camera?", "Has my password been leaked?", "Make me a strong password",
         "I gave my card details to a fake site"),
        tools=("computer_safety_check", "virus_scan_start"),
        keywords=("hacked", "virus", "malware", "antivirus", "defender", "firewall", "spying", "leaked password", "data breach", "password", "protected", "infected", "encrypted", "remote desktop",
                  "using my camera", "using my microphone", "using my webcam", "watching me", "scammed", "fake site", "fake website"),
        opens="_open_security", opens_label="Security",
    ),
    Capability(
        "money", "Earn and manage money", "💰",
        "Start a business or service, price it, get a website and marketing kit, find clients, invoice them, "
        "prepare digital products for sale, and track actual income and withdrawal records.",
        "Open Business → Products to create and refine deliverables, build a ZIP, and verify delivery. "
        "Say \"Help me start a business\", or open Business and its Launch tab. Or just ask about invoices, expenses, clients, "
        "hours, leads or your wallet: \"I spent 38.50 on printer ink\" is noted when you say yes, \"undo that\" takes it back. "
        "In chat, start with Customer NAME: their inquiry, then ask for the next customer action.",
        ("Create an invoice for Acme for 3 hours at 40 dollars", "Who owes me money?", "What did I spend on software this year?",
         "Note an expense of 38.50 for printer ink", "Show my wallet",
         "Find freelance gigs for logo design and track them as leads", "Help me start a business",
         "Make a website for my business", "Calculate my hourly rate for 2000 dollars a month at 20 hours a week",
         "Show my income streams", "Show my business brief", "Do a deep review of my business", "When will I get paid?",
         "Add 5000 to my wallet from HDFC savings", "Create a payment QR for INV-2026-0001",
         "What should I do with my money?", "Can I afford a 300 dollar laptop?", "Set aside 25% of income for tax",
         "Find solar installers in Austin, Texas and make a lead list",
         "I want to make 1 billion by 2030, what would it take?"),
        tools=("business_*", "books_*", "client_*", "customer_*", "time_*", "quote_*", "invoice_*", "expense_*", "lead_*", "income_*",
               "wallet_*", "product_*", "venture_*", "service_*", "rate_calculator", "landing_page_create",
               "marketing_kit_create", "find_prospects", "money_method*", "payment_request", "ambition_evaluate"),
        keywords=("money", "earn", "income", "invoice", "invoices", "expenses", "my books", "owes me", "did i spend", "did i earn", "client", "clients", "customer", "prospect", "prospects", "lead list", "leads", "inquiry", "business", "wallet",
                  "withdraw", "withdrawal", "sell", "product", "freelance", "gig", "expense", "profit", "quote",
                  "payment", "paid", "start a business", "side hustle", "service", "services", "launch", "marketing",
                  "rate", "pricing", "website for my business", "make money", "cash flow", "late payers", "hourly rate",
                  "pipeline", "earning opportunities", "deep review", "add money", "upi", "payment link", "payment qr",
                  "bank account", "money methods", "money decisions", "emergency fund", "hayat wallet", "set aside",
                  "can i afford"),
        opens="_open_business", opens_label="Business",
    ),
    Capability(
        "portfolio", "Portfolio & net worth (USD)", "🏦",
        "Everything you own in US dollars: cash, stocks and crypto at your own bank, broker and exchange, valued "
        "live, with gains and net worth by day. HAYAT holds and trades nothing.",
        "Record what you hold, like \"I have 2500 USD in my Chase account\" or \"I bought 10 AAPL shares at 180 on "
        "Schwab\", then say \"show my portfolio\". \"How risky is my portfolio?\" counts what one position or one bad day "
        "would do to it. A public Bitcoin or Ethereum address can be read from the chain: "
        "\"add address bc1… to my portfolio\". Or open Portfolio & net worth from the Studios menu.",
        ("Show my portfolio", "What is my net worth?", "I hold 0.25 BTC at 58000 on Coinbase",
         "I have 2500 USD in my Chase account", "I sold 2 AAPL at 210", "How risky is my portfolio?",
         "What happens to my portfolio if bitcoin halves?"),
        tools=("portfolio_*",),
        keywords=("portfolio", "net worth", "holdings", "my stocks", "my crypto", "how much am i worth", "assets",
                  "cost basis", "unrealised", "unrealized"),
        opens="_open_portfolio", opens_label="Portfolio & net worth",
    ),
    Capability(
        "growth", "Freelance, sales and revenue workflows", "📈",
        "Find public opportunities, score supplied evidence, build local drafts and bundles, track experiments and report recorded revenue.",
        "Give HAYAT your actual skills, brief, source URLs or measurements. Drafts stay local; outbound campaigns require review and email setup.",
        ("Find freelance jobs for Python automation", "Find freelance translation work in Berlin", "Show my revenue dashboard", "Show my sales pipeline",
         "Find income ideas for Python and spreadsheets", "Show Osiris playbook"),
        tools=tuple(tool.name for tool in REVENUE_TOOLS) + ('revenue_tool_catalog',),
        keywords=("freelance", "sales", "pipeline", "revenue", "outreach", "proposal", "retainer", "affiliate",
                  "subscription", "sponsorship", "conversion", "profitability", "lead", "pricing", "experiment",
                  "osiris", "income ideas", "income plan", "income actions", "unit economics", "sales funnel"),
        opens="_open_revenue", opens_label="Revenue workspace",
    ),
    Capability(
        "languages", "Learn languages", "🗣",
        "Learn to read, write, listen to and speak Arabic, read the Quran with Roman-English transliteration, and "
        "chat or hear replies in other languages.",
        "Say \"Teach me Arabic\", or open Learn a language from the Studios menu. Say \"Read Surah Al-Fatiha\" to "
        "read the Quran from the published text, then \"continue quran\".",
        ("Teach me Arabic", "Talk to me in Arabic", "Which languages can you speak?",
         "Read Surah Al-Fatiha in Roman English", "Continue quran"),
        tools=("quran_read", "quran_continue"),
        keywords=("arabic", "language", "languages", "learn arabic", "translate", "teach me", "lesson", "speak in",
                  "quran", "surah", "ayah", "transliteration", "roman english"),
        opens="_open_learn", opens_label="Learn a language",
    ),
    Capability(
        "software", "Install apps and add-ons", "📦",
        "Find and install programs, Python packages and AI models, after you say yes.",
        "Ask for the app by name. HAYAT shows what it will install and waits for your yes.",
        ("Install VLC", "Is numpy installed?", "Find a smaller AI model for coding"),
        tools=("install_package", "uninstall_package", "check_package", "package_status", "find_software",
               "install_software", "find_model", "find_models_for", "model_news", "pull_model"),
        keywords=("install", "uninstall", "software", "package", "winget", "model", "models", "add-on", "update"),
    ),
    Capability(
        "connect", "Connect other services", "🔌",
        "Link services such as GitHub through connectors and MCP servers, with keys kept in the Windows "
        "credential store.",
        "Ask what connectors are available, then enable the one you want.",
        ("Show available connectors", "List my MCP servers", "Is any secret stored for my connectors?"),
        tools=("connector_*", "mcp_enable_server", "mcp_read_tool", "mcp_register_server", "mcp_servers", "mcp_tools",
               "mcp_write_tool", "secret_broker_status"),
        keywords=("connect", "connector", "connectors", "integration", "account", "mcp", "notion", "service"),
    ),
    Capability(
        "calendar", "Dates, holidays, Sun and Moon", "🌙",
        "Work out dates of holidays and feasts, clock changes, days between dates, sunrise, sunset, prayer times, Moon phases and eclipses, right on this computer.",
        "Ask \"When is Easter 2028?\", \"How many days until Eid?\", \"When do the clocks go back in the UK?\", \"What time is sunset in Leeds?\" or \"When is the next solar eclipse?\". The answers are "
        "calculated, not remembered or searched for; a town I don't know is looked up first. \"And in 2029?\" or \"and in Paris?\" right after works too. "
        "It knows the time in every country, and days, weeks and months from a date.",
        ("What time is sunset in Leeds?", "When is Easter 2028?", "How many days until Diwali?", "When do the clocks go forward in the UK?", "When is the next full moon?", "When is the next solar eclipse?",
         "Prayer times in Bradford today", "Is Monday a bank holiday?", "What time is it in Nairobi?", "What day is 100 days before 14 March 2027?"),
        tools=("sky_times", "public_holidays"),
        keywords=("sunset", "sunrise", "daylight", "how long is the day", "prayer times", "namaz", "full moon", "new moon", "moon phase", "eclipse", "easter", "ramadan", "eid", "diwali", "clocks go", "daylight saving",
                  "leap year", "bank holiday", "public holiday", "public holidays", "national holiday", "days until", "which day"),
    ),
    Capability(
        "automation", "Automate and remind", "⏰",
        "Countdown timers, alarms and reminders that go off when due, once or again and again, rules that react to events, and jobs that run "
        "later or every day.",
        "Say \"Start a timer for 10 minutes\", \"Set an alarm for 7:30\", \"Remind me on 3 March to pay the tax\", \"Remind me the day before Easter to ...\", \"Remind me on Mondays and Thursdays at 6 to train\", "
        "\"Every ...\" or \"When ...\". What goes off is said in the chat, aloud and with a chime, while HAYAT runs.",
        ("Start a timer for 10 minutes called tea", "Set an alarm for 7:30", "Remind me in 20 minutes to call Ana",
         "Remind me every day at 9 to drink water", "Remind me on 3 March at 5pm to pay the tax", "Remind me on the last Friday of every month to send the invoice", "Show my automation rules", "When a download finishes, tell me"),
        tools=("add_proactive_rule", "proactive_rules", "countdown_timer_*", "alarm_*", "reminder_*", "reminders_list",
               "tell_when_downloaded"),
        keywords=("remind", "reminder", "reminders", "timer", "countdown", "alarm", "alarms", "wake me", "snooze",
                  "schedule", "every", "daily", "automate", "automation", "rule", "when"),
    ),
    Capability(
        "health", "Check itself and stay healthy", "🩺",
        "Check its own parts, models and resources, explain its tools, and back up its data.",
        "Ask for a self check, or open Health or Brain 5D. Startup readiness lists configured parts, deferred engines and skill dependency issues.",
        ("Run a self check", "What tools do you have?", "Back up your database", "What can't you do?",
         "How do you work?", "Which tool would you use to make an invoice?", "What are your parts doing right now?",
         "Investigate why the last reply failed", "Measure how fast your brain reads on this computer"),
        tools=("system_status", "disk_space", "list_processes", "startup_readiness", "get_agent_state", "explain_my_tools", "audit_tool_contracts", "brain_mesh_*", "metacognition_status",
               "incident_snapshot", "investigate_incident", "create_database_backup", "model_delegation_map", "my_capabilities", "about_hayat",
               "body_status", "brain_speed_measure"),
        keywords=("health", "status", "check", "backup", "back up", "diagnose", "brain", "self check", "tools",
                  "capabilities", "working", "parts doing", "coordinat", "background parts", "reading speed"),
        opens="view:operator", opens_label="Brain 5D",
    ),
    Capability(
        "learning", "Keep learning", "📚",
        "Learn new topics in the background while you are away, and review what it learned.",
        "Ask it to learn about something, or ask what it learned today. \"Keep learning 24/7\" keeps it reading public sources whenever "
        "HAYAT is open and you don't need it; \"stop learning\" ends that. The same switch is in Mind, on the Memory page.",
        ("What did you learn today?", "Learn about electric cars in the background",
         "Show your learning plan", "Keep learning 24/7", "Are you learning right now?", "What are you curious about?"),
        tools=("adaptive_learning_curriculum", "queue_adaptive_learning", "run_adaptive_review"),
        keywords=("learn", "learning", "study", "improve", "background", "curriculum", "review"),
    ),
)

BY_KEY = {capability.key: capability for capability in CATALOG}

#: How the areas are shown to a person: what most people begin with comes first. CATALOG keeps its own order, which decides between equal matches.
_SHOWN_FIRST = (
    "chat", "research", "memory", "files", "tables", "charts", "calendar", "automation", "voice", "computer", "computer_basics", "browser", "messages", "money", "jobs", "markets", "public_intelligence",
    "media", "senses", "scam_check", "computer_safety", "avatar", "code", "text_analysis", "languages", "learning", "learning_atlas", "act_online", "accounts", "growth", "portfolio", "radio_connectivity",
    "image_files", "people_recognition", "owner_check", "location_privacy", "privacy_masks", "email_check", "home_network", "wifi_sensing", "networking", "web3", "invention", "research_lab", "reverse_engineer",
    "replica", "software", "connect", "health")


def in_order() -> list[Capability]:
    """Every area, the everyday ones first; one that the list doesn't name yet stands at the end."""
    place = {key: at for at, key in enumerate(_SHOWN_FIRST)}
    return sorted(CATALOG, key=lambda capability: place.get(capability.key, len(place)))

#: Asking for the whole picture rather than about one ability.
OVERVIEW_QUESTION = re.compile(
    r"(?i)^(?:please\s+)?(?:what\s+(?:can|could)\s+you\s+do|what\s+are\s+you\s+(?:capable\s+of|able\s+to\s+do)|"
    r"what\s+(?:are|is)\s+your\s+(?:capabilities|abilities|features|powers|skills)|help|help\s+me|"
    r"show\s+me\s+what\s+you\s+can\s+do|how\s+(?:do|can)\s+i\s+use\s+you|what\s+can\s+i\s+ask(?:\s+you)?|"
    r"i(?:'?m|\s+am)\s+(?:new|a\s+beginner)(?:\s+here)?|getting\s+started|where\s+do\s+i\s+start|what\s+do\s+you\s+do)"
    r"(?:\s+(?:here|hayat|for\s+me|exactly))?[\s?.!]*$")


def _matches(pattern: str, name: str) -> bool:
    return name.startswith(pattern[:-1]) if pattern.endswith("*") else name == pattern


def tools_in(capability: Capability, names: list[str] | set[str]) -> list[str]:
    return sorted(name for name in names if any(_matches(pattern, name) for pattern in capability.tools))


def classify(names: list[str] | set[str]) -> tuple[dict[str, list[str]], list[str]]:
    """(tools per capability, tools that belong to no capability)."""
    grouped = {capability.key: tools_in(capability, names) for capability in CATALOG}
    placed = {name for tools in grouped.values() for name in tools}
    return grouped, sorted(set(names) - placed)


def match(text: str, limit: int = 3) -> list[Capability]:
    """The areas a request or question is about, best first, by the words people use."""
    words = re.findall(r"[a-z0-9'@.-]+", (text or "").lower())
    # "sales.xlsx" speaks of a spreadsheet as much as the word does.
    words += [ending for word in words if (ending := word.rpartition(".")[2]) != word and ending.isalpha()]
    lowered = " " + " ".join(words) + " "
    scored = []
    for capability in CATALOG:
        score = 0
        for word in capability.keywords:
            if f" {word} " in lowered or (len(word) > 4 and f" {word}" in lowered):
                score += 2 if " " in word else 1
        if score:
            scored.append((score, CATALOG.index(capability), capability))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [capability for _score, _index, capability in scored[:limit]]


def readiness(capability: Capability, runtime: Any) -> tuple[str, str]:
    """("ready" | "setup" | "off", a plain note on what to do). Cheap: no network, no model call."""
    authority = getattr(runtime, "authority", None)
    privacy = bool(getattr(authority, "privacy_mode", False))
    key = capability.key
    if key == "avatar":
        from app.avatar.asset import available
        return (("ready", "Face assets are built; open the face window to see expressions.") if available()
                else ("setup", "Build the face assets with scripts/build_avatar.py, then open the face window."))
    if key == "research_lab":
        missing = [name for name in ("robustness", "code_defense", "model_discovery")
                   if getattr(runtime, name, None) is None]
        if len(missing) == 3:
            return "off", "The research laboratories are unavailable in this runtime."
        if missing:
            return "setup", "Some laboratories are unavailable: " + ", ".join(name.replace("_", " ") for name in missing) + "."
        return "ready", "Laboratory services are connected. Run a measured suite or inspect a saved result; registration alone does not verify outcomes."
    if key == "reverse_engineer":
        backend = getattr(runtime, "reverse_engineer", None)
        if backend is None:
            return "off", "The reverse-engineering service is unavailable in this runtime."
        return "ready", "The local analysis service is connected. Check its engine in Reverse engineering; this catalog does not start it."
    if key == 'invention':
        if getattr(runtime, 'invention', None) is None:
            return 'off', 'The invention workbench is unavailable in this runtime.'
        if getattr(runtime, 'model', None) is None:
            return 'setup', 'Saved projects are available. Start a local HAYAT model to generate and review proposals.'
        return 'ready', 'Create a goal in Invention and run bounded research and experiment cycles.'
    if key == "chat":
        model = getattr(runtime, "model", None)
        if model is None:
            return "setup", "No AI model is running. Start Ollama (setup does this), then restart HAYAT."
        return "ready", f"Using {getattr(model, 'model', None) or 'the local model'}."
    if key == "replica":
        if getattr(runtime, "model", None) is None:
            return "setup", "Workflow preparation and offline checkers are ready. Start HAYAT's model to generate app files."
        return "ready", "Uses HAYAT's configured model. Generated apps still need actual tests before deployment."
    if key == "voice":
        voice = getattr(runtime, "voice", None)
        if voice is None:
            return "off", "Voice is not available in this session."
        return "ready", "Press Start voice to begin."
    if key == "senses":
        if privacy:
            return "off", "Privacy mode is on, so the camera and screen are not used. Turn it off to use them."
        return "ready", "The camera only turns on when you ask."
    if key == "messages":
        email = getattr(runtime, "email", None)
        if email is not None:
            try:
                status = email.status()
            except Exception:
                status = {"ready": False}
            if not status.get("ready"):
                return "setup", ("WhatsApp works if WhatsApp Desktop is installed. For email, open Business and "
                                 "press Email setup.")
        return "ready", "It only sends when you ask it to."
    if key == "money":
        business = getattr(runtime, "business", None)
        if business is None:
            return "off", "The business books are not available in this session."
        try:
            payout = business.payout()
        except Exception:
            payout = {"configured": True}
        if not payout.get("configured"):
            return "ready", "Ready. Set up a withdrawal method in Business, Wallet, whenever you like."
        return "ready", "Ready."
    if key == "code":
        if shutil.which("docker") is None:
            return "ready", "Ready. The isolated sandbox needs Docker Desktop, which is not installed."
        return "ready", "Ready."
    if key == "act_online":
        publisher = getattr(runtime, "publisher", None)
        if publisher is not None and not publisher.ready():
            return "ready", ("Forms are ready. To publish your website, connect Netlify in Business, Launch, Publishing "
                             "setup. Every action waits for your confirmation.")
        return "ready", "Every action waits for your confirmation."
    if key in {"research", "browser"}:
        return "ready", "Needs an internet connection."
    if key == "software":
        return "ready", "Nothing is installed without your yes."
    if key == "connect":
        return "ready", "Each service needs its own one-time setup."
    return "ready", "Ready."


def describe(capability: Capability, runtime: Any = None, names: list[str] | None = None) -> dict[str, Any]:
    names = names if names is not None else (sorted(runtime.registry.names()) if runtime is not None else [])
    state, note = readiness(capability, runtime) if runtime is not None else ("ready", "")
    return {"key": capability.key, "title": capability.title, "icon": capability.icon,
            "summary": capability.summary, "how": capability.how, "examples": list(capability.examples),
            "state": state, "note": note, "tools": tools_in(capability, names), "opens": capability.opens_label}


def overview(runtime: Any) -> str:
    """The plain answer to "what can you do?"."""
    names = sorted(runtime.registry.names())
    lines = [f"Here is everything I can do on this computer ({len(names)} tools behind it). "
             "Just ask in your own words.", ""]
    for capability in in_order():
        state, note = readiness(capability, runtime)
        flag = "" if state == "ready" else ("  [needs setup]" if state == "setup" else "  [off]")
        lines.append(f"{capability.icon} {capability.title}{flag}: {capability.summary}")
        lines.append(f"    Try: \"{capability.examples[0]}\"")
        if state != "ready":
            lines.append(f"    {note}")
    lines += ["", "Open Help, What can HAYAT do?, to see every area with more examples and a Try button. "
              "Ask \"can you ...?\" about anything and I'll check what I actually have."]
    return "\n".join(lines)


def can_you(question: str, runtime: Any) -> str | None:
    """Answer "can you X?" from the catalog, or None when no area matches."""
    from app.tools.introspection import ability_words, word_forms
    words = ability_words(question)
    # The catalog is a discovery index. A broad keyword hit alone cannot
    # establish that the requested target or promised outcome is supported.
    found = [item for item in match(question, limit=2)
             if words <= word_forms(' '.join(item.keywords) + ' ' + item.title)]
    if not found:
        return None
    return "\n\n".join(about(capability, runtime, question) for capability in found)


def about(capability: Capability, runtime: Any, question: str = "") -> str:
    """One area in plain words: whether it is ready, what it does, how to start and what to try."""
    state, note = readiness(capability, runtime)
    tools = tools_in(capability, sorted(runtime.registry.names()))
    opening = "Yes." if state == "ready" else ("Yes, after a setup step." if state == "setup" else "Not right now.")
    lines = [f"{opening} {capability.icon} {capability.title}: {capability.summary}", f"  How: {capability.how}",
             "  Try: " + " | ".join(f"\"{example}\"" for example in capability.examples[:2])]
    if note and note != "Ready.":
        lines.append(f"  {note}")
    if tools:
        # The tools for what was actually asked first: "invoices" lists invoice_* before business_*.
        words = {word.rstrip("s") for word in re.findall(r"[a-z]{3,}", question.lower())}
        tools = sorted(tools, key=lambda name: (-sum(word in name for word in words), name))
        lines.append(f"  Behind it: {len(tools)} tool{'s' if len(tools) != 1 else ''} "
                     f"({', '.join(tools[:5])}{', ...' if len(tools) > 5 else ''}).")
    return "\n".join(lines)


def register_capability_tools(registry: Any, runtime_supplier: Any) -> None:
    """Let HAYAT read its own catalog while planning, not only when asked."""

    def my_capabilities(area: str = "") -> dict[str, Any]:
        runtime = runtime_supplier()
        names = sorted(registry.names())
        if area:
            chosen = BY_KEY.get(area) or next(iter(match(area, limit=1)), None)
            if chosen is None:
                return {"found": False, "areas": [capability.key for capability in CATALOG]}
            return {"found": True, **describe(chosen, runtime, names)}
        return {"areas": [describe(capability, runtime, names) for capability in CATALOG],
                "tool_count": len(names)}

    registry.register(
        "my_capabilities",
        "Read the plain-language catalog of everything this assistant can do: each area, what it is for, "
        "example requests, whether it is ready or needs setup, and the tools behind it. Pass an area or a few "
        "words to get one area. Use it to answer questions about your own abilities and to pick tools.",
        {"type": "object", "properties": {"area": {"type": "string"}}, "required": [], "additionalProperties": False},
        "low", "system_read", my_capabilities,
    )


#: Common assistant abilities HAYAT may be assumed to have, and the tool-name
#: fragments that would provide them. Asked about breakfast, HAYAT offered to
#: "check your calendar or emails for clues" -- it has no tool for either.
_COMMONLY_ASSUMED: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("read the owner's email inbox", ("inbox", "email_read", "read_email", "imap", "mail_read", "account_read")),
    ("read or change a calendar", ("calendar", "account_read")),
    ("make or answer phone calls", ("phone_call", "call_phone", "voip")),
    ("read text messages or WhatsApp chats", ("whatsapp_read", "sms_read", "read_messages")),
    ("track the owner's location history", ("location_history",)),
    # "Connect your bank through Accounts & sign-in", "if you've linked a Fitbit there": neither can be linked (live, 2026-12-24).
    ("switch or check lights, heating, locks or machines in a home", ("home_assistant", "smart_home")),
    ("connect a bank or see a bank balance or statement", ("bank_read", "bank_balance", "bank_statement")),
    ("read steps, heart rate or anything else from a fitness band, a watch or a phone", ("health_read", "fitness", "wearable")),
)


#: How each commonly assumed ability is named in a reply, so a true "I can't
#: read your inbox" is never mistaken for a false denial (app.tools.introspection).
_ASSUMED_SUBJECTS = {
    "read the owner's email inbox": r"\b(?:inbox|e-?mails?|mail\s+app|gmail|outlook)\b",
    "read or change a calendar": r"\b(?:calendar|appointments?|schedule)\b",
    "make or answer phone calls": r"\b(?:phone\s+calls?|call\s+(?:him|her|them|you)|voicemails?)\b",
    "read text messages or WhatsApp chats": r"\b(?:text\s+messages?|sms|whatsapp\s+(?:chats?|messages?)|dms?)\b",
    "track the owner's location history": r"\blocation\s+history\b",
    "switch or check lights, heating, locks or machines in a home": r"\b(?:smart\s+home|lights?|lamps?|heating|thermostat|oven|washing\s+machine|front\s+door)\b",
    "connect a bank or see a bank balance or statement": r"\bbank(?:ing)?\b|\b(?:savings|current|checking)\s+account\b",
    "read steps, heart rate or anything else from a fitness band, a watch or a phone": r"\b(?:fitness\s+(?:bands?|trackers?)|smart\s*watch|wearables?|health\s+app|heart\s+rate|step\s+count|steps\s+(?:you|i)|blood\s+pressure)\b",
}


def missing_abilities(names: list[str] | set[str]) -> list[str]:
    """Commonly assumed abilities this registry genuinely lacks."""
    names = list(names)
    return [label for label, fragments in _COMMONLY_ASSUMED
            if not any(fragment in name for name in names for fragment in fragments)]


def about_missing_ability(text: str, names: list[str] | set[str]) -> bool:
    """Whether a sentence is about something HAYAT really cannot do here."""
    return any(re.search(_ASSUMED_SUBJECTS[label], str(text or ""), re.IGNORECASE)
               for label in missing_abilities(names) if label in _ASSUMED_SUBJECTS)


def abilities_note(names: list[str] | set[str]) -> str:
    """One paragraph for the reply writer: what HAYAT can offer, and what it must never offer."""
    names = list(names)
    missing = missing_abilities(names)
    note = ("Offer follow-up actions only within HAYAT's real abilities: "
            + "; ".join(capability.title for capability in CATALOG) + ". ")
    if missing:
        note += "HAYAT has no tool to " + ", ".join(missing) + ", so never offer or claim those. "
    if "account_read" in names:
        from app.accounts import PROVIDERS

        note += ("Inbox and calendar reading require a connected account and its granted scopes; check account status first. "
                 f"Accounts & sign-in can connect {', '.join(provider.name for provider in PROVIDERS.values())}; no bank, shop or health service. ")
    return note
