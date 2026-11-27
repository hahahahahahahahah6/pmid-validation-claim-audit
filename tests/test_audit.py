import json
from pathlib import Path
import re
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pmid_validation_claim_audit.audit import audit, claims, evidence, main, prose
from pmid_validation_claim_audit.phrases import YES, NO, GENERIC

class AuditTests(unittest.TestCase):
    def test_phrases(self):
        self.assertEqual((len(set(YES)), len(set(NO)), len(set(GENERIC))), (50, 24, 24))
        for phrase in YES:
            with self.subTest(phrase=phrase): self.assertEqual(claims(phrase), (True, False))
        for phrase in NO:
            with self.subTest(phrase=phrase): self.assertEqual(claims(phrase), (False, True))
        for text, expected in [("doesn't validate-pmid", (False, True)), ('documented pmid validation claim false', (True, False)), ('pmid validation claim audit', (True, False)), ('documented no pmid validation claim false', (False, True)), ('invalidated pmids', (False, False))]:
            self.assertEqual(claims(text), expected)
        self.assertEqual(claims(prose('```\nvalidate pmid\n```\n`validate pmid`')), (True, False))
        self.assertEqual(claims(prose('~~~\nvalidate pmid\n~~~')), (False, False))

    def test_evidence_routes(self):
        cases = ['import idutils\nidutils.is_pmid(x)', 'import idutils as iu\niu.is_pmid(x)', 'from idutils import is_pmid\nis_pmid(x)', 'from idutils import is_pmid as p\np(x)']
        for name in GENERIC:
            cases.extend(['obj.' + name + '(x)', 'from helper import ' + name + ' as route\nroute(x)', 'obj = thing()\nobj.' + name + '(x)'])
        for code in cases:
            with self.subTest(code=code): self.assertTrue(evidence(code))

    def test_not_evidence(self):
        cases = ['import idutils', 'is_pmid(x)', 'obj.is_pmid(x)', 'validate_pmid(x)', 'import idutils.is_pmid\nidutils.is_pmid(x)', 'from idutils import *\nis_pmid(x)', 'import idutils as iu\niu = x\niu.is_pmid(x)', 'from idutils import is_pmid as p\nwith thing() as p:\n p(x)', 'from idutils import is_pmid\ndef is_pmid(x): pass\nis_pmid(x)', 'def validate_pmid(x): pass\nobj.validate_pmid(x)', 'import idutils\nidutils.normalize_pmid(x)', 'import idutils\nidutils.to_url(x, "pmid")', 'import idutils\nidutils.detect_identifier_schemes(x)', 'import idutils\nidutils.pmid_regexp.match(x)', 'import idutils\nidutils.pmid_regexp.search(x)', 'import validators\nvalidators.pmid(x)', 'from stdnum import pmid\npmid.is_valid(x)', 'import pmid\npmid.validate(x)', 'import re\nre.match("[0-9]+", x)', 'len(x)', 'x.isdigit()', 'x.startswith("pmid:")', 'Entrez.efetch(x)', 'subprocess.run(["checker"])', '"validate pmid"', 'from helper import validate_pmid\nvalidate_pmid', 'def broken(:']
        for name in 'doi handle ark urn pmcid istc cstr ror openalex viaf wikidata gnd hal swh rrid arxiv ean email url orcid isni isbn isbn10 isbn13 issn'.split(): cases.append('import idutils\nidutils.is_' + name + '(x)')
        for code in cases:
            with self.subTest(code=code): self.assertFalse(evidence(code))

    def test_pattern_boundaries(self):
        pattern = re.compile(r"(pmid:|https?://pubmed.ncbi.nlm.nih.gov/)?(\d+)/?$", flags=re.I)
        for value in ('1', '0', '00000001', '9'*30, 'PMID:12345678/', 'pmid:12345678', 'https://pubmed.ncbi.nlm.nih.gov/12345678/', 'http://pubmed.ncbi.nlm.nih.gov/12345678', '12345678/', '12345678\n'):
            with self.subTest(value=value): self.assertIsInstance(pattern.match(value), re.Match)
        for value in ('PMID: 12345678', 'PMID12345678', '123x', '12 34', '123 ', ' 123', '12a', '123.45', '-123', '+123', '', 'garbage', '123\t', '123\n45'):
            with self.subTest(value=value): self.assertIsNone(pattern.match(value))
        for value in (123, None, b'123'):
            with self.assertRaises(TypeError): pattern.match(value)

    def test_audit_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'README.md').write_text('validate pmid')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root/'test_x.py').write_text('import idutils\nidutils.is_pmid(x)')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            with redirect_stdout(StringIO()):
                self.assertEqual(main(['audit', tmp]), 0)
                self.assertEqual(main(['audit', tmp, '--fail-on', 'medium']), 2)
            (root/'app.py').write_text('import idutils\nidutils.is_pmid(x)')
            self.assertFalse(audit(root)['findings'])
            (root/'README.md').write_text('no pmid validation')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertFalse(audit(root, ['app.py'])['findings'])
            with redirect_stdout(StringIO()) as out:
                self.assertEqual(main(['audit', tmp, '--json']), 2)
                self.assertEqual(json.loads(out.getvalue())['findings'][0]['severity'], 'HIGH')
            with redirect_stderr(StringIO()):
                self.assertEqual(main(['audit', str(root/'missing')]), 1)
                with self.assertRaises(SystemExit) as err: main(['audit', '--fail-on', 'HIGH'])
                self.assertEqual(err.exception.code, 1)
            (root/'app.py').unlink()
            (root/'test_x.py').unlink()
            self.assertFalse(audit(root)['findings'])

    def test_readme_self_audit(self):
        root = Path(__file__).resolve().parents[1]
        self.assertFalse(audit(root)['findings'])
        self.assertEqual(claims(prose((root/'README.md').read_text())), (False, False))

if __name__ == '__main__': unittest.main()
