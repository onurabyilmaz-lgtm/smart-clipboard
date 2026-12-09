import time
import tkinter as tk
from datetime import date, timedelta

from helpers import check, close_window, pump

import detector
import gui
import storage


def build_large_history(total, pin_every=10):
    """Create a synthetic high-volume history spanning all 7 types and multiple days."""
    base_day = date(2026, 12, 9)
    templates = [
        ("url", "https://example.com/page/{i}"),
        ("email", "kullanici{i}@ornek.edu.tr"),
        ("color", "#257de0"),
        ("iban", "TR33 0006 1005 1978 6457 8413 26"),
        ("phone", "+90 532 123 45 67"),
        ("code", "def func_{i}(x): return x + {i}"),
        ("text", "İstanbul IŞIK raporu kayıt #{i}"),
    ]
    records = []
    for i in range(total):
        item_type, tmpl = templates[i % len(templates)]
        day = base_day - timedelta(days=(i % 30))
        records.append({
            "text": tmpl.format(i=i),
            "type": item_type,
            "timestamp": f"{day.strftime('%Y-%m-%d')} 12:00:00",
            "pinned": (pin_every > 0 and i % pin_every == 0),
        })
    return records


def test_trim_history_stress():
    """trim_history scales linearly even on 50,000 records with thousands of pinned tail items."""
    # Case 1: 10,000 records, 100 pinned mixed -> trim to 1,000.
    history_10k = build_large_history(10_000, pin_every=100)
    t0 = time.perf_counter()
    storage.trim_history(history_10k, max_items=1000)
    dt_10k = time.perf_counter() - t0
    check(f"trim_history 10k -> 1k exact length (len={len(history_10k)}, {dt_10k*1000:.1f} ms)",
          len(history_10k) == 1000)
    check("trim_history 10k preserves all 100 pinned records",
          sum(1 for e in history_10k if e["pinned"]) == 100)
    check(f"trim_history 10k fast (< 200 ms, got {dt_10k*1000:.1f} ms)", dt_10k < 0.2)

    # Case 2: Worst-case tail of 5,000 pinned records at the end of 50,000 items.
    history_50k = [
        {"text": f"rec-{i}", "type": "text", "timestamp": "2026-12-09 10:00:00", "pinned": (i >= 45_000)}
        for i in range(50_000)
    ]
    t0 = time.perf_counter()
    storage.trim_history(history_50k, max_items=1000)
    dt_50k = time.perf_counter() - t0
    check(f"trim_history 50k worst-case keeps all 5k pinned ({dt_50k*1000:.1f} ms)",
          len(history_50k) == 5000 and all(e["pinned"] for e in history_50k))
    check(f"trim_history 50k O(n) fast (< 500 ms, got {dt_50k*1000:.1f} ms)", dt_50k < 0.5)

    # Case 3: Sequential 3,000 add_entry calls with max_items=500 and pinned items.
    rolling = []
    t0 = time.perf_counter()
    for i in range(3000):
        storage.add_entry(rolling, f"item-{i}", "text", max_items=500)
        if i in (0, 10, 20):
            storage.toggle_pin(rolling, 0)
    dt_roll = time.perf_counter() - t0
    pinned_texts = {e["text"] for e in rolling if e["pinned"]}
    check("rolling 3k add_entry caps at 500", len(rolling) == 500)
    check("rolling 3k add_entry preserves pinned early items", pinned_texts == {"item-0", "item-10", "item-20"})
    check(f"rolling 3k add_entry fast (< 1000 ms, got {dt_roll*1000:.1f} ms)", dt_roll < 1.0)


def test_filter_and_sort_stress():
    """Filtering and pinned-first sorting on 20,000 records is accurate and fast."""
    records = build_large_history(20_000, pin_every=10)

    # 1) Full pinned-first sort without filter
    t0 = time.perf_counter()
    all_idx = gui.filter_and_sort_indices(records, query="", selected_type=gui.ALL_TYPES)
    dt_all = time.perf_counter() - t0
    pinned_count = sum(1 for e in records if e["pinned"])
    check("20k unfiltered returns all 20,000 indexes", len(all_idx) == 20_000)
    check("20k unfiltered places all pinned first",
          all(records[i]["pinned"] for i in all_idx[:pinned_count])
          and not any(records[i]["pinned"] for i in all_idx[pinned_count:]))
    check("20k unfiltered preserves relative order within pinned & unpinned",
          all_idx[:pinned_count] == sorted(all_idx[:pinned_count])
          and all_idx[pinned_count:] == sorted(all_idx[pinned_count:]))
    check(f"20k unfiltered sort fast (< 200 ms, got {dt_all*1000:.1f} ms)", dt_all < 0.2)

    # 2) Turkish case-insensitive search across 20,000 records
    t0 = time.perf_counter()
    tr_idx = gui.filter_and_sort_indices(records, query="istanbul", selected_type=gui.ALL_TYPES)
    dt_tr = time.perf_counter() - t0
    expected_text_count = sum(1 for e in records if e["type"] == "text")
    check("20k Turkish query 'istanbul' finds exact text records", len(tr_idx) == expected_text_count)
    check(f"20k Turkish search fast (< 500 ms, got {dt_tr*1000:.1f} ms)", dt_tr < 0.5)

    # 3) Combined type + query filter
    t0 = time.perf_counter()
    combo_idx = gui.filter_and_sort_indices(records, query="ışık", selected_type="text")
    dt_combo = time.perf_counter() - t0
    check("20k combined type='text' + query='ışık' exact count", len(combo_idx) == expected_text_count)
    check("20k combined filter keeps pinned first",
          all(records[i]["pinned"] for i in combo_idx[:sum(1 for i in combo_idx if records[i]["pinned"])]))
    check(f"20k combined filter fast (< 300 ms, got {dt_combo*1000:.1f} ms)", dt_combo < 0.3)


