import json
import re
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from config import (
    SITE_URL,
    HEADLESS,
    DEFAULT_TIMEOUT_MS,
    BROWSER_CHANNEL,
    DEBUG_WAIT_MS,
    KEEP_BROWSER_OPEN,
)


def load_input_data(file_path: str) -> dict:
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"Файл входных данных не найден: {file_path}")

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def build_stealth_script() -> str:
    return """
(() => {
  const overrideGetter = (obj, prop, value) => {
    try {
      Object.defineProperty(obj, prop, {
        get: () => value,
        configurable: true
      });
    } catch (e) {}
  };

  overrideGetter(Navigator.prototype, 'webdriver', undefined);
  overrideGetter(Navigator.prototype, 'platform', 'Win32');
  overrideGetter(Navigator.prototype, 'vendor', 'Google Inc.');
  overrideGetter(Navigator.prototype, 'language', 'ru-RU');
  overrideGetter(Navigator.prototype, 'languages', ['ru-RU', 'ru', 'en-US', 'en']);
  overrideGetter(Navigator.prototype, 'hardwareConcurrency', 8);
  overrideGetter(Navigator.prototype, 'deviceMemory', 8);
  overrideGetter(Navigator.prototype, 'plugins', [1, 2, 3, 4, 5]);

  window.chrome = window.chrome || {
    runtime: {},
    app: {},
    csi: () => {},
    loadTimes: () => {}
  };

  const originalQuery = window.navigator.permissions && window.navigator.permissions.query;
  if (originalQuery) {
    window.navigator.permissions.query = (parameters) => (
      parameters && parameters.name === 'notifications'
        ? Promise.resolve({ state: Notification.permission })
        : originalQuery(parameters)
    );
  }

  const getParameter = WebGLRenderingContext.prototype.getParameter;
  WebGLRenderingContext.prototype.getParameter = function(parameter) {
    if (parameter === 37445) return 'Intel Inc.';
    if (parameter === 37446) return 'Intel Iris OpenGL Engine';
    return getParameter.call(this, parameter);
  };

  document.hasFocus = function() {
    return true;
  };

  Object.defineProperty(document, 'visibilityState', {
    get: () => 'visible'
  });

  Object.defineProperty(document, 'hidden', {
    get: () => false
  });

  const originalUserAgent = navigator.userAgent;
  if (originalUserAgent.includes('HeadlessChrome')) {
    overrideGetter(
      Navigator.prototype,
      'userAgent',
      originalUserAgent.replace('HeadlessChrome', 'Chrome')
    );
  }
})();
"""


def save_debug_artifacts(page, prefix: str = "debug") -> dict:
    artifacts_dir = Path("artifacts")
    artifacts_dir.mkdir(exist_ok=True)

    timestamp = int(time.time())
    screenshot_path = artifacts_dir / f"{prefix}_{timestamp}.png"
    html_path = artifacts_dir / f"{prefix}_{timestamp}.html"

    saved_screenshot = None
    saved_html = None

    try:
        page.screenshot(path=str(screenshot_path), full_page=True)
        saved_screenshot = str(screenshot_path)
    except Exception:
        pass

    try:
        html_path.write_text(page.content(), encoding="utf-8")
        saved_html = str(html_path)
    except Exception:
        pass

    return {
        "screenshot": saved_screenshot,
        "html": saved_html,
    }


def get_body_preview(page, limit: int = 4000) -> str:
    try:
        text = page.locator("body").inner_text(timeout=3000)
        text = " ".join(text.split())
        return text[:limit]
    except Exception:
        return ""


def normalize_text(text: str) -> str:
    return " ".join(text.lower().replace("ё", "е").split())


def find_first_visible(locator, timeout: int = 1200):
    try:
        count = locator.count()
    except Exception:
        return None

    for i in range(count):
        item = locator.nth(i)
        try:
            if item.is_visible(timeout=timeout):
                return item
        except Exception:
            continue

    return None


def launch_browser(p):
    launch_kwargs = {
        "headless": HEADLESS,
        "slow_mo": DEBUG_WAIT_MS,
        "args": [
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--no-first-run",
            "--no-default-browser-check",
            "--start-maximized",
        ],
    }

    if BROWSER_CHANNEL:
        launch_kwargs["channel"] = BROWSER_CHANNEL

    return p.chromium.launch(**launch_kwargs)


