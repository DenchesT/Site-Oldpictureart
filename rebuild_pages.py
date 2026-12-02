# OPA PERSONAL ART PASSPORT 2026-11-08
# -*- coding: utf-8 -*-
"""
Пересборка всех страниц сайта из posts_meta.json — без Telegram.

Зачем: build_site.py ходит в Telegram за новыми постами, поэтому починить
вёрстку и прогнать сайт заново раньше было нельзя без .env и телефона.
Этот скрипт берёт уже скачанные данные и перегенерирует HTML: страницы
картин, посещения, теги, главную, 404, sitemap, RSS, манифест, квиз,
таймлайн и карту.

Запуск:
    python rebuild_pages.py            # всё
    python rebuild_pages.py --no-map   # без карты (не ходить в Nominatim)
    python rebuild_pages.py --offline  # вообще без сети: карта по готовым
                                       # координатам, квиз — по готовым школам
"""

import os
import sys
import subprocess

os.environ.setdefault("OPA_OFFLINE_RENDER", "1")

import build_site as bs


def main():
    meta = bs.load_json(bs.META_FILE, [])
    if not meta:
        raise SystemExit(f"✕ {bs.META_FILE} пуст или не найден — пересобирать нечего")

    # Посещения живут отдельным файлом и могут не существовать вовсе:
    # раздел появляется только после того, как build_site.py найдёт
    # в канале посты #выставка или #галерея.
    visits = bs.load_json(bs.VISITS_FILE, [])
    if visits:
        # Текст поста лежит в базе целиком, поэтому правку разбора видно
        # сразу — без похода в Telegram и без перекачивания снимков.
        bs.refresh_visits(visits)
        bs.save_json(bs.VISITS_FILE, visits)

    # Текст поста тоже лежит в базе целиком, поэтому починку разбора —
    # и правку самого текста прямо в posts_meta.json — видно сразу, без
    # похода в Телеграм. Текст, поправленный уже в канале, притягивает
    # python build_site.py --refresh …
    if bs.refresh_posts(meta):
        bs.save_json(bs.META_FILE, meta)
        print("✓ Посты перечитаны по сохранённому тексту")

    # Адреса страниц. Считаются до всего остального: на имена файлов
    # опираются и ссылки между страницами, и карта сайта, и RSS.
    if bs.fix_work_years(meta):
        bs.save_json(bs.META_FILE, meta)
        print("✓ Годы создания пересчитаны по дате в названии")
    bs.prepare_slugs(meta)
    if bs.rename_pages(meta, visits):
        bs.save_json(bs.META_FILE, meta)
        if visits:
            bs.save_json(bs.VISITS_FILE, visits)
        print("✓ Адреса страниц переведены на латиницу")

    # У кого из музеев своя страница — до записи страниц: на неё ведут
    # «Собрание» у картины, карточки, опись и страницы походов.
    bs.prepare_museums(meta, visits)

    os.makedirs(bs.OUTPUT_DIR, exist_ok=True)
    os.makedirs(bs.IMAGES_DIR, exist_ok=True)
    with open(os.path.join(bs.OUTPUT_DIR, ".nojekyll"), "w"):
        pass

    print(f"Постов в базе: {len(meta)}" + (f", посещений: {len(visits)}" if visits else ""))

    # Копии для просмотра в лупе. Делаются один раз и переживают пересборки;
    # если Pillow нет, страницы соберутся и без них — лупа возьмёт оригинал.
    # Миниатюры крупнее нужного (прежние, под 1200px) — уменьшить.
    bs.shrink_thumbs(meta + visits)
    changed = bs.build_views(meta + visits)
    # Карточки для превью ссылок в мессенджерах
    changed += bs.build_cards(meta)
    if changed:
        bs.save_json(bs.META_FILE, meta)
        if visits:
            bs.save_json(bs.VISITS_FILE, visits)

    for post in meta:
        with open(os.path.join(bs.OUTPUT_DIR, post["filename"]), "w", encoding="utf-8", newline="\n") as f:
            f.write(bs.render_post_page(post, meta))
    print(f"✓ Страницы картин: {len(meta)}")

    if visits:
        bs.generate_visit_pages(visits, meta)
        print(f"✓ Посещения: {len(visits)} + visits.html")

    bs.generate_tag_pages(meta)
    # Годы жизни новых художников — из Wikidata; --offline / --no-geocode — без сети.
    bs.generate_extra_pages(meta, offline="--offline" in sys.argv or "--no-geocode" in sys.argv)
    # Страницы-перенаправления с прежних адресов. После них старая
    # ссылка из переписки или из выдачи не превращается в «не найдено».
    bs.generate_redirects(meta, visits)
    bs.generate_robots()
    bs.generate_cname()
    bs.generate_key_file()
    bs.generate_sitemap(meta, visits)
    bs.generate_manifest()
    bs.generate_rss(meta)

    with open(os.path.join(bs.OUTPUT_DIR, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(bs.render_index(meta))
    print("✓ index.html")
    bs.generate_passport(meta, visits)
    print("✓ passport.html")

    with open(os.path.join(bs.OUTPUT_DIR, "404.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(bs.render_404())
    print("✓ 404.html")

    with open(os.path.join(bs.OUTPUT_DIR, "privacy.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(bs.render_privacy())
    print("✓ privacy.html")

    with open(os.path.join(bs.OUTPUT_DIR, "auth.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(bs.render_auth_page())
    print("✓ auth.html")

    for script, flag in (("generate_quiz.py", None), ("generate_timeline.py", None), ("generate_map.py", "--no-map")):
        if flag and flag in sys.argv:
            print(f"– {script} пропущен")
            continue
        # Флаги пробрасываем дальше. --no-geocode собирает карту только по
        # готовым координатам и в сеть не ходит вообще; квиз с ним тоже не
        # спрашивает Wikidata о школах новых художников. --offline — то же
        # самое для обоих, одним словом.
        offline = "--offline" in sys.argv or "--no-geocode" in sys.argv
        if script == "generate_map.py":
            args = [a for a in ("--no-geocode", "--regeocode") if a in sys.argv]
            if offline and "--no-geocode" not in args:
                args.append("--no-geocode")
        elif script == "generate_quiz.py":
            args = ["--offline"] if offline else []
        else:
            args = []
        # Ошибка обязательного генератора должна остановить сборку и CI,
        # иначе можно опубликовать смесь новых и старых страниц.
        subprocess.run([sys.executable, script] + args, check=True)
        print(f"✓ {script}")

    # Страницы музеев — после карты: координаты берутся из её кэша.
    bs.generate_museum_pages(meta, visits)
    print("✓ Страницы музеев")

    # Афиша: крупные выставки в России и в мире (afisha.json).
    if bs.generate_afisha(bs.museum_names(meta, visits), all_posts=meta, visits=visits,
                          offline="--offline" in sys.argv or "--no-geocode" in sys.argv):
        print("✓ Афиша")

    from update_art_games import render_assets
    render_assets()
    bs.save_image_sizes()

    # Метки не на своём месте — последними, чтобы не потерялись в логе.
    bs.map_reminder(meta, visits)

    print("\nГотово. Откройте docs/index.html")


if __name__ == "__main__":
    main()
