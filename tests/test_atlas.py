import json
import re
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from src import atlas_provider, atlas_research, visualization as atlas
from src.api import app
from src.conversations import _atomic_write, create_conversation
from src.ingest import create_chunks, extract_pdf, file_path
from src.visualization_models import AtlasRequest, BranchDraft, InitialDraft


AGREEMENT = (
    "Rental Agreement. The tenant pays monthly rent. The landlord must return the deposit within 14 days "
    "after the keys are returned. The tenant may give written notice if the landlord withholds the deposit."
)
POLICY = (
    "Records Access Policy. The Records Office maintains the public register. "
    "Applicants may appeal a refusal to the Review Board."
)


def row(document, text, i=1):
    return {"id": f"{document}:{i}", "text": text, "metadata": {
        "document_id": document, "page": i, "source": "source.pdf", "chunk_index": 0,
    }}


def quote(passage, text):
    match = re.search(r"\[(S\d+)\](?:(?!\[S\d+\]).)*?" + re.escape(text), passage, re.S)
    if not match:
        raise AssertionError("Fixture requires a real source excerpt")
    return [{"id": match[1], "quote": text}]


def topic(citations, label, category, description, *, parent=None, identifier="topic", expandable=False):
    return {"id": identifier, "label": label, "category": category, "description": description,
            "takeaway": description, "details": [], "parent_id": parent, "clause": None,
            "expandable": expandable, "citations": citations}


def mocked_generation(_settings, _instructions, prompt, contract):
    data = json.loads(prompt)
    passages = data["passages"]
    if contract is not InitialDraft:
        evidence = quote(passages, "The landlord must return the deposit within 14 days after the keys are returned.")
        return json.dumps({"nodes": [topic(evidence, "Deposit refund", "finance",
            "The landlord must return the deposit within 14 days of getting the keys back.")], "links": []})
    if "Rental Agreement." in passages:
        title = "Rental Agreement"
        evidence = quote(passages, "The tenant pays monthly rent.")
        refund = quote(passages, "The landlord must return the deposit within 14 days after the keys are returned.")
        nodes = [topic(evidence, "Tenant", "party", "Pays monthly rent.", identifier="tenant"),
                 topic(refund, "Landlord", "party", "Returns the deposit.", identifier="landlord", expandable=True)]
        nodes[1]["takeaway"] = "The landlord returns the deposit within 14 days once the keys are returned."
        nodes[1]["details"] = [
            {"question": "What starts the clock?", "answer": "The return of the keys.", "citations": refund},
        ]
        timeline = [{"title": "Deposit refund", "timing_type": "relative", "timing": "within 14 days",
                     "description": "Measured from when the keys are returned.", "citations": refund}]
    elif "Records Access Policy." in passages:
        title = "Records Access Policy"
        evidence = quote(passages, "The Records Office maintains the public register.")
        nodes = [topic(evidence, "Records Office", "party", "Maintains the public register."),
                 topic(quote(passages, "Applicants may appeal a refusal to the Review Board."),
                       "Appeals", "right", "Applicants can appeal a refusal.", identifier="appeals")]
        timeline = []
    else:
        title = "Odisha Shops Amendment"
        evidence = quote(passages, "FURTHER TO AMEND THE ODISHA SHOPS AND COMMERCIAL ESTABLISHMENTS ACT, 1956.")
        nodes = [topic(evidence, "Amended law", "topic", "Updates the principal Act of 1956.")]
        timeline = []
    return json.dumps({"title": title, "summary": title, "citations": evidence,
                       "nodes": nodes, "links": [], "timeline": timeline})