def create_context(browser):
    context = browser.new_context(
        locale="ru-RU",
        timezone_id="Europe/Moscow",
        viewport={"width": 1366, "height": 900},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        ),
        extra_http_headers={
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7"
        },
    )
    context.add_init_script(build_stealth_script())
    return context


def click_start_button(page, debug_log: list[str]) -> None:
    candidates = [
        page.get_by_role("button", name="Начать задание"),
        page.get_by_role("button", name="Начать"),
        page.get_by_text("Начать задание", exact=True),
        page.get_by_text("Начать", exact=True),
        page.locator("button").filter(has_text="Начать задание"),
        page.locator("button").filter(has_text="Начать"),
        page.locator("[role='button']").filter(has_text="Начать задание"),
        page.locator("[role='button']").filter(has_text="Начать"),
        page.locator("text=Начать задание"),
        page.locator("text=Начать"),
    ]

    for idx, locator in enumerate(candidates, start=1):
        try:
            target = locator.first
            if target.is_visible(timeout=2500):
                debug_log.append(f"Кнопка старта найдена, вариант #{idx}")
                target.scroll_into_view_if_needed(timeout=3000)
                page.wait_for_timeout(500)
                target.click(timeout=5000)
                return
        except Exception:
            continue

    raise RuntimeError("Не удалось найти стартовую кнопку")


def has_real_stage1_content(page) -> bool:
    text = get_body_preview(page, limit=6000)

    real_markers = [
        "БЛОК 1",
        "Блок 1",
        "Первый этап",
        "Ответьте на несколько коротких вопросов",
        "Выберите вариант",
    ]

    for marker in real_markers:
        if marker in text:
            return True

    try:
        if page.locator("input, textarea, select, [role='combobox']").count() > 0:
            return True
    except Exception:
        pass

    return False


def wait_for_real_stage_1(page, debug_log: list[str]) -> None:
    blocked_markers = [
        "Браузерная среда не прошла проверку совместимости",
    ]

    loading_markers = [
        "ПОДГОТОВКА ЭТАПА",
        "Этап 1 подготавливается",
        "Ждем, пока откроется следующий шаг",
    ]

    end_time = time.time() + 40

    while time.time() < end_time:
        text = get_body_preview(page, limit=6000)

        for blocked in blocked_markers:
            if blocked in text:
                raise RuntimeError("Сайт отклонил браузер по проверке совместимости")

        if has_real_stage1_content(page):
            debug_log.append("Открыт реальный этап 1 с полями")
            return

        if any(marker in text for marker in loading_markers):
            debug_log.append("Пока видим экран подготовки этапа 1, продолжаем ждать")

        time.sleep(0.7)

    raise RuntimeError("Реальный этап 1 с полями не открылся")


def locate_question_block(page, question_pattern: str):
    question = page.get_by_text(re.compile(question_pattern, re.IGNORECASE)).first
    try:
        if question.is_visible(timeout=2500):
            block = question.locator(
                "xpath=ancestor::div[(.//input or .//textarea or .//select or .//*[@role='combobox'] or .//button)][1]"
            ).first
            return block
    except Exception:
        return None
    return None


def fill_text_in_block(block, value: str, label: str, debug_log: list[str]) -> None:
    candidates = [
        block.locator("input:not([type='hidden']):not([type='file'])"),
        block.locator("textarea"),
    ]

    for locator in candidates:
        field = find_first_visible(locator)
        if field is None:
            continue

        try:
            field.scroll_into_view_if_needed(timeout=3000)
            field.click(timeout=3000)
            field.fill(value, timeout=5000)
            debug_log.append(f"{label}: введено '{value}'")
            return
        except Exception:
            continue

    raise RuntimeError(f"Не удалось заполнить поле: {label}")


