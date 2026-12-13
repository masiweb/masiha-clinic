"""Offline Playwright tests for importer recovery and original gallery media."""
import base64
import contextlib
import io
import hashlib
import pathlib
import tempfile
import time
from unittest.mock import patch

from playwright.sync_api import sync_playwright

import worker
from parser import row_identity
from test_worker_media_ui import PIXEL

SOURCE = "https://app.boghrat.com/synthetic-reception"


def key(n):
    return row_identity(["1", f"Synthetic {n}", "", f"{n:010}", "", ""])[0]


def mobile_key(mobile):
    return hashlib.sha256(f"mobile:{mobile}".encode()).hexdigest()


def canonical(n):
    return mobile_key(f"091{n:08}")


def profile_tabs(page, index, cells, *, open_history, complete_menu, row=None):
    assert not open_history and complete_menu
    assert worker._row_cells(page, index) == cells
    profile = worker.patient_rows(page).nth(index).get_attribute("data-profile")
    assert profile is not None
    return None, profile, []


def finance_fixture(reviews):
    # Reviews belong to the account, including reviews created by earlier runs.
    def bridge(op, **args):
        if op == "finance_retry_locations":
            return {"entries": [{"page_no": review["page_no"]} for review in reviews.values()
                                if review["status"] == "retry_requested"]}
        if op == "finance_pending":
            return {"pending": any(review["status"] != "resolved" for review in reviews.values())}
        raise AssertionError(op)

    def patient_states(patients):
        for source, review in reviews.items():
            if source in patients and review["status"] != "resolved":
                patients[source] = dict(patients[source], finance_status=review["status"])
        return {"patients": patients}

    return bridge, patient_states


def identity_fixture(legacy_keys=()):
    pages = {}
    cases = {}

    def bridge(op, **args):
        if op == "identity_coverage":
            return {"legacy": False}
        if op == "identity_cases":
            return {"cases": list(cases.values())}
        if op == "identity_review_list":
            return {"unresolved": len(cases)}
        if op == "identity_page":
            number = args["page"]
            observations = []
            for index, (fingerprint, source, contact, national, mobile, profile) in enumerate(args["rows"]):
                assert profile and profile["mobile"] == mobile
                observations.append(dict(row_hash=fingerprint, source_key=source, contact_key=contact,
                                         canonical_key=source if source in legacy_keys else mobile_key(mobile),
                                         mobile_key=mobile_key(mobile), national_key=national,
                                         page_no=number, row_no=index))
            pages[number] = observations
            fields = ("source_key", "canonical_key", "contact_key", "mobile_key", "national_key")
            related = []
            routed = []
            for row in observations:
                matches = [other for page_no in sorted(pages) for other in pages[page_no]
                           if any(row[field] and row[field] == other[field] for field in fields)]
                related.append(matches)
                routed.append([row[field] for field in ("row_hash", "source_key", "contact_key", "canonical_key")])
                if len(matches) > 1:
                    case_key = row["mobile_key"] if sum(
                        other["mobile_key"] == row["mobile_key"] for other in matches) > 1 else row["source_key"]
                    cases[case_key] = dict(
                        source_key=case_key, decision="pending", applied_at=None,
                        member_keys=sorted({other[field] for other in matches for field in fields if other[field]}),
                        locations=[(other["page_no"], other["row_no"]) for other in matches],
                    )
            return {"rows": routed, "related": related, "legacy": {}}
        raise AssertionError(op)

    return bridge, cases


