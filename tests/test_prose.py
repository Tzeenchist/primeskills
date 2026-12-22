"""Offline mechanical checks. Editorial decisions are reviewed in the corpus."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills/prose'
CASES = ROOT / 'tests/fixtures/prose/cases.tsv'
TOOL = SKILL / 'bin/prose.py'


def cases():
    return [line.split('\t') for line in CASES.read_text(encoding='utf-8').splitlines()]


class Corpus(unittest.TestCase):
    def test_paired_examples(self):
        rows = cases()
        self.assertEqual([r[0] for r in rows],
                         [f'{group}{i}' for group in 'PMTA' for i in range(1, 7)])
        for group in 'PMTA':
            sizes = [len(r[1].split()) for r in rows if r[0][0] == group]
            self.assertLess(min(sizes), 15)
            self.assertGreater(max(sizes), 50)
        for key, source, baseline, expected in rows:
            self.assertTrue(source and baseline and expected, key)
            if key.startswith('A'):
                self.assertEqual(source, expected)


def report(source, *args, status=0):
    proc = subprocess.run([sys.executable, str(TOOL), *args], input=source,
                          capture_output=True, text=True, encoding='utf-8')
    if proc.returncode != status:
        raise AssertionError((proc.returncode, proc.stderr, proc.stdout[:300]))
    return json.loads(proc.stdout)


class Counts(unittest.TestCase):
    def test_occurrences_and_paragraphs(self):
        data = report("One — two — three — four.\nSame paragraph.\n\nLast paragraph.", "--lang", "en")
        self.assertEqual(data["before"]["hits"]["em_dash"], 3)
        self.assertEqual(data["before"]["paragraphs"], 2)
        self.assertEqual(data["before"]["words"], 8)

    def test_separate_protected(self):
        data = report('Важно отметить: важно отметить. Не только мы. Таким образом.\n'
                      'Он ответил: «важно отметить». ' + chr(96) + 'не только' + chr(96) +
                      '\n> Таким образом.\n# Важно отметить\n~~~py\nне только\n~~~\n'
                      'Пример: таким образом.\nНазвание романа')
        hits = data["before"]["hits"]
        self.assertEqual(hits["важно отметить"], 2)
        self.assertEqual(hits["не только"], 1)
        self.assertEqual(hits["таким образом"], 1)
        self.assertNotIn("em_dash", hits)

    def test_denominator(self):
        self.assertEqual(report("«Итак». Итак, пора.")["before"]["words"], 2)
        self.assertEqual(report("")["before"]["words"], 0)
        self.assertEqual(report("Важно отметить", "--keep", "Важно отметить")["before"]["words"], 0)


class Frequency(unittest.TestCase):
    def test_short_text(self):
        data = report("Важно отметить успех.")["before"]
        self.assertEqual(data["groups"]["opening"]["per_1000"], 333.33)
        self.assertNotIn("opening", data["review"])
        self.assertIn("opening", report("Стоит подчеркнуть. Важно отметить.")["before"]["review"])

    def test_strict_boundary(self):
        sample = "Итак, " + "слово " * 999
        self.assertNotIn("intro", report(sample * 2)["before"]["review"])
        self.assertIn("intro", report(sample + "Итак.")["before"]["review"])
        self.assertFalse(report("— — —", "--lang", "en")["before"]["review"])


class Normalize(unittest.TestCase):
    def test_keyboard(self):
        data = report('\ufeffИ\u200bтак,  1\u00a0000\u202fруб. — «Мост»…  \n'
                      '• Ок ✓ → 2–3. It’s “fine”.\t\n')
        self.assertEqual(data["text"], 'Итак, 1 000 руб. - "Мост"...  \n'
                         '- Ок [x] -> 2-3. It\'s "fine".\n')
        self.assertIn('U+200B', data['changed'])

    def test_modes(self):
        source = 'Он — «автор»… 1\u00a0000'
        self.assertEqual(report(source, '--mode', 'print')['text'], source)
        self.assertEqual(report(source + '   ', '--plain')['text'], 'Он - "автор"... 1 000')
        self.assertEqual(report('10  ₽  ', '--mode', 'print')['text'], '10 ₽')

    def test_context(self):
        ticks = chr(96)
        source = ('Он сказал: «Да — конечно…»\n> “No…”\n'
                  '~~~python\nx = "—"  \n~~~\n'
                  '    a — b\n' + ticks + 'x…' + ticks +
                  ' https://example.com/a–b [тест](a–b) 👩\u200d💻\n'
                  '2 × 3 ≤ 7, x − y ≠ 0, 25 °C, €5, 6 ₽, © 2026')
        self.assertEqual(report(source)['text'], source)
        self.assertEqual(report('У O’Neil — обед', '--keep', 'O’Neil')['text'], "У O’Neil - обед")
        self.assertEqual(report('Он сказал «да…»', '--keep', '«да…»')['text'], 'Он сказал «да…»')
        self.assertEqual(report('Вставка\n\n\nНовая строка\n')['text'], 'Вставка\n\n\nНовая строка\n')

    def test_extras(self):
        data = report("Заказ ✦ №2. Ждём 👩\u200d💻. В 5\u2060ч.")
        self.assertIn("U+2726", data["review_symbols"])
        self.assertIn("U+2060", data["review_symbols"])
        self.assertEqual(data["text"], "Заказ ✦ №2. Ждём 👩\u200d💻. В 5\u2060ч.")
        self.assertEqual(report("Заказ ✦ номер два.", "--drop", "✦")["text"], "Заказ номер два.")


class Protection(unittest.TestCase):
    def test_explicit_multiline(self):
        quoted = 'Первая — строка.\nИ ещё…'
        self.assertEqual(report(quoted + ' Далее…', '--keep', quoted)['text'],
                         quoted + ' Далее...')

    def test_layout(self):
        data = report('Номер «Северный ветер»\n\nПлан: «Да»\n# Версия — 2\n'
                      'a  ' + chr(96) + 'b' + chr(96) + '  c\n')
        self.assertEqual(data['text'], 'Номер "Северный ветер"\n\nПлан: «Да»\n# Версия - 2\n'
                         'a ' + chr(96) + 'b' + chr(96) + ' c\n')

    def test_barriers(self):
        for text in ['важно «это» отметить', 'важно\n\nотметить']:
            self.assertEqual(report(text)['before']['hits']['важно отметить'], 0)
        self.assertEqual(report('важно\nотметить')['before']['hits']['важно отметить'], 1)


class Editorial(unittest.TestCase):
    def test_examples(self):
        # Only the editor may remove a sentence. Mechanical cleanup alone must
        # preserve every word, including a dubious claim awaiting a decision.
        for key, source, _, target in cases():
            data = report(source, "--lang", "en" if key in {"T1", "T2", "T5", "T6"} else "ru")
            if key in {"P5", "M5", "T1", "T2", "T4", "T5"} or key.startswith("A"):
                self.assertEqual(data["text"], target, key)
            if key in {"P1", "P2", "P3", "P4", "P6", "M1", "M2", "M3", "M6", "T3", "T6"}:
                self.assertEqual(data["text"], source, key)
                self.assertNotEqual(data["text"], target, key)


class FinalPass(unittest.TestCase):
    def test_check_exit(self):
        changed = report("Yes — no…", "--lang", "en", "--check", status=1)
        self.assertEqual(changed["before"]["hits"]["em_dash"], 1)
        self.assertEqual(changed["after"]["hits"]["em_dash"], 0)
        self.assertEqual(changed["text"], "Yes - no...")
        self.assertFalse(report(changed["text"], "--check")["changed"])
        self.assertEqual(report("✦", "--check", status=1)["review_symbols"], {"U+2726": 1})
        self.assertEqual(report("✦", "--check", "--keep", "✦")["review_symbols"], {})
        self.assertEqual(report("Тест…", "--check", "--mode", "print")["text"], "Тест…")

    def test_all_pairs_stable(self):
        for key, source, _, expected in cases():
            with self.subTest(case=key):
                args = ["--lang", "en" if key in {"T1", "T2", "T5", "T6"} else "ru"]
                if key == "M5":
                    args += ["--keep", "₽"]
                first = report(source, *args)
                second = report(first["text"], *args, "--check")
                self.assertEqual(second["text"], first["text"])
                self.assertEqual(second["before"], first["after"])
                self.assertEqual(report(expected, *args, "--check")["text"], expected)

    def test_source_controls(self):
        data = report("Срок — до 5 мая.\r\nСумма — 250 ₽.\r\n", "--keep", "₽")
        self.assertEqual(data["text"], "Срок - до 5 мая.\r\nСумма - 250 ₽.\r\n")
        self.assertEqual(data["changed"], {"U+2014": 2})


class EdgeCases(unittest.TestCase):
    def test_verbatim_spans(self):
        for source in ('Он ответил: ‘Жду…’', 'Use $x → y$ here.',
                       '<code>x — y</code>', 'Ссылка https://example.org/a—b'):
            self.assertEqual(report(source, '--check')['text'], source)
        self.assertEqual(report("План  \r\nна  март  \r\n", "--plain")["text"],
                         "План\r\nна март\r\n")

    def test_count_excludes_fenced_fragments(self):
        source = '~~~\n«проба\n~~~\nВажно отметить.\n~~~\nконец»\n~~~\n'
        self.assertEqual(report(source)['before']['hits']['важно отметить'], 1)

    def test_non_destructive_drop(self):
        for value in ('а', 'Jan', '−', '₽', ''):
            proc = subprocess.run([sys.executable, str(TOOL), '--drop', value],
                                  input='', text=True, capture_output=True)
            self.assertEqual(proc.returncode, 2)
            self.assertIn('--drop requires', proc.stderr)


class ReviewCases(unittest.TestCase):
    def test_currency_range_is_not_math(self):
        for price in ["$10 — $20", "$10–$20"]:
            data = report(price, "--lang", "en", "--check", status=1)
            self.assertEqual(data["text"], price.replace("—", "-").replace("–", "-"))
        self.assertEqual(report("$x → y$", "--check")["text"], "$x → y$")

    def test_malformed_input_is_not_an_edit(self):
        proc = subprocess.run([sys.executable, str(TOOL), "--check"],
                              input=b"draft\xff", capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"UTF-8", proc.stderr)
        self.assertNotIn(b"Traceback", proc.stderr)
        self.assertEqual(proc.stdout, b"")


if __name__ == '__main__':
    unittest.main()
