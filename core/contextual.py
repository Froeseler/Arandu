"""Seleção lexical local de bases: compara cobertura de termos, não BM25 entre índices."""
from .knowledge import STOP, knowledge_paths, retrieve, lookup_terms
from .routing import tokens
from .terminology import acronym_query

EXTRA_STOP = set("estamos falando assunto anterior agora gostaria preciso quero saber significa seria sono esse essa isso dele dela sua seu voce perguntas pergunta documento texto".split())

def terms(text):
    return {t for t in tokens(text) if len(t) >= 2 and t not in STOP and t not in EXTRA_STOP}

def coverage(query, context, text):
    words = terms(text)
    return 3 * len(query & words) + len(context & words)

def select_base(app, root, prompt, context, limit):
    current = terms(prompt)
    prior = terms(context) - current
    acronym = acronym_query(prompt)
    candidates = []
    for skill_id, skill in sorted(app.skills.items()):
        if skill.permissions or skill.manual_only or not knowledge_paths(root, skill_id)[0].is_dir():
            continue
        passages = retrieve(root, skill_id, prompt, limit)
        from skills.preprocessing.qa import match
        reviewed=match(root,skill_id,prompt)
        if reviewed: passages=list(dict.fromkeys([reviewed["passage"]]+passages))[:limit]
        related = retrieve(root, skill_id, context, limit) if prior else []
        # Uma pergunta com entidade explícita precisa de evidência sobre ela.
        if not passages and current:
            continue
        hits = passages or related
        if not hits:
            continue
        score = max(coverage(current, prior, p.text) for p in hits)
        # Contexto em outro trecho da mesma fonte é evidência auxiliar.
        if prior:
            documents = {p.source for p in hits}
            score += max((len(prior & terms(p.text)) for p in related if p.source in documents), default=0)
        if acronym:
            entry = lookup_terms(root, skill_id, [acronym], refresh=False)[acronym]
            if entry["status"] != "unknown":
                score += 1
        if reviewed: score=max(score,3*len(current)) + (2 if reviewed["exact"] else 1)
        if score:
            candidates.append({"skill_id": skill_id, "score": score})
    candidates.sort(key=lambda c: (-c["score"], c["skill_id"]))
    winner = candidates[0]["skill_id"] if candidates and (len(candidates) == 1 or candidates[0]["score"] > candidates[1]["score"]) else None
    return {"selected": winner, "candidates": candidates, "method": "lexical_context",
            "reason": "best_evidence" if winner else "ambiguous" if candidates else "no_evidence"}

def choose_definition(root, skill, entry, context, acronym):
    if entry["truncated"] or not context.strip():
        return None
    words = terms(context) - {acronym.lower()}
    if not words:
        return None
    passages = retrieve(root, skill, context, 6)
    scores = []
    for definition in entry["definitions"]:
        score = len(words & terms(definition["expansion"]))
        for passage in passages:
            if (passage.source == definition["source"] and passage.page == definition["page"]
                    and passage.first_line <= definition["first_line"] <= passage.last_line):
                score = max(score, len(words & terms(passage.text)))
        scores.append(score)
    best = max(scores)
    # Exija dois sinais lexicais e liderança exclusiva; não é probabilidade.
    return scores.index(best) if best >= 2 and scores.count(best) == 1 else None
