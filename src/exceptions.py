class ParserFindTagException(Exception):
    """Вызывается, когда парсер не может найти тег."""
    pass


class CustomParsingError(Exception):
    """Ошибка парсинга, если не найден нужный элемент."""
    pass
