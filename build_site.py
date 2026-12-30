# OPA PERSONAL ART PASSPORT 2026-11-08
# -*- coding: utf-8 -*-
"""Сборка Old Picture Art и публикация в GitHub. --no-push оставляет изменения локально."""
import asyncio
import os
import sys
import subprocess
import logging
import logging.handlers
from pathlib import Path

from sitebuild.safety import write_generated
from sitebuild.topics import prepare_topics
from sitebuild.similarity import prepare_similar
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logging.handlers.RotatingFileHandler('parser.log', maxBytes=2_000_000,
        backupCount=2, encoding='utf-8'), logging.StreamHandler()])
logger = logging.getLogger(__name__)
from html import escape as h  # noqa: F401
from urllib.parse import quote  # noqa: F401
from site_common import (head_common, scroll_top_button, theme_button, site_footer,
    mark_svg, TELEGRAM_URL, TELEGRAM_NAME, SITE_DOMAIN, hires_url,
    COMMON_JS, SCROLL_TOP_JS, LUPA_JS, TOAST_JS, SHARE_JS, AUTH_JS, CLOUD_JS, BASE_URL,
    VISITS_FILE, has_visits, visit_places, place_parts, visit_organizers,
    METRIKA_ID, SITE_OWNER, PRIVACY_CONTACT, PRIVACY_CONTACT_TEXT, PRIVACY_DATE,
    work_year, AUTH_API_URL, YANDEX_CLIENT_ID, VK_CLIENT_ID,
    TRANSLIT, translit, latin_slug, museum_page, visit_kind_label, MAP_LAYERS_JS)
from sitebuild.config import *  # noqa: F401,F403
from sitebuild.text import *  # noqa: F401,F403
from sitebuild.slugs import *  # noqa: F401,F403
from sitebuild.links import *  # noqa: F401,F403
from sitebuild.html import *  # noqa: F401,F403
from sitebuild.images import *  # noqa: F401,F403
from sitebuild.places import *  # noqa: F401,F403
from sitebuild.visits import *  # noqa: F401,F403
from sitebuild.posts import *  # noqa: F401,F403
from sitebuild.artists import *  # noqa: F401,F403
from sitebuild.museums import *  # noqa: F401,F403
from sitebuild.static import *  # noqa: F401,F403
from sitebuild.telegram import *  # noqa: F401,F403
from sitebuild.refresh import *  # noqa: F401,F403
from sitebuild.artist_info import *  # noqa: F401,F403
from sitebuild.deps import *  # noqa: F401,F403
from sitebuild.indexnow import *  # noqa: F401,F403
from sitebuild.afisha import *  # noqa: F401,F403
from sitebuild.passport import *  # noqa: F401,F403


def auto_update_modules():
    logger.info("Проверка модулей...")
    if ensure_requirements() == "installed":
        sys.exit(subprocess.call([sys.executable] + sys.argv + ["--no-update"]))


async def _image_comments(client, message):
    """Изображения из комментариев к картине или посещению."""
    result = []
    replies = getattr(message, "replies", None)
    if not replies or not getattr(replies, "replies", 0):
        return result
    try:
        async for reply in client.iter_messages(CHANNEL_URL, reply_to=message.id):
            document = getattr(reply, "document", None)
            mime = getattr(document, "mime_type", "") or ""
            if mime.startswith("image/"):
                result.append(reply)
    except Exception as exc:
        logger.warning("Комментарии: %s", exc)
    return result