def choose_school_option(page, block, value: str, debug_log: list[str]) -> None:
    native_select = find_first_visible(block.locator("select"))
    if native_select is not None:
        try:
            native_select.select_option(label=value, timeout=5000)
            debug_log.append(f"Школа: выбрано '{value}' через native select")
            return
        except Exception:
            pass

    trigger_candidates = [
        block.locator("[role='combobox']"),
        block.locator("[aria-haspopup='listbox']"),
        block.locator("button"),
        block.locator("div[tabindex]"),
        block.locator("div").filter(has_text="Выберите вариант"),
    ]

    trigger = None
    for locator in trigger_candidates:
        trigger = find_first_visible(locator, timeout=1500)
        if trigger is not None:
            break

    if trigger is None:
        raise RuntimeError("Не удалось найти выпадающий список в блоке школы")

    trigger.scroll_into_view_if_needed(timeout=3000)
    page.wait_for_timeout(300)
    trigger.click(timeout=5000)
    page.wait_for_timeout(700)

    option_candidates = [
        page.get_by_role("option", name=re.compile(f"^{re.escape(value)}$", re.IGNORECASE)),
        page.locator("[role='option']").filter(has_text=re.compile(f"^{re.escape(value)}$", re.IGNORECASE)),
        page.get_by_text(value, exact=True),
        page.locator("li").filter(has_text=re.compile(f"^{re.escape(value)}$", re.IGNORECASE)),
        page.locator("div").filter(has_text=re.compile(f"^{re.escape(value)}$", re.IGNORECASE)),
    ]

    for locator in option_candidates:
        option = find_first_visible(locator, timeout=1500)
        if option is None:
            continue

        try:
            option.scroll_into_view_if_needed(timeout=3000)
            option.click(timeout=5000)
            page.wait_for_timeout(700)

            block_text = normalize_text(block.inner_text(timeout=2000))
            if normalize_text(value) in block_text:
                debug_log.append(f"Школа: выбрано '{value}'")
                return
        except Exception:
            continue

    raise RuntimeError(f"Не удалось выбрать вариант '{value}' в блоке школы")


def fill_stage_1(page, debug_log: list[str]) -> None:
    school_block = locate_question_block(page, r"Как называется школа, в которой учились Гарри, Рон и Гермиона")
    owl_block = locate_question_block(page, r"Как звали сову Гарри Поттера")
    faculty_block = locate_question_block(page, r"На какой факультет распределили Гарри Поттера")

    if school_block is None:
        raise RuntimeError("Не найден блок с вопросом про школу")
    if owl_block is None:
        raise RuntimeError("Не найден блок с вопросом про сову")
    if faculty_block is None:
        raise RuntimeError("Не найден блок с вопросом про факультет")

    choose_school_option(page, school_block, "Хогвартс", debug_log)
    fill_text_in_block(owl_block, "Букля", "Сова", debug_log)
    fill_text_in_block(faculty_block, "Гриффиндор", "Факультет", debug_log)

    debug_log.append("Этап 1 заполнен полностью")


def click_stage1_next(page, debug_log: list[str]) -> None:
    candidate_texts = [
        "далее",
        "дальше",
        "продолжить",
        "следующий этап",
        "перейти дальше",
    ]

    for _ in range(8):
        buttons = page.locator("button, [role='button']")
        try:
            count = buttons.count()
        except Exception:
            count = 0

        for i in range(count):
            btn = buttons.nth(i)
            try:
                if not btn.is_visible(timeout=500):
                    continue

                text = normalize_text(btn.inner_text(timeout=1000))
                if any(candidate in text for candidate in candidate_texts):
                    btn.scroll_into_view_if_needed(timeout=3000)
                    page.wait_for_timeout(300)
                    btn.click(timeout=5000)
                    debug_log.append(f"Нажата кнопка перехода после этапа 1: {text}")
                    return
            except Exception:
                continue

        page.mouse.wheel(0, 1200)
        page.wait_for_timeout(500)

    raise RuntimeError("Не удалось найти кнопку перехода после этапа 1")


