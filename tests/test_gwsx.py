"""Offline checks for gwsx against a fake gwscli. All data is synthetic."""

from __future__ import annotations

import json
import os
import shlex
import sys
import time
from pathlib import Path

import pytest

from agent_clis import gwsx
from agent_clis.common import AgentCliError


FAKE_GWSCLI = '''\
import json, os, subprocess, sys, time
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "calls.jsonl"), "a", encoding="utf-8") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "env": dict(os.environ)}) + "\\n")
with open(os.path.join(here, "replies.json"), encoding="utf-8") as handle:
    replies = json.load(handle)
with open(os.path.join(here, "calls.jsonl"), encoding="utf-8") as log:
    reply = replies[min(len(log.readlines()), len(replies)) - 1]
if reply.get("hang"):
    # Like the npm launcher: a grandchild that inherits our pipes.
    subprocess.run([sys.executable, "-c", "import time; time.sleep(30)"])
sys.stdout.buffer.write(reply.get("out", "").encode("utf-8"))
sys.stderr.buffer.write(reply.get("err", "").encode("utf-8"))
sys.exit(reply.get("code", 0))
'''
SIGNED_OUT = (
    "Error: failed to obtain token source: no valid cached token found. "
    "Run `gwscli auth login gmail search_threads` before rerunning this command\n"
)
LONG_URL = "https://links.example.com/track/" + "a1b2" * 40


class Fake:
    def __init__(self, folder: Path):
        self.folder = folder
        self.script = folder / "fake_gwscli.py"
        self.script.write_text(FAKE_GWSCLI, encoding="utf-8")

    def replies(self, *replies):
        encoded = [reply if "raw" not in reply else {"out": json.dumps(reply["raw"])} for reply in replies]
        (self.folder / "replies.json").write_text(json.dumps(encoded), encoding="utf-8")

    def returns(self, *payloads):
        self.replies(*({"raw": payload} for payload in payloads))

    @property
    def calls(self):
        log = self.folder / "calls.jsonl"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


@pytest.fixture
def fake(tmp_path, monkeypatch):
    home = tmp_path / "home dir"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("AGENT_CLIS_CACHE", str(tmp_path / "cache"))
    folder = tmp_path / "bin"
    folder.mkdir()
    fake = Fake(folder)
    monkeypatch.setattr(gwsx, "resolve_gwscli", lambda: [sys.executable, str(fake.script)])
    return fake


def thread(idx=1, **message):
    latest = {
        "sender": "sender@example.com",
        "date": "2026-01-02T03:04:05Z",
        "subject": f"Subject {idx}",
        "snippet": "do not print me",
        **message,
    }
    return {"id": f"thread{idx}", "messageCount": 3, "messages": [latest]}


# --- mail search ---


