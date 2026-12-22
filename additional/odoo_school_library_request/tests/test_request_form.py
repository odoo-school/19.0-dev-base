import json
import re

from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged

CSRF_RE = re.compile(r'name="csrf_token" value="([^"]+)"')


@tagged('post_install', '-at_install', 'osl_request')
class TestLibraryRequestForm(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Book = cls.env['odoo.school.library.book']
        cls.book = Book.create({'name': 'Kobzar'})
        cls.missing_book = Book.create({'name': 'Lost Manuscript', 'inventory_state': 'out_of_stock'})
        cls.Request = cls.env['odoo.school.library.request']

    def _get_csrf_token(self):
        # Токен прив'язаний до сесії, тому беремо його з тієї ж сторінки,
        # яку відкрив би відвідувач, та шлемо POST в тій самій сесії
        response = self.url_open('/library/request')
        self.assertEqual(response.status_code, 200)
        return CSRF_RE.search(response.text).group(1)

    def _submit(self, data, files=None, with_csrf=True):
        if with_csrf:
            data = dict(data, csrf_token=self._get_csrf_token())
        return self.url_open('/library/request/submit', data=data, files=files)

    def _valid_data(self, **overrides):
        data = {
            'name': 'Olena Kovalenko',
            'email': 'olena@example.com',
            'phone': '+380 67 123 45 67',
            'request_type': 'reserve',
            'book_id': str(self.book.id),
            'tos_accepted': 'on',
        }
        data.update(overrides)
        return data

    def test_form_page_lists_only_available_books(self):
        response = self.url_open('/library/request')
        self.assertIn('action="/library/request/submit"', response.text)
        self.assertIn('enctype="multipart/form-data"', response.text)
        self.assertIn(self.book.name, response.text)
        self.assertNotIn(self.missing_book.name, response.text)

    def test_reserve_with_document(self):
        files = {'document': ('card.pdf', b'%PDF-1.4 library card', 'application/pdf')}
        response = self._submit(self._valid_data(), files=files)
        self.assertTrue(response.url.endswith('/library/request/thanks'), 'Post/Redirect/Get expected')
        request = self.Request.search([('email', '=', 'olena@example.com')])
        self.assertEqual(len(request), 1)
        self.assertEqual(request.book_id, self.book)
        self.assertEqual(request.document_name, 'card.pdf')
        self.assertEqual(request.state, 'new')
        attachment = self.env['ir.attachment'].search([
            ('res_model', '=', request._name), ('res_id', '=', request.id), ('res_field', '=', 'document')])
        self.assertEqual(attachment.raw, b'%PDF-1.4 library card', 'The file is stored as an attachment')

    def test_suggest_and_create_book(self):
        self._submit(self._valid_data(request_type='suggest', book_id='', book_title='Tiger Trappers'))
        request = self.Request.search([('email', '=', 'olena@example.com')])
        self.assertEqual(request.book_title, 'Tiger Trappers')
        self.assertFalse(request.book_id)
        request.action_create_book()
        self.assertEqual(request.state, 'done')
        self.assertEqual(request.created_book_id.name, 'Tiger Trappers')
        with self.assertRaises(UserError):
            request.action_create_book()

    def test_server_side_validation(self):
        response = self._submit(self._valid_data(
            email='not-an-email', tos_accepted='', desired_date='2000-01-01'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('Enter a valid email address.', response.text)
        self.assertIn('You have to accept the terms.', response.text)
        self.assertIn('The date cannot be in the past.', response.text)
        # Введене залишається в формі
        self.assertIn('value="Olena Kovalenko"', response.text)
        self.assertFalse(self.Request.search_count([]))

    def test_unavailable_book_is_rejected(self):
        # Відвідувач може підставити в select будь-який id, навіть книги,
        # якої немає в списку
        response = self._submit(self._valid_data(book_id=str(self.missing_book.id)))
        self.assertIn('Choose a book that is available.', response.text)
        # '²'.isdigit() - True, але int('²') падає: сторінка не повинна дати 500
        response = self._submit(self._valid_data(book_id='²'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('Choose a book that is available.', response.text)
        self.assertFalse(self.Request.search_count([]))

    def test_file_checks(self):
        response = self._submit(self._valid_data(), files={'document': ('virus.exe', b'MZ', 'application/pdf')})
        self.assertIn('Only PDF, PNG and JPG files are allowed.', response.text)
        response = self._submit(
            self._valid_data(), files={'document': ('fake.pdf', b'<html>not a pdf</html>', 'application/pdf')})
        self.assertIn('The file content does not match its extension.', response.text)
        big = b'0' * (5 * 1024 * 1024 + 1)
        response = self._submit(self._valid_data(), files={'document': ('big.pdf', big, 'application/pdf')})
        self.assertIn('The file is larger than 5 MB.', response.text)
        self.assertFalse(self.Request.search_count([]))

    def test_csrf_token_is_required(self):
        response = self._submit(self._valid_data(), with_csrf=False)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.Request.search_count([]))

    def test_form_builder_respects_whitelist(self):
        # Так шле дані блок Form конструктора сайту. state не в білому
        # списку, тому значення відвідувача буде проігноровано
        response = self.url_open('/website/form/odoo.school.library.request', data={
            'name': 'Builder Visitor',
            'email': 'builder@example.com',
            'state': 'done',
        })
        record_id = json.loads(response.text).get('id')
        request = self.Request.browse(record_id)
        self.assertEqual(request.name, 'Builder Visitor')
        self.assertEqual(request.state, 'new')
