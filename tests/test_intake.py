from dataclasses import replace

import pytest

from labcheck.domain import SubmissionError
from labcheck.intake import MemoryRepository, SubmissionService


def test_replay_conflict_and_new_version(submission):
    repo = MemoryRepository()
    service = SubmissionService(repo)
    assert service.accept(submission).status == "accepted"
    repeated = service.accept(replace(submission))
    assert repeated.status == "duplicate"
    assert repeated.submission is submission
    changed = replace(submission, code=submission.code + " ")
    with pytest.raises(SubmissionError) as err:
        service.accept(changed)
    assert (err.value.code, err.value.field) == ("conflict", "submission_id")
    assert len(repo) == 1
    assert repo.get(submission.submission_id) is submission
    assert service.accept(replace(changed, submission_id="v2")).status == "accepted"
    assert len(repo) == 2