class AtlasTests(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        directory = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict("os.environ", {
            "CLEARCLAUSE_HISTORY_DIR": str(directory / "history"),
            "CLEARCLAUSE_ATLAS_REQUEST_LIMIT": "5",
            "CLOUDFLARE_ACCOUNT_ID": "a" * 32, "CLOUDFLARE_API_TOKEN": "mock-key",
        }))
        stack.enter_context(patch.object(atlas, "CACHE_DIR", directory / "cache"))
        self.doc, self.other, self.statute = (str(uuid4()) for _ in range(3))
        self.documents = {self.doc: [row(self.doc, AGREEMENT)], self.other: [row(self.other, POLICY)]}
        self.documents[self.statute] = [
            {"id": f"{self.statute}:{i}", "text": chunk["text"],
             "metadata": dict(chunk, document_id=self.statute)}
            for i, chunk in enumerate(create_chunks(extract_pdf(file_path)))
        ]
        stack.enter_context(patch.object(atlas, "_indexed_chunks", side_effect=lambda doc: self.documents.get(doc, [])))
        self.provider = stack.enter_context(patch.object(atlas, "generate_json", side_effect=mocked_generation))
        self.client = TestClient(app)
        self.session = self.request(self.doc)

    @staticmethod
    def request(doc):
        return {"document_id": doc, "conversation_id": create_conversation(doc)}

    def generate(self, payload=None):
        return self.client.post("/atlas/generate", json=payload or self.session)

    def test_distinct_hierarchies_sources_timeline_and_disk_cache(self):
        start = perf_counter()
        agreement = self.generate()
        first_ms = (perf_counter() - start) * 1000
        self.assertEqual(200, agreement.status_code, agreement.text)
        graph = agreement.json()["graph"]
        self.assertEqual(["Rental Agreement", "Tenant", "Landlord"], [n["label"] for n in graph["nodes"]])
        self.assertEqual(3, graph["schema_version"])
        self.assertIn("within 14 days", graph["nodes"][2]["takeaway"])
        self.assertEqual("What starts the clock?", graph["nodes"][2]["details"][0]["question"])
        self.assertEqual(1, graph["nodes"][2]["details"][0]["citations"][0]["page"])
        event = graph["timeline"][0]
        self.assertEqual(("relative", "within 14 days"), (event["timing_type"], event["timing"]))
        self.assertIn("after the keys are returned", event["citations"][0]["excerpt"])
        self.assertTrue(all(cite["document_id"] == self.doc and cite["page"] == 1
                            for node in graph["nodes"] for cite in node["citations"]))
        start = perf_counter()
        cached = self.generate(self.request(self.doc)).json()
        cached_ms = (perf_counter() - start) * 1000
        self.assertTrue(cached["cached"])
        self.assertEqual(graph, cached["graph"])
        self.assertEqual(1, self.provider.call_count)
        policy = self.generate(self.request(self.other))
        statute = self.generate(self.request(self.statute))
        self.assertEqual(200, policy.status_code, policy.text)
        self.assertEqual(200, statute.status_code, statute.text)
        self.assertEqual(["Records Access Policy", "Records Office", "Appeals"],
                         [node["label"] for node in policy.json()["graph"]["nodes"]])
        self.assertEqual("Amended law", statute.json()["graph"]["nodes"][1]["label"])
        self.assertEqual([], policy.json()["graph"]["timeline"])
        self.assertEqual(3, self.provider.call_count)
        print(f"Atlas mock request: {first_ms:.1f} ms initial, {cached_ms:.1f} ms disk-cache hit")

    def test_expansion_scoped_merged_and_reused(self):
        import sys

        graph = self.generate().json()["graph"]
        node = next(item for item in graph["nodes"] if item["label"] == "Landlord")
        payload = {**self.session, "node_id": node["id"]}
        retriever = SimpleNamespace(hybrid_search=Mock(return_value=self.documents[self.other]))
        with patch.dict(sys.modules, {"src.retriever": retriever}):
            result = self.client.post("/atlas/expand", json=payload)
        self.assertEqual(200, result.status_code, result.text)
        retriever.hybrid_search.assert_called_once()
        self.assertEqual(self.doc, retriever.hybrid_search.call_args.kwargs["document_id"])
        self.assertNotIn("Records Access", self.provider.call_args.args[2])
        new = result.json()["graph"]
        self.assertEqual(node["id"], new["nodes"][-1]["parent_id"])
        self.assertIn("14 days", new["nodes"][-1]["citations"][0]["excerpt"])
        self.assertTrue(self.client.post("/atlas/expand", json=payload).json()["cached"])
        self.assertEqual(2, self.provider.call_count)
        self.assertEqual(403, self.client.post("/atlas/expand", json={**payload, "document_id": self.other}).status_code)
        self.assertEqual(404, self.client.post("/atlas/expand", json={**payload, "node_id": "unknown"}).status_code)

    def test_statute_keeps_supported_nodes_and_omits_invalid_items(self):
        def mixed(settings, instructions, prompt, contract):
            result = json.loads(mocked_generation(settings, instructions, prompt, contract))
            node = result["nodes"][0]
            citation = node["citations"][0]
            result["nodes"] += [
                {**node, "id": "bad", "label": "Invented provision",
                 "citations": [{**citation, "quote": "This invented quote is not in the statute."}]},
                {**node, "id": "dependent", "parent_id": "bad", "label": "Orphan"},
                {**node, "id": "missing", "label": "False source",
                 "citations": [{**citation, "id": "S99999"}]},
                {**node, "id": "schema", "label": "Bad category", "category": "not-a-category"},
                {**node, "id": "excerpt", "label": "Page 1 · Excerpt 4"},
                {**node, "id": "new-year", "label": "Different law", "takeaway": "Updates the Act of 1999."},
            ]
            result["links"] = [{"source_id": "document", "target_id": "bad",
                                 "relationship": "unsupported", "citations": [citation]}]
            result["timeline"] = [{"title": "Unsupported date", "timing": "1 January 2035",
                                   "timing_type": "absolute", "description": "Invented date.",
                                   "citations": [citation]}]
            return json.dumps(result)

        self.provider.side_effect = mixed
        req = self.request(self.statute)
        result = self.generate(req)
        self.assertEqual(200, result.status_code, result.text)
        graph = result.json()["graph"]
        self.assertEqual("partial", graph["verification"])
        self.assertEqual(["Odisha Shops Amendment", "Amended law"], [n["label"] for n in graph["nodes"]])
        self.assertEqual(1, len(graph["edges"]))
        self.assertEqual([], graph["timeline"])
        self.assertTrue(self.generate(req).json()["cached"])
        self.provider.assert_called_once()

    def test_fully_rejected_draft_has_unavailable_state_without_graph(self):
        self.provider.side_effect = None
        self.provider.return_value = '{"nodes":[{"id":"fabricated","description":"Invented content"}]}'
        result = self.generate()
        self.assertEqual(502, result.status_code)
        self.assertEqual("draft_schema", result.headers["X-Atlas-Error"])
        self.assertNotIn("graph", result.json())
        self.assertEqual(2, self.provider.call_count)

    def test_partial_card_keeps_supported_detail_and_discards_invented_deadline(self):
        def mixed(*args):
            result = json.loads(mocked_generation(*args))
            node = result["nodes"][1]
            node["details"].append({
                "question": "What is the deadline?",
                "answer": "20 business days.",
                "citations": node["citations"],
            })
            return json.dumps(result)

        self.provider.side_effect = mixed
        result = self.generate()
        self.assertEqual(200, result.status_code)
        graph = result.json()["graph"]
        self.assertEqual("partial", graph["verification"])
        self.assertEqual(["What starts the clock?"], [d["question"] for d in graph["nodes"][2]["details"]])
        self.provider.assert_called_once()

    def test_old_excerpt_graph_is_replaced_without_resetting_attempts(self):
        request = AtlasRequest.model_validate(self.session)
        path = atlas._cache_path(request, self.documents[self.doc])
        _atomic_write(path, {"attempts": 2, "seen": [], "graph": {
            "document_id": self.doc, "language": "English", "schema_version": 2, "verification": "excerpts",
        }})
        result = self.generate()
        self.assertEqual(200, result.status_code)
        self.assertEqual(3, result.json()["requests_used"])
        self.assertEqual(3, result.json()["graph"]["schema_version"])
        self.provider.assert_called_once()

    def test_real_faq_pdf_builds_cited_topics_with_one_mocked_provider_call(self):
        faq = str(uuid4())
        self.documents[faq] = [
            {"id": f"{faq}:{i}", "text": chunk["text"], "metadata": dict(chunk, document_id=faq)}
            for i, chunk in enumerate(create_chunks(extract_pdf(file_path.with_name("qa-rbi-ombudsman-2026-faq.pdf"))))
        ]

        def faq_generation(_settings, _instructions, prompt, _contract):
            sources = dict(re.findall(r"(?m)^\[(S\d+)\]\n[\s\S]*?^Text: ([^\n]+)", json.loads(prompt)["passages"]))
            def evidence_for(term):
                for name, passage in sources.items():
                    offset = passage.casefold().find(term)
                    if offset != -1:
                        return [{"id": name, "quote": passage[max(0, offset - 30):offset + 80].strip()}]
                self.fail("Expected FAQ concept missing from prepared context")
            ombudsman, complaints = evidence_for("ombudsman"), evidence_for("complaint")
            return json.dumps({
                "title": "RBI Ombudsman FAQ",
                "summary": "The FAQ covers the Ombudsman and complaints.",
                "citations": ombudsman + complaints,
                "nodes": [topic(ombudsman, "Ombudsman", "party", "The FAQ describes the Ombudsman.",
                                identifier="authority"),
                          topic(complaints, "Complaints", "topic", "The FAQ covers complaints.")],
                "links": [], "timeline": [],
            })

        self.provider.side_effect = faq_generation
        result = self.generate(self.request(faq))
        self.assertEqual(200, result.status_code)
        nodes = result.json()["graph"]["nodes"]
        self.assertEqual(["RBI Ombudsman FAQ", "Ombudsman", "Complaints"], [node["label"] for node in nodes])
        self.assertTrue(all(citation["page"] >= 1 and citation["document_id"] == faq
                            for node in nodes for citation in node["citations"]))
        self.provider.assert_called_once()

    def test_invalid_overview_header_is_replaced_without_losing_supported_nodes(self):
        def bad_header(settings, instructions, prompt, contract):
            result = json.loads(mocked_generation(settings, instructions, prompt, contract))
            result["summary"] = "Unsupported overview"
            result["citations"] = [{**result["citations"][0], "id": "S99999"}]
            return json.dumps(result)
        self.provider.side_effect = bad_header
        result = self.generate()
        self.assertEqual(200, result.status_code, result.text)
        graph = result.json()["graph"]
        self.assertEqual("partial", graph["verification"])
        self.assertIn("Landlord", [n["label"] for n in graph["nodes"]])
        self.assertNotIn("Unsupported overview", result.text)

    def test_recovery_resolves_child_after_parent_in_unordered_draft(self):
        def unordered(settings, instructions, prompt, contract):
            result = json.loads(mocked_generation(settings, instructions, prompt, contract))
            parent = result["nodes"][0]
            child = {**parent, "id": "rent", "parent_id": parent["id"], "label": "Monthly rent"}
            result["nodes"].insert(0, child)
            result["nodes"].insert(1, {**child, "id": "invalid", "parent_id": "invalid"})
            return json.dumps(result)
        self.provider.side_effect = unordered
        result = self.generate()
        self.assertEqual(200, result.status_code, result.text)
        nodes = {n["label"]: n for n in result.json()["graph"]["nodes"]}
        self.assertEqual(nodes["Tenant"]["id"], nodes["Monthly rent"]["parent_id"])
        self.assertEqual(4, len(nodes))

    def test_failed_provider_calls_still_count(self):
        with patch.dict("os.environ", {"CLEARCLAUSE_ATLAS_REQUEST_LIMIT": "2"}):
            self.provider.side_effect = atlas_provider.AtlasError(504, "Mock timeout")
            self.assertEqual(504, self.generate().status_code)
            self.assertEqual(504, self.generate().status_code)
            self.assertEqual(429, self.generate().status_code)
            self.assertEqual(2, self.provider.call_count)

    def test_long_context_samples_whole_document_within_budget(self):
        chunks = [row(self.doc, ("Section %d. Notice, appeal, and responsibilities. " % i) * 30, i)
                  for i in range(1, 181)]
        context = atlas.build_context(atlas._representative(chunks), max_chars=atlas.OVERVIEW_CHARS)
        pages = [cite["page"] for cite in context["citations"].values()]
        self.assertIn(1, pages)
        self.assertTrue(any(page > 160 for page in pages))
        self.assertLess(len(pages), len(chunks))
        self.assertLessEqual(len(context["context"]), atlas.OVERVIEW_CHARS)

    def test_missing_document_and_bad_configuration_do_not_spend(self):
        self.assertEqual(404, self.generate(self.request(str(uuid4()))).status_code)
        with patch.dict("os.environ", {"CLOUDFLARE_ACCOUNT_ID": "invalid"}):
            self.assertEqual(503, self.generate().status_code)
        self.assertEqual(0, self.provider.call_count)

    def mock_endpoint(self, outcomes):
        requests = []
        self.provider.side_effect = atlas_provider.generate_json
        def respond(request):
            data = json.loads(request.content)
            endpoint = atlas_provider.atlas_settings()
            self.assertEqual(endpoint.url, str(request.url))
            self.assertEqual("Bearer mock-key", request.headers["Authorization"])
            self.assertEqual({"type", "json_schema"}, set(data["response_format"]))
            self.assertEqual("json_schema", data["response_format"]["type"])
            self.assertEqual("object", data["response_format"]["json_schema"]["type"])
            self.assertNotIn("model", data)
            instructions = atlas.COMPACT_INSTRUCTIONS if data["max_tokens"] == 1500 else atlas.ATLAS_INSTRUCTIONS
            self.assertEqual(atlas_provider.serialized_size(endpoint, instructions, data["messages"][1]["content"],
                                                           InitialDraft), len(request.content))
            requests.append(request.content)
            outcome = next(outcomes)
            if isinstance(outcome, Exception):
                raise outcome
            if outcome == "success":
                draft = mocked_generation(None, "", data["messages"][1]["content"], InitialDraft)
                return httpx.Response(200, json={"success": True, "result": {"response": json.loads(draft)}})
            status, body = outcome
            if isinstance(status, int):
                return httpx.Response(status, json=body)
            return httpx.Response(200, json={"success": True, "result": {"response": body, "finish_reason": status}})
        client = self.enterContext(httpx.Client(transport=httpx.MockTransport(respond)))
        self.enterContext(patch.object(atlas_provider.httpx, "post", side_effect=client.post))
        return requests

    def test_cloudflare_success_and_cached_metadata(self):
        calls = self.mock_endpoint(iter(["success"]))
        result = self.generate().json()
        self.assertEqual("cloudflare", result["provider_used"])
        self.assertEqual([{"provider": "cloudflare", "code": "verified"}], result["attempts"])
        self.assertEqual([], self.generate().json()["attempts"])
        self.assertEqual(1, len(calls))

    def test_native_overview_and_expansion_schema(self):
        from jsonschema import Draft202012Validator
        for contract in (InitialDraft, BranchDraft):
            prompt = json.dumps({"passages": "[S1] " + AGREEMENT})
            fixture = json.loads(mocked_generation(None, "", prompt, contract))
            for compact in (False, True):
                schema = atlas_provider.provider_schema(contract, compact)
                Draft202012Validator.check_schema(schema)
                if compact:
                    for node in fixture["nodes"]:
                        node["details"] = []
                    if "timeline" in fixture:
                        fixture["timeline"] = []
                Draft202012Validator(schema).validate(fixture)
                self.assertNotIn("$ref", json.dumps(schema))
                self.assertEqual(set(contract.model_fields), set(schema["required"]))
                node_fields = schema["properties"]["nodes"]["items"]["properties"]
                self.assertIn("finance", node_fields["category"]["enum"])
                self.assertNotIn("document", node_fields["category"]["enum"])
                self.assertEqual({"id", "quote"}, set(node_fields["citations"]["items"]["required"]))

    def test_parseable_wrong_shape_recovers_without_logging_provider_fields(self):
        bad = ("stop", '{"private-input-key":"private-source-text","nodes":"private-value"}')
        calls = self.mock_endpoint(iter([bad, "success"]))
        with self.assertLogs("src.visualization", level="WARNING") as captured:
            result = self.generate()
        self.assertEqual(200, result.status_code, result.text)
        self.assertEqual(["draft_schema", "verified"], [item["code"] for item in result.json()["attempts"]])
        logs = " ".join(captured.output)
        self.assertNotIn("private", logs)
        self.assertIn("nodes/list_type", logs)
        self.assertLess(len(calls[1]), len(calls[0]))
        self.assertTrue(self.generate().json()["cached"])
        self.assertEqual(2, len(calls))

    def test_wrong_shape_at_cap_and_absent_citations_are_distinct(self):
        with patch.dict("os.environ", {"CLEARCLAUSE_ATLAS_REQUEST_LIMIT": "1"}):
            calls = self.mock_endpoint(iter([(200, {"success": True, "result": {"response": []}})]))
            result = self.generate()
            self.assertEqual("draft_schema", result.headers["X-Atlas-Error"])
            self.assertEqual("document_budget", self.generate().headers["X-Atlas-Error"])
            self.assertEqual(1, len(calls))
        prompt = json.dumps({"passages": "[S1] " + AGREEMENT})
        draft = json.loads(mocked_generation(None, "", prompt, InitialDraft))
        for node in draft["nodes"]:
            node["citations"] = []
        calls = self.mock_endpoint(iter([("stop", json.dumps(draft))]))
        doc = str(uuid4())
        self.documents[doc] = [row(doc, AGREEMENT)]
        result = self.generate(self.request(doc))
        self.assertEqual("no_evidence", result.headers["X-Atlas-Error"])
        self.assertEqual(1, len(calls))

    def test_wire_413_then_success_cache_and_unicode_budget(self):
        self.documents[self.doc] += [row(self.doc, "भाडे आणि देयक " * 1800, i) for i in range(2, 60)]
        requests = self.mock_endpoint(iter([(413, None), "success"]))
        result = self.generate()
        self.assertEqual(200, result.status_code, result.text)
        self.assertEqual(2, result.json()["requests_used"])
        self.assertTrue(self.generate().json()["cached"])
        self.assertEqual(2, len(requests))
        first, second = [json.loads(body) for body in requests]
        self.assertLessEqual(len(requests[0]), atlas.request_budget())
        self.assertLess(len(requests[1]), len(requests[0]))
        self.assertLess(second["max_tokens"], first["max_tokens"])
        self.assertEqual("json_schema", second["response_format"]["type"])
        selected = re.findall(r"^\[S\d+\]$", json.loads(second["messages"][1]["content"])["passages"], re.M)
        self.assertEqual(len(selected), result.json()["graph"]["coverage"]["selected_chunks"])

    def test_wire_recovery_matrix(self):
        rejected = (200, {"success": False, "errors": [{"message": "JSON Mode couldn't be met"}]})
        cases = [(rejected, "success", None), (rejected, rejected, "output_format"),
                 ((413, None), (413, None), "request_size"),
                 (("length", "{"), ("length", "{"), "response_truncated"),
                 (("stop", "{"), ("stop", "{"), "response_malformed"),
                 (("stop", ""), ("stop", ""), "response_empty")]
        outcomes = iter(item for first, second, _ in cases for item in (first, second))
        calls = self.mock_endpoint(outcomes)
        with patch.dict("os.environ", {"CLEARCLAUSE_ATLAS_REQUEST_LIMIT": "2"}):
            for i, (_, _, expected) in enumerate(cases, 1):
                doc = str(uuid4())
                self.documents[doc] = [row(doc, AGREEMENT)]
                req = self.request(doc)
                result = self.generate(req)
                self.assertEqual(expected, result.headers.get("X-Atlas-Error"), result.text)
                again = self.generate(req)
                self.assertEqual(429 if expected else 200, again.status_code)
                self.assertEqual(i * 2, len(calls))

    def test_wire_nonretryable_matrix(self):
        cases = [((400, None), "provider_unknown"), ((401, None), "provider_auth"),
                 ((403, None), "provider_auth"), ((500, None), "provider_upstream"),
                 ((429, None), "provider_quota"), (httpx.ReadTimeout("private"), "provider_timeout"),
                 (httpx.ConnectError("private"), "provider_network"),
                 ((400, {"error": {"code": "invalid_json_schema"}}), "request_unsupported"),
                 ((200, {"success": False, "errors": [{"code": 5007}]}), "model_unsupported"),
                 (("content_filter", ""), "response_incomplete")]
        calls = self.mock_endpoint(iter(outcome for outcome, _ in cases))
        for i, (_, code) in enumerate(cases, 1):
            doc = str(uuid4())
            self.documents[doc] = [row(doc, AGREEMENT)]
            result = self.generate(self.request(doc))
            self.assertEqual(code, result.headers.get("X-Atlas-Error"), result.text)
            detail = result.json()["detail"]
            self.assertEqual("provider", detail["stage"])
            self.assertEqual("cloudflare", detail["provider"])
            self.assertEqual([{"provider": "cloudflare", "code": code}], detail["attempts"])
            self.assertNotIn("private", result.text)
            self.assertEqual(i, len(calls))

    def test_envelope_failures_and_text_response(self):
        cases = [(200, {"success": False, "errors": [{"code": 10000, "message": "private"}]}, "provider_auth"),
                 (200, {"success": False, "errors": [{"code": 3036}]}, "provider_quota"),
                 (200, {"success": True, "result": []}, "response_malformed"),
                 (200, {"success": True, "result": {}}, "response_empty"),
                 (200, {"success": False, "errors": [{"code": 777777}]}, "provider_unknown")]
        with patch.dict("os.environ", {"CLEARCLAUSE_ATLAS_REQUEST_LIMIT": "1"}):
            sends = self.mock_endpoint(iter([(status, data) for status, data, _ in cases]))
            for status, data, code in cases:
                doc = str(uuid4())
                self.documents[doc] = [row(doc, AGREEMENT)]
                req = self.request(doc)
                result = self.generate(req)
                self.assertEqual(code, result.headers["X-Atlas-Error"])
                self.assertNotIn("private", result.text)
                self.assertEqual("document_budget", self.generate(req).headers["X-Atlas-Error"])
            self.assertEqual(len(cases), len(sends))
        draft = mocked_generation(None, "", json.dumps({"passages": "[S1] " + AGREEMENT}), InitialDraft)
        self.mock_endpoint(iter([("stop", draft)]))
        self.assertEqual(200, self.generate().status_code)

    def test_preflight_and_storage_errors_do_not_send(self):
        with patch.dict("os.environ", {"CLEARCLAUSE_ATLAS_REQUEST_BYTES": "1024"}):
            self.assertEqual("request_size", self.generate().headers["X-Atlas-Error"])
        with patch.dict("os.environ", {"CLEARCLAUSE_ATLAS_REQUEST_BYTES": "bad"}):
            self.assertEqual("config_invalid", self.generate().headers["X-Atlas-Error"])
        with patch.dict("os.environ", {"CLOUDFLARE_API_TOKEN": ""}):
            self.assertEqual("config_missing", self.generate().headers["X-Atlas-Error"])
        with patch.object(atlas, "_atomic_write", side_effect=OSError):
            self.assertEqual("storage_unavailable", self.generate().headers["X-Atlas-Error"])
        path = atlas._cache_path(AtlasRequest.model_validate(self.session), self.documents[self.doc])
        _atomic_write(path, {"attempts": -1})
        self.assertEqual("cache_invalid", self.generate().headers["X-Atlas-Error"])
        self.provider.assert_not_called()

    def test_legacy_at_cap_and_language_budget(self):
        req = AtlasRequest.model_validate(self.session)
        _atomic_write(atlas._cache_path(req, self.documents[self.doc]), {"attempts": 5, "seen": [],
                      "graph": {"document_id": self.doc, "language": "English", "schema_version": 2}})
        self.assertEqual("legacy_budget", self.generate().headers["X-Atlas-Error"])
        self.assertEqual("document_budget", self.generate({**self.session, "language": "Hindi"}).headers["X-Atlas-Error"])
        self.provider.assert_not_called()

    def test_concurrent_generate_and_quote_outside_supplied_excerpt(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.generate().json(), range(2)))
        self.assertEqual([False, True], sorted(result["cached"] for result in results))
        self.provider.assert_called_once()
        tail = "This sentence occurs only outside the supplied excerpt."
        self.documents[self.other] = [row(self.other, POLICY + " x" * 40000 + tail)]
        def unsupported(*args):
            result = json.loads(mocked_generation(*args))
            result["nodes"] = [topic([{"id": "S1", "quote": tail}], "Tail", "topic", "Hidden text.")]
            return json.dumps(result)
        self.provider.side_effect = unsupported
        result = self.generate(self.request(self.other))
        self.assertEqual("no_evidence", result.headers["X-Atlas-Error"])

    def test_public_research_payload_filters_private_inputs_and_caches(self):
        payload = {**self.session, "topic": "tenancy", "jurisdiction": "odisha"}
        response = httpx.Response(200, request=httpx.Request("POST", "https://api.olostep.com/v1/answers"),
                                  json={"result": {
                                      "json_content": json.dumps({"findings": [
                                          {"heading": "Deposit refund",
                                           "answer": "Check whether the official tenancy rules cover deductions and how the refund process is triggered.",
                                           "source_url": "https://www.indiacode.nic.in/"},
                                          {"heading": "Invented source",
                                           "answer": "This is sufficiently long, but the provider did not report its source.",
                                           "source_url": "https://other.example/"},
                                          {"heading": "Internal address",
                                           "answer": "This is sufficiently long, but its source cannot be linked safely.",
                                           "source_url": "https://127.0.0.1/"},
                                      ]}),
                                      "sources": ["https://www.indiacode.nic.in/", "https://127.0.0.1/",
                                                  "https://example.org@malicious.example/"],
                                  }})
        with patch.dict("os.environ", {"OLOSTEP_API_KEY": "mock-olo"}), patch.object(httpx, "stream") as stream:
            stream.return_value.__enter__.return_value = response
            self.assertEqual(422, self.client.post("/atlas/research", json={**payload, "topic": AGREEMENT}).status_code)
            self.assertEqual(422, self.client.post("/atlas/research", json={**payload, "excerpt": AGREEMENT}).status_code)
            self.assertEqual(403, self.client.post("/atlas/research", json={**payload, "document_id": self.other}).status_code)
            stream.assert_not_called()
            self.assertEqual(200, self.generate().status_code)
            stream.assert_not_called()
            result = self.client.post("/atlas/research", json=payload)
            self.assertEqual(200, result.status_code, result.text)
            self.assertEqual(["https://www.indiacode.nic.in/"], result.json()["sources"])
            self.assertEqual(["Deposit refund"], result.json()["ideas"])
            self.assertEqual(1, len(result.json()["findings"]))
            finding = result.json()["findings"][0]
            self.assertIn("how the refund process is triggered", finding["answer"])
            self.assertEqual("https://www.indiacode.nic.in/", finding["source_url"])
            self.assertEqual(result.json(), self.client.post("/atlas/research", json=payload).json())
            stream.assert_called_once()
            task = stream.call_args.kwargs["json"]["task"]
            self.assertIn("Tenancy and deposits", task)
            self.assertIn("Odisha, India", task)
            self.assertNotIn(self.doc, task)
            self.assertNotIn("landlord", task)
            self.assertNotIn("14 days", task)
            self.assertNotIn(self.session["conversation_id"], task)

    def test_public_research_rejects_link_only_and_unattributed_answers(self):
        payload = {**self.session, "topic": "privacy", "jurisdiction": "india"}
        response = httpx.Response(200, request=httpx.Request("POST", "https://api.olostep.com/v1/answers"),
                                  json={"result": {"json_content": '{"findings":[]}',
                                                   "sources": ["https://www.indiacode.nic.in/"]}})
        with patch.dict("os.environ", {"OLOSTEP_API_KEY": "mock-olo"}), patch.object(httpx, "stream") as stream:
            stream.return_value.__enter__.return_value = response
            result = self.client.post("/atlas/research", json=payload)
            self.assertEqual(502, result.status_code, result.text)
            self.assertIn("did not return an answer", result.json()["detail"])

    def test_public_research_missing_key_and_daily_cap(self):
        payload = {**self.session, "topic": "tenancy", "jurisdiction": "india"}
        with patch.dict("os.environ", {"OLOSTEP_API_KEY": ""}):
            self.assertEqual(503, self.client.post("/atlas/research", json=payload).status_code)
        with patch.dict("os.environ", {"OLOSTEP_API_KEY": "mock-olo"}), patch.object(
            atlas_research, "_answers", side_effect=atlas_provider.AtlasError(504, "Mock timeout"),
        ) as answers:
            self.assertEqual(504, self.client.post("/atlas/research", json=payload).status_code)
            self.assertEqual(429, self.client.post("/atlas/research", json=payload).status_code)
            for topic in ("notice", "finance"):
                self.assertEqual(504, self.client.post("/atlas/research", json={**payload, "topic": topic}).status_code)
            self.assertEqual(429, self.client.post("/atlas/research", json={**payload, "topic": "privacy"}).status_code)
            self.assertEqual(3, answers.call_count)
        self.assertEqual(200, self.generate().status_code)
