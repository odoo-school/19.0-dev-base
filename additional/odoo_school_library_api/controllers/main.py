from werkzeug.exceptions import NotFound, UnprocessableEntity

from odoo import fields, http
from odoo.http import request

DEFAULT_LIMIT = 20
MAX_LIMIT = 100
# Білий список: лише ці поля клієнт може записати. Решту (inventory_number,
# user_id, purchase_price...) відхиляємо з помилкою, не пропускаємо мовчки
WRITABLE_FIELDS = ('name', 'isbn', 'publication_date')


class OSLApiController(http.Controller):
    """JSON endpoints of the book catalogue.

    Common for every route:

    * ``type='json2'`` - the body is plain JSON, the returned value becomes
      the JSON response, exceptions become JSON errors with an HTTP status;
    * ``auth='bearer'`` - the client sends ``Authorization: Bearer <API key>``.
      The code runs with the rights of the key's owner, so there is no
      ``sudo()``: access rights and record rules do their job (403).
    """

    # v1 в адресі: зміниться формат - додамо v2, старі клієнти працюватимуть далі.
    # readonly=True - запит лише читає, Odoo може віддати його репліці бази
    @http.route('/library/api/v1/books', type='json2', auth='bearer', methods=['GET'], readonly=True)
    def list_books(self):
        # json2 передає в метод лише тіло запиту та частини адреси.
        # Параметри після "?" беремо самі
        args = request.httprequest.args
        limit = min(self._to_int(args, 'limit', DEFAULT_LIMIT), MAX_LIMIT)
        offset = self._to_int(args, 'offset', 0)
        domain = []
        if search := args.get('search', '').strip():
            domain = ['|', ('name', 'ilike', search), ('author_id.name', 'ilike', search)]
        Book = request.env['odoo.school.library.book']
        # total - скільки книг усього: клієнт знає, чи є наступна сторінка.
        # id в сортуванні робить порядок однозначним, інакше книги з однаковою
        # назвою можуть повторитись на двох сторінках
        return {
            'total': Book.search_count(domain),
            'items': [
                self._serialize(book)
                for book in Book.search(domain, limit=limit, offset=offset, order='name, id')
            ],
        }

    @http.route('/library/api/v1/books/<int:book_id>', type='json2', auth='bearer', methods=['GET'], readonly=True)
    def get_book(self, book_id):
        # search, не browse: неіснуюча чи закрита правилами книга дасть
        # порожній результат, тобто однакову відповідь 404
        book = request.env['odoo.school.library.book'].search([('id', '=', book_id)])
        if not book:
            raise NotFound(request.env._("Book %(id)s does not exist.", id=book_id))
        return self._serialize(book)

    # Повторний ISBN тут не перевіряємо: база відмовить сама, далі Odoo
    # перетворить помилку унікальності на ValidationError - відповідь 422
    @http.route('/library/api/v1/books', type='json2', auth='bearer', methods=['POST'])
    def create_book(self, **payload):
        book = request.env['odoo.school.library.book'].create(self._prepare_book_vals(payload))
        # 201 Created, не 200: клієнт бачить, що запис саме створено
        return request.make_json_response(self._serialize(book), status=201)

    def _prepare_book_vals(self, payload):
        """Check the request body and return values for ``create``.

        :raises UnprocessableEntity: HTTP 422 with an explanation for the client
        """
        _ = request.env._
        if unknown := sorted(payload.keys() - set(WRITABLE_FIELDS)):
            raise UnprocessableEntity(_("Unknown fields: %(names)s.", names=', '.join(unknown)))
        # JSON має типи: замість рядка може прийти число, список чи навіть словник
        for name, value in payload.items():
            if value is not None and not isinstance(value, str):
                raise UnprocessableEntity(_("Field '%(name)s' must be a string.", name=name))
        vals = {name: (value or '').strip() or False for name, value in payload.items()}
        if not vals.get('name'):
            raise UnprocessableEntity(_("Field 'name' is required."))
        if vals.get('publication_date'):
            try:
                vals['publication_date'] = fields.Date.to_date(vals['publication_date'])
            except ValueError as error:
                raise UnprocessableEntity(_("Field 'publication_date' must be YYYY-MM-DD.")) from error
        return vals

    def _serialize(self, book):
        # Формат відповіді описуємо явно, не через book.read(): нове поле
        # моделі не потрапить назовні випадково. Дата в JSON - рядок
        # ISO 8601, порожнє значення - null, не False, як в ORM
        return {
            'id': book.id,
            'name': book.name,
            'isbn': book.isbn or None,
            # Бібліотекар бачить книгу, проте доступу до контакту може не мати.
            # sudo() лише заради імені, яке він однаково бачить в списку книг
            'author': book.author_id.sudo().name or None,
            'publication_date': fields.Date.to_string(book.publication_date) or None,
            'inventory_state': book.inventory_state,
        }

    @staticmethod
    def _to_int(args, name, default):
        value = args.get(name)
        if value is None:
            return default
        if not value.isdecimal():
            raise UnprocessableEntity(request.env._("Parameter '%(name)s' must be a non-negative integer.", name=name))
        return int(value)
