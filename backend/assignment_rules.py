"""Recover explicit named assignments while keeping literal source evidence.

These rules supplement the local model. Questions, hypotheses, completed work
and unclear subjects remain outside automatic assignment.
"""
import re

from task_matching import key, named_people, signature
from name_matching import COMMON_STARTS, alias_pattern, fold

# Whisper often writes names in lowercase; these are recognized as people even then.
COMMON_NAMES = set("""alejandra alejandro ana andrea andres antonio beatriz camila carla carlos carmen claudia
cristina daniel daniela david diana diego eduardo elena enrique fernanda fernando francisco gabriel gabriela
guadalupe guillermo hector ivan javier jesus jorge jose juan julia julio karla laura leonardo lucia luis manuel
marco marcos maria mariana mario marta martha miguel monica natalia oscar pablo patricia paola pedro rafael
raul ricardo roberto rodrigo rosa santiago sara sergio sofia valeria veronica victor ximena""".split())

ADVERBS = r"(?:(?:también|además|ahora|luego|después|finalmente|tambien|ademas|despues)\s*,?\s+){0,2}"
COMMITMENT = r"(?:va a|debe|deberá|debera|tiene que|se encarga de|se encargará de|se encargara de|se compromete a|se comprometió a|se comprometio a|queda encargado de|quedó encargado de|quedo encargado de)"
FUTURE = r"(?:\w+(?:ará|erá|irá)|preparara|enviara|remitira|revisara|realizara|redactara|desarrollara|elaborara|entregara|actualizara|analizara|escribira|creara|validara|probara|implementara|corregira|hara)"
PRESENT = {"prepara":"preparar", "envia":"enviar", "revisa":"revisar", "elabora":"elaborar",
           "entrega":"entregar", "agrega":"agregar", "actualiza":"actualizar", "redacta":"redactar"}
UNCERTAIN = re.compile(r"\b(?:quizas|quiza|tal vez|podria|podrias|puedes|deberia|supongamos|ojala|quiere|quisiera|desea|desearia)\b")
DATE = re.compile(r"\b(?:(?:para|antes del?|a mas tardar|hasta)\s+)?(?:el\s+)?(?:lunes|martes|miercoles|jueves|viernes|sabado|domingo|manana|hoy)\b|\b(?:para|antes del?|a mas tardar|hasta)\s+(?:el\s+)?\d{1,2}(?:\s+de\s+\w+|[/.-]\d{1,2}(?:[/.-]\d{2,4})?)?\b|\bel\s+\d{1,2}\s+de\s+\w+\b|\b\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?\b|\ba las\s+\d{1,2}(?::\d{2})?\b", re.I)


SECOND = r"(?:vas a|tienes que|debes|deberás|deberas|te encargas de|te vas a encargar de|te encargarás de|te encargaras de)"
TAG_QUESTION = re.compile(r",?\s*¿?(?:ok|okay|vale|sí|si|verdad|de acuerdo|entendido|me explico|está bien|esta bien)\s*\?\s*$", re.I)
# "La segunda tarea que tienes que hacer, Carlos, es la documentación".
TASK_IS = (r"(?P<lead>\b(?:\w+\s+){{0,2}}(?:tarea|pendiente|trabajo|parte|cosa)\s+(?:que\s+)?(?:vas a|tienes que|debes)\s+(?:hacer|ser))"
           r"(?:\s*,?\s*(?P<name>{names})\s*,?)?\s+(?:es|son|será|sera)\s+(?:que\s+)?(?P<task>[^.;!?]+)")
CLAUSE_END = re.compile(
    r"\s*(?:[.;:!?]|,?\s*\b(?:ok|okay|porque|para que|ya que|entonces|cuando|una vez que|acuérdate|acuerdate|recuerda|"
    r"esa es|eso es|ahora|luego|después de eso|despues de eso)\b"
    r"|,?\s*(?:y\s+)?(?:además\s+|ademas\s+|también\s+|tambien\s+)?(?:(?:me|te|se|nos)\s+)?(?:(?:lo|la|los|las)\s+)?" + SECOND + r"\b)", re.I)
MARKER = re.compile(r"(?<!\w)(?:(?:me|te|se|nos)\s+)?(?:(?P<clitic>lo|la|los|las)\s+)?" + SECOND + r"\s+", re.I)
LATE_END = re.compile(r"\s+(?:esa|ese|eso|esta|este|y posteriormente|y luego|y después|y despues)\b", re.I)
NOT_TASKS = {"encontrar", "tener", "ser", "estar", "saber", "poder", "recibir", "querer", "necesitar", "ver"}
VAGUE = re.compile(r"^\w+\s+(?:lo que (?:yo\s+)?te (?:diga|digo|pida|pido)|esto|eso|algo|todo)$", re.I)
GENERIC = re.compile(r"^(?:(?:\w+)\s+)?(?:tareas|cosas|pendientes|partes|trabajos)\b", re.I)