def test_detector_redos_and_throughput():
    """Detector resists catastrophic backtracking on 100k-char strings and classifies rapidly."""
    adversarial = [
        ("100k word chars", "a" * 100_000, "text"),
        ("100k spaces", " " * 100_000, "text"),
        ("50k open parens", "a(" * 25_000, "text"),
        ("100k semicolons", ";" * 99_999 + "x", "text"),
    ]
    for label, text, expected in adversarial:
        t0 = time.perf_counter()
        got = detector.detect_type(text)
        dt = time.perf_counter() - t0
        check(f"detector ReDoS guard [{label}] -> {expected} ({dt*1000:.1f} ms)", got == expected and dt < 0.2)

    samples = [
        "https://www.python.org/docs",
        "ali.veli@ogrenci.edu.tr",
        "#257de0",
        "TR33 0006 1005 1978 6457 8413 26",
        "+90 532 123 45 67",
        "def topla(a, b): return a + b",
        "Merhaba dünya, sunum hazırlığı",
    ]
    t0 = time.perf_counter()
    for i in range(7000):
        detector.detect_type(samples[i % len(samples)])
    dt = time.perf_counter() - t0
    check(f"detector classifies 7,000 mixed items fast (< 500 ms, got {dt*1000:.1f} ms)", dt < 0.5)


def test_analytics_and_expiry_stress():
    """count_by_type, count_by_day, and remove_expired handle 20,000 records quickly."""
    records = build_large_history(20_000, pin_every=10)
    today = date(2026, 12, 9)

    t0 = time.perf_counter()
    type_counts = storage.count_by_type(records)
    day_counts = storage.count_by_day(records, days=7, today=today)
    kept = storage.remove_expired(records, max_age_days=7, today=today)
    dt = time.perf_counter() - t0

    check("20k count_by_type sums to 20,000", sum(type_counts.values()) == 20_000)
    check("20k count_by_day returns 7 days with positive counts",
          len(day_counts) == 7 and all(c > 0 for _, c in day_counts))
    check("20k remove_expired removes old unpinned and keeps pinned",
          len(kept) < 20_000 and sum(1 for e in kept if e["pinned"]) == 2000)
    check(f"20k analytics + expiry fast (< 500 ms, got {dt*1000:.1f} ms)", dt < 0.5)


def test_gui_1000_records_load():
    """GUI Treeview loads, sorts, and filters 1,000 records (max_items ceiling) smoothly."""
    saved_originals = {
        "load_history": gui.load_history,
        "save_history": gui.save_history,
        "load_settings": gui.load_settings,
        "save_settings": gui.save_settings,
        "paste": gui.pyperclip.paste,
    }
    records_1k = build_large_history(1000, pin_every=25)
    gui.load_history = lambda: list(records_1k)
    gui.save_history = lambda history: True
    gui.load_settings = lambda: dict(storage.DEFAULT_SETTINGS, max_items=1000)
    gui.save_settings = lambda settings: True
    gui.pyperclip.paste = lambda: ""

    root = tk.Tk()
    try:
        t0 = time.perf_counter()
        app = gui.ClipboardApp(root)
        pump(root, 0.05)
        dt_init = time.perf_counter() - t0

        children = app.tree.get_children()
        check(f"GUI loads 1,000 rows ({dt_init*1000:.1f} ms)", len(children) == 1000)
        check("GUI 1,000 rows: first 40 are pinned",
              all(app.history[int(cid)]["pinned"] for cid in children[:40])
              and not app.history[int(children[40])]["pinned"])

        t1 = time.perf_counter()
        app.type_var.set("code")
        app.search_var.set("func_5")
        pump(root, 0.05)
        dt_filter = time.perf_counter() - t1

        filtered = app.tree.get_children()
        check("GUI 1,000 rows filter finds matching code rows",
              len(filtered) > 0 and all(app.history[int(cid)]["type"] == "code" for cid in filtered))
        check(f"GUI 1,000 rows load+filter responsive (< 2000 ms, got {(dt_init+dt_filter)*1000:.1f} ms)",
              (dt_init + dt_filter) < 2.0)
    finally:
        close_window(root)
        gui.load_history = saved_originals["load_history"]
        gui.save_history = saved_originals["save_history"]
        gui.load_settings = saved_originals["load_settings"]
        gui.save_settings = saved_originals["save_settings"]
        gui.pyperclip.paste = saved_originals["paste"]


def run():
    """Run all stress and load QA tests."""
    test_trim_history_stress()
    test_filter_and_sort_stress()
    test_detector_redos_and_throughput()
    test_analytics_and_expiry_stress()
    test_gui_1000_records_load()