def reception(page, number=1, pages=None, delay=800):
    page.set_content("""<table><tbody></tbody></table><ul></ul>
    <script>
      window.opened=[];
      window.visited=[];
      function show(n){
        visited.push(n);
        const render=()=>document.querySelector('tbody').innerHTML=fixturePages[n-1].map(i=>
          ('<tr data-profile="کد ملی: '+String(i).padStart(10,'0')+'&#10;موبایل: 091'+String(i).padStart(8,'0')+'">'+
          '<td>'+i+'</td><td>Synthetic '+i+'</td><td></td><td>'+String(i).padStart(10,'0')+
          '</td><td>091'+String(i).padStart(8,'0')+'</td><td><button aria-label="info" onclick="opened.push('+i+')">Info</button></td></tr>')).join('');
        document.querySelector('ul').innerHTML=
          '<li role="button" class="'+(n===1?'disabled':'')+'" onclick="show('+(n-1)+')">keyboard_arrow_right</li>'+
          '<li role="button" class="active">'+n+'</li>'+
          '<li role="button" class="'+(n===fixturePages.length?'disabled':'')+'" onclick="show('+(n+1)+')">keyboard_arrow_left</li>';
        if(visited.length===1)render();else setTimeout(render,fixtureDelay);
      }
    </script>""")
    page.evaluate("""({number,pages,delay})=>{
      window.fixturePages=pages;window.fixtureDelay=delay;show(number)
    }""", {"number": number, "pages": pages or [list(range(1,11)),[11,12],[13,14]], "delay": delay})


def recovery(page):
    entries = {key(n): {"linked": True, "archived": True, "status": "complete"} for n in range(1,10) if n != 3}
    entries[key(12)] = {"status": "incomplete", "revisited": True, "linked": True, "archived": True,
                        "predecessor_verified": False, "page": 2, "row": 1}
    identity, _ = identity_fixture({*entries, key(13)})
    finance, finance_states = finance_fixture({})
    reads = []
    status = "running"
    first_failure = None
    previous_checks = []

    def bridge(op, **args):
        if op == "state":
            previous = args.get("previous_key")
            if previous:
                previous_checks.append(previous)
            return {"run": {"status": status, "total_limit": 0, "processed": 8},
                    "previous_exists": not previous or entries.get(previous, {}).get("linked", False)}
        if op in {"finance_retry_locations", "finance_pending"}:
            return finance(op, **args)
        if op == "patient_states":
            return finance_states({k: entries[k] for k in args["keys"] if k in entries})
        if op == "reserve":
            return {"ok": status == "running", "stop": status != "running"}
        if op == "checkpoint_init":
            return {"checkpoint": {"page_no": 3, "row_no": 0, "source_key": key(13), "status": "pending"}}
        if op == "checkpoint_begin":
            return {"ok": True}
        if op == "checkpoint_finish":
            entries[args["source_key"]] = dict(args, status="incomplete" if args["error_code"] else "complete",
                                               linked=True, archived=True)
            return {"ok": True}
        if op == "checkpoint_queue":
            return {"entries": [dict(row, page_no=row["page"], row_no=row["row"])
                                for row in entries.values() if row["status"] == "incomplete"]}
        return identity(op, **args)

    def extract(browser_page, config, storage, number, index, cells, revisit, **kwargs):
        nonlocal first_failure
        current = kwargs.get("proof", {}).get("canonical", row_identity(cells)[0])
        worker.patient_rows(browser_page).nth(index).get_by_role("button", name="info").click()
        assert browser_page.evaluate("opened.at(-1)") == int(cells[3])
        reads.append((int(cells[3]), revisit))
        entries.setdefault(current, {}).update(linked=True, archived=True)
        if current == canonical(11):
            if first_failure is None:
                first_failure = time.monotonic()
                return "media_download_failed"
            else:
                assert time.monotonic() - first_failure >= 5
        if current == key(12):
            assert revisit
            return "media_link_expired"
        return ""

    def expect_stop(code, action):
        try:
            action()
        except worker.Stop as exc:
            assert exc.code == code, exc.code
        else:
            raise AssertionError(f"expected {code}")

    reception(page, 3)
    output = io.StringIO()
    with (
        patch.object(worker, "bridge", side_effect=bridge),
        patch.object(worker, "import_record", side_effect=extract),
        patch.object(worker, "_read_profile_tabs", side_effect=profile_tabs),
        patch.object(worker, "_close_verified_profile"),
        patch.object(worker, "_open_reception", side_effect=lambda p, *a, **kw: reception(p) or True),
        contextlib.redirect_stdout(output),
    ):
        expect_stop("reconciliation_incomplete", lambda: worker.traverse(page, {}, None, {"page_no": 3, "row_no": 1}))
        assert reads == [(n, n == 12) for n in [3, 10, 11, 11, 12, 12, 13, 14]], reads
        assert entries[canonical(11)]["status"] == "complete"
        assert entries[key(12)]["error_code"] == "media_link_expired"
        assert all(key(n) in previous_checks for n in [2, 9, 13])
        assert all(canonical(n) in previous_checks for n in [10, 11])
        assert key(12) not in previous_checks
        assert "extracting page=1 row=10" in output.getvalue()
        assert "Synthetic" not in output.getvalue() and key(10) not in output.getvalue()

        reception(page, delay=0)
        predecessor = (1, 9, worker._page_snapshot(page), canonical(10))
        worker.return_to_page(page, 2)
        prior_entry = entries.pop(canonical(10))
        proof = {"row_key": key(11)}
        with patch.object(worker, "import_record") as read:
            expect_stop("previous_patient_unlinked", lambda: worker.run_record(
                page, {}, None, 2, 0, canonical(11), previous=predecessor, proof=proof))
            read.assert_not_called()
        entries[canonical(10)] = prior_entry
        worker.return_to_page(page, 2)

        def pause_during_failure(*args, **kwargs):
            nonlocal status
            status = "paused"
            return "media_incomplete"

        prior_checkpoint = entries[key(12)].copy()
        with (
            patch.object(worker, "import_record", side_effect=pause_during_failure) as read,
            patch.object(worker, "_open_reception") as reopen,
        ):
            expect_stop("operator_pause", lambda: worker.run_record(
                page, {}, None, 2, 1, key(12), revisit=True, previous=(2, 0, worker._page_snapshot(page), canonical(11)),
                proof={"row_key": key(12)}))
            read.assert_called_once()
            reopen.assert_not_called()
        assert entries[key(12)] == prior_checkpoint
        assert entries[canonical(11)]["status"] == "complete"


