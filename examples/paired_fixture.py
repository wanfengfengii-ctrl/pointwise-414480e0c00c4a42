import argparse
import json
from tempfile import TemporaryDirectory

from examples.replay import require_equal
from tests.http_fixture import LiveService


PATH = "/paired_evidence"
SEATS = ("lead", "sound")


def actions(seat, interval):
    prefix = "L" if seat == "lead" else "S"
    changes = zip(interval, ("pause", "resume"))
    return [{"button_id": f"{prefix}{index}", "beat": beat, "kind": kind}
            for index, (beat, kind) in enumerate(changes, 1) if beat < 8]


def candidate(name, lead, sound):
    return {"candidate_id": name, "lead": actions("lead", lead), "sound": actions("sound", sound)}


def draft_id(round_id, beat):
    return f"{round_id}-{beat}"


def prepare(live, round_id, beats):
    live.open_round(round_id, limit=3)
    for seat in SEATS:
        live.hold(round_id, seat)
    events = {2: ("lead", "L1", "pause"), 4: ("sound", "S1", "pause"), 6: ("lead", "L2", "resume")}
    for beat in sorted(set(beats) | events.keys()):
        live.advance(round_id, beat)
        if beat in events:
            seat, button_id, kind = events[beat]
            live.press(round_id, seat, button_id, beat, kind)
        if beat in beats:
            submission_id = draft_id(round_id, beat)
            require_equal("待核交稿", live.draft(submission_id, round_id),
                          {"submission_id": submission_id, "received_beat": beat, "status": "pending"})
    require_equal("停收并列原稿", live.post("/seal_round", round_id=round_id),
                  {"round_id": round_id, "status": "pending",
                   "pending_ids": [draft_id(round_id, beat) for beat in beats]})


def resume(live, round_id, beat):
    return live.draft(draft_id(round_id, beat), round_id, resume=True)


def check_receipt(reply, beat, bounds, candidate_ids=None):
    require_equal("按原拍准时", (reply["received_beat"], reply["status"]), (beat, "on_time"))
    receipt = reply["receipt"]
    require_equal("冻结用时范围", (receipt["minimum_beats"], receipt["maximum_beats"]), bounds)
    if candidate_ids is not None:
        ref = receipt["paired_evidence"]
        require_equal("冻结包号", ref["bundle_id"], "P")
        require_equal("冻结候选", sorted(ref["candidate_ids"]), candidate_ids)
    return receipt


def finish(live, round_id, receipts):
    book = live.post("/seal_round", round_id=round_id)
    require_equal("册中原收稿顺位与首执", [entry["receipt"] for entry in book["entries"]], receipts)
    live.restart()
    require_equal("重开读册", live.get("/read_book", book_id=book["book_id"]), book)
    return book


def baseline(live):
    prepare(live, "ordinary", (8,))
    for seat in SEATS:
        live.checkpoint("ordinary", seat)
    receipt = check_receipt(resume(live, "ordinary", 8), 8, (2, 2))
    book = finish(live, "ordinary", [receipt])
    require_equal("重开领原执", resume(live, "ordinary", 8)["receipt"], receipt)
    return book


def register(live, round_id, first, second, status=200):
    payload = {"round_id": round_id, "bundle_id": "P", "through": 8, "candidates": [first, second]}
    return payload, live.post(PATH, status, **payload)


def send(live, round_id, seat, values, through=8, status=200):
    return live.post(PATH + "/report", status, round_id=round_id, seat=seat, through=through, actions=values)


def paired(live):
    first = candidate("A", (2, 6), (4, 8))
    swapped = candidate("B", (4, 8), (2, 6))
    other = candidate("B", (0, 4), (0, 4))
    prepare(live, "agree", (8,))
    live.checkpoint("agree", "sound", through=2)
    register(live, "agree", first, other, status=409)
    payload, original = register(live, "agree", first, swapped)
    send(live, "agree", "sound", [], through=3)
    agreement = check_receipt(resume(live, "agree", 8), 8, (2, 2), ["A", "B"])
    agree_book = finish(live, "agree", [agreement])
    require_equal("封册后复领登记", live.post(PATH, **payload), original)

    prepare(live, "differ", (5, 8))
    payload, _ = register(live, "differ", first, other)
    live.post(PATH, 409, **dict(payload, bundle_id="other"))
    early = check_receipt(resume(live, "differ", 5), 5, (1, 2), ["A", "B"])
    require_equal("范围跨限时待核", resume(live, "differ", 8)["status"], "pending")
    send(live, "differ", "sound", first["sound"])
    live.restart()
    view = live.get(PATH, round_id="differ")
    policy = view["policy"]
    if policy == "both_seats":
        require_equal("保存两席合证待办", view["awaiting_seats"], ["lead"])
        require_equal("单到不缩窄", sorted(view["candidate_ids"]), ["A", "B"])
        require_equal("候齐期间不得首签", resume(live, "differ", 8)["status"], "pending")
    else:
        require_equal("公布单席口径", policy, "single_seat")
        check_receipt(resume(live, "differ", 8), 8, (2, 2), ["A"])
    send(live, "differ", "lead", other["lead"], status=409)
    require_equal("冲突不改包", live.get(PATH, round_id="differ"), view)
    send(live, "differ", "lead", first["lead"])
    final = check_receipt(resume(live, "differ", 8), 8, (2, 2), ["A"])
    require_equal("先签原执不受缩窄影响", resume(live, "differ", 5)["receipt"], early)
    differ_book = finish(live, "differ", [early, final])
    return {"policy": policy, "agree": agree_book, "differ": differ_book}


def main():
    parser = argparse.ArgumentParser(description="Recital evidence exercise")
    parser.add_argument("mode", choices=("baseline", "feature"))
    args = parser.parse_args()
    with TemporaryDirectory(prefix="recital-paired-") as directory, LiveService(directory) as live:
        result = baseline(live) if args.mode == "baseline" else paired(live)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