async def main():
    if Path.cwd().resolve() != Path(__file__).resolve().parent:
        raise RuntimeError("Запустите сборку из корня репозитория")
    rebuilding = "--rebuild" in sys.argv
    if rebuilding and "--refresh" in sys.argv:
        raise ValueError("--rebuild удаляет записи, выбранные для --refresh. Запускайте команды отдельно.")
    processed_ids = set() if rebuilding else set(load_json(PROCESSED_FILE, []))
    all_posts = [] if rebuilding else load_json(META_FILE, [])
    all_visits = [] if rebuilding else load_json(VISITS_FILE, [])
    # Без сохранённых ID сборка повторно скачает уже опубликованные альбомы.
    if any(p.get("id") and p["id"] not in processed_ids for p in all_posts + all_visits):
        raise RuntimeError(f"В {PROCESSED_FILE} нет части сохранённых постов. "
                           "Восстановите согласованные файлы данных из резервной копии или Git.")
    to_refresh = refresh_targets(all_posts + all_visits)
    if to_refresh is not None and not to_refresh:
        raise ValueError("--refresh: ни один пост не подошёл, сборка не начата")
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(IMAGES_DIR, exist_ok=True)
    write_generated(os.path.join(OUTPUT_DIR, ".nojekyll"), "")
    if not PIL_AVAILABLE: logger.warning("Pillow не установлен")
    logger.info("Подключение к Telegram...")
    api_id, api_hash, phone = require_credentials()
    client = await connect_with_proxy(api_id, api_hash, phone, load_telegram_proxies())
    try:
        if to_refresh:
            await refetch_texts(client, to_refresh)
        await backfill_links(client, all_posts + all_visits)
        full_scan = (rebuilding or not os.path.exists(VISITS_FILE)
                     or not all(v.get("extras_done") for v in all_visits)
                     or "--rescan" in sys.argv)
        accepted, new_visits, extras_for_known = await fetch_new_posts(
            client, processed_ids, full_scan, all_visits)
        if rebuilding:
            # Не удаляем локальную базу при ошибке подключения или пустом канале.
            if not accepted:
                raise RuntimeError("--rebuild: не найдены картины, сброс отменён")
            rebuild_reset()
        for i, (mm, group, parsed) in enumerate(accepted, 1):
            date = mm.date.strftime("%Y-%m-%d")
            provisional = {**parsed, "date": date}
            base = post_slug(provisional, prepare_slugs(all_posts + [provisional]))
            fn, n = f"{base}.html", 2
            ex = {p["filename"] for p in all_posts}
            while fn in ex or os.path.exists(os.path.join(OUTPUT_DIR, fn)):
                fn = f"{base}-{n}.html"
                n += 1
            logger.info(f"[{i}/{len(accepted)}] {parsed['artist'][:40]} — {parsed['title'][:50]}")
            im, hi, th = await download_images(
                client, group, await _image_comments(client, mm), fn[:-5])
            post = {"id":mm.id,"date":date,"filename":fn,"images":im,"hires":hi,"thumbs":th,
                    "links":message_links(group),**parsed}
            all_posts.append(post)
            processed_ids.update(m.id for m in group)

        async def add_photos(visit, groups, slug):
            for g in groups:
                im, hi, th = await download_images(client, g, [], slug,
                                                   start=len(visit.get("images") or []))
                visit["images"] = (visit.get("images") or []) + im
                visit["hires"] = (visit.get("hires") or []) + hi
                visit["thumbs"] = (visit.get("thumbs") or []) + th
                processed_ids.update(m.id for m in g)

        for i, (vm, group, parsed, extra) in enumerate(new_visits, 1):
            date = vm.date.strftime("%Y-%m-%d")
            base = f"visit-{date}-{slugify(visit_heading(parsed))}"
            fn, n = f"{base}.html", 2
            ex = {v["filename"] for v in all_visits}
            while fn in ex or os.path.exists(os.path.join(OUTPUT_DIR, fn)):
                fn = f"{base}-{n}.html"
                n += 1
            logger.info(f"[посещение {i}/{len(new_visits)}] {visit_heading(parsed)[:60]}"
                        + (f" (+{len(extra)} без подписи)" if extra else ""))
            im, hi, th = await download_images(client, group, await _image_comments(client, vm), fn[:-5])
            visit = {"id":vm.id,"date":date,"filename":fn,"images":im,"hires":hi,"thumbs":th,
                     "extras_done":True, "links":message_links(group), **parsed}
            processed_ids.update(m.id for m in group)
            await add_photos(visit, extra, fn[:-5])
            all_visits.append(visit)
        by_id = {v.get("id"): v for v in all_visits}
        for vid, groups in extras_for_known.items():
            visit = by_id.get(vid)
            if not visit: continue
            before = len(visit.get("images") or [])
            await add_photos(visit, groups, visit["filename"][:-5])
            added = len(visit.get("images") or []) - before
            if added:
                logger.info(f"[посещение] {visit_heading(visit)[:50]}: +{added} снимков без подписи")
        if full_scan:
            for v in all_visits: v["extras_done"] = True
    finally:
        await client.disconnect()
        logger.info("Отключено")
    if PIL_AVAILABLE:
        miss = [p for p in all_posts + all_visits if not p.get("thumbs") and p.get("images")]
        if miss:
            logger.info(f"Миниатюры для {len(miss)} постов...")
            for p in miss:
                sl = p["filename"][:-5]
                th = []
                for i, ir in enumerate(p["images"], 1):
                    t = make_thumbnail(os.path.join(OUTPUT_DIR, ir), sl, i)
                    if t: th.append(t)
                p["thumbs"] = th
        shrink_thumbs(all_posts + all_visits)
        build_views(all_posts + all_visits)
    sync_hires(all_posts + all_visits)
    refresh_visits(all_visits)
    refresh_posts(all_posts)
    fix_work_years(all_posts)
    prepare_slugs(all_posts)
    rename_pages(all_posts, all_visits)
    # refresh_posts сбрасывает превью при правке подписи. Пересоздаём его
    # в этом же запуске, когда уже известны новые поля и окончательный адрес.
    if PIL_AVAILABLE:
        build_cards(all_posts)
    prepare_topics(all_posts, OUTPUT_DIR, allow_install="--no-update" not in sys.argv)
    prepare_similar(all_posts, OUTPUT_DIR, allow_install="--no-update" not in sys.argv)
    from sitebuild.media_variants import prepare_variants
    prepare_variants(all_posts, all_visits)
    from sitebuild.discovery import prepare_discovery
    duplicates = prepare_discovery(all_posts, OUTPUT_DIR, allow_install="--no-update" not in sys.argv)
    prepare_museums(all_posts, all_visits)
    save_json(VISITS_FILE, all_visits)
    for post in all_posts:
        write_generated(os.path.join(OUTPUT_DIR, post["filename"]), render_post_page(post, all_posts))
    save_json(META_FILE, all_posts)
    save_json(PROCESSED_FILE, sorted(processed_ids))
    generate_visit_pages(all_visits, all_posts)
    generate_tag_pages(all_posts)
    generate_extra_pages(all_posts)
    generate_redirects(all_posts, all_visits)
    generate_robots()
    generate_cname()
    generate_key_file()
    generate_sitemap(all_posts, all_visits)
    generate_manifest()
    generate_rss(all_posts)
    generate_museums_page(all_posts)
    generate_museum_pages(all_posts, all_visits)
    generate_afisha(museum_names(all_posts, all_visits), all_posts=all_posts, visits=all_visits)
    generate_passport(all_posts, all_visits)
    subprocess.run([sys.executable, "generate_quiz.py"], check=True)
    logger.info("Квиз сгенерирован")
    subprocess.run([sys.executable, "generate_timeline.py"], check=True)
    logger.info("Хронология сгенерирована")
    from time import perf_counter
    started = perf_counter()
    homepage = render_index(all_posts)
    render_ms = (perf_counter() - started) * 1000
    write_generated(os.path.join(OUTPUT_DIR, "index.html"), homepage)
    write_generated(os.path.join(OUTPUT_DIR, "404.html"), render_404())
    write_generated(os.path.join(OUTPUT_DIR, "privacy.html"), render_privacy())
    write_generated(os.path.join(OUTPUT_DIR, "auth.html"), render_auth_page())
    save_image_sizes()
    try:
        from sitebuild.audit import audit_site
        audit_site(OUTPUT_DIR, all_posts + all_visits, duplicates, render_ms)
    except Exception as exc:
        logger.warning("Диагностика сайта не завершена: %s", exc)
    logger.info(f"Новых постов: {len(accepted)}. Всего: {len(all_posts)}")
    map_reminder(all_posts, all_visits)
    logger.info("Сайт собран локально.")


def indexnow_command():
    i = sys.argv.index("--indexnow")
    n = sys.argv[i + 1] if len(sys.argv) > i + 1 and sys.argv[i + 1].isdigit() else "1"
    notify_commits(int(n))


def build_and_publish():
    """Запуск из VS Code, update.bat или refresh.bat."""
    from preflight import check, publish

    if "--no-update" not in sys.argv:
        auto_update_modules()
    asyncio.run(main())
    if "--no-push" in sys.argv:
        if not check():
            raise SystemExit(1)
        logger.info("Проверка пройдена. Отправка отключена (--no-push).")
    else:
        publish()


if __name__ == "__main__":
    try:
        if "--indexnow" in sys.argv:
            indexnow_command()
        else:
            build_and_publish()
    except KeyboardInterrupt:
        logger.info("Прервано")
        sys.exit(130)
    except Exception:
        logger.exception("Критическая ошибка")
        sys.exit(1)