def fresh_traversal(page):
    reception(page, pages=[[1, 2], [3], [4]], delay=0)
    identity, _ = identity_fixture()
    finance, finance_states = finance_fixture({})
    linked = set()
    reads = []

    def bridge(op, **args):
        if op == "state":
            return {"run": {"status": "running", "total_limit": 0, "processed": len(linked)},
                    "previous_exists": args.get("previous_key") in linked}
        if op == "checkpoint_init":
            return {"checkpoint": None}
        if op in {"finance_retry_locations", "finance_pending"}:
            return finance(op, **args)
        if op == "patient_states":
            return finance_states({k: {"linked": True, "archived": True}
                                   for k in args["keys"] if k in linked})
        if op == "checkpoint_queue":
            return {"entries": []}
        if op in {"reserve", "checkpoint_begin", "checkpoint_finish"}:
            return {"ok": True}
        return identity(op, **args)

    def extract(browser_page, config, storage, number, index, cells, revisit, **kwargs):
        assert page.evaluate("max => visited.every(number => number <= max)", number)
        reads.append((number, index))
        linked.add(kwargs["proof"]["canonical"])
        return ""

    with (
        patch.object(worker, "bridge", side_effect=bridge),
        patch.object(worker, "import_record", side_effect=extract),
        patch.object(worker, "_read_profile_tabs", side_effect=profile_tabs),
        patch.object(worker, "_close_verified_profile"),
    ):
        try:
            worker.traverse(page, {}, None, {"page_no": 1, "row_no": 0})
        except worker.Stop as exc:
            assert exc.code == "end_of_list" and exc.status == "complete", exc.code
        else:
            raise AssertionError("expected successful completion")
    assert reads == [(1, 0), (1, 1), (2, 0), (3, 0)], reads


