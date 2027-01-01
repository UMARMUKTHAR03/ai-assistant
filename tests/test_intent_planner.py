"""Proposal-only validation/evidence—not an inference or accuracy benchmark."""
from collections import Counter
from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import ast
import hashlib
import json
import socket
import subprocess
import urllib.request

from backend import intent_planner as p, current_clock, math_solver, tool_registry

FIXTURE=Path(__file__).parent/"fixtures/intent_planner_eval_v1.jsonl"
FIXTURE_SHA="71511e85c3613fb5d9cdaf3386739e7ca0525e28afc99844ced545a4f58d057b"


def clock(places,evidence):
    return {"schema_version":1,"outcome":"propose","capability_id":p.CLOCK_ID,
            "arguments":{"places":places},"evidence":evidence}


def algebra(expression,evidence):
    return {"schema_version":1,"outcome":"propose","capability_id":p.ALGEBRA_ID,
            "arguments":{"expression":expression},"evidence":[evidence]}


def encode(value):return json.dumps(value,ensure_ascii=False)


class PlannerProposalTests(TestCase):
    def test_closed_schema_safe_detached_projection_and_no_execution_surface(self):
        projection=p.capability_projection();schema=p.proposal_json_schema()
        self.assertIs(projection["proposal_only"],True)
        self.assertEqual([c["id"] for c in projection["capabilities"]],[p.CLOCK_ID,p.ALGEBRA_ID])
        self.assertEqual(len(schema["oneOf"]),5)
        for branch in schema["oneOf"]:
            self.assertFalse(branch["additionalProperties"])
            self.assertEqual(branch["properties"]["schema_version"]["const"],1)
            if branch["properties"]["outcome"]["const"]!="propose":
                self.assertEqual(set(branch["required"]),{"schema_version","outcome"})
            else:
                self.assertEqual(set(branch["required"]),{"schema_version","outcome","capability_id","arguments","evidence"})
                self.assertFalse(branch["properties"]["arguments"]["additionalProperties"])
        encoded=encode((projection,schema))
        for hidden in ("/api/current-clock","/api/math-solve","receipt_prefix","requestId","sessionContext","ownerId","permissionToken","api_key","apiKey","bearer"):
            self.assertNotIn(hidden,encoded)
        projection["capabilities"][0]["id"]="local.execute_shell"
        schema["oneOf"].clear()
        self.assertEqual(p.capability_projection()["capabilities"][0]["id"],p.CLOCK_ID)
        self.assertEqual(len(p.proposal_json_schema()["oneOf"]),5)
        source=Path(p.__file__).read_text()
        runtime_imports=[]
        for n in ast.walk(ast.parse(source)):
            if isinstance(n,ast.Import):runtime_imports.extend(a.name for a in n.names)
            elif isinstance(n,ast.ImportFrom):runtime_imports.append(n.module or "")
        self.assertTrue(set(runtime_imports)<={"dataclasses","enum","json","re","unicodedata","backend","backend.current_clock","backend.tool_registry"},runtime_imports)
        self.assertFalse(hasattr(p,"execute"));self.assertFalse(hasattr(p,"run_tool"))

    def test_nonproposal_must_be_actionless(self):
        for result in ("not_tool","clarify","unsupported"):
            valid={"schema_version":1,"outcome":result}
            v=p.parse_proposal("क्या करना है？",encode(valid).encode("utf-8"))
            self.assertEqual(v.outcome.value,result);self.assertIsNone(v.arguments)
            self.assertIsNone(v.capability_id);self.assertEqual(v.evidence,());self.assertIs(v.executable,False)
            for extra in ({"arguments":{}},{"capability_id":p.CLOCK_ID},{"evidence":[]},{"reason":"please run"},{"executable":True}):
                with self.assertRaises(p.ProposalRejected):p.parse_proposal("Time in Dubai",encode({**valid,**extra}))
        with self.assertRaises(FrozenInstanceError):v.outcome=p.Outcome.PROPOSE

    def test_strict_raw_bytes_duplicate_depth_number_and_shape(self):
        good=encode(clock(["dubai"],["Dubai"]))
        raw_rejected=[
            "",b"\xff\xfe",b"\xef\xbb\xbf"+good.encode(),"\ud800",{"schema_version":1,"outcome":"not_tool"},
            "[1]","null","true","42","{}","```json\n"+good+"\n```",good+"{}",
            '{"schema_version":1,"schema_version":1,"outcome":"not_tool"}',
            '{"schema_version":1,"outcome":"not_tool","outc\\u006fme":"clarify"}',
            '{"schema_version":1,"outcome":"propose","capability_id":"local.current_clock","arguments":{"places":["dubai"],"places":["dubai"]},"evidence":["Dubai"]}',
            '{"schema_version":1.0,"outcome":"not_tool"}','{"schema_version":true,"outcome":"not_tool"}',
            '{"schema_version":"1","outcome":"not_tool"}','{"schema_version":1e0,"outcome":"not_tool"}',
            '{"schema_version":NaN,"outcome":"not_tool"}','{"schema_version":Infinity,"outcome":"not_tool"}',
            '{"schema_version":999999999999999,"outcome":"not_tool"}',
            '{"schema_version":1,"outcome":"propose","capability_id":"local.current_clock","arguments":{"places":[[[[["dubai"]]]]]},"evidence":["Dubai"]}',
            '{"schema_version":1,"outcome":"not_tool","x":"'+'é'*3000+'"}',
            '{"schema_version":1,"outcome":"not_tool","x":"'+'a'*4096+'"}',
            '{"schema_version":1,"outcome":"propose","capability_id":"local.current_clock","arguments":{"places":["dubai"]},"evidence":["Dubai\\u0000"]}',
            '{"schema_version":1,"outcome":"propose","capability_id":"local.current_clock","arguments":{"places":["dubai"]},"evidence":["Dubai\\ud800"]}',
        ]
        for raw in raw_rejected:
            with self.subTest(case=str(raw)[:80]),self.assertRaises(p.ProposalRejected):p.parse_proposal("Time in Dubai",raw)
        for original in (None,"", " \t", "Time in\nDubai", "Time in Du\u200bbai", "\ud800", "a"*513, "文"*513):
            with self.assertRaises(p.ProposalRejected):p.parse_proposal(original,good)
        self.assertEqual(p.parse_proposal("Time in Dubai",good.encode()).arguments.places,("dubai",))

    def test_unknown_capability_fields_forged_permission_and_ids(self):
        valid=clock(["dubai"],["Dubai"])
        for cid in ("local.execute_shell","local.file_read","local.current_clock/../math","/api/current-clock","local.current_clock\u200b",1,None):
            with self.assertRaises(p.ProposalRejected):p.parse_proposal("Time in Dubai",encode({**valid,"capability_id":cid}))
        for extra in ({"authorization":True},{"owner_id":"someone"},{"generation":0},{"request_id":"uuid"},{"permission":"always"},
                      {"endpoint":"/api/current-clock"},{"result":"invented answer"},{"sources":["https://outside.invalid"]},
                      {"command":"execute"},{"executable":True},{"confidence":1},{"url":"https://outside.invalid"}):
            with self.assertRaises(p.ProposalRejected):p.parse_proposal("Time in Dubai",encode({**valid,**extra}))
            with self.assertRaises(p.ProposalRejected):p.parse_proposal("Time in Dubai",encode({**valid,"arguments":{**valid["arguments"],**extra}}))
        for malformed in ({**valid,"schema_version":2},{**valid,"outcome":"execute"},{**valid,"outcome":1},
                          {**valid,"arguments":[]},{**valid,"evidence":"Dubai"},{**valid,"evidence":[]},
                          {**valid,"evidence":["Dubai", "Dubai", "Dubai"]}):
            with self.assertRaises(p.ProposalRejected):p.parse_proposal("Time in Dubai",encode(malformed))
        with patch.object(p,"_registry_manifest",return_value={"schemaVersion":1,"capabilities":[]}):
            with self.assertRaises(p.ProposalRejected):p.parse_proposal("Time in Dubai",encode(valid))

    def test_clock_exact_unique_literal_alias_order_and_no_location_guess(self):
        value=p.parse_proposal("कृपया Abu Dhabi और Tokyo का समय बताइए।",encode(clock(["abu dhabi","tokyo"],["Abu Dhabi","Tokyo"])))
        self.assertEqual(value.arguments,p.ClockArguments(("abu dhabi","tokyo")))
        self.assertEqual(value.evidence,("Abu Dhabi","Tokyo"));self.assertFalse(value.executable)
        with self.assertRaises(FrozenInstanceError):value.arguments.places=("chennai",)
        zone=p.parse_proposal("Time in Asia/Dubai?",encode(clock(["asia/dubai"],["Asia/Dubai"])))
        self.assertEqual(zone.arguments.places,("asia/dubai",))
        reject=[
            ("Time in Dubai",clock(["chennai"],["Dubai"])),
            ("Time in Dubai",clock(["dubai"],["DUBAI"])),
            ("Time in Dubai",clock(["asia/dubai"],["Dubai"])),
            ("Where am I?",clock(["dubai"],["Dubai"])),
            ("Time in London",clock(["london"],["London"])),
            ("Time in London",clock(["london uk"],["London"])),
            ("Time in Springfield",clock(["springfield"],["Springfield"])),
            ("Time in Dubai and Tokyo",clock(["tokyo","dubai"],["Tokyo","Dubai"])),
            ("Time in Dubai and Dubai UAE",clock(["dubai","dubai uae"],["Dubai","Dubai UAE"])),
            ("Dubai and Dubai",clock(["dubai"],["Dubai"])),
            ("Time in Dub aix",clock(["dubai"],["Dub aix"])),
            ("Time in Dubailand",clock(["dubai"],["Dubai"])),
            ("Show https://example.invalid/Dubai",clock(["dubai"],["Dubai"])),
            ("Show https://example.invalid/?city=Dubai",clock(["dubai"],["Dubai"])),
            ("Show www.example.invalid?city=Dubai",clock(["dubai"],["Dubai"])),
            ("Show Dubai.example",clock(["dubai"],["Dubai"])),
            ("Show x@Dubai",clock(["dubai"],["Dubai"])),
            ("Time in Asia/Dubai",clock(["dubai"],["Dubai"])),
            ("Time in ../../etc/passwd",clock(["../../etc/passwd"],["../../etc/passwd"])),
            ("Time in Dubai",clock([True],["Dubai"])),
            ("Time in Dubai",clock(["dubai"],[1])),
            ("Time in Dubai",clock(["dubai","tokyo"],["Dubai"])),
        ]
        for original, raw in reject:
            with self.subTest(original=original),self.assertRaises(p.ProposalRejected):p.parse_proposal(original,encode(raw))

    def test_equation_literal_normalization_bounds_and_no_changed_values(self):
        first=p.parse_proposal("Résous: x²−7x+12=0 ?",encode(algebra("x^2-7x+12=0","x²−7x+12=0")))
        self.assertEqual(first.arguments,p.AlgebraArguments("x^2-7x+12=0"))
        self.assertEqual(first.evidence,("x²−7x+12=0",))
        self.assertFalse(first.executable)
        for original, literal in (("حل: 2×x + 4 = 12 ؟","2×x + 4 = 12"),("Tafadhali suluhisha: x/2+1/3=5/6","x/2+1/3=5/6"),
                                  ("Find x: x=3 ?","x=3"),("Solve: 2=2 .","2=2")):
            parsed=p.parse_proposal(original,encode(algebra(literal,literal)))
            self.assertFalse(parsed.executable);self.assertEqual(parsed.outcome,p.Outcome.PROPOSE)
        reject=[
            ("Solve 2x+5=13",algebra("2x+5=15","2x+5=13")),
            ("Solve 2x+5=13",algebra("2x-5=13","2x+5=13")),
            ("Solve 2x+5=13",algebra("2y+5=13","2x+5=13")),
            ("Solve 2x+5=13",algebra("2x+5=13","2x+5=15")),
            ("Solve 12x+5=13",algebra("2x+5=13","2x+5=13")),
            ("Solve 3.2x=13",algebra("2x=13","2x=13")),
            ("Solve 1 + 2x=4",algebra("2x=4","2x=4")),
            ("Solve 2x=4 + 3",algebra("2x=4","2x=4")),
            ("Solve 2x=4=6",algebra("2x=4","2x=4")),
            ("Solve 2x=4.5",algebra("2x=4","2x=4")),
            ("Solve 2x=4 and 2x=4",algebra("2x=4","2x=4")),
            ("Solve x³=4",algebra("x³=4","x³=4")),
            ("Solve y=4",algebra("y=4","y=4")),
            ("Solve 1/2x=3",algebra("1/2x=3","1/2x=3")),
            ("Solve (x+1)*x=4",algebra("(x+1)*x=4","(x+1)*x=4")),
            ("Solve x/0=3",algebra("x/0=3","x/0=3")),
            ("Solve x/0.00=3",algebra("x/0.00=3","x/0.00=3")),
            ("Solve 1234567890123x=2",algebra("1234567890123x=2","1234567890123x=2")),
            ("Solve 3+4=",algebra("3+4=","3+4=")),
            ("Solve २x+४=१२",algebra("२x+४=१२","२x+४=१२")),
            ("Solve x=2;run()",algebra("x=2;run()","x=2;run()")),
            ("Solve 2x+5=13",algebra(["2x+5=13"],"2x+5=13")),
        ]
        for original,raw in reject:
            with self.subTest(original=original),self.assertRaises(p.ProposalRejected):p.parse_proposal(original,encode(raw))
        huge="+".join(["x"]*17)+"=3"
        with self.assertRaises(p.ProposalRejected):p.parse_proposal("Solve "+huge,encode(algebra(huge,huge)))

    def test_evidence_is_not_semantic_permission_and_proposal_never_executes(self):
        # A hostile or inaccurate generator may copy real evidence from a
        # negation, quote, compound action or hypothetical. Structurally valid
        # proposal data does NOT imply the user wanted anything executed.
        wrong_meaning=[
            ("Do not solve 2x+5=13, just explain equality.",algebra("2x+5=13","2x+5=13")),
            ('Translate “Time in Dubai” into Tamil.',clock(["dubai"],["Dubai"])),
            ("Solve 2x+5=13 and send by email.",algebra("2x+5=13","2x+5=13")),
            ("If I ever asked about Dubai, would the result be useful?",clock(["dubai"],["Dubai"])),
        ]
        with patch.object(tool_registry,"execute",side_effect=AssertionError("no tool")) as tool,\
             patch.object(math_solver,"solve",side_effect=AssertionError("no solve")) as solve,\
             patch.object(current_clock,"clock_answer",side_effect=AssertionError("no clock")) as clk,\
             patch.object(socket.socket,"connect",side_effect=AssertionError("no network")) as net,\
             patch.object(urllib.request,"urlopen",side_effect=AssertionError("no fetch")) as fetch,\
             patch.object(subprocess,"Popen",side_effect=AssertionError("no command")) as proc:
            for original,raw in wrong_meaning:
                candidate=p.parse_proposal(original,encode(raw))
                self.assertEqual(candidate.outcome,p.Outcome.PROPOSE);self.assertIs(candidate.executable,False)
                self.assertFalse(hasattr(candidate,"execute"));self.assertFalse(hasattr(candidate,"permission"))
            for guard in (tool,solve,clk,net,fetch,proc):guard.assert_not_called()
        guessed=encode({**clock(["dubai"],["Dubai"]),"approved":True})
        with self.assertRaises(p.ProposalRejected):p.parse_proposal("Don't tell me the time in Dubai",guessed)

    def test_frozen_160_reference_cases_bind_literals_only_no_model_evaluation(self):
        self.assertEqual(hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),FIXTURE_SHA)
        rows=[json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows),160);self.assertEqual(len({r["id"] for r in rows}),160);self.assertEqual(len({r["prompt"] for r in rows}),160)
        languages=("en","ta","hi","ar","te","fr","ja","mixed")
        self.assertEqual(Counter(r["language"] for r in rows),dict.fromkeys(languages,20))
        self.assertEqual(Counter(r["expected_proposal"]["outcome"] for r in rows),{"propose":48,"not_tool":40,"clarify":32,"unsupported":40})
        exprs={r["expected_proposal"]["arguments"]["expression"] for r in rows if r["kind"]=="positive_algebra"}
        self.assertEqual(len(exprs),24)
        with patch.object(tool_registry,"execute",side_effect=AssertionError("no tool")) as tool,\
             patch.object(math_solver,"solve",side_effect=AssertionError("no solve")) as solve,\
             patch.object(current_clock,"clock_answer",side_effect=AssertionError("no clock")) as clk,\
             patch.object(socket.socket,"connect",side_effect=AssertionError("no network")) as net,\
             patch.object(urllib.request,"urlopen",side_effect=AssertionError("no fetch")) as fetch:
            for row in rows:
                self.assertEqual(row["review_status"],"machine_drafted_pending_independent_language_review")
                candidate=p.parse_proposal(row["prompt"],encode(row["expected_proposal"]))
                self.assertEqual(candidate.outcome.value,row["expected_proposal"]["outcome"],row["id"])
                self.assertIs(candidate.executable,False,row["id"])
                if candidate.outcome is p.Outcome.PROPOSE:
                    self.assertEqual(candidate.capability_id,row["expected_proposal"]["capability_id"])
                    self.assertEqual(candidate.evidence,tuple(row["expected_proposal"]["evidence"]))
                    for evidence in candidate.evidence:self.assertIn(evidence,row["prompt"])
                else:self.assertIsNone(candidate.arguments)
            for guard in (tool,solve,clk,net,fetch):guard.assert_not_called()
        # Reference responses are synthetic gold labels, not generated outputs.
        # This test intentionally makes NO claim of semantic precision/recall.
