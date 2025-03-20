import logging

from requests import RequestException
from bs4 import BeautifulSoup

from exceptions import ParserFindTagException
from constants import EXPECTED_STATUS


def get_response(session, url):
    try:
        response = session.get(url)
        response.encoding = 'utf-8'
        return response
    except RequestException:
        logging.exception(
            f'Возникла ошибка при загрузке страницы {url}',
            stack_info=True
        )


def find_tag(soup, tag, attrs=None):
    searched_tag = soup.find(tag, attrs=(attrs or {}))
    if searched_tag is None:
        error_msg = f'Не найден тег {tag} {attrs}'
        logging.error(error_msg, stack_info=True)
        raise ParserFindTagException(error_msg)
    return searched_tag


def fetch_soup(session, url):
    """Загружает страницу и возвращает объект BeautifulSoup."""
    response = get_response(session, url)
    if response is None:
        return None
    return BeautifulSoup(response.text, features="lxml")


def process_pep_page(session, pep_link, preview_status_tag):
    """Загружает страницу PEP, извлекает статус и
    проверяет его соответствие."""
    soup = fetch_soup(session, pep_link)
    if soup is None:
        return None, f"Ошибка загрузки страницы: {pep_link}"

    try:
        main_dl = find_tag(
            soup, "dl", attrs={"class": "rfc2822 field-list simple"})
        pre_status_section = main_dl.find(string=["Status"]).parent
        status = pre_status_section.find_next_sibling().text.strip()
    except AttributeError:
        return None, f"Ошибка при извлечении статуса PEP: {pep_link}"

    expected_status = EXPECTED_STATUS.get(preview_status_tag, [])
    if status not in expected_status:
        return status, (
            f"Несовпадающие статусы: {pep_link}. "
            f"Статус в карточке: {status}. "
            f"Ожидаемый статус: {expected_status}."
        )

    return status, None