def wait_for_stage_2(page, debug_log: list[str]) -> None:
    blocked_markers = [
        "Браузерная среда не прошла проверку совместимости",
    ]

    loading_markers = [
        "ПОДГОТОВКА ЭТАПА",
        "Этап 2 подготавливается",
        "Ждем, пока откроется следующий шаг",
    ]

    stage2_markers = [
        "ЭТАП 2",
        "Этап 2",
        "Второй этап",
        "Загрузка файла",
        "Загрузите файл",
        "Прикрепите файл",
    ]

    end_time = time.time() + 45

    while time.time() < end_time:
        text = get_body_preview(page, limit=6000)

        for blocked in blocked_markers:
            if blocked in text:
                raise RuntimeError("Сайт отклонил браузер по проверке совместимости")

        for marker in stage2_markers:
            if marker in text:
                debug_log.append(f"Открыт этап 2, найден маркер: {marker}")
                return

        try:
            if page.locator("input[type='file']").count() > 0:
                debug_log.append("Открыт этап 2, найден input[type='file']")
                return
        except Exception:
            pass

        if any(marker in text for marker in loading_markers):
            debug_log.append("Пока видим подготовку этапа 2, продолжаем ждать")

        time.sleep(0.7)

    raise RuntimeError("Этап 2 не открылся после заполнения этапа 1")


def upload_file_on_stage_2(page, file_path: str, debug_log: list[str]) -> None:
    upload_path = Path(file_path).expanduser().resolve()

    if not upload_path.exists():
        raise FileNotFoundError(f"Файл для загрузки не найден: {upload_path}")

    filename = upload_path.name
    end_time = time.time() + 20
    last_error = None

    while time.time() < end_time:
        try:
            file_inputs = page.locator("input[type='file']")
            count = file_inputs.count()
        except Exception as e:
            last_error = e
            count = 0

        if count == 0:
            page.wait_for_timeout(700)
            continue

        debug_log.append(f"Этап 2: найдено input[type='file'] = {count}")

        for i in range(count):
            field = file_inputs.nth(i)
            try:
                field.set_input_files(str(upload_path))
                page.wait_for_timeout(1200)

                input_value = ""
                try:
                    input_value = field.input_value(timeout=1000) or ""
                except Exception:
                    pass

                debug_log.append(
                    f"Этап 2: попытка загрузки файла в input #{i + 1}, input_value='{input_value}'"
                )

                if filename.lower() in input_value.lower():
                    debug_log.append(f"Файл успешно загружен: {filename}")
                    return

            except Exception as e:
                last_error = e
                continue

        page.wait_for_timeout(700)

    save_debug_artifacts(page, prefix="stage2_upload_error")

    if last_error:
        raise RuntimeError(f"Не удалось загрузить файл на этапе 2: {last_error}")

    raise RuntimeError("Не удалось загрузить файл на этапе 2")


def fill_visible_stage_2_fields(page, debug_log: list[str], fallback_answer: str) -> None:
    filled_any = False

    fields = page.locator("input:not([type='hidden']):not([type='file']), textarea")
    try:
        count = fields.count()
    except Exception:
        count = 0

    for i in range(count):
        field = fields.nth(i)
        try:
            if not field.is_visible(timeout=500):
                continue

            value = field.input_value(timeout=1000)
            if value and value.strip():
                continue

            field.scroll_into_view_if_needed(timeout=3000)
            field.click(timeout=3000)
            field.fill(fallback_answer, timeout=5000)
            filled_any = True
            debug_log.append(f"Этап 2: заполнено текстовое поле значением '{fallback_answer}'")
        except Exception:
            continue

    selects = page.locator("select")
    try:
        select_count = selects.count()
    except Exception:
        select_count = 0

    for i in range(select_count):
        select_el = selects.nth(i)
        try:
            if not select_el.is_visible(timeout=500):
                continue
            select_el.select_option(index=1, timeout=5000)
            filled_any = True
            debug_log.append("Этап 2: выбран первый доступный вариант в native select")
        except Exception:
            continue

    custom_dropdowns = page.locator("[role='combobox'], [aria-haspopup='listbox']")
    try:
        dd_count = custom_dropdowns.count()
    except Exception:
        dd_count = 0

    for i in range(dd_count):
        dd = custom_dropdowns.nth(i)
        try:
            if not dd.is_visible(timeout=500):
                continue

            current_text = normalize_text(dd.inner_text(timeout=1000))
            if current_text and "выберите" not in current_text:
                continue

            dd.scroll_into_view_if_needed(timeout=3000)
            dd.click(timeout=5000)
            page.wait_for_timeout(600)

            options = page.locator("[role='option'], li, [data-value]")
            option = find_first_visible(options, timeout=800)
            if option is not None:
                option.click(timeout=5000)
                page.wait_for_timeout(500)
                filled_any = True
                debug_log.append("Этап 2: выбран первый доступный вариант в custom dropdown")
        except Exception:
            continue

    if not filled_any:
        debug_log.append("Этап 2: дополнительных полей для заполнения не найдено")


