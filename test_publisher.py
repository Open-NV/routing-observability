import unittest
from publisher import matches_manifest, REPO, ROLES, SPECIFICATIONS, SPEC_BLOB, CONSTITUTION_BLOB, approved, digest, normative_entries, spec_review, verdicts


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.pr = {"number": 3, "state": "open", "base": {"sha": "base", "ref": "main", "repo": {"full_name": REPO}},
                   "head": {"sha": "head"}}
        self.batch = {"repository": REPO, "base": "base", "head": "head", "pr": 3,
                      "approved_commit": "head", "spec_number": "001", "reviews": []}
        self.review = {"commit_id": "head", "user": {"id": 42218163}, "state": "COMMENTED",
                       "body": "I approve Spec 001 and the project constitution at head.", "html_url": "url"}
        for role in ROLES:
            receipt = {k: self.batch[k] for k in ("pr", "repository", "base", "head")}
            receipt.update(spec_blob=SPEC_BLOB, constitution_blob=CONSTITUTION_BLOB, role=role, evidence="checked", verdict="pass")
            self.batch["reviews"].append({"session": role, "receipt": receipt, "digest": digest(receipt)})

    def result(self, same=True):
        return verdicts(self.pr, self.batch, self.review, same, "url")

    def test_valid(self):
        self.assertEqual(["success"] * 4, [r["conclusion"] for r in self.result()])

    def test_stale(self):
        self.pr["head"]["sha"] = "next"
        with self.assertRaises(ValueError):
            self.result()

    def test_missing_role(self):
        self.batch["reviews"].pop()
        with self.assertRaises(ValueError):
            self.result()

    def test_one_reviewer_twice(self):
        self.batch["reviews"][0]["session"] = "security"
        with self.assertRaises(ValueError):
            self.result()

    def test_spoofed_approval(self):
        self.review["user"]["id"] = 1
        self.assertEqual("failure", self.result()[0]["conclusion"])

    def test_dismissed_or_changed_spec(self):
        self.assertEqual("failure", self.result(False)[0]["conclusion"])
        self.review["state"] = "DISMISSED"
        self.assertFalse(approved(self.review, "head", "001"))

    def test_rejected_or_corrupt_receipt(self):
        item = self.batch["reviews"][0]
        item["receipt"]["verdict"] = "changes-requested"
        with self.assertRaises(ValueError):
            self.result()
        item["digest"] = digest(item["receipt"])
        self.assertEqual("failure", self.result()[1]["conclusion"])

    def test_receipt_for_another_normative_revision(self):
        item = self.batch["reviews"][1]
        item["receipt"]["spec_blob"] = "another-spec"
        item["digest"] = digest(item["receipt"])
        with self.assertRaisesRegex(ValueError, "normative"):
            self.result()

    def test_spec_two_requires_its_own_approval_and_receipts(self):
        self.batch["spec_number"] = "002"
        with self.assertRaisesRegex(ValueError, "normative"):
            self.result()
        for item in self.batch["reviews"]:
            item["receipt"]["spec_blob"] = SPECIFICATIONS["002"][1]
            item["digest"] = digest(item["receipt"])
        self.assertEqual(self.result()[0]["conclusion"], "failure")
        self.review["body"] = "I approve Spec 002 and the project constitution at head."
        self.assertEqual(["success"] * 4, [r["conclusion"] for r in self.result()])

    def test_spec_three_requires_its_own_approval_and_receipts(self):
        self.batch["spec_number"] = "003"
        with self.assertRaisesRegex(ValueError, "normative"):
            self.result()
        for item in self.batch["reviews"]:
            item["receipt"]["spec_blob"] = SPECIFICATIONS["003"][1]
            item["digest"] = digest(item["receipt"])
        self.assertEqual(self.result()[0]["conclusion"], "failure")
        self.review["body"] = "I approve Spec 003 and the project constitution at head."
        self.assertEqual(["success"] * 4, [r["conclusion"] for r in self.result()])

    def test_spec_three_binds_both_contracts_at_review_and_candidate(self):
        manifest = {path: ("100644", blob) for path, blob in SPECIFICATIONS.values()}
        manifest[".specify/memory/constitution.md"] = ("100644", CONSTITUTION_BLOB)
        for number in ("001", "002"):
            path, blob = SPECIFICATIONS[number]
            for ref in ("review", "candidate"):
                for changed in (("100644", "different"), ("120000", blob)):
                    trees = {name: dict(manifest) for name in ("review", "candidate", "base")}
                    self.assertTrue(matches_manifest("003", trees, "review", "candidate"))
                    trees[ref][path] = changed
                    trees["base"][path] = changed
                    self.assertFalse(matches_manifest("003", trees, "review", "candidate"))

    def test_spec_four_needs_its_own_approval_and_receipts(self):
        self.batch["spec_number"] = "004"
        self.review["body"] = "I approve Spec 003 and the project constitution at head."
        with self.assertRaisesRegex(ValueError, "normative"):
            self.result()
        for item in self.batch["reviews"]:
            item["receipt"]["spec_blob"] = SPECIFICATIONS["004"][1]
            item["digest"] = digest(item["receipt"])
        self.assertEqual("failure", self.result()[0]["conclusion"])
        self.review["body"] = "I approve Spec 004 and the project constitution at head."
        self.assertEqual(["success"] * 4, [result["conclusion"] for result in self.result()])

    def test_spec_four_binds_the_first_three_contracts(self):
        manifest = {path: ("100644", blob) for path, blob in SPECIFICATIONS.values()}
        manifest[".specify/memory/constitution.md"] = ("100644", CONSTITUTION_BLOB)
        for ref in ("review", "candidate"):
            for number in ("001", "002", "003"):
                with self.subTest(ref=ref, dependency=number):
                    trees = {name: dict(manifest) for name in ("review", "candidate")}
                    self.assertTrue(matches_manifest("004", trees, "review", "candidate"))
                    trees[ref].pop(SPECIFICATIONS[number][0])
                    self.assertFalse(matches_manifest("004", trees, "review", "candidate"))

    def test_spec_five_requires_its_own_approval_and_receipts(self):
        self.batch["spec_number"] = "005"
        self.review["body"] = "I approve Spec 004 and the project constitution at head."
        with self.assertRaisesRegex(ValueError, "normative"):
            self.result()
        for item in self.batch["reviews"]:
            item["receipt"]["spec_blob"] = SPECIFICATIONS["005"][1]
            item["digest"] = digest(item["receipt"])
        self.assertEqual("failure", self.result()[0]["conclusion"])
        self.review["body"] = "I approve Spec 005 and the project constitution at head."
        self.assertEqual(["success"] * 4, [result["conclusion"] for result in self.result()])

    def test_spec_five_binds_all_upstream_contracts(self):
        upstream = [
            SPECIFICATIONS["001"],
            SPECIFICATIONS["002"],
            SPECIFICATIONS["003"],
            ("specs/004-observability-prototype/spec.md", "8136d254e940d19784af711308343dee568f1ca9"),
        ]
        manifest = {path: ("100644", blob) for path, blob in (*upstream, SPECIFICATIONS["005"])}
        manifest[".specify/memory/constitution.md"] = ("100644", CONSTITUTION_BLOB)
        trees = {ref: dict(manifest) for ref in ("review", "candidate")}
        self.assertTrue(matches_manifest("005", trees, "review", "candidate"))
        for path, blob in upstream:
            for ref in trees:
                for invalid in (None, ("100644", "different"), ("120000", blob)):
                    with self.subTest(path=path, ref=ref, invalid=invalid):
                        trees[ref].pop(path)
                        if invalid:
                            trees[ref][path] = invalid
                        self.assertFalse(matches_manifest("005", trees, "review", "candidate"))
                        trees[ref][path] = ("100644", blob)

    def test_spec_five_cannot_publish_to_the_stacked_base(self):
        self.batch["spec_number"] = "005"
        self.pr["base"]["ref"] = "004-observability-prototype"
        with self.assertRaisesRegex(ValueError, "Wrong PR target"):
            self.result()

    def test_other_normative_changes_block_spec_approval(self):
        selected, _ = SPECIFICATIONS["002"]
        path, blob = SPECIFICATIONS["001"]
        entry = {"path": path, "mode":"100644", "sha":blob}
        def inventory(*entries):
            result = normative_entries({"tree":list(entries), "truncated":False})
            result.pop(selected, None)
            return result
        before = inventory(entry)
        self.assertEqual(before, inventory(entry, {**entry,"path":selected}))
        for after in [inventory(), inventory({**entry,"sha":"changed"}), inventory({**entry,"path":"specs/renamed/spec.md"})]:
            self.assertEqual("failure", self.result(before == after)[0]["conclusion"])
        with self.assertRaises(ValueError):
            normative_entries({"tree":[], "truncated":True})

    def test_normative_paths_use_literal_git_mode_and_blob(self):
        for path, blob in (SPECIFICATIONS["002"], (".specify/memory/constitution.md", CONSTITUTION_BLOB)):
            inventory = normative_entries({"truncated":False, "tree":[{"path":path,"sha":blob,"mode":"120000"}]})
            self.assertNotEqual(inventory[path], ("100644", blob))

    def test_missing_owner_review_blocks_only_spec_and_later_resolves(self):
        self.batch.update(spec_pr=4, review_id=None)
        def outcomes(reviews):
            decision = spec_review(lambda path: reviews, self.batch)
            return [r["conclusion"] for r in verdicts(self.pr, self.batch, decision, True, "url")]
        self.assertEqual(outcomes([]), ["failure", "success", "success", "success"])
        self.assertEqual(outcomes([self.review]), ["success"] * 4)
        self.assertEqual(outcomes([self.review, {**self.review, "state":"CHANGES_REQUESTED"}])[0], "failure")

    def test_explicit_review_id_cannot_select_a_superseded_approval(self):
        self.batch.update(spec_pr=4, review_id=11)
        yes = {**self.review, "id":11}
        no = {**yes, "id":12, "state":"CHANGES_REQUESTED"}
        self.assertEqual(spec_review(lambda _: [yes], self.batch), yes)
        decision = spec_review(lambda _: [yes, no], self.batch)
        self.assertFalse(approved(decision, "head", "001"))
