"""What a town has, named by a travel guide or the open map instead of from memory (app/intelligence/place_guide.py)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest

from app.intelligence.explore import explore_report, explore_request
from app.intelligence.place_guide import (CREDIT_GUIDE, CREDIT_MAP, PlaceGuide, about_of, place_question, place_request, plain, read_page,
                                          register_place_guide)

PORTO = """{{pagebanner|Porto banner.jpg}}
'''Porto''' is a city in [[Portugal]].

==See==
* {{see
| name=Livraria Lello | url=https://www.livrarialello.pt | address=Rua das Carmelitas 144 | lat=41.1469 | long=-8.6148
| hours=Daily 09:30-19:00 | price={{EUR|5}} | lastedit=2023-04-02
| content=A bookshop of 1906 with a '''carved staircase'''.<ref>A source.</ref>
}}
* '''Clérigos Tower''', Rua de São Filipe de Nery. Climb 240 steps for the view.

==Eat==
Porto has some of the finest restaurants in Portugal, and people here like to say so to visitors.

Try ''tripas à moda do Porto'', a tripe dish, and the ''[[francesinha]]'', a sandwich under melted cheese and a hot sauce.

===Budget===
* {{eat
| name=Casa das Tortas | address=R. de Passos Manuel 181 | price=€6-10 | lastedit=2022-08-01
| content=Home cooking and pastries. [http://example.org Locals] come for the francesinha.
}}
* {{eat | name=O Verde | address=Rua do Almada 1 | content=Vegan lunches. }}
===Splurge===
* {{listing | type=eat | name=Mesa Alta | content=A tasting menu with {{EUR|90-120}} wines, {{km|2}} from the centre. | lastedit=2025-01-15 }}
* {{eat | name=Nameless Grill }}
* '''Pastel de nata''' - a small custard tart

==Go next==
* {{see | name=Braga | content=Not in Porto. }}
"""
LONDON = """==Districts==
* [[London/Soho|Soho]] and [[London/Camden|Camden]]
==Eat==
See the district pages for places to eat in the parts of London where you are staying.
"""
SOHO = "==Eat==\n* {{eat | name=Soho Noodles | content=Hand-pulled noodles. }}\n* {{eat | name=Bar Blanc | content=Small plates. }}\n"
CAMDEN = "==Eat==\n* {{eat | name=Camden Curry | content=A market curry stall. }}\n* {{eat | name=Lock Pizza | content=Pizza by the canal. }}\n"
WHICH = "'''Springfield''' may be:\n* [[Springfield (Illinois)]], the capital of Illinois\n* [[Springfield (Missouri)]], in Missouri\n{{disamb}}\n"
MISSOURI = "==See==\n* {{see | name=Fantastic Caverns | content=A cave you ride through. }}\n* {{see | name=The Zoo | content=450 animals. }}\n"
PAGES = {"Porto": PORTO, "Oporto": "#REDIRECT [[Porto]]", "London": LONDON, "London/Soho": SOHO, "London/Camden": CAMDEN, "Springfield": WHICH,
         "Springfield_(Missouri)": MISSOURI, "Emptyham": "==See==\nNothing much is written about this village yet, except that it exists.\n"}
MAPPED = {"elements": [
    {"type": "node", "lat": 41.35, "lon": -8.74, "tags": {"name": "Tasca do Rio", "amenity": "restaurant", "cuisine": "portuguese;fish", "website": "https://tasca.example",
                                                          "addr:street": "Rua do Cais", "addr:housenumber": "4", "opening_hours": "Tu-Su 12:00-22:00"}},
    {"type": "way", "center": {"lat": 41.351, "lon": -8.741}, "tags": {"name": "Snack Bar", "amenity": "fast_food"}},
    {"type": "node", "lat": 41.352, "lon": -8.742, "tags": {"amenity": "restaurant"}}]}


class Fetcher:
    def __init__(self, pages=PAGES, fail=None):
        self.pages, self.fail, self.asked = pages, fail, []

    def fetch(self, url, max_bytes=0, accept=None, headers=None, timeout=None):
        assert url.startswith("https://en.wikivoyage.org/wiki/") and url.endswith("?action=raw") and "text/x-wiki" in accept
        assert "HAYAT" in (headers or {}).get("User-Agent", "")                  # Wikimedia asks programs to say who they are
        title = httpx.URL(url).path.removeprefix("/wiki/")
        self.asked.append(title)
        if self.fail:
            raise self.fail
        if title not in self.pages:
            request = httpx.Request("GET", url)
            raise httpx.HTTPStatusError("404", request=request, response=httpx.Response(404, request=request))
        return SimpleNamespace(content=self.pages[title].encode("utf-8"))


def explorer(fetcher=None, mapped=MAPPED):
    def json_reply(key, url, ttl, max_bytes=0, disk=False):
        explore.mapped.append(url)
        if isinstance(mapped, Exception):
            raise mapped
        return mapped

    where = {"springfield": {"name": "Springfield", "region": "Missouri", "country": "United States", "latitude": 37.2, "longitude": -93.3}}
    explore = SimpleNamespace(fetcher=fetcher or Fetcher(), mapped=[], _json=json_reply,
                              resolve=lambda place: where.get(place.lower(), {"name": place, "latitude": 41.35123, "longitude": -8.74456}))
    explore._place = lambda place: {**explore.resolve(place), "name": explore.resolve(place)["name"]}
    return explore


def guide(fetcher=None, mapped=MAPPED, clock=None):
    return PlaceGuide(explorer(fetcher, mapped), {"User-Agent": "HAYAT/1.0 (test)"}, **({"clock": clock} if clock else {}))


# ------------------------------------------------------------------------------------------ reading a guide page
def test_a_guide_page_is_read_by_kind_with_prices_dates_and_plain_words():
    page = read_page(PORTO)
    lello = page["see"]["entries"][0]
    assert (lello.name, lello.address, lello.price, lello.checked) == ("Livraria Lello", "Rua das Carmelitas 144", "€5", "2023-04-02")
    assert lello.about == "A bookshop of 1906 with a carved staircase." and lello.url == "https://www.livrarialello.pt" and lello.latitude == 41.1469
    assert [entry.name for entry in page["see"]["named"]] == ["Clérigos Tower"]
    eat = page["eat"]
    assert [(entry.name, entry.group) for entry in eat["entries"]] == [("Casa das Tortas", "Budget"), ("O Verde", "Budget"), ("Mesa Alta", "Splurge"),
                                                                       ("Nameless Grill", "Splurge")]
    assert eat["entries"][0].about == "Home cooking and pastries. Locals come for the francesinha."
    assert eat["entries"][2].about == "A tasting menu with €90-120 wines, 2 km from the centre."
    # A bold line under "Eat" is as often a dish as a place, and what lies beyond the town is not in it.
    assert [entry.name for entry in eat["named"]] == ["Pastel de nata"]
    assert "Braga" not in json.dumps(page, default=str)
    # The paragraph that names dishes is kept with the guide's words.
    assert "Try tripas à moda do Porto" in eat["advice"] and "francesinha" in eat["advice"]


@pytest.mark.parametrize("source, words", [
    ("[[Lisbon|the capital]] and [[Braga]]", "the capital and Braga"), ("'''Bold''' and ''leaning''", "Bold and leaning"),
    ("See [https://example.org the site] , or [https://example.org]", "See the site, or"), ("{{GBP|5}} a day<!-- not now -->", "£5 a day"),
    ("[[File:Plan.jpg|thumb|A [[plan]] of it]]The town", "The town"), ("Fish &amp; chips{{Dead link|date=May}}", "Fish & chips"),
])
def test_source_text_becomes_what_a_reader_sees(source, words):
    assert plain(source) == words


# ------------------------------------------------------------------------------------------ what a message asks
@pytest.mark.parametrize("message, place, wants", [
    ("what should I eat in Porto?", "Porto", ("eat",)), ("what's good to eat in porto", "porto", ("eat",)), ("best street food in Hyderabad", "Hyderabad", ("eat",)),
    ("things to do in new york with kids", "new york", ("do",)), ("what should i see in ho chi minh city", "ho chi minh city", ("see",)),
    ("I have 3 days in Rome, any plan?", "Rome", ("see", "do", "eat")), ("trip to Kyoto in April, tips?", "Kyoto", ("see", "do", "eat")),
    ("what's worth seeing there?", "Porto", ("see",)), ("where should we stay?", "Porto", ("sleep",)), ("good restaurants", "Porto", ("eat",)),
    ("find restaurants near me", "here", ("eat",)),
])
def test_a_question_about_a_town_is_read(message, place, wants):
    asked = place_question(message, ["We're going to Porto in May"])
    assert (asked.place, asked.wants) == (place, wants)


@pytest.mark.parametrize("message", [
    "how many bars are in Leeds?", "what did romans eat in Rome?", "how do astronauts eat in space?", "what should I do in Python to sort a list",
    "recommend me a good book", "where can I buy a used car in Texas", "what to do in case of fire", "what can I do to sleep better?",
    "what should I do about my landlord?", "going to the gym, what should I eat before?", "is it safe to visit Colombia", "what should I do in the evening?",
])
def test_other_messages_are_not_about_a_town(message):
    assert place_question(message, ["We're going to Porto in May"]) is None


@pytest.mark.parametrize("message, arguments", [
    ("museums in Vienna", {"place": "Vienna", "want": "see", "about": "museum"}), ("show me hotels in Braga", {"place": "Braga", "want": "sleep", "about": "hotel"}),
    ("find restaurants near me", {"place": "here", "want": "eat"}), ("vegan restaurants in Berlin", {"place": "Berlin", "want": "eat", "about": "vegan"}),
    ("places to eat in Hyderabad?", {"place": "Hyderabad", "want": "eat"}),
    ("hotels near the Eiffel Tower", {"place": "Eiffel Tower", "want": "sleep", "about": "hotel"}),
])
def test_a_plain_list_goes_to_the_tool(message, arguments):
    assert explore_request(message) == {"tool": "place_guide", "arguments": arguments} == place_request(message)


@pytest.mark.parametrize("message", ["find restaurants in Porto without a website", "find me restaurants in Porto as leads", "list the museums in my database",
                                     "things to do in new york with kids", "what should I eat in Porto?", "hotels in the evening"])
def test_a_wish_or_a_search_for_leads_does_not(message):
    assert place_request(message) is None


def test_what_sort_is_wanted():
    assert about_of("cheap vegetarian places in Lahore") == "budget vegetarian" and about_of("museums and galleries in Rome") == "museum gallery"
    assert about_of("what should I eat in Porto?") == ""


# ------------------------------------------------------------------------------------------ looking a town up
def test_the_guide_answers_and_what_fits_comes_first():
    fetcher = Fetcher()
    book = guide(fetcher)
    found = book.look("Oporto", "eat", about="vegan")
    assert found["place"] == "Porto" and found["source"] == CREDIT_GUIDE and found["url"].endswith("/wiki/Porto") and found["checked"] == "2022 to 2025"
    assert [entry["name"] for entry in found["entries"]] == ["O Verde", "Casa das Tortas", "Mesa Alta", "Nameless Grill"]
    book.look("porto", "see")
    assert fetcher.asked == ["Oporto", "Porto"]                                   # a page is read once
    said = explore_report(found)
    assert "**Where to eat in Porto**" in said and "1. **O Verde**, Budget, Rua do Almada 1: Vegan lunches." in said and "CC BY-SA 4.0" in said


def test_a_big_city_is_read_from_its_districts_a_few_from_each():
    names = [(entry["name"], entry["group"]) for entry in guide().look("London", "eat")["entries"]]
    assert names == [("Soho Noodles", "Soho"), ("Camden Curry", "Camden"), ("Bar Blanc", "Soho"), ("Lock Pizza", "Camden")]


def test_which_springfield_is_settled_by_the_place_the_map_finds():
    assert guide().look("Springfield", "see")["place"] == "Springfield (Missouri)"


def test_without_a_guide_page_the_open_map_answers():
    book = guide()
    found = book.look("Vila Pequena", "eat")
    assert found["source"] == CREDIT_MAP and [entry["name"] for entry in found["entries"]] == ["Tasca do Rio", "Snack Bar"]
    assert found["entries"][0]["about"] == "portuguese, fish" and found["entries"][0]["address"] == "Rua do Cais 4"
    # No exact address leaves the computer: three decimals, about 100 metres.
    assert "around%3A1500%2C41.351%2C-8.745" in book.explore.mapped[0]
    assert guide().look("Emptyham", "eat")["source"] == CREDIT_MAP
    near = guide().look("here", "eat")
    assert near["place"] == "you" and explore_report(near).startswith("**Where to eat near you**")
    with pytest.raises(ValueError, match="Neither the travel guide nor the open map"):
        guide(mapped={"elements": []}).look("Vila Pequena", "eat")


# ------------------------------------------------------------------------------------------ what the brain is told
def test_the_brain_gets_the_places_it_may_name():
    note = guide().note("what should I eat in Porto?")
    assert note.startswith("Real places for this question, from Wikivoyage (entries last checked 2022 to 2025).")
    assert "- Casa das Tortas (Budget), R. de Passos Manuel 181: Home cooking" in note and "Pastel de nata: a small custard tart" in note
    assert "take it from this list" in note
    # "And where should I eat there?" is about the town the conversation is about; another message gets nothing.
    assert "Casa das Tortas" in guide().note("and where should I eat there?", ["We're going to Porto in May"])
    assert guide().note("tell me a joke") == "" == guide().note("find restaurants near me")


def test_with_no_list_at_hand_it_is_told_to_name_no_place():
    note = guide(Fetcher(fail=httpx.ConnectError("no network")), mapped=httpx.ConnectError("no network")).note("what should I eat in Porto?")
    assert note.startswith("No list of places in Porto could be read just now. Name no restaurant")


def test_a_page_is_read_again_after_a_week():
    now = [1000.0]
    fetcher = Fetcher()
    book = guide(fetcher, clock=lambda: now[0])
    book.look("Porto", "see")
    now[0] += 6 * 86400
    book.look("Porto", "see")
    assert fetcher.asked == ["Porto"]
    now[0] += 2 * 86400
    book.look("Porto", "see")
    assert fetcher.asked == ["Porto", "Porto"]


def test_the_tool_runs_through_the_registry(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW"}, tmp_path))
    register_place_guide(registry, guide())
    result = registry.execute("place_guide", {"place": "Porto", "want": "eat", "limit": 2})
    assert result.success and [entry["name"] for entry in result.output["entries"]] == ["Casa das Tortas", "O Verde"] and result.output["count"] == 4


def test_the_conversation_puts_the_places_before_his_message(tmp_path):
    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase
    from tests.test_executive_invention import ScriptedModel

    answer = "Have a francesinha at Casa das Tortas, R. de Passos Manuel 181: home cooking and pastries (Wikivoyage, may have changed)."
    model = ScriptedModel(answer, answer, "Hi! How is it going?", "Hi! How is it going?")
    memory = MemoryDatabase(tmp_path / "c.db")
    memory.initialize()
    chat = ConversationService(model, memory, "places")
    chat.place_facts = guide().note
    chat.reply("what should I eat in Porto?")
    sent = [item for item in model.calls[0] if item.role == "system"]
    assert any("Casa das Tortas" in item.content for item in sent) and model.calls[0][-1].content.startswith("what should I eat in Porto?")
    before = len(model.calls)
    chat.reply("hi there")
    assert len(model.calls) > before and not any("Real places" in item.content for item in model.calls[-1])
