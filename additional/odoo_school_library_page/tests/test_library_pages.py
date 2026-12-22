from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install', 'osl_page')
class TestLibraryPages(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Book = cls.env['odoo.school.library.book']
        author = cls.env['res.partner'].create({'name': 'Ivan Franko'})
        cls.available = Book.create({
            'name': 'Zakhar Berkut', 'isbn': '978-osl-1', 'author_id': author.id, 'purchase_price': 4321.0})
        cls.taken = Book.create({'name': 'Hidden Book', 'isbn': '978-osl-2', 'inventory_state': 'out_of_stock'})
        cls.other = Book.create({'name': 'Kobzar', 'isbn': '978-osl-3'})

    def test_static_page_from_module(self):
        page = self.env.ref('odoo_school_library_page.library_page')
        self.assertEqual(page.url, '/library')
        response = self.url_open('/library')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Бібліотека <strong>Odoo School</strong>', response.text)
        # Блоки мають data-snippet - редактор бачить їх як звичайні блоки
        self.assertIn('data-snippet="s_call_to_action"', response.text)

    def test_menu_added_to_website(self):
        website = self.env['website'].get_current_website()
        menu = self.env['website.menu'].search([('url', '=', '/library'), ('website_id', '=', website.id)])
        self.assertTrue(menu, 'The template menu is copied into the website menu')

    def test_catalog_lists_only_available_books(self):
        response = self.url_open('/library/books')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Zakhar Berkut', response.text)
        self.assertIn('Ivan Franko', response.text)
        self.assertNotIn('Hidden Book', response.text)
        # sudo() в контролері не повинен вивести закриті поля
        self.assertNotIn('4321', response.text)
        self.assertIn('oe_structure_osl_library_books_top', response.text)

    def test_catalog_search(self):
        response = self.url_open('/library/books?search=franko')
        self.assertIn('Zakhar Berkut', response.text)
        self.assertNotIn('Kobzar', response.text)
        response = self.url_open('/library/books?search=<script>')
        self.assertNotIn('<script>', response.text.split('</header>')[-1].split('<footer')[0])
        self.assertIn('нічого не знайдено', response.text)
