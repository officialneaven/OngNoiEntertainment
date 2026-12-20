"""Opt-in Chromium smoke test with live Google reads and isolated reading history."""
import tempfile
import re
import threading
from pathlib import Path
import time

import uvicorn
from playwright.sync_api import expect, sync_playwright
import main


def smoke(base):
    with sync_playwright() as p:
        browser = p.chromium.launch(args=['--mute-audio'])
        errors = []
        page = browser.new_page(viewport=dict(width=1280, height=800))
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.set_default_timeout(45000)
        page.goto(base, wait_until='domcontentloaded')
        visible = [p for p in main.catalog.playlists() if not p.get('hidden')]
        expect(page.locator('#playlists button')).to_have_count(len(visible))
        page.click('.poster')
        expect(page.locator('#stage iframe')).to_have_count(1)
        page.click('#next')
        expect(page.locator('#series')).to_contain_text('2 /')
        page.click('#settings-open')
        page.click('#drive')
        page.locator('#drive-list button').first.click()
        for _ in range(45):
            page.wait_for_timeout(1000)
            if page.evaluate("document.querySelector('video')?.currentTime > 0.1"):
                print('Drive playing', flush=True)
                break
        else:
            raise AssertionError('Drive playback did not start')
        page.click('#close')
        expect(page.locator('#watching .resume-card').first).to_be_visible()
        row = page.locator('#watching').bounding_box()
        column = page.locator('#video-sidebar .sidebar').bounding_box()
        player = page.locator('#video-main').bounding_box()
        assert column['y'] >= row['y'] + row['height'] and column['x'] == row['x']
        assert player['x'] > row['x'] + row['width'] and player['y'] == row['y']
        page.click('#book-tab')
        page.locator('.entry').filter(has_text='EPUB').first.locator('.open').click()
        page.wait_for_selector('#number')
        page.fill('#number', '120')
        page.press('#number', 'Enter')
        page.wait_for_selector('[data-page="119"] article')
        page.click('#increase')
        distance = """el => el.getBoundingClientRect().top + parseFloat(getComputedStyle(el).paddingTop)
                       - el.querySelector('[data-page="119"]').getBoundingClientRect().top"""
        page.eval_on_selector('#paper', 'el=>el.scrollTop += 190 - (' + distance + ')(el)')
        page.click('#save')
        expect(page.locator('#saved')).to_contain_text('Đã đánh dấu')
        page.click('#back')
        page.locator('#reading .resume-card').first.click()
        page.wait_for_selector('#paper article')
        expect(page.locator('#number')).to_have_value('120')
        assert abs(page.eval_on_selector('#paper',distance)-190)<3
        print('EPUB resume OK', flush=True)
        page.wait_for_selector('#chapters button')
        chapters = page.locator('#chapters button')
        target = chapters.filter(has_text=re.compile(r'^Truyện 2Trang')).first
        previous = chapters.filter(has_text=re.compile(r'^Truyện 1Trang')).first
        target.click()
        new_page = int(target.locator('small').inner_text().split()[-1])
        expect(page.locator('#number')).to_have_value(str(new_page))
        page.wait_for_selector(f'[data-page="{new_page - 2}"]')
        page.locator('#paper').hover()
        page.mouse.wheel(0, -180)
        expect(previous).to_have_attribute('aria-current', 'true')
        page.click('#save')
        expect(page.locator('#saved')).to_contain_text('Đã đánh dấu')
        page.click('#back')
        page.locator('#reading .resume-card').first.click()
        page.wait_for_selector(f'[data-page="{new_page - 1}"]')
        expect(previous).to_have_attribute('aria-current', 'true')
        page.locator('#paper').hover()
        page.mouse.wheel(0, 950)
        expect(target).to_have_attribute('aria-current', 'true')
        print('Scroll across stories OK', new_page - 1, new_page, flush=True)
        for w,h in [(320,568),(390,844),(640,360),(820,768),(980,680),(1024,768),(1280,800)]:
            page.set_viewport_size(dict(width=w,height=h))
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), w
        start = int(page.locator('#number').input_value())
        page.click('#next-page')
        expect(page.locator('#number')).to_have_value(str(start + 1))
        assert not errors, errors
        browser.close()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        main.DATA = Path(folder)
        server = uvicorn.Server(uvicorn.Config(main.app, host='127.0.0.1', port=8010, log_level='warning'))
        worker = threading.Thread(target=server.run, daemon=True)
        worker.start()
        try:
            for _ in range(50):
                if server.started:
                    break
                time.sleep(.1)
            assert server.started
            smoke('http://127.0.0.1:8010')
            print('Smoke OK')
        finally:
            server.should_exit = True
            worker.join(3)