def clause(body, clitic=None):
    """First instruction in body: an infinitive and its object, without the next instruction."""
    body = body.strip()
    end = CLAUSE_END.search(body)
    if end:
        body = body[:end.start()]
    late = LATE_END.search(body)
    if late and len(body[:late.start()].split()) >= 4:
        body = body[:late.start()]
    other = re.search(r"\s+y\s+\w+\s+(?:va a|tiene que|debe|deberá|debera|se encarga)\b", body, re.I)
    if other:
        body = body[:other.start()]  # "…y Mariana va a preparar…" is someone else's task.
    words = body.strip(" ,").split()[:30]
    if not words:
        return None
    if not re.search(r"(?:ar|er|ir)(?:lo|la|los|las|le|les|se|me)?$", key(words[0])):
        # "La segunda tarea es la documentación": name the work as something to do.
        if GENERIC.match(" ".join(words)) or not re.match(r"(?:el|la|los|las|un|una|tu|tus)$", key(words[0])):
            return None
        words = ["hacer"] + words
    if key(words[0]) in NOT_TASKS:
        return None
    if clitic and not re.search(r"(?:lo|la|los|las)$", key(words[0])):
        words[0] += clitic.lower()
    action = " ".join(words)
    return None if VAGUE.match(action) or len(words) < 2 else action


def _relative(before):
    """'lo que vas a hacer…' or 'el proyecto que te toca' describe, they do not assign."""
    match = re.search(r"(\w+)\s+que\s*$", before)
    return bool(match) and key(match[1]) not in {"es", "son", "sera", "decir"}


def addressed_tasks(text, user, aliases=()):
    """Instructions addressed to the user in the second person.

    "Carla, vas a ejecutar el proyecto" names the user next to the instruction, so it
    is a direct assignment. "Tu segunda tarea es anotar los resultados" right after
    addressing the user has no name of its own: it is only proposed for confirmation.
    """
    names = alias_pattern([user, *aliases])
    vocative = re.compile(r"(?<!\w)(?:" + names + r")(?!\w)", re.I)
    others = other_people(text, user, aliases)
    certain, unsure, seen = [], [], []
    last_mention = None
    offset = 0
    for sentence in sentences(text):
        start_in_text = text.find(sentence, offset)
        offset = max(offset, start_in_text)
        cleaned = without_tag_question(sentence)
        folded = key(cleaned)
        if ("?" in cleaned or "¿" in cleaned or UNCERTAIN.search(folded) or len(cleaned) > 2000
                or re.search(r"\bsi\b", cleaned, re.I)):
            if vocative.search(sentence):
                last_mention = start_in_text
            continue
        spans = []
        for told in re.finditer(TASK_IS.format(names=names), cleaned, re.I):
            action = clause(told["task"])
            if action and not told["name"] and _addressee(cleaned, told.start(), vocative, others) == "other":
                spans.append((told.start(), told.end()))
                continue
            if action:
                spans.append((told.start(), told.start("task") + len(clause_text(told["task"]))))
                before = [m for m in vocative.finditer(cleaned, 0, told.start())]
                named = told["name"] or (before[-1].group() if before and told.start() - before[-1].start() <= 400 else None)
                first = told.start() if told["name"] or not before else before[-1].start()
                evidence = cleaned[first:told.start("task") + len(clause_text(told["task"]))].strip(" ,")
                _add(certain if named else unsure, seen, action, user, evidence, named, last_mention, start_in_text)
        for marker in MARKER.finditer(cleaned):
            if any(a <= marker.start() < b for a, b in spans) or _relative(cleaned[:marker.start()]):
                continue
            action = clause(cleaned[marker.end():], marker["clitic"])
            if not action or _addressee(cleaned, marker.start(), vocative, others) == "other":
                continue
            before = [m for m in vocative.finditer(cleaned, 0, marker.start())]
            near = before and marker.start() - before[-1].start() <= 400
            first = before[-1].start() if near else marker.start()
            evidence = cleaned[first:marker.end() + len(clause_text(cleaned[marker.end():]))].strip(" ,")
            _add(certain if near else unsure, seen, action, user, evidence, near, last_mention, start_in_text)
        last = _addressee(cleaned, len(cleaned), vocative, others)
        if last == "user":
            last_mention = start_in_text
        elif last == "other":
            last_mention = None  # The conversation moved on to someone else.
    return certain, unsure


