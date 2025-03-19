import re
import logging
import requests_cache

from urllib.parse import urljoin
from bs4 import BeautifulSoup
from tqdm import tqdm

from configs import configure_argument_parser, configure_logging
from constants import (BASE_DIR, EXPECTED_STATUS, MAIN_DOC_URL,
                       PEP_MAIN_URL, STATUS_COUNT_TABLE)
from outputs import control_output
from utils import find_tag, get_response, fetch_soup
from exceptions import CustomParsingError


def whats_new(session):
    """Парсит страницу 'What's new' и собирает
      информацию о новых версиях Python."""
    whats_new_url = urljoin(MAIN_DOC_URL, "whatsnew/")
    soup = fetch_soup(session, whats_new_url)
    if soup is None:
        return

    try:
        main_div = find_tag(
            soup, "section", attrs={"id": "what-s-new-in-python"})
        div_with_ul = find_tag(
            main_div, "div", attrs={"class": "toctree-wrapper"})
        sections_by_python = div_with_ul.find_all(
            "li", attrs={"class": "toctree-l1"})
    except CustomParsingError:
        logging.error("Ошибка парсинга главной страницы 'What's new'")
        return

    results = [("Ссылка на статью", "Заголовок", "Редактор, автор")]
    for section in tqdm(sections_by_python, desc="Парсинг нововведений"):
        version_a_tag = find_tag(section, "a")
        version_link = urljoin(whats_new_url, version_a_tag["href"])

        soup = fetch_soup(session, version_link)
        if soup is None:
            continue

        try:
            h1 = find_tag(soup, "h1")
            dl = find_tag(soup, "dl")
        except CustomParsingError:
            logging.error(f"Ошибка парсинга страницы {version_link}")
            continue

        results.append((version_link, h1.text, dl.text.replace("\n", " ")))
    return results


def latest_versions(session):
    """Парсит сайт и получает список последних версий Python и их статусы."""
    soup = fetch_soup(session, MAIN_DOC_URL)
    if soup is None:
        return

    try:
        sidebar = find_tag(
            soup, "div", attrs={"class": "sphinxsidebarwrapper"})
        ul_tags = sidebar.find_all("ul")
    except CustomParsingError:
        logging.error("Ошибка парсинга боковой панели с версиями Python")
        return

    for ul in ul_tags:
        if "All versions" in ul.text:
            a_tags = ul.find_all("a")
            break
    else:
        raise CustomParsingError("Не удалось найти список версий Python")

    results = [("Ссылка на документацию", "Версия", "Статус")]
    pattern = r"Python (?P<version>\d\.\d+) \((?P<status>.*)\)"
    for a_tag in a_tags:
        text_match = re.search(pattern, a_tag.text)
        version, status = text_match.groups() if text_match else (
            a_tag.text, "")
        results.append((a_tag["href"], version, status))
    return results


def download(session):
    """Загружает PDF-документацию Python."""

    downloads_url = urljoin(MAIN_DOC_URL, 'download.html')
    response = get_response(session, downloads_url)
    if response is None:
        return
    soup = BeautifulSoup(response.text, features='lxml')

    main_tag = find_tag(
        soup, 'div', {'role': 'main'}
    )
    table_tag = find_tag(
        main_tag, 'table', {'class': 'docutils'}
    )
    pdf_a4_tag = find_tag(
        table_tag, 'a', {'href': re.compile(r'.+pdf-a4\.zip$')}
    )
    pdf_a4_link = pdf_a4_tag['href']

    archive_url = urljoin(downloads_url, pdf_a4_link)
    filename = archive_url.split('/')[-1]
    downloads_dir = BASE_DIR / 'downloads'
    downloads_dir.mkdir(exist_ok=True)
    archive_path = downloads_dir / filename

    response = session.get(archive_url)
    with open(archive_path, 'wb') as file:
        file.write(response.content)

    logging.info(f'Архив был загружен и сохранён: {archive_path}')


def process_pep_page(session, pep_link, preview_status_tag):
    """Загружает страницу PEP, извлекает
      статус и проверяет его соответствие."""
    soup = fetch_soup(session, pep_link)
    if soup is None:
        return None, None

    try:
        main_dl = find_tag(
            soup, "dl", attrs={"class": "rfc2822 field-list simple"})
        pre_status_section = main_dl.find(string=["Status"]).parent
        status = pre_status_section.find_next_sibling().text.strip()
    except AttributeError:
        logging.error(f"Ошибка при извлечении статуса PEP {pep_link}")
        return None, None

    expected_status = EXPECTED_STATUS.get(preview_status_tag, [])
    if status not in expected_status:
        return status, (
            f"Несовпадающие статусы: {pep_link}. "
            f"Статус в карточке: {status}. "
            f"Ожидаемый статус: {expected_status}."
        )

    return status, None


def pep(session):
    """Парсит все PEP-документы, сравнивает статусы и считает их количество."""
    logging.info("Начинаем парсинг PEP...")
    soup = fetch_soup(session, PEP_MAIN_URL)
    if soup is None:
        return

    main_table = soup.find_all(
        "table", attrs={"class": "pep-zero-table docutils align-default"})
    mismatches = []

    for table in tqdm(main_table, desc="Парсинг PEP"):
        table_body = find_tag(table, "tbody")
        sections_with_pep = table_body.find_all("tr")

        for section in sections_with_pep:
            try:
                preview_status_tag = section.find("abbr").text[1:]
            except AttributeError:
                logging.exception(f"Ошибка при обработке {section}")
                continue

            href_section = section.find(
                "a", attrs={"class": "pep reference internal"})
            pep_link = urljoin(PEP_MAIN_URL, href_section["href"])

            status, mismatch = process_pep_page(
                session, pep_link, preview_status_tag)

            if mismatch:
                mismatches.append(mismatch)
                continue

            if status:
                STATUS_COUNT_TABLE[status] += 1

    if mismatches:
        logging.warning("\n".join(mismatches))

    STATUS_COUNT_TABLE["Total"] = sum(STATUS_COUNT_TABLE.values())
    return [("Статус", "Количество")] + list(STATUS_COUNT_TABLE.items())


MODE_TO_FUNCTION = {
    'whats-new': whats_new,
    'latest-versions': latest_versions,
    'download': download,
    'pep': pep,
}


def main():
    configure_logging()
    logging.info('Парсер запущен!')
    arg_parser = configure_argument_parser(MODE_TO_FUNCTION.keys())
    args = arg_parser.parse_args()
    logging.info(f'Аргументы командной строки: {args}')

    session = requests_cache.CachedSession()
    if args.clear_cache:
        session.cache.clear()
    parser_mode = args.mode
    results = MODE_TO_FUNCTION[parser_mode](session)
    if results is not None:
        control_output(results, args)
    logging.info('Парсер завершил работу.')


if __name__ == '__main__':
    main()
