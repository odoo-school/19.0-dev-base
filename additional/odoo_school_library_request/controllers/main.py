import base64
import os

from odoo import fields, http
from odoo.http import request
from odoo.tools import email_normalize
from odoo.tools.mimetypes import guess_mimetype

# Межі для файлу з форми. Перевіряємо на сервері: атрибут accept в <input>
# лише фільтрує діалог вибору файлу, обійти його - справа однієї секунди
MAX_FILE_SIZE = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = ('.pdf', '.png', '.jpg', '.jpeg')
# Розширення - лише частина імені, його легко змінити. Справжній тип
# визначаємо за першими байтами вмісту
ALLOWED_MIMETYPES = ('application/pdf', 'image/png', 'image/jpeg')
REQUEST_TYPES = ('reserve', 'suggest')


class OSLRequestController(http.Controller):

    def _get_available_books(self):
        # Анонімний відвідувач не має прав на модель книги. sudo() тут
        # безпечний: домен обмежує вибірку доступними книгами, до того ж в шаблон
        # потрапляють лише id та назва
        return request.env['odoo.school.library.book'].sudo().search(
            [('inventory_state', '=', 'available')], order='name')

    def _render_form(self, values=None, errors=None):
        return request.render('odoo_school_library_request.request_form_page', {
            'books': self._get_available_books(),
            # values - те, що ввів відвідувач: після помилки форма
            # показується знову та не змушує вводити все спочатку
            'values': values or {},
            'errors': errors or {},
        })

    # GET лише показує форму. sitemap=True - сторінка потрапить в /sitemap.xml
    @http.route('/library/request', type='http', auth='public', website=True,
                methods=['GET'], sitemap=True)
    def request_form(self, **kwargs):
        return self._render_form()

    # POST приймає форму. csrf не вимкнено: для type='http' Odoo сам
    # перевіряє приховане поле csrf_token та відповідає 400, якщо його немає
    @http.route('/library/request/submit', type='http', auth='public', website=True,
                methods=['POST'], sitemap=False)
    def request_submit(self, **post):
        vals, errors = self._prepare_request_vals(post)
        if errors:
            # Файл назад в форму не повертається - браузер цього не дозволяє,
            # тому відвідувач обирає його ще раз
            return self._render_form(values=post, errors=errors)
        # sudo() потрібен: в публічного користувача немає прав на модель.
        # Це безпечно: vals ми зібрали самі - поле за полем, не create(post)
        request.env['odoo.school.library.request'].sudo().create(vals)
        # Post/Redirect/Get: оновлення сторінки "Дякуємо" не надішле
        # форму вдруге. Персональних даних в URL не передаємо
        return request.redirect('/library/request/thanks')

    @http.route('/library/request/thanks', type='http', auth='public', website=True,
                methods=['GET'], sitemap=False)
    def request_thanks(self, **kwargs):
        return request.render('odoo_school_library_request.request_thanks_page')

    def _prepare_request_vals(self, post):
        """Validate the raw form data and build values for ``create``.

        :param dict post: request parameters: strings for text inputs and a
            ``werkzeug.datastructures.FileStorage`` for the file input
        :return: tuple ``(vals, errors)``; ``errors`` maps a field name to
            the message shown under that field
        """
        _ = request.env._
        errors = {}

        name = (post.get('name') or '').strip()
        if not name:
            errors['name'] = _("Enter your full name.")

        # email_normalize повертає False для некоректної адреси
        email = email_normalize(post.get('email') or '')
        if not email:
            errors['email'] = _("Enter a valid email address.")

        # Значення radio та select приходять рядками. Відвідувач може
        # надіслати будь-що, тому перевіряємо, що значення з дозволеного списку
        request_type = post.get('request_type')
        if request_type not in REQUEST_TYPES:
            errors['request_type'] = _("Choose what you want to do.")

        book = request.env['odoo.school.library.book']
        book_title = (post.get('book_title') or '').strip()
        if request_type == 'reserve':
            book_id = post.get('book_id') or ''
            # isdecimal, не isdigit: для '²' isdigit поверне True, проте int() впаде
            if book_id.isdecimal():
                book = self._get_available_books().filtered(lambda b: b.id == int(book_id))
            if not book:
                errors['book_id'] = _("Choose a book that is available.")
        elif request_type == 'suggest' and not book_title:
            errors['book_title'] = _("Enter the title of the book you suggest.")

        # <input type="date"> надсилає рядок YYYY-MM-DD чи порожній рядок
        desired_date = False
        if post.get('desired_date'):
            try:
                desired_date = fields.Date.to_date(post['desired_date'])
            except ValueError:
                errors['desired_date'] = _("Enter a valid date.")
            else:
                if desired_date < fields.Date.context_today(request.env.user):
                    errors['desired_date'] = _("The date cannot be in the past.")

        # Неввімкнений checkbox в запит не потрапляє взагалі
        if not post.get('tos_accepted'):
            errors['tos_accepted'] = _("You have to accept the terms.")

        document = False
        document_name = False
        upload = post.get('document')
        # Без вибраного файлу браузер однаково надсилає порожнє поле, тому
        # перевіряємо filename, не лише наявність ключа
        if upload and getattr(upload, 'filename', None):
            document_name = os.path.basename(upload.filename)
            content = upload.read(MAX_FILE_SIZE + 1)
            if not document_name.lower().endswith(ALLOWED_EXTENSIONS):
                errors['document'] = _("Only PDF, PNG and JPG files are allowed.")
            elif not content:
                errors['document'] = _("The file is empty.")
            elif len(content) > MAX_FILE_SIZE:
                errors['document'] = _("The file is larger than 5 MB.")
            elif guess_mimetype(content) not in ALLOWED_MIMETYPES:
                errors['document'] = _("The file content does not match its extension.")
            else:
                # Binary-поле в ORM приймає вміст в base64
                document = base64.b64encode(content)

        vals = {
            'name': name,
            'email': email,
            'phone': (post.get('phone') or '').strip()[:32],
            'request_type': request_type,
            'book_id': book.id,
            'book_title': book_title if request_type == 'suggest' else False,
            'desired_date': desired_date,
            'note': (post.get('note') or '').strip(),
            'tos_accepted': True,
            'document': document,
            'document_name': document_name,
        }
        return vals, errors
