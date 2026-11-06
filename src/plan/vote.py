from src.evaluator import score_single_prediction


def _agree(a: dict, b: dict) -> bool:
    return (score_single_prediction(a, {**b, "alias": []}) == 1
            and score_single_prediction(b, {**a, "alias": []}) == 1)


def decide(samples: list[dict], sem_status: str) -> tuple[dict | None, str]:
    if sem_status == "norm_fail":
        return None, "norm_fail"
    answers = [s["answer"] for s in samples if s.get("answer") is not None]
    if not answers:
        return None, "all_failed"
    groups: list[list[dict]] = []
    for a in answers:
        for g in groups:
            if _agree(g[0], a):
                g.append(a)
                break
        else:
            groups.append([a])
    best = max(groups, key=len)  # max keeps the first of equal-size groups
    if len(best) < 2:
        return None, "no_agreement"
    return best[0], "agree"
