"""Extract explicit first-person commitments from confirmed speaker segments."""
import re
import unicodedata


def _plain(text):
    return "".join(char for char in unicodedata.normalize("NFD", text.lower())
                   if unicodedata.category(char) != "Mn")


def proposals(transcription, user_name):
    confirmed = {speaker["id"] for speaker in transcription.get("hablantes", [])
                 if speaker.get("confirmado") and _plain(speaker.get("nombre") or "") == _plain(user_name)}
    found = []
    for segment in transcription.get("segmentos", []):
        if segment.get("hablante_id") not in confirmed:
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", segment["texto"]):
            quote = sentence.strip()
            plain = _plain(quote)
            if re.search(r"\b(?:no|si|quizas|tal vez|podria|puedo)\s+(?:me encargo|voy a)\b", plain):
                continue
            match = re.search(r"\b(?:yo\s+)?(?:me encargo de|voy a|me comprometo a)\s+(.+)", quote, re.I)
            if not match:
                continue
            description = match.group(1).strip(" .,!?")
            if len(description) < 6 or len(description) > 300:
                continue
            found.append({"descripcion": description, "responsable": user_name,
                          "fecha_limite": None, "evidencia": quote,
                          "inicio": segment["inicio"], "fin": segment["fin"],
                          "motivo": "Compromiso en primera persona de un hablante identificado; confirma la tarea.",
                          "opciones": [user_name]})
    return found