def quarantines_across_pages(page):
    # A later sighting must quarantine the identity before another write.
    reception(page, pages=[[1, 21], [11, 12, 13, 14, 15, 16, 17, 21, 21, 22], [23]], delay=0)
    identity, observed = identity_fixture()
    finance, finance_states = finance_fixture({})
    linked = set()
    reads = []

    def bridge(op, **args):
        if op == "state":
            return {"run": {"status": "running", "total_limit": 0, "processed": len(linked)},
                    "previous_exists": args.get("previous_key") in linked}
        if op == "checkpoint_init":
            return {"checkpoint": None}
        if op in {"finance_retry_locations", "finance_pending"}:
            return finance(op, **args)
        if op == "patient_states":
            return finance_states({k: {"linked": True, "archived": True}
                                   for k in args["keys"] if k in linked})
        if op == "checkpoint_queue":
            return {"entries": []}
        if op in {"reserve", "checkpoint_begin", "checkpoint_finish"}:
            return {"ok": True}
        return identity(op, **args)

    def extract(browser_page, config, storage, number, index, cells, revisit, **kwargs):
        if number == 1:
            assert not observed
        else:
            assert observed[canonical(21)]["locations"] == [(1, 1), (2, 7), (2, 8)]
        n = int(cells[3])
        reads.append(n)
        linked.add(kwargs["proof"]["canonical"])
        return ""

    with (
        patch.object(worker, "bridge", side_effect=bridge),
        patch.object(worker, "import_record", side_effect=extract),
        patch.object(worker, "_read_profile_tabs", side_effect=profile_tabs),
        patch.object(worker, "_close_verified_profile"),
    ):
        try:
            worker.traverse(page, {}, None, {"page_no": 1, "row_no": 0})
        except worker.Stop as exc:
            assert exc.code == "identity_review_pending" and exc.status == "blocked", exc.code
        else:
            raise AssertionError("expected unresolved identity review")
    assert reads == [1, 21, 11, 12, 13, 14, 15, 16, 17, 22, 23], reads


