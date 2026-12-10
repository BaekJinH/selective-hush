"""Exercise the local blind-review page and export/seal path using synthetic audio."""
import argparse
from copy import deepcopy
from contextlib import contextmanager
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import wave

from playwright.sync_api import sync_playwright

spec = spec_from_file_location("listen", Path(__file__).with_name("r5-listen.py"))
listen = module_from_spec(spec)
spec.loader.exec_module(listen)


@contextmanager
def rejects(message):
    try:
        yield
    except ValueError as error:
        assert message in str(error), str(error)
    else:
        raise AssertionError("Expected a rejection for " + message)


def download(page, path):
    with page.expect_download() as event:
        page.click("#download")
    event.value.save_as(path)


def play_clip(page):
    page.evaluate("document.querySelector('#player').play()")
    page.wait_for_function("document.querySelector('#player').ended")


def main(browser):
    with TemporaryDirectory(dir="work",prefix="blind-ui-test-") as d:
        root = Path(d).resolve()
        scene, pack, key = root / "scene", root / "pack", root / "key.json"
        (scene / "audio").mkdir(parents=True)
        queue = []
        for n in range(2):
            name = f"audio/synthetic-{n}.wav"
            wav = scene / name
            with wave.open(str(wav), "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", ""))
                w.writeframes(b"\0\0" * (16000 + n * 1600))
            queue.append(dict(file=name, durationMs=1000 + n * 100,
                              sha256=hashlib.sha256(wav.read_bytes()).hexdigest()))
        queue_path = scene / "review-queue.json"
        listen.write_new(queue_path, queue)
        listen.write_new(scene / "review-method.json", {"status":"pending"})
        listen.build("test", scene, pack, key)
        with sync_playwright() as pw:
            app = pw.chromium.launch(executable_path=browser, headless=True,
                                     args=["--autoplay-policy=no-user-gesture-required"])
            page = app.new_page(accept_downloads=True)
            page.goto((pack / "index.html").as_uri())
            page.locator("#done").click()
            assert "전체" in page.locator("#status").inner_text()
            play_clip(page)
            page.select_option("#sound", "uncertain")
            page.fill("#start","0.2")
            page.fill("#end","0.4")
            page.click("#add")
            page.click("#done")
            assert "완료했습니다" in page.locator("#status").inner_text()
            page.reload()
            assert "100.0% · 완료" in page.locator("#coverage").inner_text()
            first = root / "export-one.json"
            download(page, first)
            second_page = app.new_page(accept_downloads=True)
            second_page.goto((pack / "index.html").as_uri())
            second_page.select_option("#clip", index=1)
            play_clip(second_page)
            second_page.click("#clear")
            assert "완료했습니다" in second_page.locator("#status").inner_text()
            second = root / "export-two.json"
            download(second_page, second)
            app.close()
        # This stamp lives only in the temporary synthetic test directory.
        assignment = listen.read(key)
        result = listen.read(first)
        token = next(token for token, row in result["data"].items() if row["reviewed"])
        with rejects("partial"):
            listen.seal(scene, [first], assignment)
        conflicting = deepcopy(result)
        conflicting["data"][token]["intervals"] = []
        conflict = root / "conflict.json"
        listen.write_new(conflict, conflicting)
        with rejects("Conflicting blind reviews"):
            listen.seal(scene, [first, second, conflict], assignment)
        incomplete = deepcopy(result)
        incomplete["data"][token]["played"] = [[0, 0.3], [0, 0.3]]
        short = root / "short.json"
        listen.write_new(short, incomplete)
        for paths in ([short, first, second], [first, second, short]):
            with rejects("Incomplete coverage"):
                listen.seal(scene, paths, assignment)
        original_queue = queue_path.read_bytes()
        queue_path.write_text(json.dumps(queue[:1]))
        with rejects("queue changed"):
            listen.seal(scene, [first, second], assignment)
        queue_path.write_bytes(original_queue)
        assert not (scene / "labels.json").exists()
        listen.seal(scene, [first, second], assignment)
        labels = listen.read(scene / "labels.json")
        assert len(labels) == 2 and all(row["reviewed"] and not row["events"] for row in labels)
        assert sorted([r["uncertain"] for r in labels], key=len) == [[], [{"onsetMs":200,"offsetMs":400}]]
        assert listen.read(scene / "review-method.json")["labelsSha256"] == hashlib.sha256((scene/"labels.json").read_bytes()).hexdigest()
        with rejects("already locked"):
            listen.seal(scene, [first, second], assignment)
        print("PASS: real Chromium playback, saved progress, blind partial exports, merge, conflict and incomplete-coverage rejection, stale queue rejection, one-time seal")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser",required=True)
    main(parser.parse_args().browser)