def clause_text(body):
    """Source span covered by clause(), so evidence stays a literal substring."""
    end = CLAUSE_END.search(body)
    body = body[:end.start()] if end else body
    late = LATE_END.search(body)
    if late and len(body[:late.start()].split()) >= 4:
        body = body[:late.start()]
    other = re.search(r"\s+y\s+\w+\s+(?:va a|tiene que|debe|deberá|debera|se encarga)\b", body, re.I)
    if other:
        body = body[:other.start()]
    return body.rstrip(" ,")


def other_people(text, user, aliases):
    """Pattern for names of other participants, so their instructions are not proposed to the user."""
    own = {fold(word) for name in [user, *aliases] for word in re.findall(r"\w+", name)}
    names = {fold(word) for word in COMMON_NAMES} - own
    # Other names only count when used to address someone ("Rocío, vas a…"), so
    # capitalized products such as "Java" or "Drive" are not taken for people.
    for match in re.finditer(r"(?:^|[.,;!?]\s*|\b(?:a ver|oye|bueno|hola|y)\s+)([A-ZÁÉÍÓÚÑ][a-záéíóúñ]{2,})\s*,", text):
        word = fold(match[1])
        if word not in COMMON_STARTS and word not in own:
            names.add(word)
    return re.compile(r"(?<!\w)(?:" + "|".join(sorted(map(re.escape, names), key=len, reverse=True)) + r")(?!\w)") if names else None


def _addressee(sentence, position, vocative, others):
    """'user', 'other' or None: who was named last before position in this sentence."""
    own = [m.start() for m in vocative.finditer(sentence, 0, position)]
    folded = fold(sentence[:position])  # Same length as the source for ordinary NFC text.
    other = [m.start() for m in others.finditer(folded)] if others else []
    if not own and not other:
        return None
    return "user" if (own[-1] if own else -1) > (other[-1] if other else -1) else "other"


def _add(target, seen, action, user, evidence, named, last_mention, position):
    if not named and (last_mention is None or position - last_mention > 1500):
        return  # Nobody addressed the user recently: the instruction may be for someone else.
    ordered = signature(action)
    words = set(ordered)
    for other_words, other_list, other in list(seen):
        # A repetition keeps the verb and its object: "abrir el pull request (de tu rama)".
        if ordered[:2] != signature(other["descripcion"])[:2]:
            continue
        if words <= other_words:
            return
        if other_words <= words:
            other_list.remove(other)
            seen.remove((other_words, other_list, other))
    task = {"descripcion": action[:1].upper() + action[1:], "responsable": user,
            "fecha_limite": literal_date(action), "evidencia": evidence}
    if not named:
        task["motivo"] = "Se te habla en segunda persona después de mencionarte. Confirma si esta tarea es tuya."
    target.append(task)
    seen.append((words, target, task))


def sentences(text):
    return [part.strip() for part in re.split(r"(?<=[.!?;])\s+|\n+", text) if part.strip()]


def infinitive(verb):
    irregular = {"hara":"hacer", "pondra":"poner", "tendra":"tener", "dira":"decir", "saldra":"salir"}
    folded = key(verb)
    if folded in PRESENT:
        return PRESENT[folded]
    if folded in irregular:
        return irregular[folded]
    return verb[:-1] if folded.endswith(("ara", "era", "ira")) else verb


def coordinated_action(action):
    return re.sub(r"\by\s+(?P<pronoun>lo|la|los|las)\s+(?P<verb>" + FUTURE + r")\b",
                  lambda match: "y " + infinitive(match["verb"]) + match["pronoun"].lower(), action, flags=re.I)


def without_tag_question(sentence):
    # "..., ok?" confirms an instruction; it does not turn it into a question.
    return TAG_QUESTION.sub("", sentence.strip()).rstrip()


