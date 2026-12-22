import base64
import csv
import io
import math
import zipfile
from datetime import date, datetime

import openpyxl
import psycopg2
from openpyxl.utils.exceptions import InvalidFileException
from psycopg2 import errorcodes

from odoo import fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

# Ключ - поле, яке заповнює колонка; значення - назви колонки, які приймаємо.
# Порівнюємо без урахування регістру та пробілів по краях
COLUMN_ALIASES = {
    'name': ('name', 'title', 'назва'),
    'isbn': ('isbn',),
    'author': ('author', 'автор'),
    'publication_date': ('publication_date', 'publication date', 'дата видання'),
    'purchase_price': ('purchase_price', 'purchase price', 'ціна'),
}
# Дата з Excel приходить готовим datetime, з CSV - рядком в одному з форматів
DATE_FORMATS = ('%Y-%m-%d', '%d.%m.%Y')
MAX_FILE_SIZE = 10 * 1024 * 1024
MANAGER_GROUP = 'odoo_school_library.odoo_school_library_group_manager'
# Помилки, які дає лише сам запис: унікальність ISBN, @api.constrains,
# права доступу. Перевірка рядків до запису їх не бачить - їх ловить savepoint
WRITE_ERRORS = (ValidationError, AccessError, UserError, psycopg2.IntegrityError)
# Що кидає openpyxl на пошкодженому файлі: не zip, немає потрібної частини,
# зламаний XML (ParseError - нащадок SyntaxError), книга без аркушів
XLSX_ERRORS = (zipfile.BadZipFile, InvalidFileException, KeyError, ValueError, SyntaxError, IndexError)


class _DryRun(Exception):
    """Raised inside a savepoint to roll back a check-only import."""