def click_final_button(page, debug_log: list[str]) -> None:
    candidate_texts = [
        "завершить",
        "отправить",
        "получить результат",
        "сохранить",
        "завершить заполнение",
        "завершить прохождение",
        "показать результат",
        "готово",
        "зафиксировать идентификатор",
        "зафиксировать",
    ]

    for _ in range(12):
        candidates = [
            page.locator("button"),
            page.locator("[role='button']"),
            page.locator("input[type='submit']"),
            page.locator("input[type='button']"),
            page.get_by_text(re.compile("зафиксировать идентификатор", re.IGNORECASE)),
            page.get_by_text(re.compile("получить результат", re.IGNORECASE)),
            page.get_by_text(re.compile("завершить", re.IGNORECASE)),
        ]

        for locator in candidates:
            try:
                count = locator.count()
            except Exception:
                count = 0

            for i in range(count):
                btn = locator.nth(i)
                try:
                    if not btn.is_visible(timeout=700):
                        continue

                    text = ""
                    try:
                        text = normalize_text(btn.inner_text(timeout=1000))
                    except Exception:
                        try:
                            text = normalize_text(btn.text_content(timeout=1000) or "")
                        except Exception:
                            text = ""

                    if not text:
                        try:
                            value_attr = btn.get_attribute("value")
                            text = normalize_text(value_attr or "")
                        except Exception:
                            text = ""

                    if any(candidate in text for candidate in candidate_texts):
                        try:
                            disabled = btn.get_attribute("disabled")
                            aria_disabled = btn.get_attribute("aria-disabled")
                            if disabled is not None or aria_disabled == "true":
                                debug_log.append(f"Финальная кнопка найдена, но ещё disabled: {text}")
                                continue
                        except Exception:
                            pass

                        btn.scroll_into_view_if_needed(timeout=3000)
                        page.wait_for_timeout(400)
                        btn.click(timeout=5000, force=True)
                        debug_log.append(f"Нажата финальная кнопка: {text}")
                        return

                except Exception:
                    continue

        page.mouse.wheel(0, 1200)
        page.wait_for_timeout(700)

    raise RuntimeError("Не удалось найти финальную кнопку отправки")


def wait_for_final_result(page, debug_log: list[str]) -> tuple[str, str]:
    result_markers = [
        "СОХРАНЕНО",
        "Прохождение завершено",
        "Сгенерированный идентификатор",
        "ИДЕНТИФИКАТОР",
    ]

    loading_markers = [
        "ПОДГОТОВКА ЭТАПА",
        "Рисую результат",
        "Собираю экран завершения",
    ]

    end_time = time.time() + 90
    result_url_seen = False
    loading_seen = False

    while time.time() < end_time:
        current_url = page.url

        try:
            body_text = page.locator("body").inner_text(timeout=3000)
        except Exception:
            body_text = ""

        body_text_normalized = " ".join(body_text.split())

        url_has_result = "/result" in current_url
        text_has_result = any(marker in body_text_normalized for marker in result_markers)
        text_is_loading = any(marker in body_text_normalized for marker in loading_markers)

        if url_has_result and not result_url_seen:
            debug_log.append("Открыт URL результата")
            result_url_seen = True

        if text_is_loading and not loading_seen:
            debug_log.append("Экран результата ещё подготавливается")
            loading_seen = True

        if text_has_result and not text_is_loading:
            generated_id = extract_generated_id(body_text_normalized)

            if generated_id:
                debug_log.append(f"Найден generated_id: {generated_id}")
                return current_url, generated_id

            debug_log.append("Экран результата открыт, но generated_id пока не найден")

        page.wait_for_timeout(700)

    save_debug_artifacts(page, prefix="final_result_timeout")
    raise RuntimeError("Финальный экран результата не успел отрисоваться или generated_id не найден")


