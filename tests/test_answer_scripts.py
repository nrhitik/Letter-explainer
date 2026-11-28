"""The scripts that prepare answer files: they must never touch final letters' answers wrongly."""

import builtins
import datetime as dt
import sys

import yaml

from letter_explainer.answers import check, load
from scripts import draft_answers, fill_answers, prepare_final_answers

SPLIT = "build: [L001]\ntest: [L002, L003]\ncheck: [L002]\nfinal: [L003]\n"


def run(module, monkeypatch, tmp_path, *args):
    (tmp_path / "split.yaml").write_text(SPLIT, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["x", *args, "--data", str(tmp_path), "--split", str(tmp_path / "split.yaml")])
    return module.main()


def test_drafts_are_refused_for_final_letters(monkeypatch, tmp_path, capsys):
    assert run(draft_answers, monkeypatch, tmp_path, "L003") == 1
    assert "Final letters must be answered from scratch" in capsys.readouterr().out


def test_final_letters_get_a_key_fields_form(monkeypatch, tmp_path):
    (tmp_path / "L003").mkdir()
    (tmp_path / "L003" / "answers.yaml").write_text("letter_type:\nsender:\nreferences: []\n", encoding="utf-8")
    assert run(prepare_final_answers, monkeypatch, tmp_path) == 0
    data, problem = load(tmp_path / "L003" / "answers.yaml")
    assert problem is None and data["scope"] == "key_fields"
    assert check(data).status() == "not started"
    assert not (tmp_path / "L002" / "answers.yaml").exists()  # check letters are left alone


def typing(monkeypatch, *answers):
    """Stand in for the person at the keyboard."""
    left = list(answers)

    def fake_input(prompt=""):
        if not left:
            raise EOFError
        return left.pop(0)

    monkeypatch.setattr(builtins, "input", fake_input)


def test_the_helper_writes_a_correct_key_fields_file(monkeypatch, tmp_path):
    (tmp_path / "L003").mkdir()
    typing(
        monkeypatch,
        "9", "3",                 # letter type: 9 is not an option, asked again -> bank
        "Beispielbank AG", "2",   # sender, company
        "35.13.2026", "5.6.26",   # an impossible date, asked again
        "y", "55,08", "1", "n",   # one amount, you pay it
        "y", "2", "2", "2", "3", "n",  # a deadline: 2 weeks, start not stated
        "y", "",                  # action needed, no notes
        "y",                      # save
    )
    assert run(fill_answers, monkeypatch, tmp_path) == 0  # no letter named: the next final letter, L003
    data, problem = load(tmp_path / "L003" / "answers.yaml")
    assert problem is None and check(data).status() == "ok"
    assert data["scope"] == "key_fields" and data["letter_type"] == "bank" and data["sender_kind"] == "company"
    assert data["letter_date"] == dt.date(2026, 6, 5)
    assert data["amounts"] == [{"amount": "55,08", "category": "pay"}]
    assert data["deadlines"] == [{"kind": "relative", "count": 2, "unit": "weeks", "starts_from": "unclear"}]
    assert data["action_needed"] is True


def test_the_helper_is_only_for_final_letters(monkeypatch, tmp_path, capsys):
    assert run(fill_answers, monkeypatch, tmp_path, "L001") == 1
    assert "not a final letter" in capsys.readouterr().out


def test_stopping_the_helper_saves_nothing(monkeypatch, tmp_path):
    (tmp_path / "L003").mkdir()
    typing(monkeypatch, "3", "Beispielbank AG")  # then the keyboard input ends
    assert run(fill_answers, monkeypatch, tmp_path, "L003") == 1
    assert not (tmp_path / "L003" / "answers.yaml").exists()


def test_a_started_answer_file_is_never_replaced(monkeypatch, tmp_path, capsys):
    (tmp_path / "L003").mkdir()
    started = "letter_type: bank\nsender:\n"
    (tmp_path / "L003" / "answers.yaml").write_text(started, encoding="utf-8")
    assert run(prepare_final_answers, monkeypatch, tmp_path) == 0
    assert (tmp_path / "L003" / "answers.yaml").read_text(encoding="utf-8") == started
    assert "kept as it is" in capsys.readouterr().out
    assert yaml.safe_load(started)["letter_type"] == "bank"
