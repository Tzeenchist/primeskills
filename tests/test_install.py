#!/usr/bin/env python3
"""An installer must never delete what it did not create.

Written after an external review found two unconditional deletions: a foreign
`prime-analyst.md` was unlinked, and a `prime-<name>` directory belonging to
another tool would have gone through `shutil.rmtree`.
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "bin" / "primeskills-install"


def run(home, *args):
    """Installation checks are about this working copy, so they ask for it.

    Pinned is the default since 2026-08-18: a plain --apply builds a worktree
    at HEAD and installs from there, which would test the last commit instead
    of the change under test.
    """
    if "--apply" in args and "--live" not in args and "--pin" not in args:
        args = args + ("--live",)
    env = dict(os.environ, HOME=home)
    return subprocess.run([sys.executable, str(TOOL), *args],
                          capture_output=True, text=True, env=env)


def main():
    failures, checks = [], 0

    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        # a foreign profile and a foreign skill directory, both squatting on
        # names the installer wants
        prof = h / ".config" / "opencode" / "agents" / "prime-analyst.md"
        prof.parent.mkdir(parents=True)
        prof.write_text("someone else's profile\n", encoding="utf-8")

        # the prefix only kicks in on a first collision, so squat on both names:
        # `autoplan` forces the rename, `prime-autoplan` is what the rename hits
        first = h / ".claude" / "skills" / "autoplan"
        first.mkdir(parents=True)
        (first / "SKILL.md").write_text("someone else's autoplan\n", encoding="utf-8")
        squat = h / ".claude" / "skills" / "prime-autoplan"
        squat.mkdir(parents=True)
        (squat / "SKILL.md").write_text("someone else's skill\n", encoding="utf-8")
        (h / ".codex").mkdir(exist_ok=True)

        out = run(home, "--apply").stdout

        checks += 1
        if not prof.is_file() or "someone else" not in prof.read_text(encoding="utf-8"):
            failures.append("чужой prime-analyst.md удалён или перезаписан")
        checks += 1
        if "not ours, left alone" not in out:
            failures.append("про чужой профиль не сказано в отчёте")

        checks += 1
        if "someone else's skill" not in (squat / "SKILL.md").read_text(encoding="utf-8"):
            failures.append("чужой каталог prime-autoplan затёрт")
        checks += 1
        if "someone else's autoplan" not in (first / "SKILL.md").read_text(encoding="utf-8"):
            failures.append("чужой каталог autoplan затёрт")
        checks += 1
        if "LEFT ALONE" not in out:
            failures.append("про чужой каталог не сказано в отчёте")

        # and it still installs everything it legitimately can
        checks += 1
        linked = list((h / ".claude" / "skills").glob("*/SKILL.md"))
        if len(linked) < 20:
            failures.append(f"установлено слишком мало навыков: {len(linked)}")

        # uninstall removes only ours
        run(home, "--uninstall", "--apply")
        checks += 1
        if not prof.is_file():
            failures.append("uninstall удалил чужой профиль")
        checks += 1
        if not (squat / "SKILL.md").is_file() or not (first / "SKILL.md").is_file():
            failures.append("uninstall удалил чужой каталог")

    # the collision that ended: ours under `prime-<name>` while the plain name
    # came free. Two names for one skill is a host-visible defect -- the skill
    # is offered twice -- and it made the doctor's count read full while a
    # skill was missing (2026-08-21, `prime-autoplan`).
    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        skills = h / ".claude" / "skills"
        foreign = skills / "autoplan"
        foreign.mkdir(parents=True)
        (foreign / "SKILL.md").write_text("someone else's autoplan\n", encoding="utf-8")
        (h / ".codex").mkdir(exist_ok=True)

        run(home, "--apply")
        checks += 1
        if not (skills / "prime-autoplan").exists():
            failures.append("коллизия: наш autoplan не встал под префиксным именем")

        # the squatter leaves; the next install must take the plain name and
        # take back what it left under the prefix
        shutil.rmtree(foreign)
        out = run(home, "--apply").stdout

        checks += 1
        if not (skills / "autoplan" / "SKILL.md").exists():
            failures.append("плоское имя освободилось, а навык под него не встал")
        checks += 1
        if (skills / "prime-autoplan").exists():
            failures.append("префиксная копия осталась: хост увидит навык дважды")
        checks += 1
        if "stale copy removed: prime-autoplan" not in out:
            failures.append(f"про снятую копию не сказано в отчёте:\n{out}")

        # the doctor names what is missing instead of printing a bare count
        doctor = ROOT / "bin" / "primeskills-doctor"
        (skills / "handoff").exists() and shutil.rmtree(skills / "handoff")
        told = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                              text=True, env=dict(os.environ, HOME=home)).stdout
        checks += 1
        if "missing: handoff" not in told:
            failures.append(f"доктор не назвал отсутствующий навык:\n{told}")

    # PS-098: the doctor checks every command the installer puts on PATH, not a
    # list of its own -- it named three of seven, so a missing primeskills-floor
    # read "0 failed" while vet's step 6 would get exit 127
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, HOME=home,
                   PATH=f"{home}/.local/bin:/usr/local/bin:/usr/bin:/bin")
        subprocess.run([sys.executable, str(TOOL), "--apply", "--live"],
                       capture_output=True, text=True, env=env)
        doctor = ROOT / "bin" / "primeskills-doctor"
        # a timeout, because a doctor that probes itself recurses without end
        told = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                              text=True, env=env, timeout=120).stdout
        for name in ("primeskills-run", "primeskills-help", "primeskills-handoffs",
                     "primeskills-doctor", "primeskills-release", "primeskills-secrets",
                     "primeskills-floor"):
            checks += 1
            if not re.search(rf"\[ok  \] shared\s+{name} on PATH", told):
                failures.append(f"доктор не проверил {name} на PATH:\n{told[-600:]}")
        (Path(home) / ".local" / "bin" / "primeskills-floor").unlink()
        told = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                              text=True, env=env, timeout=120).stdout
        checks += 1
        if not re.search(r"\[FAIL\] shared\s+primeskills-floor on PATH", told):
            failures.append(f"доктор промолчал о пропавшем primeskills-floor:\n{told[-600:]}")

        # a link into the pinned tree is ours too: the installer leaves links
        # into the working copy alone and adds new ones into the pinned tree,
        # so on 0.22.1 five led one way and two the other -- and the doctor,
        # comparing with its own tree only, called the two "not ours"
        pinned_bin = Path(home) / ".primeskills" / "pinned" / "bin"
        shutil.copytree(ROOT / "bin", pinned_bin)
        (Path(home) / ".local" / "bin" / "primeskills-floor").symlink_to(
            pinned_bin / "primeskills-floor")
        told = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                              text=True, env=env, timeout=120).stdout
        checks += 1
        if not re.search(r"\[ok  \] shared\s+primeskills-floor on PATH", told):
            failures.append(f"ссылка в закреплённое дерево названа чужой:\n{told[-600:]}")
        # and still not ours: a file outside both trees, or our tree's other file
        floor_link = Path(home) / ".local" / "bin" / "primeskills-floor"
        foreign = Path(home) / "elsewhere" / "primeskills-floor"
        foreign.parent.mkdir()
        shutil.copy(ROOT / "bin" / "primeskills-floor", foreign)
        for wrong in (foreign, pinned_bin / "primeskills-run"):
            floor_link.unlink()
            floor_link.symlink_to(wrong)
            told = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                                  text=True, env=env, timeout=120).stdout
            checks += 1
            if not re.search(r"\[warn\] shared\s+primeskills-floor on PATH .*not ours", told):
                failures.append(f"ссылка на {wrong} названа своей:\n{told[-600:]}")

        # a probe that hangs past its timeout is a failed check, not a traceback
        # that ends the report halfway: loaded in-process with run() made to
        # time out, since no shared tool of ours can be made to hang on demand
        loader = importlib.machinery.SourceFileLoader("_doctor", str(doctor))
        mod = importlib.util.module_from_spec(
            importlib.util.spec_from_loader("_doctor", loader))
        loader.exec_module(mod)

        def hang(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))

        mod.subprocess = types.SimpleNamespace(run=hang,
                                               TimeoutExpired=subprocess.TimeoutExpired)
        saved, os.environ["PATH"] = os.environ["PATH"], env["PATH"]
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                mod.check_command(mod.Report())
            told = out.getvalue()
        except subprocess.TimeoutExpired as e:
            told = f"{out.getvalue()}TimeoutExpired: {e}"
        finally:
            os.environ["PATH"] = saved
        checks += 1
        if not re.search(r"\[FAIL\] shared\s+primeskills-run on PATH — .*timed out", told):
            failures.append(f"зависшая проба не дала строки FAIL:\n{told[-600:]}")

    # the same installation, read from another tree. `--apply` builds a pinned
    # worktree and runs from there, so everything installed live led out of the
    # tree it was reading -- and 27 skills got a second copy under prime-<name>
    # in three agents (2026-08-21). The manifest is what tells ours from a
    # stranger's when the paths differ.
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as other:
        h = Path(home)
        skills = h / ".claude" / "skills"
        skills.mkdir(parents=True)
        (h / ".codex").mkdir(exist_ok=True)

        elsewhere = Path(other) / "skills" / "verify"
        elsewhere.mkdir(parents=True)
        (elsewhere / "SKILL.md").write_text("verify, installed from another tree\n",
                                            encoding="utf-8")
        dest = skills / "verify"
        dest.mkdir()
        (dest / "SKILL.md").symlink_to(elsewhere / "SKILL.md")
        record = h / ".primeskills" / "installed.json"
        record.parent.mkdir(parents=True)
        record.write_text(json.dumps({str(dest): str(elsewhere)}), encoding="utf-8")

        run(home, "--apply")
        checks += 1
        if (skills / "prime-verify").exists():
            failures.append("своя установка из другого дерева продублирована под префиксом")
        checks += 1
        if os.path.realpath(dest / "SKILL.md") != str(ROOT / "skills" / "verify" / "SKILL.md"):
            failures.append("своя прежняя установка не обновлена на месте")

    # the record only covers what still points where it was recorded to point
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as other:
        h = Path(home)
        skills = h / ".claude" / "skills"
        skills.mkdir(parents=True)
        (h / ".codex").mkdir(exist_ok=True)
        taken = skills / "verify"
        taken.mkdir()
        (taken / "SKILL.md").write_text("someone else took this name since\n",
                                        encoding="utf-8")
        record = h / ".primeskills" / "installed.json"
        record.parent.mkdir(parents=True)
        record.write_text(json.dumps({str(taken): str(Path(other) / "skills" / "verify")}),
                          encoding="utf-8")
        run(home, "--apply")
        checks += 1
        if "someone else took this name" not in (taken / "SKILL.md").read_text(encoding="utf-8"):
            failures.append("запись манифеста дала снести чужой каталог под тем же именем")

    # the doctor asks the same question and must get the same answer. Run from
    # the working copy against an installation made from another tree, it said
    # "none found" for all three agents -- a correct pinned installation
    # reported as missing (2026-08-21, the third copy of this rule).
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as other:
        h = Path(home)
        skills = h / ".claude" / "skills"
        skills.mkdir(parents=True)
        elsewhere = Path(other) / "skills" / "verify"
        elsewhere.mkdir(parents=True)
        (elsewhere / "SKILL.md").write_text("verify, from another tree\n", encoding="utf-8")
        dest = skills / "verify"
        dest.mkdir()
        (dest / "SKILL.md").symlink_to(elsewhere / "SKILL.md")
        record = h / ".primeskills" / "installed.json"
        record.parent.mkdir(parents=True)
        record.write_text(json.dumps({str(dest): str(elsewhere)}), encoding="utf-8")

        doctor = ROOT / "bin" / "primeskills-doctor"
        told = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                              text=True, env=dict(os.environ, HOME=home)).stdout
        want = len(list(ROOT.glob("skills/*/SKILL.md")))
        # only claude has anything installed in this HOME; the other two are
        # legitimately empty, and "none found" there is the right answer
        said = next((l for l in told.splitlines()
                     if "claude" in l and "skills linked" in l), "")
        checks += 1
        if "none found" in said:
            failures.append(f"доктор не узнал установку из другого дерева:\n{told}")
        checks += 1
        if f"1 of {want}" not in said:
            failures.append(f"доктор не засчитал узнанный навык:\n{told}")

    # a foreign directory under the prefix is still not ours to clear
    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        skills = h / ".claude" / "skills"
        squat = skills / "prime-autoplan"
        squat.mkdir(parents=True)
        (squat / "SKILL.md").write_text("someone else's skill\n", encoding="utf-8")
        (h / ".codex").mkdir(exist_ok=True)
        run(home, "--apply")
        checks += 1
        if "someone else's skill" not in (squat / "SKILL.md").read_text(encoding="utf-8"):
            failures.append("чужой prime-autoplan снесён как устаревшая копия")

    # cline discovers ~/.cline/skills and reads the cross-tool AGENTS.md.
    # Same shape as codex: one symlink per skill, core reachable through a
    # managed block with exact markers. The file at ~/.agents/AGENTS.md is
    # shared with every other tool speaking the agents.md standard, so
    # uninstall must take back our block and nothing else.
    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        (h / ".cline").mkdir()
        out = run(home, "--apply")
        skills = h / ".cline" / "skills"
        want = len(list(ROOT.glob("skills/*/SKILL.md")))
        linked = list(skills.glob("*")) if skills.is_dir() else []
        checks += 1
        if len(linked) < want:
            failures.append(f"cline: слинковано {len(linked)} из {want} навыков")
        agents = h / ".agents" / "AGENTS.md"
        text = agents.read_text(encoding="utf-8") if agents.is_file() else ""
        checks += 1
        if ("<!-- primeskills:begin -->" not in text
                or "core/PRINCIPLES.md" not in text):
            failures.append("cline: указателя на core нет в ~/.agents/AGENTS.md")
        run(home, "--apply", "--uninstall", "cline")
        checks += 1
        if agents.is_file() and "primeskills:begin" in agents.read_text(encoding="utf-8"):
            failures.append("cline: uninstall не снял блок из ~/.agents/AGENTS.md")

    with tempfile.TemporaryDirectory() as home:
        gemini = Path(home) / ".gemini"
        host = gemini / "antigravity-cli"
        rules = gemini / "config" / "AGENTS.md"
        rules.parent.mkdir(parents=True)
        rules.write_text("Owner instructions\n", encoding="utf-8")
        # A shared config directory alone does not mean the CLI is installed.
        skipped = run(home, "--apply")
        checks += 1
        if (skipped.returncode or host.exists()
                or rules.read_text(encoding="utf-8") != "Owner instructions\n"):
            failures.append("agy: touched a profile without Antigravity CLI")

        skills = host / "skills"
        foreign = skills / "local" / "SKILL.md"
        foreign.parent.mkdir(parents=True)
        foreign.write_text("Owner skill\n", encoding="utf-8")
        plan = run(home, "agy")
        checks += 1
        if (plan.returncode or str(skills) not in plan.stdout
                or list(skills.iterdir()) != [foreign.parent]
                or rules.read_text(encoding="utf-8") != "Owner instructions\n"):
            failures.append(f"agy: bad dry run: {plan.stdout}{plan.stderr}")

        auto = run(home, "--apply")
        expected = {p.parent.name for p in ROOT.glob("skills/*/SKILL.md")}
        checks += 1
        if auto.returncode or any((skills / n).resolve() != ROOT / "skills" / n
                                  for n in expected):
            failures.append("agy: automatic install missed CLI skills")
        again = run(home, "agy", "--apply")
        text = rules.read_text(encoding="utf-8")
        checks += 1
        if (again.returncode or text.count("<!-- primeskills:begin -->") != 1
                or any(str(ROOT / "core" / name) not in text
                       for name in ("PRINCIPLES.md", "GUARDRAILS.md", "OUTPUT.md"))
                or (host / "commands").exists() or (gemini / "skills").exists()
                or (rules.parent / "skills").exists()):
            failures.append("agy: bad core pointer or unexpected shared skills/commands")

        report = subprocess.run([sys.executable, str(ROOT / "bin" / "primeskills-doctor")],
                                capture_output=True, text=True, env=dict(os.environ, HOME=home))
        checks += 1
        if not all(re.search(rf"\[ok  \] agy\s+{field}", report.stdout)
                   for field in ("skills linked", "core reachable")):
            failures.append("agy: doctor did not recognize the installation")
        uninstall = run(home, "agy", "--uninstall", "--apply")
        checks += 1
        if (uninstall.returncode or list(skills.iterdir()) != [foreign.parent]
                or foreign.read_text(encoding="utf-8") != "Owner skill\n"
                or rules.read_text(encoding="utf-8") != "Owner instructions\n"):
            failures.append("agy: uninstall did not restore the user's profile")

    for relocated in ("", "profiles/reviewer"):
        with tempfile.TemporaryDirectory() as home:
            h = Path(home)
            host = h / (relocated or ".freehand")
            host.mkdir(parents=True)
            instructions = host / "AGENTS.md"
            instructions.write_text("Owner instructions\n", encoding="utf-8")
            config = host / "config.json"
            config.write_text('{"model":"glm-5.4"}\n', encoding="utf-8")
            foreign = host / "skills" / "priymak" / "SKILL.md"
            foreign.parent.mkdir(parents=True)
            foreign.write_text("Another skill\n", encoding="utf-8")
            env = dict(os.environ, HOME=home, FREEHAND_HOME=relocated)

            def freehand_install(*args):
                return subprocess.run(
                    [sys.executable, str(TOOL), "freehand", "--live", *args],
                    cwd=home, capture_output=True, text=True, env=env,
                )

            install = freehand_install("--apply")
            checks += 1
            expected = {p.parent.name for p in ROOT.glob("skills/*/SKILL.md")}
            links = {p.name for p in (host / "skills").iterdir()
                     if p.is_symlink() and (p / "SKILL.md").is_file()}
            if install.returncode or links != expected:
                failures.append(f"freehand: skills in {host}: {install.stdout}{install.stderr}")
            checks += 1
            text = instructions.read_text(encoding="utf-8")
            if (not text.startswith("Owner instructions\n")
                    or text.count("<!-- primeskills:begin -->") != 1
                    or str(ROOT / "core" / "PRINCIPLES.md") not in text):
                failures.append(f"freehand: no managed core pointer in {instructions}")

            doctor = ROOT / "bin" / "primeskills-doctor"
            report = subprocess.run([sys.executable, str(doctor)], cwd=home,
                                    capture_output=True, text=True, env=env)
            checks += 1
            if not all(re.search(rf"\[ok  \] freehand\s+{field}", report.stdout)
                       for field in ("skills linked", "core reachable")):
                failures.append(f"freehand: doctor did not recognize {host}:\n{report.stdout}")

            uninstall = freehand_install("--apply", "--uninstall")
            checks += 1
            if (uninstall.returncode or list((host / "skills").iterdir()) != [foreign.parent]
                    or foreign.read_text(encoding="utf-8") != "Another skill\n"
                    or instructions.read_text(encoding="utf-8").strip() != "Owner instructions"
                    or config.read_text(encoding="utf-8") != '{"model":"glm-5.4"}\n'
                    or (host / "commands").exists()
                    or (relocated and (h / ".freehand").exists())):
                failures.append(f"freehand: uninstall did not preserve user files: {uninstall.stderr}")

    # OMP uses its native agent directory for both skills and AGENTS.md. The
    # directory is relocatable through PI_CODING_AGENT_DIR, so both the default
    # and relocated paths must be real inputs rather than documentation-only.
    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        agent_dir = h / ".omp" / "agent"
        agent_dir.mkdir(parents=True)
        agents = agent_dir / "AGENTS.md"
        agents.write_text("my OMP notes\n", encoding="utf-8")

        run(home, "omp", "--apply")
        skills = agent_dir / "skills"
        want = len(list(ROOT.glob("skills/*/SKILL.md")))
        linked = list(skills.glob("*")) if skills.is_dir() else []
        checks += 1
        if len(linked) != want:
            failures.append(f"omp: слинковано {len(linked)} из {want} навыков")
        checks += 1
        text = agents.read_text(encoding="utf-8")
        if "my OMP notes" not in text or "<!-- primeskills:begin -->" not in text:
            failures.append("omp: AGENTS.md потерял чужой текст или не получил core")

        doctor = ROOT / "bin" / "primeskills-doctor"
        checked = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                                 text=True, env=dict(os.environ, HOME=home))
        checks += 1
        if "[ok  ] omp" not in checked.stdout:
            failures.append(f"doctor не признал установку OMP:\n{checked.stdout}")

        run(home, "omp", "--uninstall", "--apply")
        checks += 1
        if "my OMP notes" not in agents.read_text(encoding="utf-8"):
            failures.append("omp: uninstall удалил чужой текст из AGENTS.md")
        checks += 1
        if "primeskills:begin" in agents.read_text(encoding="utf-8"):
            failures.append("omp: uninstall не снял managed block из AGENTS.md")

    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        relocated = h / "profiles" / "reviewer" / "agent"
        relocated.mkdir(parents=True)
        env = dict(os.environ, HOME=home, PI_CODING_AGENT_DIR=str(relocated))
        moved = subprocess.run(
            [sys.executable, str(TOOL), "omp", "--apply", "--live"],
            capture_output=True, text=True, env=env,
        )
        checks += 1
        if moved.returncode != 0 or not (relocated / "skills" / "build").exists():
            failures.append(f"omp: PI_CODING_AGENT_DIR не соблюдён:\n{moved.stdout}{moved.stderr}")
        checks += 1
        if (h / ".omp" / "agent").exists():
            failures.append("omp: при relocation создан дефолтный agent dir")

    for bad_dir in ("", "profiles/reviewer/agent"):
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, HOME=home, PI_CODING_AGENT_DIR=bad_dir)
            refused = subprocess.run(
                [sys.executable, str(TOOL), "omp", "--apply", "--live"],
                cwd=home, capture_output=True, text=True, env=env,
            )
            checks += 1
            if (refused.returncode == 0
                    or "PI_CODING_AGENT_DIR must be an absolute path" not in refused.stderr):
                failures.append(
                    f"omp: опасный agent dir {bad_dir!r} не отклонён:\n"
                    f"{refused.stdout}{refused.stderr}"
                )
            checks += 1
            if (Path(home) / "skills").exists() or (Path(home) / "profiles").exists():
                failures.append(f"omp: отказ для {bad_dir!r} успел записать каталог")
            (Path(home) / ".claude").mkdir()
            unaffected = subprocess.run(
                [sys.executable, str(TOOL), "claude", "--apply", "--live"],
                capture_output=True, text=True, env=env,
            )
            checks += 1
            if unaffected.returncode != 0 or not (Path(home) / ".claude" / "skills").is_dir():
                failures.append(
                    f"omp: плохой agent dir сломал установку Claude:\n"
                    f"{unaffected.stdout}{unaffected.stderr}"
                )
            doctor = ROOT / "bin" / "primeskills-doctor"
            diagnosed = subprocess.run(
                [sys.executable, str(doctor)], capture_output=True, text=True, env=env,
            )
            checks += 1
            if "[FAIL] omp" not in diagnosed.stdout or "must be an absolute path" not in diagnosed.stdout:
                failures.append(f"doctor не диагностировал плохой OMP agent dir:\n{diagnosed.stdout}")

    with tempfile.TemporaryDirectory() as home:
        skipped = run(home, "omp", "--apply")
        checks += 1
        if skipped.returncode != 0 or "not installed here, skipped" not in skipped.stdout:
            failures.append(f"omp: отсутствующий хост не пропущен явно:\n{skipped.stdout}{skipped.stderr}")
        checks += 1
        if (Path(home) / ".omp").exists():
            failures.append("omp: installer создал каталог отсутствующего хоста")

    # kilo is an OpenCode fork: skills under its config dir, core through the
    # `instructions` field, prime-analyst in agent/. Two things are its own.
    # It accepts four config names and reads the one that exists, so the
    # installer must write into that one rather than create a canonical
    # `kilo.json` the host may load second or not at all. And a `.jsonc` may
    # carry comments: unreadable JSON is reported, never rewritten.
    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        cfg = h / ".config" / "kilo" / "kilo.jsonc"
        cfg.parent.mkdir(parents=True)
        cfg.write_text('{"$schema": "https://app.kilo.ai/config.json"}\n', encoding="utf-8")
        run(home, "--apply")

        skills = h / ".config" / "kilo" / "skills"
        want = len(list(ROOT.glob("skills/*/SKILL.md")))
        linked = list(skills.glob("*")) if skills.is_dir() else []
        checks += 1
        if len(linked) < want:
            failures.append(f"kilo: слинковано {len(linked)} из {want} навыков")

        checks += 1
        if (h / ".config" / "kilo" / "kilo.json").exists():
            failures.append("kilo: создан kilo.json рядом с живым kilo.jsonc")

        data = json.loads(cfg.read_text(encoding="utf-8"))
        checks += 1
        if not any("core/PRINCIPLES.md" in i for i in data.get("instructions", [])):
            failures.append("kilo: core не попал в instructions живого конфига")
        checks += 1
        if data.get("$schema") != "https://app.kilo.ai/config.json":
            failures.append("kilo: чужие ключи конфига потеряны при записи")

        prof = h / ".config" / "kilo" / "agent" / "prime-analyst.md"
        source = ROOT / "adapters" / "kilo" / prof.name
        checks += 1
        if prof.is_symlink() or not prof.is_file() or prof.read_bytes() != source.read_bytes():
            failures.append("kilo: профиль должен быть обычным файлом из адаптера")

        doctor = ROOT / "bin" / "primeskills-doctor"
        report = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                                text=True, env=dict(os.environ, HOME=home)).stdout
        checks += 1
        if not re.search(r"\[ok\s+\]\s+kilo\s+prime-analyst profile", report):
            failures.append("kilo: doctor не опознал установленный профиль")

        for legacy in (source, h / ".primeskills" / "pinned" / source.relative_to(ROOT)):
            prof.unlink(missing_ok=True)
            prof.symlink_to(legacy)
            run(home, "kilo")
            checks += 1
            if not prof.is_symlink() or prof.readlink() != legacy:
                failures.append("kilo: сухой ход заменил старый симлинк")
            run(home, "--apply", "kilo")
            checks += 1
            if prof.is_symlink() or not prof.is_file() or prof.read_bytes() != source.read_bytes():
                failures.append(f"kilo: старый симлинк не заменён обычным файлом: {legacy}")

        if not prof.is_symlink() and prof.is_file():
            with prof.open("a", encoding="utf-8") as stream:
                stream.write("\nOld managed profile content\n")
        run(home, "--apply", "kilo")
        checks += 1
        if prof.is_symlink() or not prof.is_file() or prof.read_bytes() != source.read_bytes():
            failures.append("kilo: ранее установленный профиль не обновился")

        run(home, "--apply", "--uninstall", "kilo")
        checks += 1
        if prof.exists() or prof.is_symlink():
            failures.append("kilo: uninstall оставил установленный профиль")
        data = json.loads(cfg.read_text(encoding="utf-8"))
        checks += 1
        if any("primeskills" in i for i in data.get("instructions", [])):
            failures.append("kilo: uninstall не убрал core из instructions")

        prof.unlink(missing_ok=True)
        foreign = b"Someone else's profile\n"
        prof.write_bytes(foreign)
        run(home, "--apply", "kilo")
        run(home, "--apply", "--uninstall", "kilo")
        checks += 1
        if not prof.is_file() or prof.is_symlink() or prof.read_bytes() != foreign:
            failures.append("kilo: установка или удаление затронули чужой профиль")

        foreign_source = prof.with_name("custom.md")
        prof.rename(foreign_source)
        prof.symlink_to(foreign_source)
        run(home, "--apply", "kilo")
        run(home, "--apply", "--uninstall", "kilo")
        checks += 1
        if not prof.is_symlink() or prof.readlink() != foreign_source or foreign_source.read_bytes() != foreign:
            failures.append("kilo: установка или удаление затронули чужой симлинк")

    # a config with comments is valid JSONC and unreadable as JSON: rewriting
    # it would delete the user's own notes, so the installer says so and stops
    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        cfg = h / ".config" / "kilo" / "kilo.jsonc"
        cfg.parent.mkdir(parents=True)
        before = '// my notes\n{"$schema": "https://app.kilo.ai/config.json"}\n'
        cfg.write_text(before, encoding="utf-8")
        out = run(home, "--apply").stdout
        checks += 1
        if cfg.read_text(encoding="utf-8") != before:
            failures.append("kilo: конфиг с комментариями переписан")
        checks += 1
        if "not valid JSON" not in out:
            failures.append("kilo: про нечитаемый конфиг ничего не сказано")

    # a damaged marker block must stop the rewrite, not be repaired blindly
    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        (h / ".claude").mkdir(parents=True)
        (h / ".claude" / "CLAUDE.md").write_text(
            "mine\n<!-- primeskills:begin -->\nno closing marker\n", encoding="utf-8")
        (h / ".codex").mkdir()
        out = run(home, "claude", "--apply").stdout
        checks += 1
        if "markers are damaged" not in out:
            failures.append("повреждённые маркеры не остановили правку")
        checks += 1
        if "no closing marker" not in (h / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"):
            failures.append("файл с повреждёнными маркерами всё-таки переписан")

    # a config is never left half-written, and a backup exists after the change
    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        (h / ".claude").mkdir(parents=True)
        (h / ".claude" / "CLAUDE.md").write_text("my own notes\n", encoding="utf-8")
        (h / ".codex").mkdir()
        run(home, "claude", "--apply")
        checks += 1
        backup = h / ".claude" / "CLAUDE.md.primeskills-backup"
        if not backup.is_file() or "my own notes" not in backup.read_text(encoding="utf-8"):
            failures.append("бэкап конфига не создан до правки")
        checks += 1
        if "my own notes" not in (h / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"):
            failures.append("правка конфига затёрла чужой текст")
        checks += 1
        if list((h / ".claude").glob("*.primeskills-tmp")):
            failures.append("остался временный файл после атомарной записи")

        # uninstall follows the manifest and puts the file back to its own content
        run(home, "claude", "--uninstall", "--apply")
        checks += 1
        left = list((h / ".claude" / "skills").glob("*/SKILL.md")) if (h / ".claude" / "skills").is_dir() else []
        if left:
            failures.append(f"после uninstall осталось {len(left)} наших навыков")
        checks += 1
        manifest = h / ".primeskills" / "installed.json"
        if manifest.is_file() and json.loads(manifest.read_text(encoding="utf-8")):
            failures.append("манифест не опустел после uninstall")

    # a file the user added into our directory must survive uninstall
    with tempfile.TemporaryDirectory() as tmp:
        h = Path(tmp)
        (h / ".claude").mkdir()          # the installer skips a host that is not here
        run(tmp, "claude", "--apply")
        theirs = h / ".claude" / "skills" / "build" / "notes.md"
        if theirs.parent.is_dir():
            theirs.write_text("мои заметки\n", encoding="utf-8")
            out = run(tmp, "claude", "--uninstall", "--apply")
            checks += 1
            if not theirs.is_file():
                failures.append("uninstall снёс чужой файл внутри нашего каталога")
            checks += 1
            if "not ours" not in (out.stdout + out.stderr):
                failures.append("uninstall промолчал про оставленное")
            checks += 1
            if (h / ".claude" / "skills" / "verify").exists():
                failures.append("uninstall не убрал наши каталоги без чужого содержимого")

    # the guards are armed by the installer, not by invoking the skill, and
    # uninstall must leave a stranger's hook and the rest of settings alone
    with tempfile.TemporaryDirectory() as tmp:
        h = Path(tmp)
        (h / ".claude").mkdir()
        (h / ".claude" / "settings.json").write_text(json.dumps({
            "theme": "dark",
            "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
                {"type": "command", "command": "python3 /home/other/guard.py"}]}]},
        }), encoding="utf-8")
        run(tmp, "claude", "--apply")
        settings = json.loads((h / ".claude" / "settings.json").read_text(encoding="utf-8"))
        armed = json.dumps(settings)
        checks += 1
        if "check-commands.py" not in armed or "check-boundary.py" not in armed:
            failures.append(f"хуки не встали при установке: {armed[:200]}")
        checks += 1
        if "/home/other/guard.py" not in armed or settings.get("theme") != "dark":
            failures.append("установка затёрла чужие настройки")

        doctor = ROOT / "bin" / "primeskills-doctor"
        env = dict(os.environ, HOME=tmp)
        checked = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                                 text=True, env=env)
        checks += 1
        if "[ok  ] claude     hook armed for Bash" not in checked.stdout:
            failures.append(f"doctor не исполнил установленный command hook:\n{checked.stdout}")

        for entry in settings["hooks"]["PreToolUse"]:
            if entry.get("matcher") == "Bash":
                entry["hooks"][0]["command"] = f"python3 {ROOT / 'bin' / 'primeskills-help'}"
        (h / ".claude" / "settings.json").write_text(
            json.dumps(settings), encoding="utf-8")
        checked = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                                 text=True, env=env)
        checks += 1
        if "[FAIL] claude     hook armed for Bash" not in checked.stdout:
            failures.append("doctor принял строку hook, не проверив её фактический ответ")
        (h / ".claude" / "settings.json").write_text(armed, encoding="utf-8")

        run(tmp, "claude", "--uninstall", "--apply")
        left = (h / ".claude" / "settings.json").read_text(encoding="utf-8")
        checks += 1
        if "check-commands.py" in left:
            failures.append("uninstall оставил наши хуки")
        checks += 1
        if "/home/other/guard.py" not in left or "dark" not in left:
            failures.append("uninstall снёс чужой хук или чужие настройки")

    # a pin makes the agents read a fixed commit instead of the working copy.
    # It needs ROOT to be a git repository; where it is not — an extracted copy
    # of the index, for one — the case is not applicable, and n/a is not a
    # failure (R4).
    # Against a clone, never against this repository: pinning writes worktree
    # metadata into .git, and a test that leaves traces in the tree it tests is
    # the harness tampering G7 forbids.
    in_repo = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--git-dir"],
                             capture_output=True).returncode == 0
    if not in_repo:
        print("пин: не применимо — ROOT не git-репозиторий")
    with tempfile.TemporaryDirectory() as tmp:
      if in_repo:
          h = Path(tmp) / "home"
          h.mkdir()
          (h / ".claude").mkdir()
          clone = Path(tmp) / "clone"
          made = subprocess.run(["git", "clone", "--quiet", "--no-hardlinks",
                                 str(ROOT), str(clone)], capture_output=True)
          if made.returncode == 0:
              # the clone carries the committed state; the test is about the
              # working tree, so the working files go over it — and are
              # committed there, because a pin checks out a commit and would
              # otherwise install the code as it was before the change
              for part in ("bin", "core", "skills", "docs", "tests"):
                  if (ROOT / part).is_dir():
                      shutil.copytree(ROOT / part, clone / part, dirs_exist_ok=True)
              subprocess.run(["git", "-C", str(clone), "-c", "user.email=t@t",
                              "-c", "user.name=t", "commit", "-qam", "рабочая копия"],
                             capture_output=True)
          if made.returncode != 0:
              print("пин: не применимо — клон не создан")
          else:
              tool = clone / "bin" / "primeskills-install"
              env = dict(os.environ, HOME=str(h))
              # PS-099: without --apply a pin is a plan like any other -- on
              # 2026-10-03 the "dry run" moved the machine before the mandate
              # for it was spent
              plan = subprocess.run([sys.executable, str(tool), "claude", "--pin", "HEAD"],
                                    capture_output=True, text=True, env=env)
              checks += 1
              if (plan.returncode != 0 or "would pin" not in plan.stdout
                      or (h / ".primeskills" / "pinned").exists()
                      or (h / ".primeskills" / "pin.json").exists()):
                  failures.append(f"--pin без --apply изменил машину:\n{plan.stdout}{plan.stderr}")
              subprocess.run([sys.executable, str(tool), "claude", "--pin", "HEAD", "--apply"],
                             capture_output=True, text=True, env=env)
              link = h / ".claude" / "skills" / "build" / "SKILL.md"
              checks += 1
              if not (link.is_symlink() and "/.primeskills/pinned/" in os.path.realpath(link)):
                  failures.append("пин не переключил ссылки на закреплённое дерево")
              checks += 1
              if not (h / ".primeskills" / "pin.json").is_file():
                  failures.append("пин не записан")
              # An annotated tag has its own object id. The pin record must
              # name the commit actually checked out, not that tag object,
              # or doctor/status report a source that no agent reads.
              subprocess.run(["git", "-C", str(clone), "-c", "user.email=t@t",
                              "-c", "user.name=t", "tag", "-a", "pin-test",
                              "-m", "pin test"], capture_output=True)
              tagged = subprocess.run(
                  [sys.executable, str(tool), "claude", "--pin", "pin-test", "--apply"],
                  capture_output=True, text=True, env=env)
              state = json.loads(
                  (h / ".primeskills" / "pin.json").read_text(encoding="utf-8"))
              deployed = subprocess.run(
                  ["git", "-C", str(h / ".primeskills" / "pinned"),
                   "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
              checks += 1
              if tagged.returncode != 0 or state.get("commit") != deployed:
                  failures.append(
                      "annotated tag записал в pin.json не deployed commit: "
                      f"recorded={state.get('commit')} deployed={deployed}")
              # and --unpin without --apply leaves the pin, its tree and links
              plan = subprocess.run([sys.executable, str(tool), "claude", "--unpin"],
                                    capture_output=True, text=True, env=env)
              checks += 1
              if (plan.returncode != 0 or "would unpin" not in plan.stdout
                      or not (h / ".primeskills" / "pin.json").is_file()
                      or "/.primeskills/pinned/" not in os.path.realpath(link)):
                  failures.append(f"--unpin без --apply изменил машину:\n{plan.stdout}{plan.stderr}")
              # uncommitted work inside the pinned tree must stop the removal
              (h / ".primeskills" / "pinned" / "DIRTY.txt").write_text("моё\n",
                                                                      encoding="utf-8")
              checks += 1
              out = subprocess.run([sys.executable, str(tool), "claude", "--unpin",
                                    "--apply"], capture_output=True, text=True, env=env)
              if "uncommitted work" not in (out.stdout + out.stderr):
                  failures.append("снятие пина не заметило незакоммиченную работу")
              off = subprocess.run([sys.executable, str(tool), "claude", "--unpin",
                                    "--force", "--apply"],
                                   capture_output=True, text=True, env=env)
              checks += 1
              if "/.primeskills/pinned/" in os.path.realpath(link):
                  failures.append("снятие пина не вернуло ссылки на рабочую копию")
              # PS-048: the guard used to survive unpinning in two copies, and
              # the command reported success and then raised. Both were invisible
              # until someone read settings.json.
              checks += 1
              if off.returncode != 0:
                  failures.append(f"снятие пина завершилось не нулём:\n{off.stdout}{off.stderr}")
              armed = json.loads((h / ".claude" / "settings.json").read_text(encoding="utf-8"))
              cmds = [x["command"] for e in armed["hooks"]["PreToolUse"] for x in e["hooks"]]
              checks += 1
              if len(cmds) != 2 or any("/.primeskills/pinned/" in c for c in cmds):
                  failures.append(f"после снятия пина сторож остался в двух деревьях: {cmds}")
              checks += 1
              if (h / ".primeskills" / "pin.json").exists():
                  failures.append("запись пина пережила снятие")
              checks += 1
              if (h / ".primeskills" / "pinned").exists():
                  failures.append("закреплённое дерево не снято — падение унесло уборку")

    # the update path must also take back only its own links: uninstall was
    # fixed first and reinstall kept deleting whole directories
    with tempfile.TemporaryDirectory() as tmp:
        h = Path(tmp)
        (h / ".claude").mkdir()
        run(tmp, "claude", "--apply")
        theirs = h / ".claude" / "skills" / "verify" / "notes.md"
        if theirs.parent.is_dir():
            theirs.write_text("моё\n", encoding="utf-8")
            run(tmp, "claude", "--apply")
            checks += 1
            if not theirs.is_file():
                failures.append("повторная установка снесла чужой файл")

    # ownership is decided by path components, not by substring: a neighbour
    # directory whose name merely begins with ours is not ours, and the caller
    # of this check is allowed to shutil.rmtree what it owns
    loader = importlib.machinery.SourceFileLoader("_pi_test", str(TOOL))
    spec = importlib.util.spec_from_loader("_pi_test", loader)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    neighbour = str(mod.ROOT) + "-foreign"
    checks += 1
    if mod.under_root(neighbour):
        failures.append(f"{neighbour} опознан как наш каталог")
    checks += 1
    if not mod.under_root(str(mod.ROOT / "skills")):
        failures.append("собственный каталог не опознан как наш")

    # PS-053. A dry run described writes it never made: three status lines were
    # built from `remove`/`present` alone and never consulted `apply_it`, so
    # `primeskills-install kilo` printed "core added to instructions" beside
    # "would link 29 skills" -- one run, one output block, two tenses. The
    # last check here is the one that matters: it asks the filesystem whether
    # the dry run stayed dry, not the wording whether it claims it did.
    with tempfile.TemporaryDirectory() as tmp:
        h = Path(tmp)

        # config branch: a config must exist, or bootstrap() returns
        # "no config, skipped" and never reaches the line under test
        kilo_cfg = h / ".config" / "kilo" / "kilo.json"
        kilo_cfg.parent.mkdir(parents=True)
        kilo_cfg.write_text("{}\n", encoding="utf-8")
        # a host whose directory is absent is skipped before the line under
        # test is ever reached (bin/primeskills-install:772)
        (h / ".claude").mkdir()
        (h / ".config" / "opencode").mkdir(parents=True)

        dry = run(tmp, "kilo").stdout
        checks += 1
        if "core added to instructions" in dry:
            failures.append("сухой ход отчитался о записи core в instructions")
        checks += 1
        if "core would be added to instructions" not in dry:
            failures.append(f"сухой ход не сказал would про instructions:\n{dry}")
        checks += 1
        if json.loads(kilo_cfg.read_text(encoding="utf-8")) != {}:
            failures.append("сухой ход всё-таки записал конфиг")

        # always-loaded branch
        dry = run(tmp, "claude").stdout
        checks += 1
        if "core pointer added to CLAUDE.md" in dry:
            failures.append("сухой ход отчитался о записи указателя core")
        checks += 1
        if "core pointer would be added to CLAUDE.md" not in dry:
            failures.append(f"сухой ход не сказал would про указатель:\n{dry}")

        # profile branch
        dry = run(tmp, "opencode").stdout
        checks += 1
        if "prime-analyst linked into" in dry:
            failures.append("сухой ход отчитался о создании профиля")
        checks += 1
        if "prime-analyst would be linked into" not in dry:
            failures.append(f"сухой ход не сказал would про профиль:\n{dry}")

        # removal is dry too
        dry = run(tmp, "kilo", "--uninstall").stdout
        checks += 1
        if "core removed from instructions" in dry:
            failures.append("сухое удаление отчиталось о снятии core")
        checks += 1
        if "core would be removed from instructions" not in dry:
            failures.append(f"сухое удаление не сказало would:\n{dry}")

        checks += 1
        # "would remove 30 skills" contains "remove 30 skills", so the bare
        # verb has to be anchored to where the line actually starts it. The
        # count is read from the set: written by hand it went stale the first
        # time a skill was added.
        want = len(list(ROOT.glob("skills/*/SKILL.md")))
        if f": remove {want} skills" in dry:
            failures.append(f"сухое удаление отчиталось о снятии скиллов:\n{dry}")
        checks += 1
        if f"would remove {want} skills" not in dry:
            failures.append(f"сухое удаление не сказало would про скиллы:\n{dry}")

        # the point of all of the above: nothing was created
        checks += 1
        stray = [p for p in ((h / ".config" / "opencode" / "agents" / "prime-analyst.md"),
                             (h / ".claude" / "CLAUDE.md"))
                 if p.exists()]
        if stray:
            failures.append(f"сухой ход создал файлы: {stray}")

    # and the wording survives a real run: --apply still speaks in the past
    with tempfile.TemporaryDirectory() as tmp:
        h = Path(tmp)
        kilo_cfg = h / ".config" / "kilo" / "kilo.json"
        kilo_cfg.parent.mkdir(parents=True)
        kilo_cfg.write_text("{}\n", encoding="utf-8")
        wet = run(tmp, "kilo", "--apply").stdout
        checks += 1
        if "core added to instructions" not in wet:
            failures.append(f"боевой прогон потерял прежнюю строку:\n{wet}")
        checks += 1
        if "would" in wet:
            failures.append(f"боевой прогон заговорил сослагательно:\n{wet}")

    # The slash menu. OpenCode and Kilo complete `/name` from the command
    # loader and never from the linked skills, so these files are the whole of
    # what the user sees when typing. They are also plain files in a directory
    # the user writes by hand, which is why ownership is read from the file.
    with tempfile.TemporaryDirectory() as tmp:
        h = Path(tmp)
        commands = h / ".config" / "opencode" / "command"
        commands.mkdir(parents=True)
        (commands / "eng.md").write_text("someone else's command\n", encoding="utf-8")
        (commands / "gone.md").write_text(
            '---\ndescription: "x"\n---\n\n<!-- primeskills:command -->\n'
            "Use the `gone` skill and follow it for this task.\n", encoding="utf-8")

        out = run(tmp, "opencode", "--apply").stdout
        want = sorted(p.parent.name for p in ROOT.glob("skills/*/SKILL.md"))

        checks += 1
        written = sorted(p.stem for p in commands.glob("*.md")
                         if "primeskills:command" in p.read_text(encoding="utf-8"))
        if written != [n for n in want if n != "eng"]:
            failures.append(f"команды написаны не по составу набора: {written}")

        checks += 1
        if (commands / "eng.md").read_text(encoding="utf-8") != "someone else's command\n":
            failures.append("чужая команда eng.md перезаписана")
        checks += 1
        if "LEFT ALONE, not ours: eng" not in out:
            failures.append(f"про чужую команду не сказано в отчёте:\n{out}")
        checks += 1
        if (commands / "gone.md").exists():
            failures.append("команда снятого скилла осталась в меню")

        text = (commands / "vet.md").read_text(encoding="utf-8")
        checks += 1
        if "Use the `vet` skill" not in text:
            failures.append(f"тело команды не называет скилл:\n{text}")
        checks += 1
        if "$ARGUMENTS" not in text:
            failures.append(f"команда не передаёт аргументы:\n{text}")
        # read from the skill rather than typed here: a description copied into
        # the test goes stale the first time the skill is reworded
        source = [line.split(":", 1)[1].strip()
                  for line in (ROOT / "skills" / "vet" / "SKILL.md")
                  .read_text(encoding="utf-8").splitlines()
                  if line.startswith("description:")]
        checks += 1
        if not source or source[0] not in text:
            failures.append(f"описание не взято из SKILL.md: {source}")

        # the doctor reads the same state the installer left: a name held by
        # the user's own command is not a missing install, and a FAIL telling
        # them to run --apply would never clear -- the installer refuses that
        # name on purpose
        doctor = ROOT / "bin" / "primeskills-doctor"
        told = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                              text=True, env=dict(os.environ, HOME=tmp)).stdout
        line = [l for l in told.splitlines() if "slash commands" in l and "opencode" in l]
        checks += 1
        if not any("[warn]" in l and "eng" in l for l in line):
            failures.append(f"доктор не предупредил про чужую команду:\n{told}")
        checks += 1
        if any("[FAIL]" in l for l in line):
            failures.append(f"доктор ругается на законное состояние:\n{told}")

        # uninstall takes back ours and only ours
        run(tmp, "opencode", "--uninstall", "--apply")
        checks += 1
        left = sorted(p.name for p in commands.glob("*.md"))
        if left != ["eng.md"]:
            failures.append(f"после uninstall в каталоге команд осталось: {left}")

    # with nothing of the user's in it, the directory goes too: it is ours
    with tempfile.TemporaryDirectory() as tmp:
        h = Path(tmp)
        (h / ".config" / "opencode").mkdir(parents=True)
        run(tmp, "opencode", "--apply")
        commands = h / ".config" / "opencode" / "command"
        checks += 1
        if not commands.is_dir():
            failures.append("каталог команд не создан установкой")
        run(tmp, "opencode", "--uninstall", "--apply")
        checks += 1
        if commands.exists():
            failures.append("после uninstall остался пустой каталог команд")

    # qoder is Claude Code-shaped: skills under its own config directory,
    # AGENTS.md as the always-loaded file, commands in `commands/` -- plural,
    # unlike opencode's `command/` -- and PreToolUse hooks in settings.json.
    # That file also holds the host's model and permission settings, so the
    # writer has to give back everything it did not put there.
    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        (h / ".qoder").mkdir()
        (h / ".qoder" / "settings.json").write_text(json.dumps({
            "model": {"name": "qfmodel"},
            "permissions": {"trustDirectories": [str(h)]},
        }, indent=2) + "\n", encoding="utf-8")

        run(home, "qoder", "--apply")
        want = len(list(ROOT.glob("skills/*/SKILL.md")))

        skills = h / ".qoder" / "skills"
        linked = sorted(skills.glob("*")) if skills.is_dir() else []
        checks += 1
        if len(linked) != want:
            failures.append(f"qoder: слинковано {len(linked)} из {want} навыков")
        # one symlink per skill, the codex shape. Proved live 2026-09-21: qoder
        # reads both SKILL.md and the ref/ payload through such a link, so the
        # per-file shape claude needs is not needed here.
        checks += 1
        if not all(p.is_symlink() for p in linked):
            failures.append("qoder: навык поставлен не ссылкой на каталог")
        checks += 1
        if linked and not (linked[0] / "SKILL.md").is_file():
            failures.append("qoder: через ссылку не читается SKILL.md")

        agents = h / ".qoder" / "AGENTS.md"
        text = agents.read_text(encoding="utf-8") if agents.is_file() else ""
        checks += 1
        if ("<!-- primeskills:begin -->" not in text
                or "core/PRINCIPLES.md" not in text):
            failures.append("qoder: указателя на core нет в ~/.qoder/AGENTS.md")

        commands = h / ".qoder" / "commands"
        written = (sorted(p.stem for p in commands.glob("*.md")
                          if "primeskills:command" in p.read_text(encoding="utf-8"))
                   if commands.is_dir() else [])
        checks += 1
        if len(written) != want:
            failures.append(f"qoder: команд написано {len(written)} из {want}")

        settings = json.loads((h / ".qoder" / "settings.json").read_text(encoding="utf-8"))
        armed = [x["command"] for e in settings.get("hooks", {}).get("PreToolUse", [])
                 for x in e.get("hooks", [])]
        checks += 1
        if not any("check-commands.py" in c for c in armed):
            failures.append(f"qoder: сторож не взведён в settings.json: {armed}")
        checks += 1
        if settings.get("model", {}).get("name") != "qfmodel":
            failures.append("qoder: запись хуков потеряла чужие настройки")

        doctor = ROOT / "bin" / "primeskills-doctor"
        told = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                              text=True, env=dict(os.environ, HOME=home)).stdout
        checks += 1
        if "[ok  ] qoder" not in told:
            failures.append(f"доктор не признал установку qoder:\n{told}")

        run(home, "qoder", "--uninstall", "--apply")
        left = json.loads((h / ".qoder" / "settings.json").read_text(encoding="utf-8"))
        # the root itself stays, as it does for every other host: uninstall
        # takes back the links it made and does not claim the directory
        checks += 1
        if skills.is_dir() and list(skills.glob("*")):
            failures.append(f"qoder: uninstall оставил {len(list(skills.glob('*')))} ссылок")
        checks += 1
        if "hooks" in left:
            failures.append("qoder: uninstall не снял хуки")
        checks += 1
        if left.get("model", {}).get("name") != "qfmodel":
            failures.append("qoder: uninstall затёр чужие настройки")
        checks += 1
        if agents.is_file() and "primeskills:begin" in agents.read_text(encoding="utf-8"):
            failures.append("qoder: uninstall не снял блок из AGENTS.md")

    # a HOME without qoder gets nothing: a host that is not installed must not
    # have its configuration directory created for it
    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        out = run(home, "qoder", "--apply").stdout
        checks += 1
        if (h / ".qoder").exists():
            failures.append("qoder: установщик создал каталог отсутствующего хоста")
        checks += 1
        if "not installed here, skipped" not in out:
            failures.append(f"qoder: пропуск не назван в отчёте:\n{out}")

    # A hook the installer wrote from the pinned tree is ours, exactly as one
    # written from a live checkout is: the installer has accepted both roots
    # since PS-048, and the doctor was still comparing against its own. The
    # first real install of qoder from the pin (2026-09-21) came back
    # "installed command is not ours" for the two hooks it had just armed.
    with tempfile.TemporaryDirectory() as home:
        h = Path(home)
        (h / ".qoder").mkdir()
        pinned = h / ".primeskills" / "pinned" / "skills" / "fence" / "bin"
        pinned.mkdir(parents=True)
        for script in ("check-commands.py", "check-boundary.py"):
            shutil.copy2(ROOT / "skills" / "fence" / "bin" / script, pinned / script)
        (h / ".qoder" / "settings.json").write_text(json.dumps({"hooks": {"PreToolUse": [
            {"matcher": "Bash",
             "hooks": [{"type": "command",
                        "command": f"python3 {pinned / 'check-commands.py'}"}]},
            {"matcher": "Edit|Write|NotebookEdit",
             "hooks": [{"type": "command",
                        "command": f"python3 {pinned / 'check-boundary.py'}"}]},
        ]}}, indent=2) + "\n", encoding="utf-8")

        doctor = ROOT / "bin" / "primeskills-doctor"
        told = subprocess.run([sys.executable, str(doctor)], capture_output=True,
                              text=True, env=dict(os.environ, HOME=home)).stdout
        armed = [l for l in told.splitlines() if "qoder" in l and "hook armed" in l]
        checks += 1
        if len(armed) != 2 or any("not ours" in l for l in armed):
            failures.append("доктор не узнал хук из закреплённого дерева:\n"
                            + "\n".join(armed))

    # PS-087. A hook a live checkout armed is still ours when the next run
    # happens from the pinned tree: there ROOT == PINNED, the two roots
    # collapse into one, and a path test alone calls our own hook a
    # stranger's. The repin of 2026-09-22 left both pairs armed and claude ran
    # the guard twice. Ownership of a hook is now a record, like ownership of
    # a link: what this installer armed, it can take back from any tree.
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as other:
        h, o = Path(home), Path(other)
        (h / ".qoder").mkdir()
        settings = h / ".qoder" / "settings.json"
        gone = o / "skills" / "fence" / "bin"
        armed = [f"python3 {gone / 'check-commands.py'}",
                 f"python3 {gone / 'check-boundary.py'}"]
        settings.write_text(json.dumps({"hooks": {"PreToolUse": [
            {"matcher": "Bash",
             "hooks": [{"type": "command", "command": armed[0]}]},
            {"matcher": "Edit|Write|NotebookEdit",
             "hooks": [{"type": "command", "command": armed[1]}]},
            {"matcher": "Bash",
             "hooks": [{"type": "command", "command": "python3 /home/other/guard.py"}]},
        ]}}, indent=2) + "\n", encoding="utf-8")
        record = h / ".primeskills" / "hooks.json"
        record.parent.mkdir(parents=True)
        record.write_text(json.dumps({str(settings): armed}), encoding="utf-8")

        run(home, "qoder", "--apply")
        live = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        commands = [x["command"] for e in live for x in e.get("hooks", [])]
        ours = [c for c in commands if "/skills/fence/bin/" in c]
        checks += 1
        if any(str(o) in c for c in commands):
            failures.append(f"хук прежнего дерева остался взведённым: {commands}")
        checks += 1
        if len(ours) != 2:
            failures.append(f"сторож взведён {len(ours)} раз вместо двух: {ours}")
        checks += 1
        if "python3 /home/other/guard.py" not in commands:
            failures.append(f"чужой хук снесён вместе с нашими: {commands}")
        checks += 1
        kept = json.loads(record.read_text(encoding="utf-8")).get(str(settings))
        if kept != ours:
            failures.append(f"запись не описывает взведённое: {kept} vs {ours}")

        run(home, "qoder", "--uninstall", "--apply")
        checks += 1
        after = json.loads(settings.read_text(encoding="utf-8")).get("hooks", {})
        left = [x["command"] for e in after.get("PreToolUse", []) for x in e.get("hooks", [])]
        if left != ["python3 /home/other/guard.py"]:
            failures.append(f"после uninstall осталось: {left}")
        checks += 1
        if json.loads(record.read_text(encoding="utf-8")).get(str(settings)):
            failures.append("запись о снятых хуках не убрана")

    for f in failures:
        print(f)
    print(f"{checks} checks, {len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
