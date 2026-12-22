import json
from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

URL = '/library/api/v1/books'


@tagged('post_install', '-at_install', 'osl_api')
class TestLibraryApi(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.librarian = new_test_user(
            cls.env, login='osl_api_librarian', groups='odoo_school_library.odoo_school_library_group_user')
        cls.portal = new_test_user(cls.env, login='osl_api_portal', groups='base.group_portal')
        author = cls.env['res.partner'].create({'name': 'Osl Api Author'})
        cls.Book = cls.env['odoo.school.library.book']
        cls.book, cls.second = cls.Book.create([
            {'name': 'Api Book A', 'isbn': 'api-1', 'author_id': author.id,
             'publication_date': '1883-01-01', 'purchase_price': 4321.0},
            {'name': 'Api Book B', 'isbn': 'api-2', 'author_id': author.id},
        ])

    def _call(self, url=URL, user=None, payload=None, key=None):
        # Ключ створюємо в тесті: справжнього ключа в коді бути не повинно
        user = user or self.librarian
        key = key or self.env['res.users.apikeys'].with_user(user)._generate(
            'rpc', 'test', fields.Datetime.now() + timedelta(hours=1))
        headers = {'Authorization': f'Bearer {key}'}
        data = None
        if payload is not None:
            headers['Content-Type'] = 'application/json'
            data = json.dumps(payload)
        return self.url_open(url, data=data, headers=headers)

    def test_key_is_required(self):
        self.assertEqual(self.url_open(URL).status_code, 401)
        self.assertEqual(self._call(key='wrong').status_code, 401)

    @mute_logger('odoo.http', 'odoo.addons.base.models.ir_model')
    def test_rights_of_key_owner_apply(self):
        self.assertEqual(self._call(user=self.portal).status_code, 403)

    def test_list_search_and_pages(self):
        response = self._call(f'{URL}?search=Osl Api Author&limit=1&offset=1')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body['total'], 2)
        self.assertEqual([item['name'] for item in body['items']], ['Api Book B'])
        self.assertEqual(self._call(f'{URL}?limit=-1').status_code, 422)

    def test_get_one_book(self):
        response = self._call(f'{URL}/{self.book.id}')
        # Ціни в відповіді немає: _serialize віддає лише описані поля
        self.assertEqual(response.json(), {
            'id': self.book.id,
            'name': 'Api Book A',
            'isbn': 'api-1',
            'author': 'Osl Api Author',
            'publication_date': '1883-01-01',
            'inventory_state': 'available',
        })
        self.assertEqual(self._call(f'{URL}/999999999').status_code, 404)

    def test_create(self):
        response = self._call(payload={'name': 'Api Book C', 'isbn': 'api-3', 'publication_date': '2020-02-29'})
        self.assertEqual(response.status_code, 201, response.text)
        book = self.Book.browse(response.json()['id'])
        self.assertEqual(book.name, 'Api Book C')
        self.assertEqual(book.create_uid, self.librarian)

    @mute_logger('odoo.sql_db', 'odoo.http')
    def test_create_rejects_bad_data(self):
        for payload, message in (
            ({}, "'name' is required"),
            ({'name': 'X', 'purchase_price': 1}, 'Unknown fields: purchase_price'),
            ({'name': ['X']}, "'name' must be a string"),
            ({'name': 'X', 'publication_date': 'someday'}, 'must be YYYY-MM-DD'),
            ({'name': 'X', 'isbn': 'api-1'}, 'ISBN already exists'),
        ):
            with self.subTest(payload=payload):
                response = self._call(payload=payload)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIn(message, response.json()['message'])

    def test_standard_json2_api(self):
        # Той самий виклик робить examples/json2_client.py - без коду в модулі
        response = self._call('/json/2/odoo.school.library.book/search_read', payload={
            'domain': [['isbn', '=', 'api-1']], 'fields': ['name']})
        self.assertEqual(response.json(), [{'id': self.book.id, 'name': 'Api Book A'}])