def approved_finance_recovery(page):
    reception(page, number=3, pages=[[1], [2, 3, 4, 5], [6, 7, 8]], delay=0)
    identity, _ = identity_fixture()
    reviews = {
        canonical(1): {"status": "pending", "page_no": 1, "run_id": 10},
        canonical(2): {"status": "retry_requested", "page_no": 2, "run_id": 10},
        canonical(3): {"status": "pending", "page_no": 2, "run_id": 10},
        canonical(5): {"status": "resolved", "page_no": 2, "run_id": 10},
        canonical(6): {"status": "retry_requested", "page_no": 3, "run_id": worker.RUN},
    }
    finance, finance_states = finance_fixture(reviews)
    records = {canonical(n): {"linked": True, "archived": True, "repair": n in {1, 2, 3, 6}}
               for n in range(1, 8)}

    def checkpoint_for(n, page_no, row_no, status="complete", error_code=""):
        return dict(source_key=canonical(n), page_no=page_no, row_no=row_no, status=status,
                    counted=True, error_code=error_code, revisited=False)

    old_checkpoints = {canonical(n): checkpoint_for(n, page_no, row_no, "incomplete", "finance_review_pending")
                       for n, page_no, row_no in [(1, 1, 0), (2, 2, 0), (3, 2, 1)]}
    checkpoints = {
        canonical(4): checkpoint_for(4, 2, 2),
        canonical(6): checkpoint_for(6, 3, 0, "incomplete", "finance_review_pending"),
        canonical(7): checkpoint_for(7, 3, 1),
    }
    untouched_reviews = {k: reviews[k].copy() for k in (canonical(1), canonical(3), canonical(5))}
    untouched_checkpoints = {k: old_checkpoints[k].copy() for k in (canonical(1), canonical(3))}
    anchors = {k: checkpoints[k].copy() for k in (canonical(4), canonical(7))}
    run = dict(status="running", total_limit=6, processed=3, page_no=3, row_no=2)
    attempts = 9
    reserves = []
    reads = []
    retry_locations = []
    cursor_after_finish = []
    checked_predecessors = []

    def bridge(op, **args):
        nonlocal attempts
        assert args["run_id"] == worker.RUN
        source = args.get("source_key")
        if op == "state":
            previous = args.get("previous_key")
            if previous:
                checked_predecessors.append(previous)
            return {"run": run.copy(), "previous_exists": bool(records.get(previous, {}).get("linked"))}
        if op == "finance_retry_locations":
            result = finance(op, **args)
            retry_locations.append(result["entries"])
            return result
        if op == "finance_pending":
            return finance(op, **args)
        if op == "patient_states":
            return finance_states({k: {**records.get(k, {}), **checkpoints.get(k, {})}
                                   for k in args["keys"]})
        if op == "checkpoint_init":
            return {"checkpoint": dict(checkpoints[canonical(7)], previous_key=canonical(6))}
        if op == "checkpoint_queue":
            return {"entries": [dict(row, previous_key=canonical(4)) for row in checkpoints.values()
                                if row["status"] in {"incomplete", "pending"}]}
        if op == "checkpoint_begin":
            assert not args["repair"]
            if args["revisit"]:
                assert checkpoints[source]["status"] == "incomplete"
            else:
                assert source not in checkpoints
                checkpoints[source] = dict(source_key=source, status="pending", counted=False,
                                           page_no=args["page"], row_no=args["row"])
                run.update(page_no=args["page"], row_no=args["row"])
            return {"ok": True}
        if op == "reserve":
            assert run["processed"] < run["total_limit"] or checkpoints[source]["counted"]
            attempts += 1
            reserves.append(source)
            return {"ok": True}
        if op == "checkpoint_finish":
            entry = checkpoints[source]
            assert entry["status"] == ("incomplete" if args["revisit"] else "pending")
            assert entry["counted"] and args["error_code"] == ""
            entry.update(status="complete", error_code="", revisited=args["revisit"])
            if not args["revisit"]:
                run.update(page_no=args["page"], row_no=args["row"] + 1)
            cursor_after_finish.append((run["page_no"], run["row_no"]))
            return {"ok": True}
        return identity(op, **args)

    def extract(browser_page, config, storage, number, index, cells, revisit, *, proof, expected_page):
        n = int(cells[3])
        source = proof["canonical"]
        assert source == canonical(n) and proof["row_key"] == key(n)
        assert reserves[-1] == source and worker._page_snapshot(page) == expected_page
        worker.patient_rows(browser_page).nth(index).get_by_role("button", name="info").click()
        reads.append((n, number, index, revisit))
        entry = checkpoints[source]
        if source in reviews:
            assert reviews[source]["status"] == "retry_requested"
            reviews[source].update(status="resolved", run_id=worker.RUN, page_no=number, row_no=index)
            if source in old_checkpoints:
                old_checkpoints[source].update(status="complete", error_code="")
        else:
            assert n == 8
        if not entry["counted"]:
            run["processed"] += 1
            entry["counted"] = True
        records[source] = {"linked": True, "archived": True, "repair": False}
        return ""

    with (
        patch.object(worker, "bridge", side_effect=bridge),
        patch.object(worker, "import_record", side_effect=extract),
        patch.object(worker, "_read_profile_tabs", side_effect=profile_tabs),
        patch.object(worker, "_close_verified_profile"),
    ):
        try:
            worker.traverse(page, {}, None, run.copy())
        except worker.Stop as exc:
            assert (exc.code, exc.status) == ("finance_review_pending", "blocked")
        else:
            raise AssertionError("expected unresolved finance review at end of list")

    assert retry_locations == [[{"page_no": 2}, {"page_no": 3}]]
    assert min(page.evaluate("visited")) == 2
    assert reads == [(2, 2, 0, False), (6, 3, 0, True), (8, 3, 2, False)]
    assert page.evaluate("opened") == [2, 6, 8]
    assert reserves == [canonical(n) for n in (2, 6, 8)] and attempts == 12
    assert run == dict(status="running", total_limit=6, processed=5, page_no=3, row_no=3)
    assert cursor_after_finish == [(2, 1), (2, 1), (3, 3)]
    assert checkpoints == {**anchors, canonical(2): checkpoint_for(2, 2, 0),
                           canonical(6): dict(checkpoint_for(6, 3, 0), revisited=True),
                           canonical(8): checkpoint_for(8, 3, 2)}
    assert old_checkpoints == {**untouched_checkpoints, canonical(2): checkpoint_for(2, 2, 0)}
    assert {k: reviews[k] for k in untouched_reviews} == untouched_reviews
    assert all(reviews[canonical(n)]["status"] == "resolved" for n in (2, 6))
    assert {canonical(2), canonical(4), canonical(6), canonical(7)} <= set(checked_predecessors)
    assert {canonical(1), canonical(3)}.isdisjoint(checked_predecessors)


