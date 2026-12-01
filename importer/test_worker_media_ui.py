"""Synthetic DOM checks for the visible gallery and visit attachment selectors."""
import base64
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from worker import _mark_gallery_root, _mark_visit_target, _visit_section
from playwright.sync_api import sync_playwright

PIXEL = base64.b64encode(bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000b49444154789c636000020000050001a5f645400000000049454e44ae426082")).decode()


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=pw.chromium.executable_path)
        page = browser.new_page(viewport={"width": 1365, "height": 768})
        tiles = "".join(
            f'<div class="tile"><img src="data:image/png;base64,{PIXEL}"><span>1405/09/{(i % 28) + 1:02d}</span></div>'
            for i in range(28)
        )
        page.set_content(f'''<div style="display:flex;width:1000px;height:600px">
          <div style="width:700px;height:500px"><img style="width:600px;height:400px" src="data:image/png;base64,{PIXEL}"></div>
          <div class="gallery" style="width:240px;height:300px;overflow:auto;border:1px solid">
            <div class="heading"><button>عکس‌ها</button><span>28</span></div>
            <div>{tiles}</div>
          </div>
        </div>''')
        meta, images, root = _mark_gallery_root(page)
        assert meta["expected"] == 28, meta
        assert len(images) == 28, len(images)
        assert root.count() == 1
        assert images[0]["date"] == "1405/09/01", images[0]

        page.set_content(f'''<div class="visit-card" style="width:700px;height:350px">
          <h3>مدارک و فرم‌ها:</h3>
          <img style="width:220px;height:180px" src="data:image/png;base64,{PIXEL}">
          <p>کد نوبت: 50218124</p><p>1405/09/04</p>
        </div>''')
        found = _visit_section(page)
        assert found is not None
        visit_meta, visit_root = found
        assert visit_meta["code"] == "50218124", visit_meta
        assert visit_meta["date"] == "1405/09/04", visit_meta
        assert len(visit_meta["images"]) == 1, visit_meta

        page.set_content('''<div class="visit-card" style="width:600px;height:220px"><p>1405/09/04</p><p>11:00</p><p>دکتر الف</p></div><div class="visit-card" style="width:600px;height:220px"><p>1405/09/04</p><p>11:00</p><p>دکتر ب</p></div>''')
        target = _mark_visit_target(page, '', '1405/09/04', '11:00', 'دکتر الف')
        assert target is not None and 'دکتر الف' in target['text'], target
        assert _mark_visit_target(page, '', '1405/09/04', '11:00', '') is None
        browser.close()


if __name__ == "__main__":
    main()
    print("synthetic gallery and visit DOM tests: OK")