def assignment(sentence, user, aliases=()):
    sentence = without_tag_question(sentence)
    folded = key(sentence)
    if "?" in sentence or "¿" in sentence or UNCERTAIN.search(folded) or re.search(r"\bsi\b", sentence, re.I):
        return None
    names = [user, *aliases] + named_people(sentence, user)
    subject = alias_pattern(names)
    told = re.search(TASK_IS.format(names=subject), sentence, re.I)
    # "Juan, la tarea que tienes que hacer es…" names the user before or inside the phrase.
    if told and (told["name"] or re.search(r"(?<!\w)(?:" + subject + r")(?!\w)", sentence[:told.start()], re.I)):
        named_task = clause(told["task"])
        if named_task:
            return named_task
    match = re.search(r"(?<!\w)(?:" + subject + r")(?!\w)\s*[:,]?\s+" + ADVERBS + r"(?P<action>.+)", sentence, re.I)
    if not match:
        return None
    if re.search(r"\bno\b|\bsin confirmar\b|\bdescartamos\b", key(sentence[:match.start()])):
        return None
    action = match["action"].rstrip(".!?;").strip()
    if re.match(r"no\b|nunca\b|ya\b", key(action)):
        return None
    # A second named subject must not be folded into the first person's task.
    if re.search(r"\by\s+[A-ZÁÉÍÓÚÑ][\wáéíóúñ]+\s+(?:" + ADVERBS + COMMITMENT + "|" + FUTURE + r")\b", action):
        return None
    for marker in MARKER.finditer(action):
        if not _relative(action[:marker.start()]):
            addressed = clause(action[marker.end():], marker["clitic"])
            if addressed:
                return addressed
    commitment = re.match(COMMITMENT + r"\s+(?P<body>.+)", action, re.I)
    if commitment:
        return coordinated_action(commitment["body"].strip())
    future = re.match(r"(?P<verb>" + FUTURE + r")\b(?P<body>.*)", action, re.I)
    if future and key(future["verb"]) not in {"sera", "estara", "podra", "llegara", "sabra"}:
        return coordinated_action(infinitive(future["verb"]) + future["body"])
    first, _, rest = action.partition(" ")
    # Present + explicit coordinated future: "prepara X y lo enviará".
    coordinated = re.search(r"\by\s+(?P<pronoun>lo|la|los|las)\s+(?P<verb>" + FUTURE + r")\b", rest, re.I)
    if key(first) in PRESENT and coordinated:
        return coordinated_action(PRESENT[key(first)] + " " + rest)
    return None


def literal_date(action):
    # Accent folding keeps character offsets for ordinary Spanish NFC text.
    match = DATE.search(key(action))
    if not match:
        return None
    # Return a source substring, never a reconstructed/calendar date.
    words = action.split()
    for start in range(len(words)):
        for end in range(start + 1, min(len(words), start + 9) + 1):
            candidate = " ".join(words[start:end]).strip(".,;:")
            if key(candidate) == match[0]:
                return candidate
    return None


def explicit_tasks(text, user, aliases=()):
    result = []
    for sentence in sentences(text):
        if len(sentence) > 2000:
            continue
        third_person = re.search(r"(?<!\w)(?:" + alias_pattern([user, *aliases]) + r")\s*,?\s+" + ADVERBS
                                 + r"(?:" + COMMITMENT + "|" + FUTURE + r")\b", sentence, re.I)
        if MARKER.search(sentence) and not third_person:
            continue  # Second-person instructions are handled by addressed_tasks.
        action = assignment(sentence, user, aliases)
        if not action or len(action) > 800:
            continue
        # Complex independent actions are left to the model; do not collapse
        # distinct deliverables into one task in the fallback.
        if re.search(r"\by\s+(?:" + FUTURE + r")\b", action, re.I):
            continue
        deadline = literal_date(action)
        description = action
        if deadline and action.endswith(deadline):
            description = action[:-len(deadline)].rstrip(" ,")
        result.append({"descripcion": description[:1].upper() + description[1:], "responsable": user,
                       "fecha_limite": deadline, "evidencia": sentence})
    return result


def supplement_tasks(candidates, doubtful, text, user, aliases=()):
    certain, unsure = addressed_tasks(text, user, aliases)
    recovered = explicit_tasks(text, user, aliases) + certain
    def replaced(item):
        quote = key(item["evidencia"]).rstrip('.!?;')
        words = signature(item["descripcion"])
        for task in recovered:
            rule_words = signature(task["descripcion"])
            if (key(item.get("responsable") or "") == key(user) and key(task["evidencia"]).rstrip('.!?;') in quote
                    and words and rule_words and (words[0] == rule_words[0] or same_work(words, rule_words))):
                return True
        return False
    return ([item for item in candidates if not replaced(item)] + recovered,
            [item for item in doubtful if not replaced(item)] + unsure)


def same_work(first, second):
    """'Diseño de la parte de afuera' and 'Hacer el diseño de la parte de afuera' are one task."""
    generic = {"hacer", "realizar", "llevar"}
    a, b = set(first) - generic, set(second) - generic
    return bool(a) and bool(b) and (a <= b or b <= a)


def upcoming_meetings(text):
    result = []
    for sentence in sentences(text):
        folded = key(sentence)
        if (len(sentence) <= 350 and not UNCERTAIN.search(folded) and "?" not in sentence and not re.search(r"\bsi\b", sentence, re.I)
                and re.search(r"\b(?:proxima|siguiente)\s+(?:reunion|sesion)\s+(?:sera|es|queda|se celebrara|se realizara)\b", folded)
                and not re.search(r"\bno\b", folded) and literal_date(sentence)):
            if sentence not in result:
                result.append(sentence)
    return result
