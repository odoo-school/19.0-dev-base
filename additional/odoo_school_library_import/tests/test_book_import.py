import base64
import io
import zipfile
from datetime import date
from unittest.mock import patch

import openpyxl

from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'osl_import')
class TestBookImport(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(
            cls.env, login='osl_import_manager',
            groups='odoo_school_library.odoo_school_library_group_manager,base.group_partner_manager')
        cls.librarian = new_test_user(
            cls.env, login='osl_import_librarian', groups='odoo_school_library.odoo_school_library_group_user')
        cls.Book = cls.env['odoo.school.library.book']
        cls.existing = cls.Book.create({'name': 'Old Title', 'isbn': '978-1'})

    def _wizard(self, content, file_name, user=None, **vals):
        user = user or self.manager
        return self.env['odoo.school.library.book.import'].with_user(user).create(dict(
            file=base64.b64encode(content), file_name=file_name, **vals))

    def _csv(self, text, file_name='books.csv', **kwargs):
        wizard = self._wizard(text.encode('utf-8-sig'), file_name, **kwargs)
        wizard.action_import()
        return wizard

    def test_csv_create_and_update(self):
        wizard = self._csv(
            'name,isbn,author,publication_date,purchase_price\n'
            'Kobzar,978-2,Taras Shevchenko,1840-04-30,"1250,50"\n'
            'New Title,978-1,,,\n'
            '\n'
            'Zakhar Berkut,978-3,Ivan Franko,01.01.1883,\n')
        self.assertEqual(wizard.state, 'done', wizard.result_message)
        kobzar = self.Book.search([('isbn', '=', '978-2')])
        self.assertEqual(kobzar.author_id.name, 'Taras Shevchenko')
        self.assertEqual(kobzar.publication_date, date(1840, 4, 30))
        self.assertEqual(kobzar.purchase_price, 1250.5)
        self.assertEqual(self.existing.name, 'New Title', 'A book with the same ISBN is updated')
        self.assertEqual(len(wizard.book_ids), 3)

    def test_semicolon_csv_and_aliases(self):
        # Так зберігає CSV Excel з українською локаллю
        wizard = self._csv('Назва;ISBN;Автор\nКобзар;978-5;Тарас Шевченко\n')
        self.assertEqual(wizard.state, 'done', wizard.result_message)
        self.assertEqual(self.Book.search([('isbn', '=', '978-5')]).name, 'Кобзар')

    def test_errors_import_nothing(self):
        wizard = self._csv(
            'name,isbn,publication_date\n'
            'Good Book,978-10,2020-01-01\n'
            ',978-11,\n'
            'Bad Date,978-12,someday\n'
            'Twin,978-10,\n')
        self.assertEqual(wizard.state, 'failed')
        self.assertIn('Row 3: the title is empty', wizard.result_message)
        self.assertIn("Row 4: 'someday' is not a date", wizard.result_message)
        self.assertIn('Row 5: ISBN 978-10 is already used in row 2', wizard.result_message)
        self.assertFalse(self.Book.search([('isbn', '=', '978-10')]), 'All or nothing: no book is created')

    def test_price_must_be_a_real_number(self):
        wizard = self._csv('name,purchase_price\nX,nan\nY,inf\n')
        self.assertEqual(wizard.state, 'failed')
        self.assertIn("Row 2: 'nan' is not a number", wizard.result_message)
        self.assertIn("Row 3: 'inf' is not a number", wizard.result_message)

    def test_skip_existing(self):
        wizard = self._csv('name,isbn\nNew Title,978-1\n', update_existing=False)
        self.assertEqual(wizard.state, 'done')
        self.assertIn('Skipped as already existing: 2', wizard.result_message)
        self.assertEqual(self.existing.name, 'Old Title')

    def test_xlsx(self):
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.append(['name', 'isbn', 'publication_date'])
        # Excel віддає дату як datetime, натомість ISBN без дефісів - як число
        sheet.append(['Forest Song', 9789660344160, date(1911, 1, 1)])
        buffer = io.BytesIO()
        workbook.save(buffer)
        wizard = self._wizard(buffer.getvalue(), 'books.xlsx')
        wizard.action_import()
        self.assertEqual(wizard.state, 'done', wizard.result_message)
        book = self.Book.search([('isbn', '=', '9789660344160')])
        self.assertEqual(book.publication_date, date(1911, 1, 1))

    def test_file_level_errors(self):
        with self.assertRaisesRegex(UserError, r'\.xlsx'):
            self._wizard(b'data', 'books.txt').action_import()
        with self.assertRaisesRegex(UserError, 'not a valid .xlsx'):
            self._wizard(b'not a zip', 'books.xlsx').action_import()
        # Справжній zip, але зі зламаним XML всередині
        buffer = io.BytesIO()
        openpyxl.Workbook().save(buffer)
        broken = io.BytesIO()
        with zipfile.ZipFile(buffer) as source, zipfile.ZipFile(broken, 'w') as target:
            for name in source.namelist():
                target.writestr(name, b'<broken' if name.endswith('sheet1.xml') else source.read(name))
        with self.assertRaisesRegex(UserError, 'not a valid .xlsx'):
            self._wizard(broken.getvalue(), 'books.xlsx').action_import()
        with self.assertRaisesRegex(UserError, 'not a valid CSV'):
            # Рядки розділено лише \r - так зберігав CSV старий Excel для Mac
            self._csv('name\rKobzar\r')
        with self.assertRaisesRegex(UserError, 'larger than 10 MB'):
            self._wizard(b'0' * (10 * 1024 * 1024 + 1), 'books.csv').action_import()
        with self.assertRaisesRegex(UserError, 'Unknown columns: titel'):
            self._csv('titel,isbn\nX,1\n')
        with self.assertRaisesRegex(UserError, "must have a 'name' column"):
            self._csv('isbn\n1\n')

    def test_librarian_rights_are_respected(self):
        # Ціна захищена groups на полі, автор - правом створення контактів
        with self.assertRaisesRegex(UserError, 'Only library administrators'):
            self._csv('name,purchase_price\nX,10\n', user=self.librarian)
        wizard = self._csv('name,author\nX,Unknown Author\n', user=self.librarian)
        self.assertEqual(wizard.state, 'failed')
        self.assertIn("author 'Unknown Author' does not exist", wizard.result_message)

    def _break_create_for(self, title):
        """Make the database refuse a book with ``title`` at write time.

        Stands for errors that only the write itself can find: a constraint
        of another module, an ISBN taken by a parallel import, a record rule.
        """
        Book = type(self.Book)
        original_create = Book.create

        def create(records, vals_list):
            for vals in [vals_list] if isinstance(vals_list, dict) else vals_list:
                if vals.get('name') == title:
                    raise ValidationError(f'{title} is refused by a constraint')
            return original_create(records, vals_list)
        return patch.object(Book, 'create', create)

    def test_check_only_saves_nothing(self):
        wizard = self._csv(
            'name,isbn,author\nKobzar,978-20,Brand New Author\nNew Title,978-1,\n', import_mode='check')
        self.assertEqual(wizard.state, 'draft', 'After a clean check the same file can be imported')
        self.assertIn('would create 1 and update 1', wizard.result_message)
        self.assertFalse(self.Book.search([('isbn', '=', '978-20')]))
        self.assertFalse(self.env['res.partner'].search([('name', '=', 'Brand New Author')]),
                         'Authors created during the check are rolled back too')
        self.assertEqual(self.existing.name, 'Old Title')

    def test_check_only_reports_database_errors(self):
        with self._break_create_for('Broken'):
            wizard = self._csv('name,isbn\nGood,978-21\nBroken,978-22\n', import_mode='check')
        self.assertEqual(wizard.state, 'failed')
        self.assertIn('Broken is refused', wizard.result_message)
        self.assertFalse(self.Book.search([('isbn', 'in', ['978-21', '978-22'])]))

    def test_all_or_nothing_rolls_back_on_database_error(self):
        with self._break_create_for('Broken'):
            wizard = self._csv('name,isbn,author\nGood,978-23,Another Author\nBroken,978-24,\n')
        self.assertEqual(wizard.state, 'failed')
        self.assertIn('the database refused the data', wizard.result_message)
        self.assertFalse(self.Book.search([('isbn', '=', '978-23')]), 'The good row is rolled back as well')
        self.assertFalse(self.env['res.partner'].search([('name', '=', 'Another Author')]))

    def test_valid_rows_are_saved_row_by_row(self):
        with self._break_create_for('Broken'):
            wizard = self._csv(
                'name,isbn,publication_date\n'
                'Good,978-25,\n'
                'Bad Date,978-26,someday\n'
                'Broken,978-27,\n'
                'New Title,978-1,\n', import_mode='valid')
        self.assertEqual(wizard.state, 'done', wizard.result_message)
        self.assertIn('Created: 1, updated: 1.', wizard.result_message)
        self.assertIn("Row 3: 'someday' is not a date", wizard.result_message)
        self.assertIn('Row 4: Broken is refused', wizard.result_message)
        self.assertTrue(self.Book.search([('isbn', '=', '978-25')]))
        self.assertFalse(self.Book.search([('isbn', 'in', ['978-26', '978-27'])]))
        self.assertEqual(self.existing.name, 'New Title')
        self.assertEqual(len(wizard.book_ids), 2)
