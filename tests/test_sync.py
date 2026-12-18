"""ATH-303 final sync and persistent history on their own: manifest, missing only, verification."""
import json

from backend.history import HistoryStore
from communication.sync import ATTEMPTS, ScoutFiles, SyncReceiver


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def scout_with_files(tmp_path, big=False):
    files = ScoutFiles(tmp_path / "scout")
    files.append("S1.json", json.dumps({"sortie_id": "S1"}))
    files.append("S1.track.csv", "sim_time_s,x_m\n" + "".join(f"{i},{i * 0.1:.1f}\n" for i in range(4000 if big else 3)))
    files.append("S1.events.jsonl", '{"code":"LINK_LOST"}')
    return files


def transfer(files, receiver, manifest_id, entries, asked):
    by_id = {e["file_id"]: e for e in entries}
    for file_id in asked:
        for chunk in files.chunks(by_id[file_id]):
            receiver.chunk(manifest_id, chunk)


def test_missing_files_are_sent_verified_and_kept_at_the_source(tmp_path):
    files = scout_with_files(tmp_path, big=True)
    entries = files.manifest()
    assert {e["name"] for e in entries} == {"S1.json", "S1.track.csv", "S1.events.jsonl"}
    assert len(files.chunks(next(e for e in entries if e["name"] == "S1.track.csv"))) > 1  # really chunked
    receiver = SyncReceiver(tmp_path / "jaafar", clock=Clock())
    asked = receiver.start("M1", entries)
    assert sorted(asked) == sorted(e["file_id"] for e in entries)
    transfer(files, receiver, "M1", entries, asked)
    assert receiver.status() == {"manifest_id": "M1", "phase": "complete", "required_total": 3,
                                 "required_verified": 3, "failed_file_ids": []}
    for e in entries:
        assert (tmp_path / "jaafar" / e["name"]).read_bytes() == (tmp_path / "scout" / e["name"]).read_bytes()
    files.mark_persisted([e["file_id"] for e in entries])
    assert files.manifest() == []  # not offered again
    assert all((tmp_path / "scout" / e["name"]).exists() for e in entries)  # never deleted


def test_only_what_jaafar_lacks_is_requested(tmp_path):
    files = scout_with_files(tmp_path)
    entries = files.manifest()
    receiver = SyncReceiver(tmp_path / "jaafar", clock=Clock())
    transfer(files, receiver, "M1", entries, receiver.start("M1", entries))
    files.append("S2.json", "{}")  # a later sortie; S1 was never marked persisted on the scout
    second = files.manifest()
    asked = receiver.start("M2", second)
    assert [e["name"] for e in second if e["file_id"] in asked] == ["S2.json"]
    assert receiver.start("M2", second) == []  # a repeated manifest asks for nothing new


def test_a_corrupted_copy_is_rejected_and_asked_for_again(tmp_path):
    files = scout_with_files(tmp_path)
    files.corrupt_next = True
    entries = files.manifest()
    clock = Clock()
    receiver = SyncReceiver(tmp_path / "jaafar", clock=clock)
    transfer(files, receiver, "M1", entries, receiver.start("M1", entries))
    assert receiver.status()["required_verified"] == 0 and receiver.mismatches() == 3
    assert not any((tmp_path / "jaafar" / e["name"]).exists() for e in entries)  # nothing unverified is kept
    transfer(files, receiver, "M1", entries, receiver.due())
    assert receiver.status()["phase"] == "complete"


def test_a_silent_scout_ends_incomplete_after_the_attempts(tmp_path):
    files = scout_with_files(tmp_path)
    files.stalled = True
    entries = files.manifest()
    clock = Clock()
    receiver = SyncReceiver(tmp_path / "jaafar", clock=clock)
    asked = receiver.start("M1", entries)
    for _ in range(ATTEMPTS + 1):
        transfer(files, receiver, "M1", entries, asked)
        clock.t += 10
        asked = receiver.due()
    status = receiver.status()
    assert status["phase"] == "incomplete" and len(status["failed_file_ids"]) == 3


def test_history_survives_reopening(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite")
    store.put("missions", "P1", {"plan_id": "P1", "status": "running"})
    store.put("missions", "P1", {"plan_id": "P1", "status": "completed"})
    store.put("sorties", "S1", {"sortie_id": "S1", "state": "DOCKED_OFF"})
    store.close()
    again = HistoryStore(tmp_path / "history.sqlite")
    assert again.latest("missions", 10) == [{"plan_id": "P1", "status": "completed"}]
    assert again.count("sorties") == 1
    again.close()
