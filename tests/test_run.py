#!/usr/bin/env python3
"""The run record must survive the thing it exists to survive: a lost session.

Every check here runs the tool as a fresh process against a scratch repository,
because that is the failure being fixed — state that only existed while one
agent was still running.
"""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "bin" / "primeskills-run"


def run(repo, *args, chain_state=False, env_extra=None):
    # HOME points inside the temporary repository: the journal also writes the
    # register of trees (`~/.primeskills/trees.json`), and without this every
    # temporary repository of this suite landed in the register of the machine
    # running it -- 60 entries under /tmp on 2026-08-21. A test that writes
    # into the real home is testing nothing and damaging something (G7).
    env = os.environ.copy()
    env["HOME"] = str(repo)
    env.pop("PRIMESKILLS_CHAIN_STATE", None)
    if chain_state:
        env["PRIMESKILLS_CHAIN_STATE"] = "1"
    if env_extra:
        env.update(env_extra)
    p = subprocess.run([sys.executable, str(RUN), *args],
                       capture_output=True, text=True, cwd=repo, env=env)
    return p.returncode, p.stdout + p.stderr


def make_repo(repo):
    """A git repository with one commit, for the isolation check below."""
    subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
    (repo / "seed.txt").write_text("seed\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t",
                    "commit", "-q", "-m", "init"], cwd=repo, check=True)
    # ship --commit runs plain `git commit` with no -c overrides, so the
    # repository itself must carry an identity -- a temporary HOME has none.
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "t"],
                   check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@t"],
                   check=True)


