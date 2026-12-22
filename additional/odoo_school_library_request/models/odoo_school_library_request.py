from odoo import fields, models
from odoo.exceptions import UserError


class OSLRequest(models.Model):
    """A request a visitor sends from the website form /library/request.

    Every field here matches one element of the HTML form: the comment next
    to a field names the element that fills it. Librarians process requests
    in the backend: reserve the book, create a suggested book or reject.
    """

    _name = 'odoo.school.library.request'
    # mail.thread - історія змін та чаттер: бібліотекар бачить, хто та коли
    # обробив заявку
    _inherit = ['mail.thread']
    _description = 'Library Request'
    _order = 'create_date desc'

    # <input type="text" name="name" required>
    name = fields.Char(
        string='Full Name',
        required=True,
    )
    # <input type="email" name="email" required>
    email = fields.Char(
        required=True,
    )
    # <input type="tel" name="phone">
    phone = fields.Char()
    # <input type="radio" name="request_type" value="reserve|suggest">
    request_type = fields.Selection(
        [('reserve', 'Reserve a book'),
         ('suggest', 'Suggest a new book')],
        required=True,
        default='reserve',
    )
    # <select name="book_id"> - опції будує контролер із наявних книг
    book_id = fields.Many2one(
        comodel_name='odoo.school.library.book',
        string='Book',
    )
    # <input type="text" name="book_title"> - назва книги, якої ще немає
    book_title = fields.Char(
        string='Suggested Title',
    )
    # <input type="date" name="desired_date">
    desired_date = fields.Date()
    # <textarea name="note">
    note = fields.Text()
    # <input type="checkbox" name="tos_accepted">
    tos_accepted = fields.Boolean(
        string='Terms Accepted',
    )
    # <input type="file" name="document">. attachment=True - вміст файлу
    # лежить в ir.attachment (filestore), не в колонці таблиці
    document = fields.Binary(
        attachment=True,
    )
    # Ім'я файлу браузер надсилає разом із вмістом, Binary його не зберігає
    document_name = fields.Char()
    state = fields.Selection(
        [('new', 'New'),
         ('done', 'Done'),
         ('rejected', 'Rejected')],
        default='new',
        required=True,
        tracking=True,
    )
    created_book_id = fields.Many2one(
        comodel_name='odoo.school.library.book',
        string='Created Book',
        readonly=True,
        copy=False,
    )

    def action_create_book(self):
        """Create the suggested book in the catalogue and close the request."""
        self.ensure_one()
        # Кнопку сховано після обробки заявки, але метод доступний через RPC:
        # без перевірки повторний виклик створив би другу книгу
        if self.state != 'new':
            raise UserError(self.env._("This request is already processed."))
        if self.request_type != 'suggest' or not self.book_title:
            raise UserError(self.env._("Only a book suggestion with a title can create a book."))
        book = self.env['odoo.school.library.book'].create({'name': self.book_title})
        self.write({'created_book_id': book.id, 'state': 'done'})
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'odoo.school.library.book',
            'res_id': book.id,
            'view_mode': 'form',
        }

    def action_done(self):
        self.write({'state': 'done'})

    def action_reject(self):
        self.write({'state': 'rejected'})
