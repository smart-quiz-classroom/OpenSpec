import unicodedata


def normalize(answer):
    return unicodedata.normalize('NFKC', answer).strip().casefold()


def acceptable_answers(values):
    seen, cleaned = set(), []
    for value in values:
        key = normalize(value)
        if key and key not in seen:
            cleaned.append(value.strip())
            seen.add(key)
    return cleaned


def check(answer, answers):
    return normalize(answer) in {normalize(value) for value in answers}
