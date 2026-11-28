"""The scripts that prepare answer files: they must never touch final letters' answers wrongly."""

import sys

import yaml

from letter_explainer.answers import check, load
from scripts import draft_answers, prepare_final_answers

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


def test_a_started_answer_file_is_never_replaced(monkeypatch, tmp_path, capsys):
    (tmp_path / "L003").mkdir()
    started = "letter_type: bank\nsender:\n"
    (tmp_path / "L003" / "answers.yaml").write_text(started, encoding="utf-8")
    assert run(prepare_final_answers, monkeypatch, tmp_path) == 0
    assert (tmp_path / "L003" / "answers.yaml").read_text(encoding="utf-8") == started
    assert "kept as it is" in capsys.readouterr().out
    assert yaml.safe_load(started)["letter_type"] == "bank"
