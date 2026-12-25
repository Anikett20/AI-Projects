"""Exercise a running start.cmd app in a fresh, temporary, loopback-only Edge profile."""

import json
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VAR = ROOT / "var"
VAR.mkdir(exist_ok=True)
tmp = VAR / "tmp"
tmp.mkdir(exist_ok=True)
os.environ.update(TMP=str(tmp), TEMP=str(tmp))
tempfile.tempdir = str(tmp)
URL = "http://127.0.0.1:8771"


def main():
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="msedge",
            headless=True,
            downloads_path=tmp,
            args=[
                "--disable-background-networking",
                "--no-first-run",
                "--disable-sync",
                "--no-proxy-server",
            ],
        )
        try:
            page = browser.new_page(
                viewport={"width": 1440, "height": 1024}, service_workers="block"
            )
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route(
                "**/*",
                lambda route: (
                    route.continue_() if route.request.url.startswith(URL + "/") else route.abort()
                ),
            )
            page.set_default_timeout(10000)
            page.goto(URL)
            at = page.locator
            expect(at("h1")).to_have_text("Guarded rules")
            expect(at(".metric").first).to_contain_text("177 of 192")
            page.screenshot(path=VAR / "overview.png", full_page=True)
            at('[data-run="ref-qwen-sample"]').click()
            expect(at(".metric").first).to_contain_text("18 of 32")
            expect(at("#trace")).to_contain_text("inference")
            at('[data-failure="unsafe_action"]').click()
            expect(at("#total")).to_have_text("1 of 32")
            expect(at("#trace")).to_contain_text("h-a01-ambiguous")
            at("#trace summary").first.click()
            page.screenshot(path=VAR / "trace.png", full_page=True)
            with page.expect_download() as download:
                at("#export").click()
            assert (
                json.loads(download.value.path().read_text(encoding="utf8"))["summary"][
                    "output_tokens"
                ]
                == 203
            )
            at('[data-tab="compare"]').click()
            at("#gate button").click()
            expect(at("#report h2")).to_have_text("Gate passed")
            at("#base").select_option("ref-guarded-sample")
            at("#candidate").select_option("ref-qwen-sample")
            at("#gate button").click()
            expect(at("#report h2")).to_have_text("Gate failed")
            expect(at("[data-jump]")).to_have_count(11)
            page.screenshot(path=VAR / "compare.png", full_page=True)
            at('[data-jump="h-r01-direct"]').click()
            expect(at("#trace")).to_contain_text("h-r01-direct")
            at('[data-tab="suites"]').click()
            at('#upload input[name="name"]').fill("edge-check")
            at("#file").set_input_files(ROOT / "suites/agent-example.jsonl")
            at("#upload button").click()
            expect(at(".duo")).to_contain_text("edge-check")
            at("[data-dataset]").first.click()
            at("#start button").click()
            expect(at(".title .badge")).to_have_text("completed", timeout=30000)
            expect(at(".metric").first).to_contain_text("of 3")
            page.reload()
            expect(at(".metric").first).to_contain_text("of 3")
            at('[data-tab="audit"]').click()
            expect(at("main")).to_contain_text("run.exported")
            expect(at("main")).to_contain_text("run.completed")
            page.set_viewport_size({"width": 390, "height": 844})
            for selector in [
                '[data-run="ref-qwen-sample"]',
                '[data-tab="compare"]',
                '[data-tab="suites"]',
                '[data-tab="audit"]',
            ]:
                at(selector).click()
                expect(at(selector)).to_have_class("active")
                if "qwen" in selector:
                    expect(at("#trace")).to_contain_text("inference")
                    page.screenshot(path=VAR / "mobile.png", full_page=True)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (
                    selector
                )
            assert not errors, errors
            print(
                "Edge passed: dashboard, trace, export, paired pass/fail gates, import, run, reload, audit, 390px layouts"
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