def extract_generated_id(text: str) -> str | None:
    if not text:
        return None

    patterns = [
        r"(?:Сгенерированный идентификатор|ИДЕНТИФИКАТОР)[^A-Z0-9]{0,80}([A-Z0-9]{10,16})",
        r"(?:идентификатор)[^A-Z0-9]{0,80}([A-Z0-9]{10,16})",
    ]

    blacklist = {
        "CROSSORIGIN",
        "TRUE",
        "FALSE",
        "BUTTON",
        "RESULT",
    }

    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            value = match.group(1).strip().upper()
            if value not in blacklist and re.fullmatch(r"[A-Z0-9]{10,16}", value):
                return value

    return None


def pause_before_close():
    if KEEP_BROWSER_OPEN:
        input("\nБраузер оставлен открытым. После проверки нажми Enter в терминале...")


def run_submit_form(input_file: str = "input_data.json") -> dict:
    data = load_input_data(input_file)
    debug_log = []

    fallback_stage2_answer = "Лорд Волан-де-Морт"
    text_answers = data.get("text_answers") or []
    if len(text_answers) >= 4:
        fallback_stage2_answer = text_answers[3]

    with sync_playwright() as p:
        browser = launch_browser(p)
        context = create_context(browser)
        page = context.new_page()
        page.set_default_timeout(DEFAULT_TIMEOUT_MS)

        try:
            debug_log.append("Открываем сайт")
            page.goto(SITE_URL, wait_until="domcontentloaded")

            debug_log.append("Ждём стартовый экран")
            page.wait_for_timeout(2500)

            debug_log.append("Проверяем стартовую страницу")
            body_preview_before = get_body_preview(page, limit=3000)
            if "Браузерная среда не прошла проверку совместимости" in body_preview_before:
                raise RuntimeError("Проверка совместимости не пройдена ещё до нажатия кнопки")

            debug_log.append("Нажимаем стартовую кнопку")
            click_start_button(page, debug_log)

            debug_log.append("Ждём реальный этап 1")
            wait_for_real_stage_1(page, debug_log)

            debug_log.append("Заполняем этап 1")
            fill_stage_1(page, debug_log)

            debug_log.append("Переходим к этапу 2")
            click_stage1_next(page, debug_log)

            debug_log.append("Ждём этап 2")
            wait_for_stage_2(page, debug_log)

            debug_log.append("Загружаем файл на этапе 2")
            upload_file_on_stage_2(page, data["file_path"], debug_log)

            debug_log.append("Заполняем оставшиеся поля этапа 2")
            fill_visible_stage_2_fields(page, debug_log, fallback_stage2_answer)

            debug_log.append("Нажимаем финальную кнопку")
            click_final_button(page, debug_log)

            debug_log.append("Ждём итоговый результат")
            final_url, generated_id = wait_for_final_result(page, debug_log)

            body_preview = get_body_preview(page, limit=4000)
            debug_artifacts = save_debug_artifacts(page, prefix="final_result")

            result = {
                "status": "ok",
                "completed_at_utc": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
                "final_submit_status": "final_result_loaded",
                "final_url": final_url,
                "generated_id": generated_id,
                "body_preview": body_preview,
                "page_errors": [],
                "debug_log": debug_log,
                "debug_artifacts": debug_artifacts,
                "received_input": data,
            }

            pause_before_close()
            context.close()
            browser.close()
            return result

        except Exception as e:
            body_preview = get_body_preview(page, limit=4000)
            debug_artifacts = save_debug_artifacts(page, prefix="stage_flow_error")

            result = {
                "status": "error",
                "completed_at_utc": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
                "error": str(e),
                "current_url": page.url,
                "body_preview": body_preview,
                "page_errors": [str(e)],
                "debug_log": debug_log,
                "debug_artifacts": debug_artifacts,
                "received_input": data,
            }

            pause_before_close()
            context.close()
            browser.close()
            return result