def test_mail_search_prints_one_line_per_thread(fake, capsys):
    names = [{"emailAddress": "SENDER@example.com", "displayName": "Test Sender"}]
    fake.returns({"threads": [thread(1, addressDisplayNames=names), thread(2, subject="a\nb\u200b\x1b[31m")]})
    assert gwsx.main(["mail", "search", "in:inbox"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "thread1 | 2026-01-02T03:04Z | Test Sender <sender@example.com> | Subject 1 | 3 msg"
    assert out[1] == "thread2 | 2026-01-02T03:04Z | sender@example.com | a b[31m | 3 msg"
    assert len(out) == 2
    assert fake.calls[0]["argv"] == [
        "gmail", "search_threads", "--query=in:inbox", "--view=THREAD_VIEW_SUMMARY", "--pageSize=10",
    ]


def test_mail_search_json_is_one_compact_document(fake, capsys):
    fake.returns({"threads": [thread()], "nextPageToken": "next"})
    assert gwsx.main(["mail", "search", "x", "--json"]) == 0
    out = capsys.readouterr().out
    assert out.count("\n") == 1
    data = json.loads(out)
    assert data == {
        "threads": [
            {
                "id": "thread1",
                "date": "2026-01-02T03:04:05Z",
                "from": "sender@example.com",
                "subject": "Subject 1",
                "messages": 3,
            }
        ],
        "more": True,
    }


@pytest.mark.parametrize(
    "argv, message",
    [
        (["mail", "search", "x"], "No threads found."),
        (["drive", "search", "x"], "No files found."),
        (["cal", "list"], "No events found."),
    ],
)
def test_empty_object_means_no_results(fake, capsys, argv, message):
    fake.returns({})
    assert gwsx.main(argv) == 0
    assert capsys.readouterr().out.startswith(message)


def test_search_reports_more_pages_and_withheld_threads(fake, capsys):
    omitted = {"omittedReasonCounts": [{"reason": "SPAM", "omittedCount": 2}]}
    fake.returns({"threads": [thread()], "nextPageToken": "next", "omittedContent": omitted})
    assert gwsx.main(["mail", "search", "x", "--limit", "1"]) == 0
    out = capsys.readouterr().out
    assert "[more threads exist" in out
    assert "[withheld_by_google: 2 SPAM]" in out


def test_search_enforces_limit_when_gwscli_returns_extra(fake, capsys):
    fake.returns({"threads": [thread(1), thread(2)]})
    assert gwsx.main(["mail", "search", "x", "--limit", "1"]) == 0
    out = capsys.readouterr().out
    assert "thread2" not in out
    assert "[more threads exist" in out


def test_search_follows_empty_pages(fake, capsys):
    fake.returns({"nextPageToken": "p2"}, {"threads": [thread()]})
    assert gwsx.main(["mail", "search", "x"]) == 0
    assert "thread1" in capsys.readouterr().out
    assert "--pageToken=p2" in fake.calls[1]["argv"]


def test_search_stops_after_too_many_empty_pages(fake, capsys):
    fake.returns({"nextPageToken": "again"})
    assert gwsx.main(["mail", "search", "x"]) == 0
    out = capsys.readouterr().out
    assert "No threads found in the pages checked." in out
    assert "[more threads exist" in out
    assert len(fake.calls) == gwsx.MAX_EMPTY_PAGES


# --- mail read ---


def test_mail_read_strips_links_padding_and_blank_lines(fake, capsys):
    body = f"Hello\r\n\u034f \u200c \u00ad\r\n \r\n\r\nSee <{LONG_URL}> or https://example.com/a.\n({LONG_URL})\n{LONG_URL}\nBye"
    fake.returns({"id": "t", "messages": [{**thread()["messages"][0], "plaintextBody": body}]})
    assert gwsx.main(["mail", "read", "t"]) == 0
    out = capsys.readouterr().out
    assert "## 1. sender@example.com | 2026-01-02T03:04Z | Subject 1\nHello\n\nSee [link] or https://example.com/a.\n[link]\nBye\n" in out
    assert "links.example.com" not in out
    assert "[3 long links replaced; use --keep-links to show them]" in out
    assert "untrusted" in out.splitlines()[0]
    assert fake.calls[0]["argv"] == ["gmail", "get_thread", "--threadId=t", "--messageFormat=PLAIN_TEXT"]


def test_mail_read_keep_links(fake, capsys):
    fake.returns({"messages": [{"plaintextBody": f"See {LONG_URL}"}]})
    assert gwsx.main(["mail", "read", "t", "--keep-links"]) == 0
    out = capsys.readouterr().out
    assert LONG_URL in out
    assert "links replaced" not in out


def test_mail_read_budget_favours_the_newest_message(fake, capsys):
    messages = [{"plaintextBody": letter * 100} for letter in "abc"]
    fake.returns({"messages": messages, "messageCount": 4})
    assert gwsx.main(["mail", "read", "t", "--max-chars", "150", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [row["body"] for row in data["messages"]] == [
        "[truncated 100 chars]", "b" * 50 + "\n\n[truncated 50 chars]", "c" * 100,
    ]
    assert data["truncated"] is True
    assert data["messages_not_returned"] == 1


def test_mail_read_caps_by_default_and_full_opts_out(fake, capsys):
    fake.returns({"messages": [{"plaintextBody": "word " * 20000}]})
    assert gwsx.main(["mail", "read", "t"]) == 0
    out = capsys.readouterr().out
    assert len(out) < gwsx.DEFAULT_READ_CHARS + 1000
    assert "[thread truncated" in out
    assert gwsx.main(["mail", "read", "t", "--full"]) == 0
    assert "truncated" not in capsys.readouterr().out


def test_mail_read_names_attachments_and_missing_bodies(fake, capsys):
    fake.returns({"messages": [{"snippet": "short preview", "attachments": [{"filename": "report.pdf"}]}]})
    assert gwsx.main(["mail", "read", "t"]) == 0
    out = capsys.readouterr().out
    assert "Attachments: report.pdf" in out
    assert "[no plain-text body; snippet: short preview]" in out


def test_mail_read_empty_result_is_an_error(fake, capsys):
    fake.returns({})
    assert gwsx.main(["mail", "read", "t"]) == 1
    assert capsys.readouterr().err == "error: No messages returned for thread t.\n"


def test_cleaning_keeps_joiners_inside_words_and_drops_hidden_tags():
    assert gwsx.strip_invisible("\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645") == "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645"
    assert gwsx.strip_invisible("a\U000e0049\U000e0047b \u200c\u200c c") == "ab  c"


def test_shorten_links_handles_markdown_and_parentheses():
    assert gwsx.shorten_links(f"[Open]({LONG_URL})[Next]({LONG_URL}_(x)).") == ("[Open][link][Next][link].", 2)


# --- drive ---


def test_drive_search_lists_reduced_fields(fake, capsys):
    files = [
        {"id": "f1", "title": "Plan", "mimeType": "application/vnd.google-apps.document",
         "modifiedTime": "2026-01-02T03:04:05.678Z", "contentSnippet": "do not print me"},
        {"id": "f2", "title": "Scan", "mimeType": "application/pdf"},
        {"id": "f3", "title": "Box", "mimeType": "application/vnd.google-apps.folder"},
    ]
    fake.returns({"files": files})
    assert gwsx.main(["drive", "search", "plan"]) == 0
    assert capsys.readouterr().out.splitlines()[:3] == [
        "f1 | Plan | doc | 2026-01-02T03:04Z", "f2 | Scan | pdf | ?", "f3 | Box | folder | ?",
    ]
    assert fake.calls[0]["argv"] == [
        "drive", "search_files", "--query=title contains 'plan' or fullText contains 'plan'",
        "--excludeContentSnippets", "--pageSize=10",
    ]


def test_drive_plain_words_cannot_add_clauses():
    assert gwsx.drive_query("a' or trashed = true or title contains '\\") == (
        "title contains 'a\\' or trashed = true or title contains \\'\\\\' or "
        "fullText contains 'a\\' or trashed = true or title contains \\'\\\\'"
    )


def test_drive_raw_query_passes_through(fake):
    fake.returns({})
    assert gwsx.main(["drive", "search", "owner = 'me'", "--raw-query"]) == 0
    assert "--query=owner = 'me'" in fake.calls[0]["argv"]


def test_drive_read_caps_text_and_keeps_links_and_indentation(fake, capsys):
    fake.returns({"title": "Notes", "fileContent": f"top\n\n\n\n    indented {LONG_URL}\n" + "x" * 9000})
    assert gwsx.main(["drive", "read", "f1"]) == 0
    out = capsys.readouterr().out
    assert f"# Notes\ntop\n\n    indented {LONG_URL}\n" in out
    assert "[file truncated; use --max-chars N or --full]" in out
    assert fake.calls[0]["argv"] == ["drive", "read_file_content", "--fileId=f1"]


@pytest.mark.parametrize("payload, text", [({"textFormattingNotSupported": True}, "unsupported"), ({}, "No content")])
def test_drive_read_without_text_is_an_error(fake, capsys, payload, text):
    fake.returns(payload)
    assert gwsx.main(["drive", "read", "f1"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert text in captured.err


# --- calendar ---


def test_cal_list_prints_events_in_a_bounded_window(fake, capsys):
    events = [
        {"id": "e1", "summary": "Standup", "status": "confirmed",
         "start": {"dateTime": "2026-01-05T09:00:00-08:00"}, "end": {"dateTime": "2026-01-05T09:15:00-08:00"}},
        {"id": "e2", "status": "tentative", "start": {"date": "2026-01-06"}, "end": {"date": "2026-01-07"}},
    ]
    fake.returns({"events": events})
    assert gwsx.main(["cal", "list", "--days", "2"]) == 0
    assert capsys.readouterr().out.splitlines()[:2] == [
        "2026-01-05T09:00-08:00 | 2026-01-05T09:15-08:00 | Standup | e1",
        "2026-01-06 | 2026-01-07 | (no title) (all day, end date exclusive; tentative) | e2",
    ]
    argv = fake.calls[0]["argv"]
    assert argv[:2] == ["calendar", "list_events"]
    flags = dict(item.removeprefix("--").split("=", 1) for item in argv[2:])
    start, end = (gwsx.dt.datetime.fromisoformat(flags[name]) for name in ("startTime", "endTime"))
    assert start.tzinfo is not None
    assert end - start == gwsx.dt.timedelta(days=2)
    assert (flags["orderBy"], flags["pageSize"]) == ("startTime", "10")


# --- running gwscli ---


def test_only_read_commands_are_allowed(fake):
    assert gwsx.READ_COMMANDS == {
        ("gmail", "search_threads"), ("gmail", "get_thread"), ("drive", "search_files"),
        ("drive", "read_file_content"), ("calendar", "list_events"),
    }
    with pytest.raises(AgentCliError, match="read-only allowlist"):
        gwsx.run_gwscli("gmail", "send_message", {}, None)
    assert fake.calls == []


def test_user_input_stays_a_single_flag_value(fake):
    fake.returns({})
    query = '--oauth_token=x; $(touch pwned) & "quoted" \u00e9'
    assert gwsx.main(["mail", "search", "--", query]) == 0
    assert fake.calls[0]["argv"][2] == f"--query={query}"


def test_gwscli_missing(monkeypatch, capsys):
    monkeypatch.setattr(gwsx.shutil, "which", lambda name: None)
    assert gwsx.main(["mail", "search", "x"]) == 1
    assert "npm install -g @googleworkspace/gwscli" in capsys.readouterr().err


@pytest.mark.skipif(sys.platform == "win32", reason="uses a shebang script")
def test_finds_and_runs_gwscli_on_path(fake, tmp_path, monkeypatch, capsys):
    monkeypatch.undo()
    exe = fake.folder / "gwscli"
    exe.write_text(f"#!{sys.executable}\n{FAKE_GWSCLI}", encoding="utf-8")
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", str(fake.folder))
    fake.returns({"threads": [thread()]})
    assert gwsx.main(["mail", "search", "x"]) == 0
    assert "thread1" in capsys.readouterr().out


@pytest.mark.parametrize("extra", [[], ["--json"]])
@pytest.mark.parametrize(
    "command", [["mail", "search", "x"], ["mail", "read", "t"], ["drive", "search", "x"], ["drive", "read", "f"], ["cal", "list"]]
)
def test_never_saves_responses_to_disk(fake, tmp_path, capsys, command, extra):
    def files():
        return {path for path in tmp_path.rglob("*") if path.name != "calls.jsonl"}

    message = {"sender": "sender@example.com", "plaintextBody": "private"}
    fake.returns({"messages": [message], "fileContent": "private", "title": "t"})
    before = files()
    assert gwsx.main([*command, *extra]) == 0
    assert files() == before
    assert "cache" not in capsys.readouterr().out


def test_not_signed_in_names_the_login_command(fake, capsys):
    fake.replies({"err": SIGNED_OUT, "code": 1})
    assert gwsx.main(["mail", "search", "x"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.endswith("Run: gwscli auth login gmail drive calendar --bundle=readonly\n")
    assert captured.err.count("\n") == 1


def test_failure_reports_one_capped_line_without_the_usage_dump(fake, capsys):
    fake.replies({"err": "gwscli (npm): updating\nError: " + "bad " * 200 + "\nUsage:\n  gwscli gmail\n", "code": 3})
    assert gwsx.main(["mail", "search", "x"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: gwscli gmail search_threads failed (exit 3): bad bad")
    assert "Usage" not in err
    assert err.count("\n") == 1 and len(err) < 300


@pytest.mark.parametrize("out", ["", "not json", "[1]"])
def test_bad_output_is_a_clean_error(fake, capsys, out):
    fake.replies({"out": out})
    assert gwsx.main(["mail", "search", "x"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "JSON" in captured.err


def test_timeout_stops_the_whole_process_tree(fake, monkeypatch, capsys):
    monkeypatch.setattr(gwsx, "TIMEOUT_SECONDS", 1)
    fake.replies({"hang": True})
    started = time.monotonic()
    assert gwsx.main(["mail", "search", "x"]) == 1
    assert time.monotonic() - started < 15
    assert "timed out after 1 seconds" in capsys.readouterr().err


@pytest.mark.parametrize("nested", [False, True])
def test_windows_npm_shim_is_replaced_by_node(tmp_path, monkeypatch, nested):
    package = Path("@googleworkspace/gwscli/bin/gwscli.js")
    folder = tmp_path / "node_modules" / ".bin" if nested else tmp_path
    script = tmp_path / "node_modules" / package
    script.parent.mkdir(parents=True)
    script.touch()
    folder.mkdir(exist_ok=True)
    (folder / "node.exe").touch()
    monkeypatch.setattr(gwsx, "is_windows", lambda: True)
    monkeypatch.setattr(gwsx.shutil, "which", lambda name: str(folder / f"{name}.CMD"))
    assert gwsx.resolve_gwscli() == [str(folder / "node.exe"), str(script)]


def test_windows_unknown_shim_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(gwsx, "is_windows", lambda: True)
    monkeypatch.setattr(gwsx.shutil, "which", lambda name: str(tmp_path / f"{name}.cmd"))
    with pytest.raises(AgentCliError, match="Could not find the gwscli package"):
        gwsx.resolve_gwscli()


def test_windows_native_binary_runs_directly(monkeypatch):
    monkeypatch.setattr(gwsx, "is_windows", lambda: True)
    monkeypatch.setattr(gwsx.shutil, "which", lambda name: "C:\\tools\\gwscli.EXE")
    assert gwsx.resolve_gwscli() == ["C:\\tools\\gwscli.EXE"]


# --- profiles ---


def test_profile_changes_only_the_child_environment(fake, monkeypatch):
    for name in gwsx.PROFILE_ENV_DROP:
        monkeypatch.setenv(name, "other-account")
    before = dict(os.environ)
    home = gwsx.profile_home("work")
    home.mkdir(parents=True)
    fake.returns({})
    assert gwsx.main(["mail", "search", "x", "--profile", "work"]) == 0
    assert gwsx.main(["mail", "search", "x"]) == 0
    assert dict(os.environ) == before
    with_profile, default = (call["env"] for call in fake.calls)
    assert with_profile["HOME"] == str(home)
    assert not set(gwsx.PROFILE_ENV_DROP) & set(with_profile)
    assert default["HOME"] == before["HOME"]


def test_windows_profile_moves_the_config_folders_too(monkeypatch):
    monkeypatch.setattr(gwsx, "is_windows", lambda: True)
    env, home = gwsx.child_env("work"), gwsx.profile_home("work")
    assert env["USERPROFILE"] == env["HOME"] == str(home)
    assert Path(env["APPDATA"]).is_relative_to(home)
    command = gwsx.profile_command("work", gwsx.LOGIN_ARGS)
    assert f"set USERPROFILE={home}&" in command
    assert f"set APPDATA={env['APPDATA']}&" in command


@pytest.mark.parametrize("exists", [False, True])
def test_signed_out_profile_names_its_own_login_command(fake, capsys, exists):
    home = gwsx.profile_home("work")
    if exists:
        home.mkdir(parents=True)
    fake.replies({"err": SIGNED_OUT, "code": 1})
    assert gwsx.main(["cal", "list", "--profile", "work"]) == 1
    err = capsys.readouterr().err
    assert "profile 'work'" in err
    if sys.platform != "win32":
        assert f"HOME={shlex.quote(str(home))} {gwsx.LOGIN_ARGS}" in err
    assert len(fake.calls) == int(exists)  # a mistyped profile never starts gwscli
    assert home.exists() is exists


@pytest.mark.parametrize("name", ["../x", "a/b", "a\\b", "..", ".hidden", "", "C:", "nul", "a b", "x\n", "-x", "a" * 65])
def test_profile_name_cannot_escape_the_profiles_folder(fake, name):
    with pytest.raises(SystemExit) as exc:
        gwsx.main(["cal", "list", f"--profile={name}"])
    assert exc.value.code == 2
    assert fake.calls == []


@pytest.mark.parametrize(
    "argv",
    [
        ["mail", "search", " "],
        ["mail", "search", "x", "--limit", "0"],
        ["mail", "search", "x", "--limit", "51"],
        ["mail", "read", "t", "--max-chars", "-1"],
        ["cal", "list", "--days", "0"],
        ["mail", "send"],
    ],
)
def test_usage_errors_exit_2(fake, argv):
    with pytest.raises(SystemExit) as exc:
        gwsx.main(argv)
    assert exc.value.code == 2