def original_gallery(page):
    original = base64.b64decode(PIXEL) + b"synthetic-original"
    original_url = "data:image/png;base64," + base64.b64encode(original).decode()
    page.set_content(f"""<div class="view-ehr-documents" style="display:flex;width:1000px;height:450px">
      <div style="width:700px"><img id="preview" style="width:600px;height:350px"></div>
      <div style="width:250px;height:360px"><button>عکس‌ها</button><span>1</span>
        <button onclick="document.querySelector('#preview').src='{original_url}'">
          <img width="80" height="80" src="data:image/png;base64,{PIXEL}">
        </button>
      </div></div>""")
    saved = []

    def bridge(op, **args):
        if op == "state":
            return {"run": {"status": "running"}}
        assert op == "media_save"
        temporary = pathlib.Path(args["temp_path"])
        saved.append(temporary.read_bytes())
        assert args["content_sha256"] == hashlib.sha256(original).hexdigest()
        temporary.unlink()
        return {"ok": True, "status": "stored"}

    with (
        tempfile.TemporaryDirectory(dir=worker.BASE.parent) as storage,
        patch.object(worker, "bridge", side_effect=bridge),
        patch.object(worker, "_media_scan_done", return_value=False),
        patch.object(worker, "_mark_scan") as mark,
    ):
        result = worker.scan_gallery(page, 1, key(1), SOURCE, storage)
    assert saved == [original], saved
    assert result["saved"] == 1 and not result["partial"]
    assert mark.call_args.args[1] == "gallery:original"
    assert mark.call_args.args[-2] == "complete"


def history_and_sections(page):
    page.set_content("""<div id="record">
      <button aria-controls="body" onclick="section('فرم نمونه','پاسخ: نمونه')">فرم نمونه</button>
      <button aria-controls="body" onclick="section('داروها','داروی نمونه')">داروها</button>
      <button aria-controls="body" onclick="section('طرح درمان','درمان نمونه')">طرح درمان</button>
      <div id="body">سوابق ویزیت<br>1405/09/01<br>کد نوبت: 101</div>
      <ul><li role="button" class="disabled">keyboard_arrow_right</li>
      <li role="button" class="active">1</li>
      <li id="next" role="button" onclick="advance()">keyboard_arrow_left</li></ul></div>
      <script>
        function advance(){
          document.querySelector('.active').textContent='2';
          document.querySelector('#next').classList.add('disabled');
          setTimeout(()=>document.querySelector('#body').innerHTML='سوابق ویزیت<br>1405/09/02<br>کد نوبت: 102',800);
        }
        function section(title,text){
          document.querySelector('ul')?.remove();
          document.querySelector('#body').innerText=title+' — '+text;
        }
      </script>""")
    root = page.locator("#record")
    with patch.object(worker, "require_running"):
        pages, _ = worker._history_pages(root)
        forms, sections, _, incomplete = worker._read_record_sections(root)
    assert len(pages)==2 and '101' in pages[0] and '102' in pages[1], pages
    assert 'پاسخ: نمونه' in forms['فرم نمونه']
    assert 'داروی نمونه' in sections['داروها']
    assert 'درمان نمونه' in sections['طرح درمان']
    assert not incomplete


