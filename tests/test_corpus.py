import json
from collections import Counter

from labcheck.schema import parse_submission


def test_corpus_and_provenance(data_dir):
    base = data_dir / "lab2"

    def read_rows(name):
        with (base / name).open(encoding="utf-8") as lines:
            return [json.loads(line) for line in lines]

    submissions = [parse_submission(row) for row in read_rows("submissions.jsonl")]
    by_id = {s.submission_id: s for s in submissions}
    origins = read_rows("origins.jsonl")
    info = {row["submission_id"]: row for row in origins}
    assert len(submissions) == len(by_id) == len(origins) == len(info) >= 30
    assert info.keys() == by_id.keys()
    assert submissions[:12] == [
        parse_submission(json.loads(line))
        for line in (data_dir / "submissions.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    families = {}
    seen_code = {}
    for sid, row in info.items():
        assert row["source"] and row["variant"]
        sub = by_id[sid]
        assert sub.assignment_id == row["assignment_id"]
        key = row["family_id"]
        assert families.setdefault(key, row["split"]) == row["split"]
        assert seen_code.setdefault(sub.code, row["split"]) == row["split"]
        if row["parent_id"]:
            assert info[row["parent_id"]]["family_id"] == key

    pairs = read_rows("pairs.jsonl")
    assert Counter(p["split"] for p in pairs) == {"tune": 64, "eval": 49}
    assert sum(p["template_only"] for p in pairs) >= 5
    seen = set()
    for pair in pairs:
        left, right = pair["left"], pair["right"]
        assert by_id[left].student_id != by_id[right].student_id
        assert by_id[left].assignment_id == by_id[right].assignment_id
        assert info[left]["split"] == info[right]["split"] == pair["split"]
        assert pair["derivation_relation"] == (info[left]["family_id"] == info[right]["family_id"])
        assert not (pair["template_only"] and pair["derivation_relation"])
        key_pair = tuple(sorted((left, right)))
        assert key_pair not in seen
        seen.add(key_pair)
