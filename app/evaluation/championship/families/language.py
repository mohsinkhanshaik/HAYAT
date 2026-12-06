"""Long documents and other languages: multi-step lookups across a long staff register, and word problems posed in
Arabic, Spanish, French, German, Hindi and Chinese whose numeric answers are graded the same way in every language."""
from __future__ import annotations

from fractions import Fraction

from app.evaluation.championship.core import family
from app.evaluation.championship.families.names import LANGUAGES, PEOPLE, SURNAMES, TEAMS

# ------------------------------------------------------------------------------------------------ long context


@family("long-context", "multi-step retrieval across a long document")
def long_context(rng, language="en"):
    while True:
        count = rng.randint(55, 75)
        names = set()
        while len(names) < count:
            names.add(f"{rng.choice(PEOPLE)} {rng.choice(SURNAMES)}")
        staff = sorted(names)
        rng.shuffle(staff)
        people = {}
        for i, name in enumerate(staff):
            people[name] = {"team": rng.choice(TEAMS), "office": rng.randint(100, 999), "speaks": rng.choice(LANGUAGES),
                            "joined": rng.randint(2005, 2025), "manager": staff[rng.randrange(i)] if i else None}
        kind = rng.randrange(3)
        if kind == 0:
            pairs = {}
            for name, p in people.items():
                pairs.setdefault((p["team"], p["speaks"]), []).append(name)
            unique = [v[0] for v in pairs.values() if len(v) == 1 and people[v[0]]["manager"]]
            if not unique:
                continue
            target = rng.choice(unique)
            p = people[target]
            question = (f"What is the office number of the manager of the only person in the {p['team']} team who "
                        f"speaks {p['speaks']}?")
            answer, kind_name = people[p["manager"]]["office"], "number"
        elif kind == 1:
            deep = [n for n, p in people.items() if p["manager"] and people[p["manager"]]["manager"]]
            target = rng.choice(deep)
            boss = people[people[target]["manager"]]["manager"]
            question = f"Who is the manager of {target}'s manager? Give the full name."
            answer, kind_name = boss, "text"
        else:
            team, year = rng.choice(TEAMS), rng.randint(2010, 2020)
            members = [n for n, p in people.items() if p["team"] == team and p["joined"] > year]
            if not 2 <= len(members) <= 6:
                continue
            question = f"How many people in the {team} team joined after {year} (not counting {year} itself)?"
            answer, kind_name = len(members), "number"
        lines = []
        for name, p in people.items():
            reports = f" and reports to {p['manager']}" if p["manager"] else " and reports to nobody (the director)"
            lines.append(f"{name} joined in {p['joined']}, works in the {p['team']} team from office {p['office']}, "
                         f"speaks {p['speaks']}{reports}.")
        prompt = ("Below is a company's staff register.\n\n" + "\n".join(lines) + f"\n\nQuestion: {question}")
        return {"prompt": prompt, "kind": kind_name, "answer": answer, "meta": {"people": count, "variant": kind}}


# ------------------------------------------------------------------------------------------------ other languages