def document_bytes(page):
    payload=b'%PDF-1.4\n% synthetic original document\n%%EOF'
    url=SOURCE+'/synthetic.pdf'
    page.set_content(f"""<div class="view-ehr-documents"><button>مدارک</button>
      <div><h3>مدارک پرونده</h3><div>۱۴۰۵/۹/۴ <a download href="{url}">دانلود</a></div></div></div>""")
    saved=[]

    def bridge(op, **args):
        if op=='state':return {'run':{'status':'running'}}
        assert op=='media_save'
        path=pathlib.Path(args['temp_path'])
        saved.append((path.read_bytes(),args['original_name'],args['source_date_jalali']))
        path.unlink()
        return {'ok':True,'status':'stored'}

    with (
        tempfile.TemporaryDirectory() as storage,
        patch.object(worker, "bridge", side_effect=bridge),
        patch.object(worker, "_ehr_filter_count", return_value=1),
        patch.object(worker, "_media_scan_done", return_value=False),
        patch.object(worker, "_mark_scan"),
    ):
        # APIRequestContext is independent of page routing, so supply its synthetic response explicitly.
        class Response:
            status=200
            ok=True
            headers={'content-disposition':'attachment; filename="original.pdf"'}

            def body(self):
                return payload

        with patch.object(worker, "_fetch_approved_media", return_value=Response()):
            result=worker.scan_documents(page,1,key(1),SOURCE,storage)
    assert result['saved']==1 and saved==[(payload,'original.pdf','1405/09/04')], (result,saved)


def dialog_ownership(page):
    page.set_content("""<div class="mt-panel">
      <header class="ehr-modal-header">
        <button class="mt-panel-close" onclick="this.closest('.mt-panel').hidden=true">×</button>
      </header>
      <main class="view-ehr-documents" aria-owns="portal">
        <button aria-pressed="false" onclick="this.setAttribute('aria-pressed','true')">نوبت‌ها ۰</button>
        <div class="mt-panel"><button class="mt-panel-close" onclick="this.remove()">Background</button></div>
        <div role="dialog"><md-dialog style="display:block">
          <button aria-label="Close" onclick="this.closest('[role=dialog]').remove()">×</button>
        </md-dialog></div>
      </main>
    </div>
    <div role="dialog" id="unrelated"><button aria-label="Close" onclick="this.remove()">×</button></div>
    <div role="dialog" id="portal" hidden>
      <button onclick="this.parentElement.hidden=true">بازگشت به تایم‌لاین</button>
    </div>""")
    assert worker._dismiss_ehr_dialogs(page) is True
    assert page.locator('md-dialog').count() == 0
    assert worker._dismiss_ehr_dialogs(page) is False
    assert page.get_by_text('Background').is_visible()
    assert page.locator('#unrelated button').is_visible()

    worker.close_patient_file(page)
    assert not page.locator('.view-ehr-documents').is_visible()
    assert page.locator('#unrelated button').is_visible()

    page.set_content("""<main class="view-ehr-documents"><div role="dialog">
      <button class="private-fixture-token" aria-label="Close" onclick="this.parentElement.remove()">×</button>
    </div></main><div style="position:fixed;inset:0;z-index:90"></div>""")
    with patch.object(worker, "READINESS_SECONDS", .25):
        try:
            worker._dismiss_ehr_dialogs(page)
        except worker.ReadinessTimeout as exc:
            assert (exc.stage, exc.status) == ('nested_popup_close', 'blocked')
        else:
            raise AssertionError('The overlay must intercept the click')
    assert page.get_by_role('button', name='Close').is_visible()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for scenario in (recovery, fresh_traversal, quarantines_across_pages,
                         original_gallery, history_and_sections, document_bytes,
                         dialog_ownership, approved_finance_recovery):
            with (
                browser.new_context(viewport={"width": 1365, "height": 768}, service_workers="block") as context,
                patch.object(worker, "RUN", 20),
            ):
                context.route("**/*", lambda route: route.fulfill(body="<html></html>")
                              if route.request.url == SOURCE else route.abort())
                page = context.new_page()
                page.goto(SOURCE)
                scenario(page)
                print(f"{scenario.__name__}: OK", flush=True)
        browser.close()