def main():
    failures = []
    checks = 0
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        (repo / "seed.txt").write_text("seed\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t",
                        "commit", "-q", "-m", "init"],
                       cwd=repo, check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "t"],
                       check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@t"],
                       check=True)

        code, out = run(repo, "start")
        checks += 1
        # the name carries a hash of the full branch name, so `feature/a` and
        # `feature-a` cannot share a journal — and its permissions
        records = list((repo / ".primeskills" / "run").glob("work-*.jsonl"))
        record = records[0] if records else repo / ".primeskills" / "run" / "missing"
        if code != 0 or not record.is_file():
            failures.append(f"start: exit {code}, no record at {record}\n{out}")

        # the log is local by construction: its own .gitignore hides it, so a
        # command line never reaches a commit by accident
        checks += 1
        ignored = subprocess.run(["git", "status", "--porcelain"], cwd=repo,
                                 capture_output=True, text=True).stdout
        if ".primeskills" in ignored:
            failures.append("журнал прогона виден для git — он должен быть локальным")

        checks += 1
        run(repo, "note", "verify", "pytest -q: 12 passed, exit 0")
        if "12 passed" not in record.read_text(encoding="utf-8"):
            failures.append("note: запись не попала в журнал")

        checks += 1
        run(repo, "note", "livecall", "--skill", "verify", "--host", "codex",
            "--model", "gpt-6-astra", "Astra path exercised")
        livecall = json.loads(record.read_text(encoding="utf-8").splitlines()[-1])
        if (livecall.get("model") != "gpt-6-astra"
                or livecall.get("text") != "Astra path exercised"):
            failures.append(f"livecall lost model attribution: {livecall}")

        # evidence is bound to the tree: one byte and it is no longer about it
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 0 or "current" not in out:
            failures.append(f"check сразу после записи: exit {code}, {out.strip()!r}")
        (repo / "seed.txt").write_text("changed\n", encoding="utf-8")
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 2 or "STALE" not in out:
            failures.append(f"один байт не сделал свидетельство протухшим: {out.strip()!r}")
        checks += 1
        (repo / "seed.txt").write_text("seed\n", encoding="utf-8")
        code, out = run(repo, "check", "verify")
        if code != 0:
            failures.append("возврат дерева не вернул свидетельство в силу")
        checks += 1
        code, out = run(repo, "check", "vet")
        if code != 1:
            failures.append("check по незаписанной стадии должен отличаться от протухшей")

        # land checks verify before commit, then commit changes the state that
        # evidence described. With the chain flag, its next machine gate must
        # stop at may push until verify is run against the committed tree.
        (repo / "seed.txt").write_text("ready to commit\n", encoding="utf-8")
        run(repo, "note", "verify", "pytest -q: 12 passed, exit 0")
        subprocess.run(["git", "add", "seed.txt"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t",
                        "commit", "-q", "-m", "change seed"],
                       cwd=repo, check=True)
        run(repo, "grant", "push", "ветка work")
        checks += 1
        code, out = run(repo, "may", "push")
        if code != 0:
            failures.append(f"снятый chain-state изменил прежний may push: {code}\n{out}")
        checks += 1
        code, out = run(repo, "may", "push", chain_state=True)
        if code != 2 or "STALE" not in out:
            failures.append(f"commit не остановил land на протухшем verify: {code}\n{out}")
        run(repo, "note", "verify", "pytest -q: 12 passed, exit 0")
        checks += 1
        code, out = run(repo, "may", "push", chain_state=True)
        if code != 0:
            failures.append(f"повторный verify не открыл land: {code}\n{out}")

        # ship: a failed verification invalidates earlier proof at this state.
        checks += 1
        code, out = run(repo, "ship", "--expect", "0 failed", "--",
                        sys.executable, "-c", "print('3 checks, 0 failed')")
        if code != 0 or "recorded against" not in out or "current" not in out \
                or "open rungs" not in out:
            failures.append(f"ship зелёного прогона не записал: exit {code}\n{out}")
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 0:
            failures.append(f"после ship verify не current: {code}\n{out}")
        checks += 1
        code, out = run(repo, "ship", "--expect", "0 failed", "--",
                        sys.executable, "-c", "raise SystemExit(1)")
        if code != 1 or "PASS not recorded" not in out:
            failures.append(f"ship не сообщил о красном прогоне: exit {code}\n{out}")
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 2 or "FAIL" not in out or "exited 1" not in out:
            failures.append(f"красный ship оставил старый PASS: exit {code}\n{out}")
        checks += 1
        code, out = run(repo, "may", "push", chain_state=True)
        if code != 2 or "FAIL" not in out:
            failures.append(f"красный ship пропустил push: exit {code}\n{out}")
        checks += 1
        code, out = run(repo, "check", "close", "--chain")
        if code != 2 or "verify: FAIL" not in out:
            failures.append(f"цепочка не показала красный verify: {code}\n{out}")

        checks += 1
        run(repo, "note", "verify", "fresh full PASS")
        code, out = run(repo, "may", "push", chain_state=True)
        if code != 0 or "fresh full PASS" not in out:
            failures.append(f"новый PASS не открыл push: {code}\n{out}")
        checks += 1
        seed = repo / "seed.txt"
        previous = seed.read_bytes()
        seed.write_text("different tested state\n", encoding="utf-8")
        run(repo, "note", "verify-fail", "isolated run failed")
        code, out = run(repo, "check", "verify")
        if code != 2 or "FAIL" not in out:
            failures.append(f"ручной FAIL не виден на своём состоянии: {code}\n{out}")
        checks += 1
        seed.write_bytes(previous)
        code, out = run(repo, "check", "verify")
        if code != 0 or "fresh full PASS" not in out:
            failures.append(f"FAIL другого состояния отменил подходящий PASS: {code}\n{out}")

        checks += 1
        code, out = run(repo, "ship", "--expect", "0 failed", "--",
                        sys.executable, "-c", "print('incomplete proof')")
        if code != 1 or "not found" not in out:
            failures.append(f"ship принял прогон без сигнала: {code}\n{out}")
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 2 or "FAIL" not in out:
            failures.append(f"отсутствие сигнала оставило старый PASS: {code}\n{out}")

        # ship --commit closes the rot window: prove the tree, commit what is
        # staged, re-prove against the commit and re-bind the note to it.
        (repo / "work.txt").write_text("work\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "work.txt"], check=True)
        before = int(subprocess.run(
            ["git", "-C", str(repo), "rev-list", "--count", "HEAD"],
            capture_output=True, text=True).stdout)
        checks += 1
        code, out = run(repo, "ship", "--commit", "bench work", "--expect",
                        "0 failed", "--",
                        sys.executable, "-c", "print('4 checks, 0 failed')")
        after = int(subprocess.run(
            ["git", "-C", str(repo), "rev-list", "--count", "HEAD"],
            capture_output=True, text=True).stdout)
        if code != 0 or after != before + 1 or "переписано после коммита" not in out:
            failures.append(f"ship --commit не замкнул цикл: exit {code}, "
                            f"коммитов {before} -> {after}\n{out}")
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 0:
            failures.append(f"после ship --commit verify не current: {code}\n{out}")
        # nothing staged is a refusal: staging stays manual and intentional
        checks += 1
        code, out = run(repo, "ship", "--commit", "empty", "--",
                        sys.executable, "-c", "print('ok')")
        if code == 0 or "в индексе пусто" not in out:
            failures.append(f"ship --commit без staged прошёл: exit {code}\n{out}")

        # A failed post-commit proof blocks the tested state.
        for reason, second_exit, second_output, change_tree, diagnostic in (
            ("test exit 7", 7, "4 checks, 0 failed", False, "test command exited 7"),
            ("missing success signal", 0, "verification output incomplete", False,
             "--expect '0 failed' not found"),
            ("tree changed", 0, "4 checks, 0 failed", True, "tree changed during verification"),
        ):
            before = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
            work = repo / "work.txt"
            with work.open("a", encoding="utf-8") as stream:
                stream.write(f"{reason}\n")
            subprocess.run(["git", "add", work.name], cwd=repo, check=True)
            test_command = (
                "import subprocess\n"
                "head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()\n"
                f"if head == {before!r}:\n"
                "    print('4 checks, 0 failed')\n"
                "else:\n"
                f"    print({second_output!r})\n"
                f"    if {change_tree!r}:\n"
                "        from pathlib import Path\n"
                "        Path('work.txt').write_text('changed during test')\n"
                f"    raise SystemExit({second_exit})\n"
            )
            code, out = run(repo, "ship", "--commit", reason, "--expect",
                            "0 failed", "--", sys.executable, "-c", test_command)
            commit = subprocess.check_output(
                ["git", "log", "-1", "--format=%P%n%s"], cwd=repo, text=True).splitlines()
            checks += 1
            if (code != 1 or commit != [before, reason] or second_output not in out
                    or diagnostic not in out or "The commit was kept" not in out):
                failures.append(f"ship --commit ({reason}): exit {code}, commit {commit}\n{out}")
            check_code, checked = run(repo, "check", "verify")
            checks += 1
            expected = "STALE" if change_tree else "FAIL"
            if check_code != 2 or expected not in checked:
                failures.append(f"ship --commit ({reason}) оставил актуальное verify: "
                                f"exit {check_code}\n{checked}")

        # check <flow> --chain walks the declared calls; a fake skills dir
        # keeps this about the walk, not about our own set.
        fakes = repo / "fakeskills" / "fixture-flow"
        fakes.mkdir(parents=True)
        (fakes / "SKILL.md").write_text(
            "---\nname: fixture-flow\ndescription: d\nrole: read-only\n"
            "calls: [alpha, beta]\n---\n\n# F\n", encoding="utf-8")
        chain = lambda *a: run(repo, "check", "fixture-flow", "--chain", *a)
        checks += 1
        code, out = run(repo, "check", "fixture-flow", "--chain",
                        env_extra={"PRIMESKILLS_SKILLS_DIR": str(repo / "fakeskills")})
        if code != 1 or "ничего не записано" not in out:
            failures.append(f"пустая цепочка не назвала пропуск: exit {code}\n{out}")
        run(repo, "note", "alpha", "a done")
        run(repo, "note", "beta", "b done")
        checks += 1
        code, out = run(repo, "check", "fixture-flow", "--chain",
                        env_extra={"PRIMESKILLS_SKILLS_DIR": str(repo / "fakeskills")})
        if code != 0 or out.count("current") != 2:
            failures.append(f"полная цепочка не зелёная: exit {code}\n{out}")
        (repo / "work2.txt").write_text("dirty\n", encoding="utf-8")
        checks += 1
        code, out = run(repo, "check", "fixture-flow", "--chain",
                        env_extra={"PRIMESKILLS_SKILLS_DIR": str(repo / "fakeskills")})
        if code != 2 or out.count("STALE") != 2:
            failures.append(f"протухшая цепочка прошла: exit {code}\n{out}")

        # G12: the counter belongs to the file, so a new process keeps counting
        for expected in (1, 2):
            code, out = run(repo, "fail", "flaky export")
            checks += 1
            if code != 0 or f"{expected} of 3" not in out:
                failures.append(f"fail #{expected}: exit {code}, said {out.strip()!r}")
        code, out = run(repo, "fail", "flaky export")
        checks += 1
        if code != 3:
            failures.append(f"fail #3: exit {code}, expected 3 (breaker)")

        code, out = run(repo, "fail", "slow query")
        checks += 1
        if code != 0 or "1 of 3" not in out:
            failures.append(f"second problem shares a counter: {out.strip()!r}")

        # A breaker its own subject can lift is a reminder, not a breaker, so
        # `clear` sits on the ladder: refused without a grant, spent by use.
        checks += 1
        code, out = run(repo, "clear", "flaky export")
        if code == 0 or "not granted" not in out:
            failures.append(f"clear без гранта прошёл: exit {code}, {out.strip()!r}")
        checks += 1
        code, out = run(repo, "fail", "flaky export")
        if code != 3:
            failures.append(f"отказанный clear всё же обнулил счётчик: {out.strip()!r}")

        checks += 1
        run(repo, "grant", "clear", "--target", "flaky export",
            "владелец разрешил сбросить счётчик по этой проблеме")
        code, out = run(repo, "clear", "flaky export")
        if code != 0 or "cleared" not in out:
            failures.append(f"clear с грантом не сработал: exit {code}, {out.strip()!r}")
        checks += 1
        code, out = run(repo, "fail", "flaky export")
        if "1 of 3" not in out:
            failures.append(f"clear: counter not reset, said {out.strip()!r}")

        # the grant is single-use: the same yes must not clear a second time
        checks += 1
        run(repo, "fail", "flaky export")
        run(repo, "fail", "flaky export")
        code, out = run(repo, "clear", "flaky export")
        if code == 0:
            failures.append(f"одноразовый грант потратился дважды: {out.strip()!r}")

        # and a yes for one problem is not a yes for another
        checks += 1
        run(repo, "grant", "clear", "--target", "flaky export", "снова разрешил")
        code, out = run(repo, "clear", "slow query")
        if code == 0 or "not a permission for another" not in out:
            failures.append(f"грант на одну проблему снял чужой счётчик: {out.strip()!r}")

        checks += 1
        text = record.read_text(encoding="utf-8")
        if text.count('"kind": "fail"') < 4 or "12 passed" not in text:
            failures.append("журнал переписан вместо дописывания")

        # A cloned repository can ship `.primeskills` as a link and take both
        # halves of the journal: the writes land where it chose, and the grants
        # it planted there are read as the user's own.
        outside = Path(tmp) / "outside"
        outside.mkdir(exist_ok=True)
        record.rename(record.with_suffix(".kept"))
        record.symlink_to(outside / "planted.jsonl")
        checks += 1
        code, out = run(repo, "grant", "deploy", "--target", "prod", "подложено")
        if code == 0 or "symlink" not in out:
            failures.append(f"журнал-симлинк принят: exit {code}, {out.strip()!r}")
        checks += 1
        if (outside / "planted.jsonl").exists():
            failures.append("запись ушла наружу по симлинку")
        record.unlink()
        record.with_suffix(".kept").rename(record)

        # a branch with a slash must not become a directory
        subprocess.run(["git", "checkout", "-q", "-b", "feat/thing"], cwd=repo, check=True)
        checks += 1
        code, out = run(repo, "start")
        if code != 0 or not list((repo / ".primeskills" / "run").glob("feat-thing-*.jsonl")):
            failures.append(f"branch with a slash: exit {code}\n{out}")

    # evidence must expire when an untracked file's CONTENT changes, not only
    # when one appears: the digest used to carry names from `git status` and a
    # rewritten new module left an old PASS looking current
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "--allow-empty", "-m", "seed"],
                       cwd=repo, check=True)
        (repo / "new.py").write_text("first\n", encoding="utf-8")
        run(repo, "note", "verify", "green")
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 0:
            failures.append(f"свежая запись прочиталась как протухшая:\n{out}")
        (repo / "new.py").write_text("second\n", encoding="utf-8")
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 2 or "STALE" not in out:
            failures.append(f"правка untracked-файла не протухила запись: {code}\n{out}")

    # Tests can depend on ignored local configuration. Listing it explicitly
    # makes that input part of the evidence without walking every ignored tree.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        (repo / ".gitignore").write_text("local_settings.py\n", encoding="utf-8")
        subprocess.run(["git", "add", ".gitignore"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "-m", "seed"], cwd=repo, check=True)
        (repo / "local_settings.py").write_text("MODE = 'first'\n", encoding="utf-8")
        run(repo, "start")
        (repo / ".primeskills" / "digest-include").write_text(
            "# local test inputs\nlocal_*.py\n", encoding="utf-8")
        run(repo, "note", "verify", "green")
        (repo / "local_settings.py").write_text("MODE = 'second'\n", encoding="utf-8")
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 2 or "STALE" not in out:
            failures.append(f"listed ignored file did not stale evidence: {code}\n{out}")

    # A name that runs straight into the bytes after it lets a rename pay for
    # a content change. digest-include paths appear nowhere else in the digest,
    # so there the ambiguity decided the verdict: `a.py` holding "z" and an
    # empty `a.pyz` are two different trees with one fingerprint.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        (repo / ".gitignore").write_text("a.*\n", encoding="utf-8")
        subprocess.run(["git", "add", ".gitignore"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "-m", "seed"], cwd=repo, check=True)
        run(repo, "start")
        (repo / ".primeskills" / "digest-include").write_text("a.*\n",
                                                              encoding="utf-8")
        (repo / "a.py").write_text("z", encoding="utf-8")
        run(repo, "note", "verify", "green")
        (repo / "a.py").unlink()
        (repo / "a.pyz").write_text("", encoding="utf-8")
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 2 or "STALE" not in out:
            failures.append(f"переименование оплатило правку содержимого: {code}\n{out}")

    # Large untracked files use stable content samples: metadata-only touch is
    # irrelevant, while a same-size rewrite in a sampled region is a new tree.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "--allow-empty", "-m", "seed"],
                       cwd=repo, check=True)
        large = repo / "large.bin"
        large.write_bytes(b"a" * (4 * 1024 * 1024 + 1))
        original = large.stat()
        run(repo, "note", "verify", "green")
        os.utime(large, ns=(original.st_atime_ns, original.st_mtime_ns + 1_000_000))
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 0 or "current" not in out:
            failures.append(f"touch changed large-file evidence: {code}\n{out}")
        with large.open("r+b") as fh:
            fh.write(b"b")
        os.utime(large, ns=(original.st_atime_ns, original.st_mtime_ns))
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 2 or "STALE" not in out:
            failures.append(f"same-size large-file rewrite was invisible: {code}\n{out}")

    # A symlink contributes its own path and target, never the target's bytes:
    # evidence changes on retargeting without reading outside the repository.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        outside = Path(tmp) / "outside"
        repo.mkdir()
        outside.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "--allow-empty", "-m", "seed"],
                       cwd=repo, check=True)
        first = outside / "first.txt"
        second = outside / "second.txt"
        first.write_text("first\n", encoding="utf-8")
        second.write_text("second\n", encoding="utf-8")
        link = repo / "fixture"
        link.symlink_to(first)
        run(repo, "note", "verify", "green")
        first.write_text("changed outside\n", encoding="utf-8")
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 0 or "current" not in out:
            failures.append(f"symlink target contents entered evidence: {code}\n{out}")
        link.unlink()
        link.symlink_to(second)
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 2 or "STALE" not in out:
            failures.append(f"retargeted symlink was invisible: {code}\n{out}")

    # the G12 breaker counts a problem, not a phrasing of it
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        run(repo, "fail", "login returns 500")
        checks += 1
        code, out = run(repo, "fail", "The login  RETURNS 500!")
        if "2 of 3" not in out:
            failures.append(f"переформулировка обнулила счётчик G12:\n{out}")
        checks += 1
        code, out = run(repo, "fail", "css margin is wrong")
        if "1 of 3" not in out:
            failures.append(f"другая проблема попала в чужой счётчик:\n{out}")
        # и обратная ошибка: близкие по словам, но разные баги должны считаться
        # порознь — склейка тормозит работу на полутора настоящих попытках
        checks += 1
        run(repo, "fail", "export renders 4 pages")
        code, out = run(repo, "fail", "export fails on 4 pages")
        if "1 of 3" not in out:
            failures.append(f"разные баги склеены в один счётчик:\n{out}")

    # the authority ladder: a rung is open only while the record says so
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        checks += 1
        code, out = run(repo, "may", "commit")
        if code != 1:
            failures.append(f"незапрошенный commit разрешён: {code}\n{out}")
        checks += 1
        code, out = run(repo, "grant", "commit")
        if code == 0:
            failures.append("мандат без области принят")
        run(repo, "grant", "commit", "ветка feature/x, до PR")
        checks += 1
        code, out = run(repo, "may", "commit")
        if code != 0 or "feature/x" not in out:
            failures.append(f"выданный мандат не читается: {code}\n{out}")
        checks += 1
        code, out = run(repo, "may", "push")
        if code != 1:
            failures.append("commit открыл push — ступень подразумевает следующую")
        run(repo, "revoke", "commit")
        checks += 1
        code, out = run(repo, "may", "commit")
        if code != 1:
            failures.append("отозванный мандат всё ещё действует")
        checks += 1
        code, out = run(repo, "grant", "deploy-everything", "всё")
        if code == 0:
            failures.append("выдуманная ступень принята")
        checks += 1
        run(repo, "grant", "push", "до PR")
        code, out = run(repo, "show")
        if "Заявленные полномочия" not in out or "до PR" not in out:
            failures.append(f"открытые ступени не видны в записи:\n{out}")

        # чувствительная ступень обязана называть цель, действует один раз и
        # не открывает дверь соседнему окружению
        checks += 1
        code, out = run(repo, "grant", "deploy", "выкатить")
        if code == 0:
            failures.append("deploy выдан без --target")
        run(repo, "grant", "deploy", "--target", "staging", "выкатить релиз")
        checks += 1
        code, out = run(repo, "may", "deploy", "--target", "production")
        if code != 1:
            failures.append(f"мандат на staging пропустил production:\n{out}")
        checks += 1
        code, out = run(repo, "may", "deploy", "--target", "staging")
        if code != 0:
            failures.append(f"мандат на свою цель не сработал:\n{out}")
        checks += 1
        code, out = run(repo, "may", "deploy", "--target", "staging")
        if code != 1:
            failures.append("одноразовый мандат сработал дважды")
        checks += 1
        run(repo, "grant", "commit", "--for", "0", "истёкший")
        code, out = run(repo, "may", "commit")
        # истёкший мандат называет причину, а не читается как «не выдан»:
        # иначе пользователя отправляют искать разрешение, которое он уже давал
        if code != 1 or "истёк" not in out:
            failures.append(f"истёкший мандат не назвал причину: {code}\n{out}")

    # PS-064: several mandates of one rung can be open at once, and they were
    # not. `open_grants` kept `rung -> entry` and the last grant won, so a
    # mandate that had not expired became invisible the moment a second one was
    # written for another target. Two branches in flight is ordinary -- a
    # finding from one PR moving into the next -- and the workaround was to
    # grant again, which teaches writing mandates to get past a check.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)

        run(repo, "grant", "push", "--target", "branch-a", "первая ветка")
        run(repo, "grant", "push", "--target", "branch-b", "вторая ветка")
        for target in ("branch-a", "branch-b"):
            checks += 1
            code, out = run(repo, "may", "push", "--target", target)
            if code != 0:
                failures.append(f"живой мандат на {target} невидим: {code}\n{out}")
        checks += 1
        code, out = run(repo, "may", "push", "--target", "branch-c")
        if code != 1 or "branch-a" not in out or "branch-b" not in out:
            failures.append(f"отказ не назвал все открытые цели: {code}\n{out}")

        # a peek with no target reports every open target, because the caller
        # -- the fence hook -- compares them against the command itself
        checks += 1
        code, out = run(repo, "may", "push", "--peek")
        if code != 0 or "branch-a" not in out or "branch-b" not in out:
            failures.append(f"peek не перечислил открытые цели: {code}\n{out}")

        # A re-grant for a target already open is one permission, not two: the
        # peek names it once. Repeats came straight from the workaround this
        # entry removes, so the list would have been mostly duplicates.
        run(repo, "grant", "push", "--target", "branch-a", "та же ветка снова")
        checks += 1
        code, out = run(repo, "may", "push", "--peek")
        if out.count("target=branch-a") != 1:
            failures.append(f"peek повторил цель: {out}")
        # ... and while several stand at once, the line says so, or the scope of
        # one mandate reads as the permission for all of them
        checks += 1
        if "мандата" not in out and "мандатов" not in out:
            failures.append(f"peek не сказал, что мандатов несколько: {out}")

        # an expired mandate beside a live one must not shadow it
        run(repo, "grant", "merge", "--for", "0", "--target", "old", "истёкший")
        run(repo, "grant", "merge", "--target", "new", "живой")
        checks += 1
        code, out = run(repo, "may", "merge", "--target", "new")
        if code != 0:
            failures.append(f"истёкший мандат заслонил живой: {code}\n{out}")

        # a mandate with no target covers any target, and a later named one
        # does not narrow it: each grant is its own yes with its own lifetime
        run(repo, "grant", "commit", "любая ветка")
        run(repo, "grant", "commit", "--target", "branch-a", "и эта тоже")
        for target in (None, "branch-z"):
            checks += 1
            args = ("may", "commit") + (("--target", target) if target else ())
            code, out = run(repo, *args)
            if code != 0:
                failures.append(f"общий мандат не покрыл {target}: {code}\n{out}")
        # ... and while one is open for anything, a peek names no target at all,
        # or the hook would demand a match the mandate does not require
        checks += 1
        code, out = run(repo, "may", "commit", "--peek")
        if code != 0 or "target=" in out:
            failures.append(f"peek назвал цель при открытом общем мандате:\n{out}")

        # single use spends its own mandate, not the neighbour's
        run(repo, "grant", "deploy", "--target", "staging", "выкатить staging")
        run(repo, "grant", "deploy", "--target", "canary", "выкатить canary")
        run(repo, "may", "deploy", "--target", "staging")
        checks += 1
        code, out = run(repo, "may", "deploy", "--target", "staging")
        if code != 1:
            failures.append("одноразовый мандат сработал дважды")
        checks += 1
        code, out = run(repo, "may", "deploy", "--target", "canary")
        if code != 0:
            failures.append(f"трата одного мандата погасила соседний: {code}\n{out}")

        # the journal is append-only text and gets hand-edited. One unreadable
        # timestamp used to be judged only when it was the last entry; read as a
        # list it would take down every mandate of the rung -- a failing check
        # closes the rung, so one bad line would revoke the lot.
        ledger = repo / ".primeskills" / "run" / "repo.jsonl"
        with ledger.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"kind": "grant", "rung": "pr", "scope": "битая",
                                 "ts": "не дата", "lifetime": 480}) + "\n")
        run(repo, "grant", "pr", "--target", "branch-a", "живой рядом с битым")
        checks += 1
        code, out = run(repo, "may", "pr", "--target", "branch-a")
        if code != 0:
            failures.append(f"нечитаемая метка времени уронила рунг: {code}\n{out}")

    # grants live in one record per repository (PS-047): written on one branch,
    # visible from another — land and merge cross branches by design. Evidence
    # journals stay per branch: slug() alone used to map feature/a and
    # feature-a to one file
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "feature/a"], cwd=repo, check=True)
        # без коммита имя ветки не разрешается и обе читаются как detached
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "--allow-empty", "-m", "seed"],
                       cwd=repo, check=True)
        run(repo, "note", "verify", "первая ветка")
        run(repo, "grant", "push", "выписан на feature/a")
        subprocess.run(["git", "checkout", "-q", "-b", "feature-a"], cwd=repo, check=True)
        checks += 1
        code, out = run(repo, "may", "push")
        if code != 0:
            failures.append(f"грант не виден с соседней ветки того же репозитория:\n{out}")
        run(repo, "note", "verify", "вторая ветка")
        checks += 1
        names = sorted(p.name for p in (repo / ".primeskills" / "run").glob("*.jsonl")
                       if p.name != "repo.jsonl")
        if len(names) != 2:
            failures.append(f"две ветки делят журнал доказательств: {names}")

        # переходный период кончился в 0.6.0: грант, дописанный старой версией
        # в журнал ветки, больше не читается. Ронять его молча было бы плохо,
        # но 480 минут — самый долгий мандат, поэтому всё, что писала старая
        # версия, к этому моменту истекло по построению.
        code, out = run(repo, "start")
        branch_record = Path(out.strip())
        legacy = {"kind": "grant", "rung": "merge", "scope": "записан старой версией",
                  "target": None, "lifetime": 480, "branch": "feature/a", "once": False,
                  "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "commit": "x", "state": "y"}
        with branch_record.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(legacy, ensure_ascii=False) + "\n")
        checks += 1
        code, out = run(repo, "may", "merge")
        if code == 0 or "старой версией" in out:
            failures.append(f"грант из записи ветки всё ещё читается:\n{out}")

    # The install is live, so the set can move between the read of core/ and
    # the read of a skill body — it did, twice, while parallel agents worked.
    # Detection, not prevention: the earlier read has already happened.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        code, out = run(repo, "start")
        record = Path(out.strip().splitlines()[0])
        checks += 1
        if not any(json.loads(l).get("kind") == "set"
                   for l in record.read_text(encoding="utf-8").splitlines() if l.strip()):
            failures.append(f"отпечаток набора не записан при start:\n{out}")
        checks += 1
        code, out = run(repo, "show")
        if "набор сдвинулся" in out:
            failures.append(f"предупреждение на неподвижном наборе:\n{out}")
        # запись от предыдущей версии набора: так это и выглядит после обновления
        with record.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"kind": "set", "version": "0.0.1",
                                 "set": "0" * 12, "ts": "2000-01-01T00:00:00+00:00",
                                 "commit": "x", "state": "y"}, ensure_ascii=False) + "\n")
        checks += 1
        code, out = run(repo, "show")
        if "набор сдвинулся" not in out or "0.0.1+000000000000" not in out:
            failures.append(f"сдвиг набора не назван:\n{out}")
        checks += 1
        code, out = run(repo, "show")
        if "набор сдвинулся" in out:
            failures.append(f"о сдвиге сказано дважды — новый отпечаток не записан:\n{out}")

    # `show` читает обе записи. С 0.6.0 полномочия живут отдельно от
    # доказательств, и функция осталась спрашивать только их: ветка с полным
    # журналом прогона и без единого гранта печатала «nothing recorded yet».
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "--allow-empty", "-m", "seed"],
                       cwd=repo, check=True)
        run(repo, "note", "verify", "зелёный прогон")
        run(repo, "fail", "экспорт рисует 4 листа")
        checks += 1
        code, out = run(repo, "show")
        if "зелёный прогон" not in out or "экспорт рисует" not in out:
            failures.append(f"show потерял журнал ветки:\n{out}")
        checks += 1
        run(repo, "grant", "push", "ветка work")
        code, out = run(repo, "show")
        if "зелёный прогон" not in out or "**push**" not in out:
            failures.append(f"show показывает не обе записи сразу:\n{out}")

    # --peek asks without spending: the pre-step check must not burn the
    # one-use mandate it only confirms (PS-047), and a plain `may` still spends
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        run(repo, "grant", "deploy", "--target", "staging", "выкатить релиз")
        checks += 1
        code, out = run(repo, "may", "deploy", "--target", "staging", "--peek")
        if code != 0 or "spent" in out:
            failures.append(f"--peek потратил мандат: {code}\n{out}")
        checks += 1
        code, out = run(repo, "may", "deploy", "--target", "staging")
        if code != 0 or "spent by this check" not in out:
            failures.append(f"мандат не дожил до шага после --peek: {code}\n{out}")

    # an unreadable line is a refusal naming the line, not a silent skip:
    # a truncated `spent` would resurrect a one-use mandate, and the fence
    # hook declines a command when the journal does not answer
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "--allow-empty", "-m", "seed"],
                       cwd=repo, check=True)
        run(repo, "grant", "deploy", "--target", "staging", "выкатить")
        run(repo, "may", "deploy", "--target", "staging")  # строка 2 repo.jsonl — spent
        ledger = repo / ".primeskills" / "run" / "repo.jsonl"
        lines = ledger.read_text(encoding="utf-8").splitlines()
        lines[1] = "{оборвано"
        ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")
        checks += 1
        code, out = run(repo, "may", "deploy", "--target", "staging", "--peek")
        if code == 0 or "строка 2" not in out:
            failures.append(f"битая строка spent воскресила мандат: {code}\n{out}")
    # то же для записи по ветке — в отдельном репозитории, чтобы отказ нельзя
    # было спутать с отказом по журналу полномочий. Прежняя редакция держала
    # обе проверки в одном дереве, и там битые строки обеих записей стояли
    # вторыми: проверка проходила, не различая, на какой из них сработал отказ
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "--allow-empty", "-m", "seed"],
                       cwd=repo, check=True)
        run(repo, "note", "verify", "green")
        record = next((repo / ".primeskills" / "run").glob("work-*.jsonl"))
        with record.open("a", encoding="utf-8") as fh:
            fh.write("не json\n")
        # номер считается, а не вписывается: запись пополняемая, и отпечаток
        # набора занимает в ней место наравне со всем остальным
        bad = len(record.read_text(encoding="utf-8").splitlines())
        for args in (("check", "verify"), ("show",)):
            checks += 1
            code, out = run(repo, *args)
            if code == 0 or f"строка {bad}" not in out or record.name not in out:
                failures.append(f"{args[0]}: битая строка не дала отказ с номером: {code}\n{out}")

    # outside a repository it must refuse, not write somewhere surprising
    with tempfile.TemporaryDirectory() as bare:
        checks += 1
        code, out = run(bare, "start")
        if code == 0:
            failures.append("start outside a git repository did not fail")

    # and the register must never appear outside the HOME it was given
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        make_repo(repo)
        real = Path(os.path.expanduser("~")) / ".primeskills" / "trees.json"
        before = real.read_text(encoding="utf-8") if real.is_file() else None
        run(repo, "note", "verify", "изоляция реестра")
        after = real.read_text(encoding="utf-8") if real.is_file() else None
        checks += 1
        if before != after:
            failures.append("реестр деревьев утёк из временного HOME в настоящий")
        checks += 1
        planted = repo / ".primeskills" / "trees.json"
        if not planted.is_file() or str(repo) not in planted.read_text(encoding="utf-8"):
            failures.append("реестр не записан в тот HOME, который дали")

        # an entry whose tree is gone is dropped on the next write: the reader
        # is read-only by role (G16), so pruning belongs to the writer.
        # Guarded, because a register written to the wrong HOME must fail the
        # check above rather than take the suite down with a FileNotFoundError
        checks += 1
        if not planted.is_file():
            failures.append("нечего чистить: реестра в данном HOME нет")
        else:
            known = json.loads(planted.read_text(encoding="utf-8"))
            known[str(Path(tmp) / "снесённое-дерево")] = "2026-01-01T00:00:00+00:00"
            planted.write_text(json.dumps(known), encoding="utf-8")
            run(repo, "note", "verify", "после сноса дерева")
            if "снесённое-дерево" in planted.read_text(encoding="utf-8"):
                failures.append("реестр не вычистил дерево, которого больше нет")

    # PS-056. A mandate names a thing, not a pattern, and a refusal has to say
    # which of three things went wrong. Both halves cost two refusals in a row
    # on 2026-08-25 with the rung open the whole time.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        make_repo(repo)

        # a glob in --target used to be accepted and then never match anything,
        # so the mandate was inert and the refusal blamed the rung
        checks += 1
        code, out = run(repo, "grant", "delete", "--target", "/tmp/probe.*",
                        "уборка", "--for", "10")
        if code == 0:
            failures.append(f"grant принял цель с метасимволом: {out.strip()!r}")
        checks += 1
        if "probe.*" not in out or "--target" not in out:
            failures.append(f"отказ не назвал ни цель, ни флаг: {out.strip()!r}")

        # a literal target is still fine
        checks += 1
        code, out = run(repo, "grant", "delete", "--target", "/tmp/probe.6JD9",
                        "уборка", "--for", "10")
        if code != 0:
            failures.append(f"grant отверг буквальную цель: {out.strip()!r}")

        # `may` without --target against a target-bound mandate said
        # "asked for None", which names the bug in the caller and not the fix
        checks += 1
        code, out = run(repo, "may", "delete")
        if "None" in out:
            failures.append(f"may без --target печатает None: {out.strip()!r}")
        checks += 1
        if "--target" not in out:
            failures.append(f"may без --target не назвал нужный флаг: {out.strip()!r}")

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        make_repo(repo)

        # A command that cannot start must leave a failed proof even on a
        # fresh journal that has no earlier PASS.
        missing_command = repo / "missing-verification-command"
        checks += 1
        code, out = run(repo, "ship", "--expect", "0 failed", "--",
                        str(missing_command))
        if code != 1 or "test command did not start" not in out:
            failures.append(f"ship скрыл ошибку запуска команды: {code}\n{out}")
        checks += 1
        code, out = run(repo, "check", "verify")
        if code != 2 or "verify: FAIL" not in out or "test command did not start" not in out:
            failures.append(f"сбой запуска не записан в свежий журнал: {code}\n{out}")

    # PS-093: a review verdict is about the tree the review started on. The
    # verdict used to bind to the tree at the moment it was written, so a fix
    # made during the review was certified without anyone reading it (PS-091,
    # 2026-09-26). Without a start mark the verdict is unbound, not current.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        make_repo(repo)

        checks += 1
        run(repo, "note", "vet", "merge: без старта")
        code, out = run(repo, "check", "vet")
        if code != 3 or "UNBOUND" not in out:
            failures.append(f"вердикт без vet-start принят: exit {code}, {out.strip()!r}")

        checks += 1
        run(repo, "note", "vet-start", "ревью начато")
        run(repo, "note", "vet", "merge: дерево не менялось")
        code, out = run(repo, "check", "vet")
        if code != 0 or "current" not in out:
            failures.append(f"честный вердикт не current: exit {code}, {out.strip()!r}")

        checks += 1
        run(repo, "note", "vet-start", "ревью начато")
        (repo / "fix.txt").write_text("правка посреди ревью\n", encoding="utf-8")
        run(repo, "note", "vet", "merge: после правки")
        code, out = run(repo, "check", "vet")
        if code != 3 or "UNBOUND" not in out:
            failures.append(f"правка посреди ревью заверена: exit {code}, {out.strip()!r}")

        # a start mark is spent by the verdict that follows it: an old start
        # cannot stand behind a later verdict on a tree nobody began reviewing
        checks += 1
        run(repo, "note", "vet-start", "ревью начато")
        run(repo, "note", "vet", "merge: первый")
        (repo / "fix.txt").write_text("вторая правка\n", encoding="utf-8")
        run(repo, "note", "vet", "merge: второй без нового старта")
        code, out = run(repo, "check", "vet")
        if code != 3:
            failures.append(f"старый старт засчитан второму вердикту: exit {code}, {out.strip()!r}")

    for f in failures:
        print(f)
    print(f"{checks} checks, {len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