SHOP = {
    "es": "{name} compra {a} cuadernos a {p} euros cada uno y {b} bolígrafos a {q} euros cada uno. Paga con un billete de {note} euros. ¿Cuántos euros le devuelven de cambio?",
    "fr": "{name} achète {a} cahiers à {p} euros pièce et {b} stylos à {q} euros pièce. Elle paie avec un billet de {note} euros. Combien d'euros lui rend-on ?",
    "de": "{name} kauft {a} Hefte zu je {p} Euro und {b} Stifte zu je {q} Euro. Sie bezahlt mit einem {note}-Euro-Schein. Wie viele Euro Wechselgeld bekommt sie?",
    "ar": "تشتري {name} {a} دفاتر بسعر {p} يورو للدفتر الواحد و{b} أقلام بسعر {q} يورو للقلم الواحد. تدفع بورقة نقدية من فئة {note} يورو. كم يورو تستعيد باقيًا؟",
    "hi": "{name} {a} कॉपियाँ {p} यूरो प्रति कॉपी और {b} पेन {q} यूरो प्रति पेन के हिसाब से खरीदती है। वह {note} यूरो का नोट देती है। उसे कितने यूरो वापस मिलेंगे?",
    "zh": "{name}买了{a}本笔记本，每本{p}欧元，又买了{b}支笔，每支{q}欧元。她用一张{note}欧元的钞票付款。她应该找回多少欧元？",
}
TANK = {
    "es": "Un grifo llena un depósito vacío en {a} minutos y un desagüe lo vacía en {b} minutos. Si ambos están abiertos a la vez, ¿cuántos minutos tarda en llenarse el depósito vacío?",
    "fr": "Un robinet remplit une cuve vide en {a} minutes et une vidange la vide en {b} minutes. Si les deux sont ouverts en même temps, en combien de minutes la cuve vide se remplit-elle ?",
    "de": "Ein Hahn füllt einen leeren Tank in {a} Minuten, ein Abfluss leert ihn in {b} Minuten. Wie viele Minuten dauert es, den leeren Tank zu füllen, wenn beide gleichzeitig offen sind?",
    "ar": "صنبور يملأ خزانًا فارغًا في {a} دقيقة، وفتحة تصريف تفرغه في {b} دقيقة. إذا فُتحا معًا، فكم دقيقة يستغرق ملء الخزان الفارغ؟",
    "hi": "एक नल खाली टंकी को {a} मिनट में भरता है और एक नाली उसे {b} मिनट में खाली कर देती है। यदि दोनों एक साथ खुले हों, तो खाली टंकी कितने मिनट में भरेगी?",
    "zh": "一个水龙头{a}分钟能注满一个空水箱，一个排水口{b}分钟能把它放空。如果两者同时打开，注满空水箱需要多少分钟？",
}
AGES = {
    "es": "Hoy {name} tiene {k} veces la edad de su hijo. Dentro de {n} años tendrá {m} veces la edad de su hijo. ¿Cuántos años tiene el hijo hoy?",
    "fr": "Aujourd'hui, {name} a {k} fois l'âge de son fils. Dans {n} ans, elle aura {m} fois l'âge de son fils. Quel âge a le fils aujourd'hui ?",
    "de": "Heute ist {name} {k}-mal so alt wie ihr Sohn. In {n} Jahren wird sie {m}-mal so alt sein wie ihr Sohn. Wie alt ist der Sohn heute?",
    "ar": "عمر {name} اليوم يساوي {k} أضعاف عمر ابنها. بعد {n} سنوات سيصبح عمرها {m} أضعاف عمر ابنها. كم عمر الابن اليوم؟",
    "hi": "आज {name} की उम्र उसके बेटे की उम्र की {k} गुना है। {n} साल बाद उसकी उम्र बेटे की उम्र की {m} गुना होगी। आज बेटे की उम्र कितनी है?",
    "zh": "今天{name}的年龄是她儿子的{k}倍。{n}年后，她的年龄将是儿子的{m}倍。儿子今年几岁？",
}
LOCAL_NAMES = {"es": "Lucía", "fr": "Camille", "de": "Greta", "ar": "ليلى", "hi": "प्रिया", "zh": "李娜"}
TAIL = "\n\n(Answer with a number. Write the ANSWER and CONFIDENCE lines in English.)"


@family("multilingual", "reasoning in other languages")
def multilingual(rng, language="en"):
    lang = rng.choice(sorted(SHOP))
    name = LOCAL_NAMES[lang]
    while True:
        kind = rng.randrange(3)
        if kind == 0:
            a, p, b, q = rng.randint(2, 9), rng.randint(2, 7), rng.randint(2, 9), rng.randint(1, 4)
            cost = a * p + b * q
            note = next(n for n in (20, 50, 100) if n > cost)
            text, answer = SHOP[lang].format(name=name, a=a, p=p, b=b, q=q, note=note), note - cost
        elif kind == 1:
            a, b = rng.randint(4, 30), rng.randint(5, 60)
            if b <= a or Fraction(a * b, b - a).denominator != 1:
                continue
            text, answer = TANK[lang].format(a=a, b=b), a * b // (b - a)
        else:
            son, k = rng.randint(3, 15), rng.choice([3, 4, 5])
            options = [(n, (k * son + n) // (son + n)) for n in range(1, 40)
                       if (k * son + n) % (son + n) == 0 and 2 <= (k * son + n) // (son + n) < k]
            if not options:
                continue
            n, m = rng.choice(options)
            text, answer = AGES[lang].format(name=name, k=k, n=n, m=m), son
        return {"prompt": text + TAIL, "kind": "number", "answer": answer, "language": lang,
                "meta": {"variant": kind, "language": lang}}