class OSLBookImport(models.TransientModel):
    """Import books from an .xlsx or .csv file.

    The file is read and every row is checked before anything is written.
    Books are matched by ISBN. Three modes control the transaction:

    * ``check`` - write everything inside a savepoint and roll it back:
      a dry run that also catches errors only the database can see;
    * ``all`` - all or nothing: one error and no book is written;
    * ``valid`` - every row in its own savepoint: good rows are saved,
      failed rows are listed with their numbers.
    """

    _name = 'odoo.school.library.book.import'
    _description = 'Book Import Wizard'

    # Binary-полю візарда не потрібен attachment=True: запис тимчасовий,
    # його прибере autovacuum разом із файлом
    file = fields.Binary(
        required=True,
    )
    file_name = fields.Char()
    import_mode = fields.Selection(
        [('check', 'Check Only, Save Nothing'),
         ('all', 'All or Nothing'),
         ('valid', 'Save Valid Rows, Skip the Rest')],
        string='Mode',
        default='all',
        required=True,
    )
    update_existing = fields.Boolean(
        string='Update Books with the Same ISBN',
        default=True,
    )
    state = fields.Selection(
        [('draft', 'Draft'),
         ('done', 'Done'),
         ('failed', 'Failed')],
        default='draft',
    )
    result_message = fields.Text(
        readonly=True,
    )
    book_ids = fields.Many2many(
        comodel_name='odoo.school.library.book',
        string='Imported Books',
        readonly=True,
    )

    def action_import(self):
        self.ensure_one()
        _ = self.env._
        rows = self._read_rows()
        to_create, to_update, skipped, errors = self._prepare_values(rows)
        if errors and self.import_mode == 'all':
            # Нічого не записуємо: виправлений файл можна завантажити ще раз,
            # не думаючи, які рядки вже потрапили в базу
            self.write({
                'state': 'failed',
                'result_message': _("Nothing was imported. Fix these rows and upload the file again:")
                + '\n' + '\n'.join(errors),
            })
            return self._reopen()

        if self.import_mode == 'valid':
            created, updated, write_errors = self._write_row_by_row(to_create, to_update)
        else:
            created, updated, write_errors = self._write_all(to_create, to_update)
        errors += write_errors
        if self.import_mode == 'check':
            return self._finish_check(len(created), len(updated), skipped, errors)
        if write_errors and self.import_mode == 'all':
            self.write({
                'state': 'failed',
                'result_message': _("Nothing was imported: the database refused the data.")
                + '\n' + '\n'.join(write_errors),
            })
            return self._reopen()

        message = _("Created: %(created)s, updated: %(updated)s.", created=len(created), updated=len(updated))
        if skipped:
            message += '\n' + _("Skipped as already existing: %(rows)s", rows=', '.join(skipped))
        if errors:
            message += '\n' + _("Not imported:") + '\n' + '\n'.join(errors)
        self.write({
            'state': 'done',
            'result_message': message,
            'book_ids': [fields.Command.set((created | updated).ids)],
        })
        return self._reopen()

    # Запис: тут працює транзакція
    # Увесь HTTP-запит - одна транзакція: Odoo зробить COMMIT, коли метод
    # кнопки поверне результат, та ROLLBACK, якщо він впаде з помилкою.
    # Тому тут немає self.env.cr.commit(): він зафіксував половину
    # файлу, яку потім вже неможливо відкотити.

    def _write_all(self, to_create, to_update):
        """Write all rows in one savepoint: fast, but a failure undoes every row.

        :return: ``(created, updated, errors)``
        """
        Book = self.env['odoo.school.library.book']
        created = updated = Book
        try:
            # savepoint - "транзакція всередині транзакції": помилка
            # відкочує лише те, що записано всередині блоку with
            with self.env.cr.savepoint():
                self._set_authors([vals for _row, vals in to_create] + [vals for _row, _book, vals in to_update])
                # Один create на всі рядки: вставка пакетом та один перерахунок
                # залежних полів. Ціна - якщо база відмовить, не видно, в якому рядку
                created = Book.create([vals for _row, vals in to_create])
                for _row, book, vals in to_update:
                    book.write(vals)
                    updated |= book
                if self.import_mode == 'check':
                    # Перевірка: все записали, база погодилась - відкочуємо
                    raise _DryRun
        except _DryRun:
            pass
        except WRITE_ERRORS as error:
            return Book, Book, [self._error_text(error)]
        return created, updated, []

    def _write_row_by_row(self, to_create, to_update):
        """Write every row in its own savepoint: slower, but one bad row does not stop the rest.

        :return: ``(created, updated, errors)``
        """
        _ = self.env._
        Book = self.env['odoo.school.library.book']
        created = updated = Book
        errors = []
        rows = [(row, Book, vals) for row, vals in to_create] + to_update
        to_update_books = Book.union(*(book for _row, book, _vals in to_update))
        for row_number, book, vals in sorted(rows, key=lambda row: row[0]):
            try:
                # Вихід з with робить flush: помилка бази з'явиться саме тут,
                # тому рядок зараховуємо лише після успішного виходу
                with self.env.cr.savepoint():
                    self._set_authors([vals])
                    if book:
                        book.write(vals)
                    else:
                        book = Book.create(vals)
            except WRITE_ERRORS as error:
                errors.append(_("Row %(row)s: %(error)s", row=row_number, error=self._error_text(error)))
                continue
            if book in to_update_books:
                updated |= book
            else:
                created |= book
        return created, updated, errors

    def _finish_check(self, created, updated, skipped, errors):
        _ = self.env._
        message = _("Check only, nothing was saved. The file would create %(created)s and update %(updated)s books.",
                    created=created, updated=updated)
        if skipped:
            message += '\n' + _("Skipped as already existing: %(rows)s", rows=', '.join(skipped))
        if errors:
            message += '\n' + _("Rows with errors:") + '\n' + '\n'.join(errors)
        # Після перевірки той самий файл можна одразу імпортувати
        self.write({'state': 'draft' if not errors else 'failed', 'result_message': message})
        return self._reopen()

    def _error_text(self, error):
        if isinstance(error, psycopg2.IntegrityError):
            # Текст помилки PostgreSQL не для користувача: показуємо зрозумілий
            if error.pgcode == errorcodes.UNIQUE_VIOLATION:
                return self.env._("a book with this ISBN already exists")
            return self.env._("the database refused the row")
        return str(error.args[0]) if error.args else str(error)

    def action_open_books(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Imported Books"),
            'res_model': 'odoo.school.library.book',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.book_ids.ids)],
        }

    def action_download_template(self):
        return {
            'type': 'ir.actions.act_url',
            'url': '/odoo_school_library_import/static/templates/books_import_template.xlsx',
            'target': 'download',
        }

    def _reopen(self):
        # Кнопка візарда за замовчуванням закриває вікно. Повертаємо дію,
        # що відкриває той самий запис, - так користувач побачить результат
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def _read_rows(self):
        """Return ``[(row_number, {field_key: raw_value}), ...]`` for non-empty rows."""
        _ = self.env._
        content = base64.b64decode(self.file)
        if len(content) > MAX_FILE_SIZE:
            raise UserError(_("The file is larger than 10 MB. Split it into parts."))
        file_name = (self.file_name or '').lower()
        if file_name.endswith('.xlsx'):
            table = self._read_xlsx(content)
        elif file_name.endswith('.csv'):
            table = self._read_csv(content)
        else:
            raise UserError(_("Upload an Excel (.xlsx) or CSV (.csv) file."))
        if not table:
            raise UserError(_("The file is empty."))

        columns = self._map_columns(table[0])
        rows = []
        # Номер рядка як в Excel: 1 - заголовок, дані починаються з 2
        for row_number, row in enumerate(table[1:], start=2):
            if all(cell in (None, '') for cell in row):
                continue
            rows.append((row_number, {
                key: row[index] if index < len(row) else None
                for index, key in columns.items()
            }))
        return rows

    def _read_xlsx(self, content):
        try:
            # read_only - не тримати весь файл в пам'яті,
            # data_only - значення формул, не самі формули
            workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            try:
                # Режим read_only: рядки читаються саме тут, тому пошкоджений
                # аркуш дасть помилку вже після успішного load_workbook
                return [list(row) for row in workbook.worksheets[0].iter_rows(values_only=True)]
            finally:
                workbook.close()
        except XLSX_ERRORS as error:
            raise UserError(self.env._("The file is not a valid .xlsx workbook.")) from error

    def _read_csv(self, content):
        try:
            # utf-8-sig прибирає BOM, який додає Excel при збереженні в CSV UTF-8
            text = content.decode('utf-8-sig')
        except UnicodeDecodeError as error:
            raise UserError(self.env._("Save the CSV file in UTF-8 encoding.")) from error
        # Excel з українською локаллю зберігає CSV через ";", тому
        # роздільник визначаємо за першими рядками файлу
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=',;')
        except csv.Error:
            dialect = csv.excel
        try:
            return list(csv.reader(io.StringIO(text), dialect))
        except csv.Error as error:
            raise UserError(self.env._("The file is not a valid CSV: %(error)s", error=error)) from error

    def _map_columns(self, header):
        """Map column indexes to field keys; reject unknown or repeated columns."""
        _ = self.env._
        alias_to_key = {alias: key for key, aliases in COLUMN_ALIASES.items() for alias in aliases}
        columns, unknown = {}, []
        for index, title in enumerate(header):
            title = str(title or '').strip().lower()
            if not title:
                continue
            key = alias_to_key.get(title)
            if not key:
                unknown.append(title)
            elif key in columns.values():
                raise UserError(_("Column '%(column)s' appears twice.", column=title))
            else:
                columns[index] = key
        # Невідома колонка - найчастіше одруківка. Мовчки пропустити її
        # означає втратити дані, тому зупиняємось та кажемо, що не так
        if unknown:
            raise UserError(_(
                "Unknown columns: %(unknown)s. Allowed columns: %(allowed)s.",
                unknown=', '.join(unknown),
                allowed=', '.join(aliases[0] for aliases in COLUMN_ALIASES.values()),
            ))
        if 'name' not in columns.values():
            raise UserError(_("The file must have a 'name' column."))
        # purchase_price захищене groups на полі: бібліотекар без прав
        # адміністратора не повинен змінити ціну та через імпорт
        if 'purchase_price' in columns.values() and not self.env.user.has_group(MANAGER_GROUP):
            raise UserError(_("Only library administrators can import the purchase price."))
        return columns

    def _prepare_values(self, rows):
        """Validate rows and split them into books to create and to update.

        :return: ``(to_create, to_update, skipped, errors)`` where
            ``to_create`` is a list of ``(row_number, vals)``, ``to_update``
            a list of ``(row_number, book, vals)``, ``skipped`` and
            ``errors`` lists of strings
        """
        _ = self.env._
        isbns = [self._to_text(values.get('isbn')) for _row, values in rows]
        # Один пошук на весь файл замість пошуку на кожен рядок.
        # active_test=False - книга в архіві теж займає свій ISBN
        existing = {
            book.isbn: book
            for book in self.env['odoo.school.library.book'].with_context(active_test=False).search(
                [('isbn', 'in', [isbn for isbn in isbns if isbn])])
        }
        # Нового автора створюємо як контакт. Без права створення контактів
        # create впав би з AccessError посеред імпорту - краще сказати про це
        # в рядку файлу. sudo() тут не варіант: він обійшов би права користувача
        author_names = {self._to_text(values.get('author')) for _row, values in rows} - {''}
        known_authors = set(self.env['res.partner'].search([('name', 'in', list(author_names))]).mapped('name'))
        can_create_authors = self.env['res.partner'].has_access('create')
        to_create, to_update, skipped, errors = [], [], [], []
        seen_isbns = {}
        for row_number, values in rows:
            row_errors = []
            # Порожня клітинка не потрапляє в vals: оновлення не зітре
            # поле, якого в файлі не заповнили
            vals = {}

            name = self._to_text(values.get('name'))
            if not name:
                row_errors.append(_("the title is empty"))
            vals['name'] = name

            isbn = self._to_text(values.get('isbn'))
            if isbn:
                if isbn in seen_isbns:
                    row_errors.append(_("ISBN %(isbn)s is already used in row %(row)s",
                                        isbn=isbn, row=seen_isbns[isbn]))
                seen_isbns[isbn] = row_number
                vals['isbn'] = isbn

            author = self._to_text(values.get('author'))
            if author:
                if author not in known_authors and not can_create_authors:
                    row_errors.append(_("author '%(author)s' does not exist and you cannot create contacts",
                                        author=author))
                # Ім'я автора, не id: id партнера знайде чи створить _set_authors
                vals['author_id'] = author

            if values.get('publication_date') not in (None, ''):
                try:
                    vals['publication_date'] = self._to_date(values['publication_date'])
                except ValueError:
                    row_errors.append(_("'%(value)s' is not a date (use YYYY-MM-DD or DD.MM.YYYY)",
                                        value=values['publication_date']))

            if values.get('purchase_price') not in (None, ''):
                try:
                    vals['purchase_price'] = self._to_float(values['purchase_price'])
                except ValueError:
                    row_errors.append(_("'%(value)s' is not a number", value=values['purchase_price']))

            if row_errors:
                errors.append(_("Row %(row)s: %(errors)s", row=row_number, errors='; '.join(row_errors)))
            elif isbn in existing:
                if self.update_existing:
                    to_update.append((row_number, existing[isbn], vals))
                else:
                    skipped.append(str(row_number))
            else:
                to_create.append((row_number, vals))
        return to_create, to_update, skipped, errors

    def _set_authors(self, vals_list):
        """Replace author names in ``vals_list`` with partner ids, creating missing authors."""
        names = {vals['author_id'] for vals in vals_list if isinstance(vals.get('author_id'), str)}
        if not names:
            return
        Partner = self.env['res.partner']
        partners = {}
        for partner in Partner.search([('name', 'in', list(names))]):
            partners.setdefault(partner.name, partner)
        missing = sorted(names - partners.keys())
        for partner in Partner.create([{'name': name} for name in missing]):
            partners[partner.name] = partner
        for vals in vals_list:
            if isinstance(vals.get('author_id'), str):
                vals['author_id'] = partners[vals['author_id']].id

    @staticmethod
    def _to_text(value):
        if value is None:
            return ''
        # Excel зберігає ISBN без дефісів як число: 9780261102354.0 -> "9780261102354"
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        return str(value).strip()

    @staticmethod
    def _to_date(value):
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        for date_format in DATE_FORMATS:
            try:
                return datetime.strptime(str(value).strip(), date_format).date()
            except ValueError:
                continue
        raise ValueError(value)

    @staticmethod
    def _to_float(value):
        if isinstance(value, (int, float)):
            return float(value)
        # "1 250,50" з української локалі -> 1250.5
        number = float(str(value).replace('\xa0', '').replace(' ', '').replace(',', '.'))
        # float() приймає також "nan", "inf" - такій ціні в базі не місце
        if not math.isfinite(number):
            raise ValueError(value)
        return number
